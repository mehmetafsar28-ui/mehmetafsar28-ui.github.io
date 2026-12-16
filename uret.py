"""veri.json, ayarlar.json ve takvim.json dosyalarından siteyi yayin/ klasörüne yazar."""
import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from html import escape
from pathlib import Path

KLASOR = Path(__file__).parent
TR = timezone(timedelta(hours=3))
AYLAR = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()

MASKOT = """<svg class="maskot" viewBox="140 110 800 {yuk}" aria-hidden="true">
<circle cx="540" cy="590" r="362" fill="#edab5c"/><path d="M152 400C152 240 320 127 540 127S928 240 928 400Z" fill="#ff7a18"/>
<rect x="150" y="380" width="780" height="86" fill="#c64514"/><text x="540" y="450" text-anchor="middle" font-size="78" font-weight="1000" fill="#ffce45">404</text>
<g fill="#fff" stroke="#1a120b" stroke-width="11"><circle cx="400" cy="585" r="90"/><circle cx="680" cy="585" r="90"/></g>
<g class="bebek"><circle cx="400" cy="585" r="38" fill="#1a120b"/><circle cx="400" cy="567" r="10" fill="#fff"/><circle cx="680" cy="585" r="38" fill="#1a120b"/><circle cx="680" cy="567" r="10" fill="#fff"/></g>
<path d="M475 731Q540 780 605 731" fill="none" stroke="#3d1f0f" stroke-width="17"/></svg>"""


YT_LOGO = '<svg class="logo" viewBox="0 0 28 20" aria-hidden="true"><rect width="28" height="20" rx="5.5" fill="#f03"/><path d="M11.2 5.7v8.6l7.4-4.3z" fill="#fff"/></svg>'
IG_LOGO = ('<svg class="logo ig" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2.1">'
           '<rect x="2" y="2" width="20" height="20" rx="5.8"/><circle cx="12" cy="12" r="4.7"/><circle cx="17.7" cy="6.3" r="1.35" fill="currentColor" stroke="none"/></svg>')


def temiz_baslik(b):
    """Sondaki etiketleri ve emojileri atar."""
    b = re.sub(r"(\s*#[\wçğıöşüÇĞİÖŞÜ]+)+\s*$", "", b)
    return re.sub(r"[\U0001F000-\U0001FAFF☀-➿️]+\s*$", "", b).strip()


def tarih_yaz(iso):
    t = datetime.fromisoformat(iso).astimezone(TR)
    return f"{t.day} {AYLAR[t.month - 1]} {t.year}"


def aciklama_html(metin):
    """Açıklamayı güvenli HTML'e çevirir, bağlantıları tıklanır yapar, etiket satırlarını atar."""
    satirlar = [s for s in metin.splitlines() if not re.fullmatch(r"\s*(#\S+\s*)+", s)]
    parcalar = re.split(r"(https?://[^\s<>\"]+)", "\n".join(satirlar).strip())
    cikti = []
    for i, p in enumerate(parcalar):
        if i % 2:
            url = p
            # Adresin kendi parantezi kalsın: wiki/Seljuk_(warlord)
            while url[-1] in ".,;:!?" or (url[-1] == ")" and url.count(")") > url.count("(")):
                url = url[:-1]
            son = p[len(url):]
            cikti.append(f'<a href="{escape(url)}" rel="noopener nofollow">{escape(url)}</a>{escape(son)}')
        else:
            cikti.append(escape(p))
    return "".join(f"<p>{b.strip().replace(chr(10), '<br>')}</p>"
                   for b in re.split(r"\n\s*\n", "".join(cikti)) if b.strip())


def ozet(metin, sinir=155):
    ilk = " ".join(metin.split("\n\n")[0].split())
    return ilk if len(ilk) <= sinir else ilk[:sinir].rsplit(" ", 1)[0] + "…"


def json_gom(veri):
    return json.dumps(veri, ensure_ascii=False).replace("<", "\\u003c")


def kapak(kimlik):
    return f"https://i.ytimg.com/vi/{kimlik}/hq720.jpg"


DONEMLER = ((500, "Eski Çağ", "eski-cag"), (1453, "Orta Çağ", "orta-cag"), (1800, "1453–1799", "1453"),
            (1900, "1800'ler", "1800ler"), (2000, "1900'ler", "1900ler"), (9999, "2000'ler", "2000ler"))


def basliktaki_yil(baslik):
    """Başlıkta tek başına duran 1000–2029 arası yıl. 1.900 ya da 28.800 gibi sayılar yıl sayılmaz."""
    m = re.search(r"(?<![\d.,])(1\d{3}|20[0-2]\d)(?![\d.,]\d|\d)", baslik)
    return int(m[1]) if m else None


def ara_yazisi(once, sonra):
    """İki olay arasındaki boşluk. Yıllardan biri kesin değilse yuvarlanır."""
    fark = sonra["yil"] - once["yil"] - (1 if once["yil"] < 0 < sonra["yil"] else 0)
    if fark < 50:
        return ""
    if once["yazi"] == str(once["yil"]) and sonra["yazi"] == str(sonra["yil"]):
        return f"{fark} yıl sonra"
    return f"yaklaşık {f'{round(fark, -1 if fark < 300 else -2):,}'.replace(',', '.')} yıl sonra"


class Site:
    def __init__(self, ayar, veri, takvim, tarih=None):
        self.ayar, self.takvim, self.sayac = ayar, takvim, veri.get("sayac", {})
        self.v = {k: {**d, "id": k, "baslik": temiz_baslik(d["baslik"])} for k, d in veri["videolar"].items()}
        self.yeni = sorted(self.v.values(), key=lambda d: d["tarih"], reverse=True)
        self.seriler = []
        for g in ayar["gruplar"]:
            for s in g["seriler"]:
                kimlikler = [k for k in veri["listeler"].get(s["liste"], []) if k in self.v]
                if kimlikler:
                    self.seriler.append({**s, "grup": g["ad"], "videolar": kimlikler})
        self.olaylar = self.tarihle(tarih or {"olaylar": [], "disarida": []})

    def tarihle(self, tarih):
        """Aynı yılın videoları tek olayda birleşir, olaylar eskiden yeniye sıralanır."""
        yillar = {o["id"]: (o["yil"], o.get("yazi") or str(o["yil"])) for o in tarih["olaylar"]}
        for k, d in self.v.items():
            yil = basliktaki_yil(d["baslik"])
            if yil and k not in yillar and k not in tarih["disarida"]:
                yillar[k] = (yil, str(yil))
        olaylar = {}
        for k, (yil, yazi) in yillar.items():
            if k in self.v:
                olaylar.setdefault((yil, yazi), []).append(self.v[k])
        return [{"yil": y, "yazi": z, "kimlik": f"y{y}" if y > 0 else f"mo{-y}", "videolar": sorted(vs, key=lambda d: d["short"])}
                for (y, z), vs in sorted(olaylar.items(), key=lambda x: x[0])]

    def sayfa(self, yol, baslik, aciklama, govde, sinif="", resim=None):
        a = self.ayar
        adres = a["adres"] + yol
        resim = resim or a["adres"] + "/dosya/paylasim.jpg"
        tam = baslik if "Gerçek Gibi 404" in baslik else f"{baslik} | Gerçek Gibi 404"
        return f"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(tam)}</title><meta name="description" content="{escape(aciklama)}">
<link rel="canonical" href="{adres}"><meta name="theme-color" content="#0b1a38">
<meta property="og:type" content="website"><meta property="og:locale" content="tr_TR"><meta property="og:site_name" content="Gerçek Gibi 404">
<meta property="og:title" content="{escape(baslik)}"><meta property="og:description" content="{escape(aciklama)}">
<meta property="og:url" content="{adres}"><meta property="og:image" content="{resim}"><meta name="twitter:card" content="summary_large_image">
<link rel="icon" href="/dosya/simge.png"><link rel="preload" href="/dosya/nunito.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/dosya/stil.css"><script src="/dosya/site.js" defer></script></head>
<body class="{sinif}"><a class="atla" href="#icerik">İçeriğe geç</a>
<header class="ust"><a class="marka" href="/"><img src="/dosya/simge.png" alt="" width="40" height="40">Gerçek Gibi 404</a>
<nav aria-label="Ana menü"><a href="/#seriler">Seriler</a><a href="/tarih/">Tarih çizgisi</a><a href="/videolar/">Videolar</a><a href="/#hakkinda">Hakkında</a><a href="/iletisim/">Bize ulaşın</a></nav>
<a class="sosyal" href="{a['instagram']}" aria-label="Instagram">{IG_LOGO}</a>
<a class="dugme abone" href="{a['youtube']}?sub_confirmation=1" aria-label="YouTube'da abone ol">{YT_LOGO}Abone ol</a></header>
<main id="icerik">{govde}</main>
<footer class="alt"><p>Gerçek Gibi 404</p><nav aria-label="Alt menü"><a href="{a['youtube']}">{YT_LOGO}YouTube</a><a href="{a['instagram']}">{IG_LOGO}Instagram</a>{f'<a href="mailto:{a["eposta"]}">{a["eposta"]}</a>' if a.get("eposta") else ""}<a href="/iletisim/">Bize ulaşın</a>{'<a href="/rehberler/">Rehberler</a>' if a.get("rehberler") else ""}<a href="/is-birligi/">İş birliği</a><a href="/nasil-hazirliyoruz/">Nasıl hazırlıyoruz?</a><a href="/gizlilik/">Gizlilik</a></nav></footer>
</body></html>"""

    def kart(self, d, sira=None, etiket="h3"):
        tur = "kisa" if d["short"] else "uzun"
        no = f"{sira}. " if sira else ""
        return (f'<a class="kart {tur}" href="/video/{d["id"]}/"><span class="kapak">'
                f'<img src="{kapak(d["id"])}" alt="" loading="lazy" width="1280" height="720"></span>'
                f'<{etiket}>{no}{escape(d["baslik"])}</{etiket}><time datetime="{d["tarih"]}">{tarih_yaz(d["tarih"])}</time></a>')

    def anasayfa(self):
        a = self.ayar
        uzun = [d for d in self.yeni if not d["short"]][:4]
        kisa = [d for d in self.yeni if d["short"]][:8]
        gruplar = ""
        for g in a["gruplar"]:
            kutular = ""
            for s in (x for x in self.seriler if x["grup"] == g["ad"]):
                uzunlar = [k for k in s["videolar"] if not self.v[k]["short"]]
                kapaklar = "".join(f'<img src="{kapak(k)}" alt="" loading="lazy">' for k in uzunlar[:1] or s["videolar"][:3])
                kutular += (f'<a class="seri" href="/seri/{s["slug"]}/"><span class="serit">{kapaklar}</span>'
                            f'<h4>{escape(s["ad"])}</h4><p>{escape(s["aciklama"])} <b>{len(s["videolar"])} video</b></p></a>')
            if kutular:
                gruplar += f'<section class="grup"><h3>{escape(g["ad"])}</h3><div class="seriler">{kutular}</div></section>'
        takvim = [{**y, "zaman": y["zaman"] + ":00+03:00" if "T" in y["zaman"] else y["zaman"]} for y in self.takvim["yayinlar"]]
        sayac = "".join(f'<a href="{a[ad]}">{logo}<b>{escape(self.sayac[ad])}</b> {birim}</a>'
                        for ad, logo, birim in (("youtube", YT_LOGO, "abone"), ("instagram", IG_LOGO, "takipçi")) if self.sayac.get(ad))
        sayac = f'<p class="sayac">{sayac}</p>' if sayac else ""
        govde = f"""<section class="giris"><div class="giris-ic"><h1>Tarihten ve deneylerden şaşırtıcı hikâyeler</h1>
<form class="ara" action="/videolar/" role="search"><label class="gizli" for="ara">Video ara</label>
<input id="ara" name="ara" type="search" placeholder="Selçuklu, penguen, deney" autocomplete="off"><button class="dugme">Video ara</button></form>
<button class="dugme ikinci" id="rastgele" type="button" hidden>Rastgele bir video aç</button>{sayac}</div>{MASKOT.format(yuk=590)}</section>
<section class="yayin" id="yayin" hidden aria-label="Yayın saatleri"><div class="siradaki"><h2>Sıradaki yayın</h2><p class="ne-zaman"></p><p class="kalan"></p></div><ol class="sonrakiler"></ol></section>
<section class="bolum" id="son"><h2>Son uzun videolar</h2><div class="uzunlar">{"".join(self.kart(d) for d in uzun)}</div></section>
<section class="bolum"><div class="baslik-satiri"><h2>Son Shorts</h2><a href="/videolar/?tur=kisa">Bütün Shorts videoları</a></div><div class="kisalar" tabindex="0" role="region" aria-label="Son Shorts">{"".join(self.kart(d) for d in kisa)}</div></section>
{self.tarih_seridi()}<section class="bolum" id="seriler"><h2>Seriler</h2>{gruplar}</section>
<section class="hakkinda" id="hakkinda"><div><h2>Hakkında</h2>
<p>Gerçek Gibi 404 iki tür hikâye anlatır: tarihte yaşanmış olaylar ve bilgisayarda çalıştırılan deneyler.</p>
<p>Tarih videolarındaki çizimler temsilîdir. Deney videoları bir bilgisayar modelidir; sonuçları gerçek hayat için tavsiye değildir. Yapay zekâyı nerede kullandığımızı <a href="/nasil-hazirliyoruz/">Nasıl hazırlıyoruz?</a> sayfasında anlattık.</p>
<p>Bir konu önermek ya da bize ulaşmak istersen <a href="/iletisim/">Bize ulaşın</a> sayfasına bak.</p>
<a class="dugme" href="{a['youtube']}?sub_confirmation=1">{YT_LOGO}YouTube'da abone ol</a> <a class="dugme ikinci" href="{a['instagram']}">{IG_LOGO}Instagram'da takip et</a></div></section>
<script type="application/json" id="takvim">{json_gom(takvim)}</script>
<script type="application/json" id="kimlikler">{json_gom([d["id"] for d in self.yeni])}</script>"""
        return self.sayfa("/", "Gerçek Gibi 404: tarihten ve deneylerden şaşırtıcı hikâyeler",
                          "Türk ve Osmanlı tarihi, bilgisayar deneyleri ve şaşırtıcı gerçek hikâyeler. Gerçek Gibi 404 kanalının bütün videoları ve serileri.",
                          govde, "ana")

    def tarih_seridi(self):
        if not self.olaylar:
            return ""
        yillar = "".join(f'<li><a href="/tarih/#{o["kimlik"]}">{o["yazi"]}</a></li>' for o in self.olaylar)
        return (f'<section class="bolum yillar"><div class="baslik-satiri"><h2>Hangi yıla gidelim?</h2><a href="/tarih/">Tarih çizgisini aç</a></div>'
                f'<ol>{yillar}</ol></section>')

    def tarih(self):
        bolumler, gecis, onceki = "", "", None
        kalan = list(self.olaylar)
        for sinir, ad, kimlik in DONEMLER:
            satirlar = ""
            while kalan and kalan[0]["yil"] < sinir:
                o = kalan.pop(0)
                ara = ara_yazisi(onceki, o) if onceki else ""
                satirlar += ((f'<li class="ara-yil">{ara}</li>' if ara else "")
                             + f'<li class="olay" id="{o["kimlik"]}"><h3>{escape(o["yazi"])}</h3><div>{"".join(self.kart(d, etiket="h4") for d in o["videolar"])}</div></li>')
                onceki = o
            if satirlar:
                gecis += f'<a href="#{kimlik}">{ad}</a>'
                bolumler += f'<section class="donem" id="{kimlik}"><h2>{ad}</h2><ol>{satirlar}</ol></section>'
        govde = f"""<section class="bolum ilk cizgi"><h1>Tarih çizgisi</h1><p class="aciklama">Videolardaki olaylar, yaşandıkları yıla göre. En eskisi en üstte.</p>
<nav class="donemler" aria-label="Dönemler">{gecis}</nav>{bolumler}</section>"""
        return self.sayfa("/tarih/", "Tarih çizgisi", "Antik Mısır'dan bugüne: Gerçek Gibi 404 videolarındaki olaylar yıllara göre sıralı.", govde)

    def videolar(self):
        kartlar = ""
        for d in self.yeni:
            aranan = " ".join([d["baslik"]] + [s["ad"] for s in self.seriler if d["id"] in s["videolar"]])
            kartlar += f'<li data-tur="{"kisa" if d["short"] else "uzun"}" data-ara="{escape(aranan)}">{self.kart(d, etiket="h2")}</li>'
        govde = f"""<section class="bolum ilk"><h1>Videolar</h1>
<form class="ara suz" role="search"><label class="gizli" for="ara">Video ara</label><input id="ara" name="ara" type="search" placeholder="Video ya da seri ara" autocomplete="off">
<fieldset><legend class="gizli">Video türü</legend><label><input type="radio" name="tur" value="" checked><span>Hepsi</span></label><label><input type="radio" name="tur" value="uzun"><span>Uzun videolar</span></label><label><input type="radio" name="tur" value="kisa"><span>Shorts</span></label></fieldset></form>
<p id="sonuc" role="status"></p><ul class="liste" id="liste">{kartlar}</ul></section>"""
        return self.sayfa("/videolar/", "Videolar", "Gerçek Gibi 404 kanalındaki bütün uzun videolar ve Shorts.", govde)

    def seri(self, s):
        kartlar = "".join(f"<li>{self.kart(self.v[k], i if s['sirali'] else None, 'h2')}</li>"
                          for i, k in enumerate(s["videolar"], 1))
        govde = f"""<section class="bolum ilk"><a class="geri" href="/#seriler">Bütün seriler</a><h1>{escape(s['ad'])}</h1><p class="aciklama">{escape(s['aciklama'])}</p>
<ul class="liste">{kartlar}</ul></section>"""
        return self.sayfa(f"/seri/{s['slug']}/", s["ad"], f"{s['aciklama']} Serinin bütün videoları sırasıyla.", govde)

    def video(self, d):
        uye = [s for s in self.seriler if d["id"] in s["videolar"]]
        seri = ""
        if uye:
            s = uye[0]
            i = s["videolar"].index(d["id"])
            sonra = [self.v[k] for k in (s["videolar"][i + 1:] + s["videolar"][:i])[:4]]
            if sonra:
                seri = (f'<section class="bolum"><h2>Serinin diğer videoları</h2><ul class="liste">'
                        + "".join(f"<li>{self.kart(x)}</li>" for x in sonra) + "</ul></section>")
        baglar = " ".join(f'<a href="/seri/{s["slug"]}/">{escape(s["ad"])}</a>' for s in uye)
        for o in self.olaylar:
            if d in o["videolar"]:
                baglar += f' <a href="/tarih/#{o["kimlik"]}">Tarih çizgisinde: {escape(o["yazi"])}</a>'
        kisa_metin = ozet(d["aciklama"]) or d["baslik"]
        yt = f"https://www.youtube.com/watch?v={d['id']}"
        ld = {"@context": "https://schema.org", "@type": "VideoObject", "name": d["baslik"], "description": kisa_metin,
              "thumbnailUrl": kapak(d["id"]), "uploadDate": d["tarih"],
              "embedUrl": f"https://www.youtube-nocookie.com/embed/{d['id']}"}
        govde = f"""<article class="izle {'kisa' if d['short'] else 'uzun'}"><div class="oynatici" data-id="{d['id']}"><a href="{yt}" aria-label="Videoyu oynat: {escape(d['baslik'])}">
<img src="{kapak(d['id'])}" alt=""><span class="oynat" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M8 5v14l11-7z"/></svg></span></a></div>
<div class="bilgi"><h1>{escape(d['baslik'])}</h1><p class="kunye"><time datetime="{d['tarih']}">{tarih_yaz(d['tarih'])}</time> {baglar}</p>
<div class="metin">{aciklama_html(d['aciklama'])}</div><a class="dugme ikinci" href="{yt}">{YT_LOGO}YouTube'da aç</a></div></article>{seri}
<script type="application/ld+json">{json_gom(ld)}</script>"""
        return self.sayfa(f"/video/{d['id']}/", d["baslik"], kisa_metin, govde, resim=kapak(d["id"]))

    def gizlilik(self):
        govde = """<section class="bolum ilk duz"><h1>Gizlilik</h1>
<p>Bu sitede üyelik, form, reklam ve ziyaretçi takibi yok. Site çerez kullanmaz.</p>
<h2>Video kapakları ve videolar</h2><p>Kapak resimleri YouTube'un sunucusundan gelir. Bu yüzden sayfayı açtığında YouTube, IP adresin gibi teknik bilgileri görebilir.</p>
<p>Videoyu oynatana kadar YouTube oynatıcısı yüklenmez. Oynattığında video YouTube'un gelişmiş gizlilik modunda açılır ve Google'ın gizlilik politikası geçerli olur.</p>
<h2>Barındırma</h2><p>Siteyi barındıran şirket, güvenlik için IP adresi gibi bağlantı kayıtları tutabilir.</p></section>"""
        return self.sayfa("/gizlilik/", "Gizlilik", "Gerçek Gibi 404 sitesinin gizlilik bilgileri.", govde)

    def iletisim(self):
        a = self.ayar
        posta = a.get("eposta")
        govde = f"""<section class="bolum ilk duz"><h1>Bize ulaşın</h1>
<p>Soru, konu önerisi, düzeltme ya da iş birliği teklifi için bize yazabilirsin.</p>
{f'<h2>E-posta</h2><p><a class="dugme" href="mailto:{posta}">{posta}</a></p><p>Gelen her mesajı okuyoruz.</p>' if posta else ""}
<h2>İş birliği ve sponsorluk</h2><p>Marka, kurum ya da sponsorluk teklifin varsa önce kanal bilgilerine ve rakamlara göz at. Teklifinde kendini ve düşündüğün iş birliğini kısaca anlat.</p><p><a class="dugme" href="/is-birligi/">İş birliği sayfası</a></p>
<h2>Sosyal medya</h2><p>Video konusu önermek için bir videonun <a href="{a['youtube']}">YouTube</a> yorumlarına yazabilir ya da <a href="{a['instagram']}">Instagram</a>'dan mesaj gönderebilirsin.</p>
<p><a class="dugme ikinci" href="{a['youtube']}">{YT_LOGO}YouTube</a> <a class="dugme ikinci" href="{a['instagram']}">{IG_LOGO}Instagram</a></p>
<h2>Bir hata mı gördün?</h2><p>Bir videoda yanlış bilgi fark ettiysen videonun adını ve hatayı e-postayla gönder. Kontrol edip gerekirse düzeltiyoruz.</p></section>"""
        return self.sayfa("/iletisim/", "Bize ulaşın", "Gerçek Gibi 404 ile iletişim: e-posta, YouTube ve Instagram.", govde)

    def rehberler(self):
        liste = "".join(f'<h2>{escape(r["ad"])}</h2><p>{escape(r["aciklama"])}</p>'
                        f'<p><a class="dugme" href="/dosya/rehber/{r["dosya"]}" download aria-label="{escape(r["ad"])} rehberini indir">Rehberi indir</a> {escape(r["bilgi"])}</p>'
                        for r in self.ayar.get("rehberler", []))
        govde = f"""<section class="bolum ilk duz"><h1>Ücretsiz rehberler</h1>
<p>Videolarda sözünü ettiğimiz rehberler burada. Üyelik ve e-posta gerekmez.</p>
{liste}</section>"""
        return self.sayfa("/rehberler/", "Ücretsiz rehberler", "Gerçek Gibi 404 videolarında anlatılan ücretsiz rehberleri PDF olarak indir.", govde)

    def nasil(self):
        govde = """<section class="bolum ilk duz"><h1>Videolarımızı nasıl hazırlıyoruz?</h1>
<p>Gerçek Gibi 404'te yapay zekâ araçlarını açıkça kullanıyoruz. Bu sayfa neyin gerçek, neyin temsilî olduğunu anlatır.</p>
<h2>Araştırma ve senaryo</h2><p>Her video bir konu ve araştırma aşamasıyla başlar. Senaryo taslakları yapay zekâ araçlarıyla hazırlanır; iki ayrı yapay zekâ birbirinin metnini kontrol eder. Konuyu, senaryoyu ve yayını kanalın sahibi onaylar.</p>
<p>Yapay zekâ da insan da hata yapabilir. Bu yüzden düzeltme bildirimlerini önemsiyoruz.</p>
<h2>Anlatım sesi</h2><p>Videolardaki Türkçe anlatım, yapay zekâyla üretilmiş bir sestir. Gerçek bir kişinin sesi taklit edilmez.</p>
<h2>Görseller ve animasyon</h2><p>Tarih videolarındaki çizimler ve canlandırmalar temsilîdir. Bunlar o döneme ait fotoğraf ya da belge değildir; kişilerin yüzleri, kıyafetleri ve mekânlar hayal gücüyle çizilmiştir.</p>
<p>Bazı animasyonlar ve deney videoları bilgisayar koduyla hazırlanır.</p>
<h2>Deneyler</h2><p>"100 kişilik deney" gibi videolar bilgisayarda çalıştırılan modellerdir. Sonuçlar modelin kurallarına göre çıkar; gerçek hayat için tavsiye ya da kanıt değildir.</p>
<h2>Alternatif tarih</h2><p>"Ya şöyle olsaydı?" videoları kurgudur. Bu videolarda gerçekte yaşananla hayal edilen kısım açıkça ayrılır.</p>
<h2>YouTube etiketi</h2><p>Yapay zekâyla üretilmiş gerçekçi görüntü ya da ses içeren videolarda YouTube'un "değiştirilmiş veya yapay içerik" bildirimini kullanırız.</p>
<h2>Hata bildirimi</h2><p>Bir videoda yanlış bilgi gördüysen <a href="/iletisim/">Bize ulaşın</a> sayfasındaki e-posta adresine videonun adını ve hatayı yaz. Kontrol edip gerekirse düzeltme notu ekliyoruz.</p></section>"""
        return self.sayfa("/nasil-hazirliyoruz/", "Videolarımızı nasıl hazırlıyoruz?",
                          "Gerçek Gibi 404 videolarında yapay zekâ nerede kullanılır, neler temsilîdir ve hatalar nasıl düzeltilir.", govde)

    def is_birligi(self):
        a = self.ayar
        posta = a.get("eposta")
        sayilar = [(self.sayac[ad], birim, a[ad]) for ad, birim in (("youtube", "YouTube abonesi"), ("instagram", "Instagram takipçisi")) if self.sayac.get(ad)]
        sayilar.append((f"{len(self.v)}+", "video", "/videolar/"))
        sayac = "".join(f'<a href="{adres}"><b>{escape(s)}</b> {birim}</a>' for s, birim, adres in sayilar)
        seriler = "".join(f"<li><b>{escape(s['ad'])}:</b> {escape(s['aciklama'])}</li>" for s in self.seriler if s["slug"] != "kanal-hakkinda")
        govde = f"""<section class="bolum ilk duz"><h1>İş birliği</h1>
<p>Gerçek Gibi 404, Türk ve Osmanlı tarihini, bilgisayar deneylerini ve şaşırtıcı gerçek hikâyeleri anlatan Türkçe bir YouTube ve Instagram kanalıdır.</p>
<p class="sayac">{sayac}</p>
<h2>Ne yayınlıyoruz?</h2><p>Her gün bir kısa video (YouTube Shorts ve Instagram Reels) ve her hafta bir uzun belgesel.</p><ul>{seriler}</ul>
<h2>Neler yapabiliriz?</h2><ul><li>Bir videoda kısa sponsor bölümü</li><li>Konusu kanala uyan bir ürün ya da hizmetin tanıtımı</li><li>Müze, yayınevi, kurum ya da şehir için tarih anlatısı</li></ul>
<p>Sponsorlu videolar YouTube'da "ücretli tanıtım" olarak işaretlenir ve videoda açıkça söylenir.</p>
<h2>Neleri kabul etmiyoruz?</h2><p>Bahis ve kumar, yatırım tavsiyesi, kanıtlanmamış sağlık iddiaları ve siyasi propaganda içeren teklifler.</p>
<h2>İzleyici bilgisi</h2><p>Yaş, ülke ve izlenme gibi ayrıntılı veriler, teklif aşamasında YouTube Studio'dan güncel olarak paylaşılır.</p>
{f'<h2>Teklif gönder</h2><p>Kendini, markanı ve düşündüğün iş birliğini kısaca anlat.</p><p><a class="dugme" href="mailto:{posta}?subject=İş birliği">{posta}</a></p>' if posta else ""}
<p>Kanalın nasıl hazırlandığını <a href="/nasil-hazirliyoruz/">Videolarımızı nasıl hazırlıyoruz?</a> sayfasında okuyabilirsin.</p></section>"""
        return self.sayfa("/is-birligi/", "İş birliği", "Gerçek Gibi 404 ile sponsorluk ve iş birliği: kanal bilgileri, rakamlar ve iletişim.", govde)

    def yok(self):
        govde = f"""<section class="yok">{MASKOT.format(yuk=850)}<div><h1>Bu sayfa gerçek gibi ama yok</h1><p>Adres yanlış yazılmış ya da video yayından kalkmış olabilir.</p><a class="dugme" href="/videolar/">Videolara dön</a></div></section>"""
        return self.sayfa("/404.html", "Sayfa bulunamadı", "Aradığın sayfa bulunamadı.", govde)

    def sayfalar(self):
        yield "index.html", self.anasayfa()
        yield "videolar/index.html", self.videolar()
        yield "tarih/index.html", self.tarih()
        yield "gizlilik/index.html", self.gizlilik()
        yield "iletisim/index.html", self.iletisim()
        if self.ayar.get("rehberler"):
            yield "rehberler/index.html", self.rehberler()
        yield "nasil-hazirliyoruz/index.html", self.nasil()
        yield "is-birligi/index.html", self.is_birligi()
        yield "404.html", self.yok()
        for s in self.seriler:
            yield f"seri/{s['slug']}/index.html", self.seri(s)
        for d in self.yeni:
            yield f"video/{d['id']}/index.html", self.video(d)


def yaz(site, hedef):
    if hedef.exists():
        shutil.rmtree(hedef)
    shutil.copytree(KLASOR / "kaynak", hedef / "dosya")
    adresler = []
    for yol, icerik in site.sayfalar():
        dosya = hedef / yol
        dosya.parent.mkdir(parents=True, exist_ok=True)
        dosya.write_text(icerik, "utf-8")
        if yol != "404.html":
            adresler.append(site.ayar["adres"] + "/" + yol.removesuffix("index.html"))
    (hedef / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{a}</loc></url>" for a in adresler) + "</urlset>", "utf-8")
    (hedef / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {site.ayar['adres']}/sitemap.xml\n", "utf-8")
    (hedef / "CNAME").write_text(site.ayar["adres"].split("//")[1] + "\n", "utf-8")
    return len(adresler) + 1


def oku(ad):
    return json.loads((KLASOR / ad).read_text("utf-8"))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(yaz(Site(oku("ayarlar.json"), oku("veri.json"), oku("takvim.json"), oku("tarih.json")), KLASOR / "yayin"), "sayfa yazıldı")
