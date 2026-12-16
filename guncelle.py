"""Kanalın herkese açık YouTube akışlarını okur ve veri.json dosyasını günceller.
Anahtar, hesap ya da kredi kullanmaz. Okunamayan akışta eski veri korunur."""
import json
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from html import unescape
from pathlib import Path

KLASOR = Path(__file__).parent
AKIS = "https://www.youtube.com/feeds/videos.xml?"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "m": "http://search.yahoo.com/mrss/"}
AKIS_SINIRI = 15  # YouTube akışları en çok 15 video verir


def indir(url):
    istek = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Cookie": "SOCS=CAI", "Accept-Language": "tr"})
    for deneme in range(3):
        try:
            with urllib.request.urlopen(istek, timeout=25) as y:
                return y.read().decode("utf-8")
        except urllib.error.HTTPError as hata:
            if hata.code < 500 or deneme == 2:
                raise
        except OSError:
            if deneme == 2:
                raise
        time.sleep(2 * (deneme + 1))


def akisi_coz(xml):
    """Akıştaki videoları sırasıyla döndürür."""
    sonuc = []
    for e in ET.fromstring(xml).findall("a:entry", NS):
        bag = e.find("a:link", NS).get("href")
        sonuc.append({
            "id": e.findtext("yt:videoId", namespaces=NS),
            "kanal": e.findtext("yt:channelId", namespaces=NS),
            "baslik": e.findtext("a:title", namespaces=NS),
            "tarih": e.findtext("a:published", namespaces=NS),
            "aciklama": e.findtext("m:group/m:description", default="", namespaces=NS) or "",
            "short": "/shorts/" in bag,
        })
    return sonuc


def sayfadan_sira(sayfa):
    """Oynatma listesi sayfasındaki video sırası. Akış 15 videoda kesildiği için gerekir."""
    return list(dict.fromkeys(re.findall(r'"(?:contentId":"|entityId":"shorts-shelf-item-)([\w-]{11})"', sayfa)))


def yayinda_mi(kimlik, getir=indir):
    """Video silinmiş ya da gizlenmişse False. Emin olunamazsa True."""
    try:
        getir(f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v={kimlik}")
        return True
    except urllib.error.HTTPError as hata:
        return hata.code not in (400, 401, 403, 404)
    except OSError:
        return True


def guncelle(ayar, eski, getir=indir):
    videolar = {k: dict(v) for k, v in eski.get("videolar", {}).items()}
    listeler = {k: list(v) for k, v in eski.get("listeler", {}).items()}
    gorulen, uyari = set(), []

    def isle(kayitlar):
        for v in kayitlar:
            if v["kanal"] != ayar["kanal_kimligi"]:
                continue
            videolar[v["id"]] = {k: v[k] for k in ("baslik", "tarih", "aciklama", "short")}
            gorulen.add(v["id"])

    kanal_okundu = False
    try:
        isle(akisi_coz(getir(AKIS + "channel_id=" + ayar["kanal_kimligi"])))
        kanal_okundu = True
    except (OSError, ET.ParseError) as hata:
        uyari.append(f"Kanal akışı okunamadı: {hata}")

    for seri in (s for g in ayar["gruplar"] for s in g["seriler"]):
        kimlik = seri["liste"]
        try:
            kayitlar = akisi_coz(getir(AKIS + "playlist_id=" + kimlik))
        except (OSError, ET.ParseError) as hata:
            uyari.append(f"{seri['ad']} okunamadı: {hata}")
            continue
        isle(kayitlar)
        sira = [v["id"] for v in kayitlar]
        eski_sira = listeler.get(kimlik, [])
        tam = []
        if sira:
            try:
                tam = sayfadan_sira(getir("https://www.youtube.com/playlist?list=" + kimlik))
            except OSError as hata:
                uyari.append(f"{seri['ad']} sırası okunamadı: {hata}")
        if tam and set(sira) <= set(tam):
            sira = tam
        elif set(sira) == set(eski_sira):
            sira = eski_sira
        elif len(sira) >= AKIS_SINIRI:
            sira += [v for v in eski_sira if v not in sira]
        listeler[kimlik] = sira

    if kanal_okundu:
        for kimlik in [k for k in videolar if k not in gorulen]:
            if not yayinda_mi(kimlik, getir):
                del videolar[kimlik]
    listeler = {k: [v for v in s if v in videolar] for k, s in listeler.items()}
    return {"videolar": videolar, "listeler": listeler}, uyari


SAYI = r"([\d.,]+(?: ?(?:bin|milyon|B|Mn))?)"


def sayaclar(ayar, eski, getir=indir):
    """Herkese açık sayfalarda yazan abone ve takipçi sayısı. Okunamazsa son bilinen sayı kalır."""
    sonuc, uyari = dict(eski), []
    for ad, url, desen in (("youtube", ayar["youtube"] + "?hl=tr", rf'"accessibilityLabel":"{SAYI} abone\b'),
                           ("instagram", ayar["instagram"], rf'content="{SAYI} Takipçi\b')):
        try:
            bulunan = re.search(desen, unescape(getir(url)))
        except OSError as hata:
            uyari.append(f"{ad} sayacı okunamadı: {hata}")
            continue
        if bulunan:
            sonuc[ad] = re.sub(r" ?B$", " bin", re.sub(r" ?Mn$", " milyon", bulunan[1]))
        else:
            uyari.append(f"{ad} sayacı sayfada bulunamadı")
    return sonuc, uyari


def main():
    ayar = json.loads((KLASOR / "ayarlar.json").read_text("utf-8"))
    yol = KLASOR / "veri.json"
    eski = json.loads(yol.read_text("utf-8")) if yol.exists() else {}
    yeni, uyari = guncelle(ayar, eski)
    yeni["sayac"], ek = sayaclar(ayar, eski.get("sayac", {}))
    uyari += ek
    for u in uyari:
        print("UYARI:", u)
    if not yeni["videolar"]:
        sys.exit("Hiç video okunamadı, veri.json değiştirilmedi.")
    yol.write_text(json.dumps(yeni, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
    print(f"{len(yeni['videolar'])} video, {sum(bool(v) for v in yeni['listeler'].values())} dolu seri")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
