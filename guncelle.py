"""Kanalın herkese açık YouTube akışlarını okur ve veri.json dosyasını günceller.
Anahtar, hesap ya da kredi kullanmaz. Okunamayan akışta eski veri korunur."""
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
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


def tam_liste(sayfa):
    """Yükleme listesi sayfası, sayfada yazan video sayısı kadar video içeriyorsa o listeyi döndürür, yoksa None.
    Bu liste yalnız herkese açık videoları içerir: gizli ve liste dışı videolar burada görünmez."""
    sayi = re.search(r'"numVideosText":\{"runs":\[\{"text":"([\d.,]+)"', sayfa)
    kimlikler = sayfadan_sira(sayfa)
    return kimlikler if sayi and kimlikler and int(re.sub(r"\D", "", sayi[1])) == len(kimlikler) else None


AYLAR = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]


def ara(veri, anahtar):
    """İç içe veride anahtarın ilk değerini bulur."""
    for v in (veri.values() if isinstance(veri, dict) else veri if isinstance(veri, list) else ()):
        if isinstance(veri, dict) and anahtar in veri:
            return veri[anahtar]
        bulunan = ara(v, anahtar)
        if bulunan is not None:
            return bulunan
    return None


def gorunen_bilgi(kimlik, sayfa, simdi=None):
    """YouTube oynatıcı bilgisini vermediğinde (GitHub'da böyle) sayfada görünen yazılardan okur."""
    m = re.search(r"ytInitialData\s*=\s*(?={)", sayfa)
    adres = re.search(r'<link rel="canonical" href="([^"]+)"', sayfa)
    if not m or not adres or kimlik not in adres[1]:
        return None
    veri = json.JSONDecoder().raw_decode(sayfa[m.end():])[0].get("contents", {})
    ust, alt = ara(veri, "videoPrimaryInfoRenderer") or {}, ara(veri, "videoSecondaryInfoRenderer") or {}
    baslik = "".join(r.get("text", "") for r in ust.get("title", {}).get("runs", []))
    kanal = ara(alt.get("owner", {}), "browseId")
    gun = re.search(rf"(\d+) ({'|'.join(AYLAR)})\w* (\d{{4}})", ust.get("dateText", {}).get("simpleText", ""))
    if not (baslik and kanal and gun):
        return None
    tarih = datetime(int(gun[3]), AYLAR.index(gun[2]) + 1, int(gun[1]), 12, tzinfo=timezone.utc)
    tarih = once_kac(json.dumps(ust.get("relativeDateText", {}), ensure_ascii=False), simdi) or tarih
    # Uzun adresler "..." ile kısaltılmış görünür; tam adres bağlantının içindedir. Konumlar UTF-16 sayılır.
    metin = alt.get("attributedDescription", {})
    ham = metin.get("content", "").encode("utf-16-le")
    for r in sorted(metin.get("commandRuns", []), key=lambda r: -r.get("startIndex", 0)):
        url = (ara(r, "urlEndpoint") or {}).get("url", "")
        hedef = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("q", [""])[0]
        if hedef.startswith("http"):
            bas = r.get("startIndex", 0) * 2
            ham = ham[:bas] + hedef.encode("utf-16-le") + ham[bas + r["length"] * 2:]
    return {"id": kimlik, "kanal": kanal, "baslik": baslik, "tarih": tarih.isoformat(),
            "aciklama": ham.decode("utf-16-le"), "short": "/shorts/" in adres[1]}


def once_kac(metin, simdi=None):
    """"15 saat önce" yazısını tarihe çevirir. Saat düzeyinde yazı yoksa None."""
    once = re.search(r"(\d+) (saniye|dakika|saat) önce", metin)
    if not once:
        return None
    birim = {"saniye": "seconds", "dakika": "minutes", "saat": "hours"}[once[2]]
    return (simdi or datetime.now(timezone.utc)).replace(microsecond=0) - timedelta(**{birim: int(once[1])})


def listedeki_basliklar(sayfa, simdi=None):
    """Oynatma listesi sayfasındaki video kartları. Açıklama bu sayfada yoktur; kayıt "eksik" işaretlenir."""
    m = re.search(r"ytInitialData\s*=\s*(?={)", sayfa)
    sonuc = {}

    def gez(o):
        if isinstance(o, list):
            for v in o:
                gez(v)
        elif isinstance(o, dict):
            ust = ara(o.get("metadata", {}), "title") if o.get("contentId") else None
            if not (isinstance(ust, dict) and ust.get("content")):
                for v in o.values():
                    gez(v)
                return
            sure = re.search(r'"text": "((?:\d+:)?\d+:\d\d)"', json.dumps(o.get("contentImage", {})))
            saniye = 0
            for parca in (sure[1].split(":") if sure else []):
                saniye = saniye * 60 + int(parca)
            tarih = once_kac(json.dumps(o["metadata"], ensure_ascii=False), simdi) or (simdi or datetime.now(timezone.utc)).replace(microsecond=0)
            sonuc[o["contentId"]] = {"baslik": ust["content"], "tarih": tarih.isoformat(), "aciklama": "",
                                     "short": 0 < saniye <= 180, "eksik": True}

    if m:
        gez(json.JSONDecoder().raw_decode(sayfa[m.end():])[0])
    return sonuc


def videoyu_oku(kimlik, getir=indir):
    """Akış bozukken tek videonun bilgisini kendi sayfasından okur. Okunamazsa None."""
    sayfa = getir("https://www.youtube.com/watch?v=" + kimlik)

    def bul(desen):
        m = re.search(desen, sayfa)
        return m and m[1]

    metin = r'("(?:[^"\\]|\\.)*")'
    baslik = bul(rf'"videoDetails":\{{"videoId":"{re.escape(kimlik)}","title":{metin}')
    kanal, tarih = bul(r'"externalChannelId":"([^"]+)"'), bul(r'"publishDate":"([^"]+)"')
    if not (baslik and kanal and tarih):
        return gorunen_bilgi(kimlik, sayfa)
    return {"id": kimlik, "kanal": kanal, "baslik": json.loads(baslik),
            "tarih": datetime.fromisoformat(tarih).astimezone(timezone.utc).isoformat(),
            "aciklama": json.loads(bul(rf'"shortDescription":{metin}') or '""'),
            "short": f'<link rel="canonical" href="https://www.youtube.com/shorts/{kimlik}"' in sayfa}


def yayinda_mi(kimlik, getir=indir):
    """Video silinmiş ya da gizlenmişse False. Emin olunamazsa True."""
    try:
        getir(f"https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v={kimlik}")
        return True
    except urllib.error.HTTPError as hata:
        return hata.code not in (400, 401, 403, 404)
    except OSError:
        return True


def guncelle(ayar, eski, getir=indir, simdi=None):
    videolar = {k: dict(v) for k, v in eski.get("videolar", {}).items()}
    listeler = {k: list(v) for k, v in eski.get("listeler", {}).items()}
    gorulen, uyari = set(), []
    simdi = simdi or datetime.now(timezone.utc)
    bugun = simdi.date().isoformat()
    yuklemeler_tam = None

    def isle(kayitlar):
        for v in kayitlar:
            if v["kanal"] != ayar["kanal_kimligi"]:
                continue
            yeni = {k: v[k] for k in ("baslik", "tarih", "aciklama", "short")}
            onceki = videolar.get(v["id"])
            # Başlık ya da açıklama gerçekten değiştiyse değişikliğin görüldüğü gün saklanır (site haritası için).
            if onceki and (onceki["baslik"], onceki["aciklama"]) != (yeni["baslik"], yeni["aciklama"]):
                yeni["degisti"] = bugun
            elif onceki and onceki.get("degisti"):
                yeni["degisti"] = onceki["degisti"]
            if onceki and onceki.get("liste_disi"):
                yeni["liste_disi"] = True
            videolar[v["id"]] = yeni
            gorulen.add(v["id"])

    kanal_okundu = False
    try:
        isle(akisi_coz(getir(AKIS + "channel_id=" + ayar["kanal_kimligi"])))
        kanal_okundu = True
        try:
            yuklemeler_tam = tam_liste(getir("https://www.youtube.com/playlist?list=UU" + ayar["kanal_kimligi"][2:]))
        except (OSError, ValueError) as hata:
            uyari.append(f"Yükleme listesi okunamadı, liste dışı kontrolü atlandı: {hata}")
    except (OSError, ET.ParseError) as hata:
        uyari.append(f"Kanal akışı okunamadı, sayfalardan okunuyor: {hata}")
        # Yedek yol: "UU" listesi kanalın bütün yüklemeleridir, en yenisi başta.
        try:
            sayfa = getir("https://www.youtube.com/playlist?list=UU" + ayar["kanal_kimligi"][2:])
            yuklemeler, kartlar = sayfadan_sira(sayfa), listedeki_basliklar(sayfa)
            yuklemeler_tam = tam_liste(sayfa)
        except (OSError, ValueError) as hata2:
            yuklemeler, kartlar = [], {}
            uyari.append(f"Yükleme listesi okunamadı: {hata2}")
        gorulen.update(v for v in yuklemeler if v in videolar)
        kanal_okundu = bool(yuklemeler)
        for kimlik in yuklemeler:
            if kimlik in videolar and kimlik in kartlar and videolar[kimlik]["baslik"] != kartlar[kimlik]["baslik"]:
                videolar[kimlik]["baslik"] = kartlar[kimlik]["baslik"]
                videolar[kimlik]["degisti"] = bugun
        # YouTube sık isteği reddeder: yalnız yeni ya da eksik videoların sayfası, turda en çok 3 tane açılır.
        yeniler = [k for k in yuklemeler if k not in videolar or videolar[k].get("eksik")]
        for i, kimlik in enumerate(yeniler):
            try:
                kayit = videoyu_oku(kimlik, getir) if i < 3 else None
            except (OSError, ValueError):
                kayit = None
            if kayit:
                isle([kayit])
            else:
                uyari.append(f"Açıklaması sonra tamamlanacak: {kimlik}")
                if kimlik in kartlar:
                    videolar.setdefault(kimlik, kartlar[kimlik])

    for seri in (s for g in ayar["gruplar"] for s in g["seriler"]):
        kimlik = seri["liste"]
        try:
            kayitlar = akisi_coz(getir(AKIS + "playlist_id=" + kimlik))
        except (OSError, ET.ParseError) as hata:
            uyari.append(f"{seri['ad']} akışı okunamadı, sayfadan okunuyor: {hata}")
            try:
                tam = sayfadan_sira(getir("https://www.youtube.com/playlist?list=" + kimlik))
            except OSError as hata2:
                tam = []
                uyari.append(f"{seri['ad']} sayfası okunamadı: {hata2}")
            if tam:
                listeler[kimlik] = tam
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
    # Liste dışı: video tam yükleme listesinde yoksa artık herkese açık değildir (oEmbed liste dışı videoyu ayırt etmez).
    # Liste okunamaz ya da eksik görünürse hiçbir işaret değişmez. Konu sayfaları liste dışı videoya bağlıysa yayınlanmaz.
    if yuklemeler_tam is not None:
        for kimlik, v in videolar.items():
            if kimlik in yuklemeler_tam or kimlik in gorulen:
                v.pop("liste_disi", None)
            else:
                v["liste_disi"] = True
    listeler = {k: [v for v in s if v in videolar] for k, s in listeler.items()}
    sonuc = {"videolar": videolar, "listeler": listeler}
    # Son başarılı kanal okuması: konu sayfası, yayın günü bu tarihten sonraysa (eski veriyle) yayınlanmaz.
    dogrulama = simdi.replace(microsecond=0).isoformat() if kanal_okundu else eski.get("son_dogrulama")
    if dogrulama:
        sonuc["son_dogrulama"] = dogrulama
    return sonuc, uyari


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
        print("::warning::" + u.replace("\n", " "))  # GitHub'ın çalışma sayfasında görünür
    if not yeni["videolar"]:
        sys.exit("Hiç video okunamadı, veri.json değiştirilmedi.")
    yol.write_text(json.dumps(yeni, ensure_ascii=False, indent=1, sort_keys=True), "utf-8")
    print(f"{len(yeni['videolar'])} video, {sum(bool(v) for v in yeni['listeler'].values())} dolu seri")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
