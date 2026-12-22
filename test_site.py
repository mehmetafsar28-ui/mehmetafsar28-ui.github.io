import json
import re
import tempfile
import unittest
import urllib.error
from pathlib import Path

import guncelle
import uret

KANAL = "UC1"


def akis(*videolar, kanal=KANAL):
    return ('<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/">'
            + "".join(f'<entry><yt:videoId>{i}</yt:videoId><yt:channelId>{kanal}</yt:channelId><title>{b}</title>'
                      f'<link href="https://www.youtube.com/{"shorts/" if s else "watch?v="}{i}"/><published>2026-12-01T22:30:00+00:00</published>'
                      f'<media:group><media:description>a</media:description></media:group></entry>' for i, b, s in videolar) + "</feed>")


AYAR = {"adres": "https://ornek.com", "youtube": "https://y", "instagram": "https://i", "kanal_kimligi": KANAL,
        "gruplar": [{"ad": "G", "seriler": [{"liste": "PL1", "slug": "s", "ad": "Seri", "aciklama": "A.", "sirali": True}]}]}


def getir(tablo):
    def f(url):
        for parca, cevap in tablo.items():
            if parca in url:
                if isinstance(cevap, Exception):
                    raise cevap
                return cevap
        raise AssertionError(url)
    return f


def http(kod):
    return urllib.error.HTTPError("u", kod, "x", {}, None)


class Guncelle(unittest.TestCase):
    ESKI = {"videolar": {"v1": {"baslik": "Eski", "tarih": "2026-01-01T00:00:00+00:00", "aciklama": "", "short": False}}, "listeler": {"PL1": ["v1"]}}

    def test_yeni_video_eklenir_ve_short_taninir(self):
        s, u = guncelle.guncelle(AYAR, {}, getir({"channel_id": akis(("v2", "İki", True)), "playlist?list": "", "playlist_id": akis(("v1", "Bir", False))}))
        self.assertEqual((s["videolar"]["v2"]["short"], s["videolar"]["v1"]["short"]), (True, False))
        self.assertEqual((s["listeler"]["PL1"], u), (["v1"], []))

    def test_okunamayan_akis_eski_veriyi_silmez(self):
        s, u = guncelle.guncelle(AYAR, self.ESKI, getir({"youtube.com": http(500)}))
        self.assertEqual(s, self.ESKI)
        self.assertEqual(len(u), 4)

    def test_akis_bozukken_sayfalardan_okunur(self):
        def sayfa(i, kanal=KANAL):
            return (f'<link rel="canonical" href="https://www.youtube.com/shorts/{i}">"videoDetails":{{"videoId":"{i}","title":"Yeni \\"1\\""}}'
                    f'"shortDescription":"a\\nb" "publishDate":"2026-12-15T09:00:05-08:00" "externalChannelId":"{kanal}"')
        a, b, c = "aaaaaaaaaaa", "bbbbbbbbbbb", "ccccccccccc"
        s, _ = guncelle.guncelle(AYAR, {"videolar": {a: self.ESKI["videolar"]["v1"]}, "listeler": {"PL1": [a]}}, getir({
            "feeds": http(503), "list=UU1": "".join(f'"contentId":"{i}"' for i in (b, c, a)), "list=PL1": f'"contentId":"{b}" "contentId":"{a}"',
            "watch?v=" + b: sayfa(b), "watch?v=" + c: sayfa(c, "UC2"), "watch?v=" + a: "robot musun?"}))
        self.assertEqual(s["videolar"][b], {"baslik": 'Yeni "1"', "tarih": "2026-12-15T17:00:05+00:00", "aciklama": "a\nb", "short": True})
        self.assertEqual((s["videolar"][a]["baslik"], c in s["videolar"], s["listeler"]["PL1"]), ("Eski", False, [b, a]))

    def test_silinen_video_kalkar_belirsiz_kalir(self):
        for kod, kalir in ((404, False), (403, False), (500, True)):
            s, _ = guncelle.guncelle(AYAR, self.ESKI, getir({"channel_id": akis(("v2", "İki", True)), "playlist?list": "", "playlist_id": akis(), "oembed": http(kod)}))
            self.assertEqual("v1" in s["videolar"], kalir, kod)

    def test_baska_kanalin_videosu_girmez(self):
        s, _ = guncelle.guncelle(AYAR, {}, getir({"channel_id": akis(("v2", "İki", True)), "playlist?list": "", "playlist_id": akis(("x", "X", False), kanal="UC2")}))
        self.assertEqual((list(s["videolar"]), s["listeler"]["PL1"]), (["v2"], []))

    def test_15ten_uzun_liste_sayfadan_tamamlanir(self):
        ids = [f"video{i:06d}" for i in range(17)]
        sayfa = "".join(f'"contentId":"{i}"' for i in ids)
        eski = {"videolar": {i: self.ESKI["videolar"]["v1"] for i in ids}}
        s, _ = guncelle.guncelle(AYAR, eski, getir({"channel_id": akis(), "playlist_id": akis(*((i, "B", True) for i in ids[:15])), "playlist?list": sayfa, "oembed": "{}"}))
        self.assertEqual(s["listeler"]["PL1"], ids)

    def test_elle_dizilmis_sira_korunur(self):
        tablo = {"channel_id": akis(), "playlist_id": akis(("aaaaaaaaaaa", "A", True), ("bbbbbbbbbbb", "B", True))}
        sayfa = '"entityId":"shorts-shelf-item-bbbbbbbbbbb" "entityId":"shorts-shelf-item-aaaaaaaaaaa"'
        s, _ = guncelle.guncelle(AYAR, {}, getir({**tablo, "playlist?list": sayfa}))
        self.assertEqual(s["listeler"]["PL1"], ["bbbbbbbbbbb", "aaaaaaaaaaa"])
        s, _ = guncelle.guncelle(AYAR, s, getir({**tablo, "playlist?list": ""}))
        self.assertEqual(s["listeler"]["PL1"], ["bbbbbbbbbbb", "aaaaaaaaaaa"])

    def test_video_sayfasi_reddedilirse_listeden_eklenir_sonra_tamamlanir(self):
        kart = lambda i, b, s: {"lockupViewModel": {"contentId": i, "contentImage": {"o": {"text": s}}, "metadata": {"m": {"title": {"content": b}}}}}
        a, b = "aaaaaaaaaaa", "bbbbbbbbbbb"
        liste = "ytInitialData = " + json.dumps({"c": [kart(b, "Yeni", "1:02"), kart(a, "Yeni ad", "6:35")]}).replace('": ', '":') + ";"
        tablo = {"feeds": http(503), "list=UU1": liste, "list=PL1": "", "watch?v=": http(429)}
        s, _ = guncelle.guncelle(AYAR, {"videolar": {a: self.ESKI["videolar"]["v1"]}}, getir(tablo))
        self.assertEqual((s["videolar"][b]["baslik"], s["videolar"][b]["short"], s["videolar"][b]["eksik"]), ("Yeni", True, True))
        self.assertEqual((s["videolar"][a]["baslik"], s["videolar"][a]["tarih"]), ("Yeni ad", "2026-01-01T00:00:00+00:00"))
        ilk = s["videolar"][b]["tarih"]
        s, _ = guncelle.guncelle(AYAR, s, getir(tablo))
        self.assertEqual(s["videolar"][b]["tarih"], ilk)
        s, _ = guncelle.guncelle(AYAR, s, getir({"channel_id": akis((b, "Yeni", True)), "playlist_id": akis(), "list=UU1": "", "oembed": "{}"}))
        self.assertNotIn("eksik", s["videolar"][b])

    def test_oynatici_bilgisi_yoksa_gorunen_yazidan_okunur(self):
        veri = {"contents": [{"videoPrimaryInfoRenderer": {"title": {"runs": [{"text": "Yeni"}]}, "dateText": {"simpleText": "15 Ara 2026"}}},
                             {"videoSecondaryInfoRenderer": {"owner": {"browseId": KANAL}, "attributedDescription": {
                                 "content": "😀 bak https://a.org/uz... son", "commandRuns": [{"startIndex": 7, "length": 19, "onTap": {
                                     "urlEndpoint": {"url": "https://www.youtube.com/redirect?q=https%3A%2F%2Fa.org%2Fuzun&v=1"}}}]}}}]}
        sayfa = f'<link rel="canonical" href="https://www.youtube.com/shorts/v9"> var ytInitialData = {json.dumps(veri)};'
        self.assertEqual(guncelle.videoyu_oku("v9", getir({"watch": sayfa})), {
            "id": "v9", "kanal": KANAL, "baslik": "Yeni", "tarih": "2026-12-15T12:00:00+00:00",
            "aciklama": "😀 bak https://a.org/uzun son", "short": True})

    def test_sayaclar(self):
        yt, ig = '"accessibilityLabel":"1,2 bin abone, 51 video"', '<meta content="12,3 B Takip&#xe7;i, 12 Takip"'
        self.assertEqual(guncelle.sayaclar(AYAR, {}, getir({"//y": yt, "//i": ig})), ({"youtube": "1,2 bin", "instagram": "12,3 bin"}, []))
        eski = {"youtube": "900", "instagram": "492"}
        s, u = guncelle.sayaclar(AYAR, eski, getir({"//y": http(429), "//i": "giriş yap"}))
        self.assertEqual((s, len(u)), (eski, 2))


class Uret(unittest.TestCase):
    def test_baslik_ve_turkiye_tarihi(self):
        self.assertEqual(uret.temiz_baslik("Matematik Dehası mı, Hile mi? #ilginçbilgiler #shorts"), "Matematik Dehası mı, Hile mi?")
        self.assertEqual(uret.temiz_baslik("Şok Edici Gerçek 😳🌙 #YapayZeka #Shorts"), "Şok Edici Gerçek")
        self.assertEqual(uret.tarih_yaz("2026-12-01T22:30:00+00:00"), "2 Aralık 2026")

    def test_basliktaki_yil(self):
        for baslik, yil in (("1453: Gemiler Tepeyi Nasıl Aştı?", 1453), ("1967'de İsveç", 1967), ("Bastı: 23 Ocak 1913", 1913), ("Selçuklu: 1040-1308 Tam Liste", 1040),
                            ("1.900 Yıllık Roma Mektupları", None), ("Denize Düşen 28.800 Oyuncak", None), ("2 Köy, 1.000 Deneme", None), ("100 Tembel", None)):
            self.assertEqual(uret.basliktaki_yil(baslik), yil, baslik)

    def test_ara_yazisi(self):
        o = lambda y, z=None: {"yil": y, "yazi": z or str(y)}
        self.assertEqual(uret.ara_yazisi(o(1726), o(1827)), "101 yıl sonra")
        self.assertEqual(uret.ara_yazisi(o(1904), o(1913)), "")
        self.assertEqual(uret.ara_yazisi(o(-1157, "MÖ 1157 dolayı"), o(100, "100 dolayı")), "yaklaşık 1.300 yıl sonra")

    def test_tarih_cizgisi_sirali_ve_birlesik(self):
        v = lambda b, s=True: {"baslik": b, "tarih": "2026-12-01T00:00:00+00:00", "aciklama": "", "short": s}
        veri = {"videolar": {"a": v("1453 kısa"), "b": v("1453 uzun", False), "c": v("Grev"), "d": v("1967 dışarıda"), "e": v("Deney")}, "listeler": {}}
        site = uret.Site(AYAR, veri, {"yayinlar": []}, {"olaylar": [{"id": "c", "yil": -1157, "yazi": "MÖ 1157 dolayı"}, {"id": "silinmis", "yil": 5}], "disarida": ["d"]})
        self.assertEqual([(o["yazi"], [d["id"] for d in o["videolar"]]) for o in site.olaylar], [("MÖ 1157 dolayı", ["c"]), ("1453", ["b", "a"])])
        self.assertIn('id="y1453"', site.tarih())

    def test_aciklama_guvenli(self):
        h = uret.aciklama_html("<script>x</script> bak https://a.com/b?x=1&y=2.\n#etiket #iki")
        self.assertNotIn("<script>", h)
        self.assertNotIn("#etiket", h)
        self.assertIn('href="https://a.com/b?x=1&amp;y=2"', h)

    def test_adresteki_parantez_korunur(self):
        h = uret.aciklama_html("https://a.org/x_(y) (bak https://a.org/z).")
        self.assertIn('href="https://a.org/x_(y)"', h)
        self.assertIn('href="https://a.org/z"', h)

    def test_site_yazilir_bos_seri_gizlenir_baglantilar_saglam(self):
        ayar = json.loads(json.dumps(AYAR))
        ayar["gruplar"][0]["seriler"].append({"liste": "PL2", "slug": "bos", "ad": "Boş", "aciklama": "", "sirali": True})
        veri, _ = guncelle.guncelle(AYAR, {}, getir({"channel_id": akis(("v2", "&lt;/script&gt;", True)), "playlist?list": "", "playlist_id": akis(("v1", "Bir", False))}))
        with tempfile.TemporaryDirectory() as t:
            h = Path(t) / "y"
            uret.yaz(uret.Site(ayar, veri, {"yayinlar": []}), h)
            self.assertFalse((h / "seri/bos").exists())
            for f in h.rglob("*.html"):
                for bag in re.findall(r'(?:href|src)="(/[^"?#]*)', f.read_text("utf-8")):
                    hedef = h / bag.lstrip("/")
                    self.assertTrue((hedef / "index.html").exists() if bag.endswith("/") else hedef.exists(), f"{f}: {bag}")

    def test_rehber_dosyalari_siteye_konur(self):
        ayar = uret.oku("ayarlar.json")
        with tempfile.TemporaryDirectory() as t:
            h = Path(t) / "yayin"
            uret.yaz(uret.Site(ayar, uret.oku("veri.json"), uret.oku("takvim.json")), h)
            sayfa = (h / "rehberler/index.html").read_text("utf-8")
            for r in ayar["rehberler"]:
                self.assertIn("/dosya/rehber/" + r["dosya"], sayfa)
                self.assertTrue((h / "dosya/rehber" / r["dosya"]).read_bytes().startswith(b"%PDF"))


KONU = {"slug": "k", "durum": "onayli", "baslik": "Konu", "aciklama": "A.", "kisa_cevap": "**Kısa** cevap <b>x</b> [bak](https://a.org/x) [kötü](javascript:alert(1))",
        "yayin": "2026-12-10", "guncelleme": "2026-12-12", "videolar": ["v1"],
        "bolumler": [{"kimlik": "b1", "baslik": "Bölüm", "paragraflar": ["Metin."]}],
        "tartismali": [{"konu": "Tarih", "metin": "961 ya da 985."}], "cizelge": [{"yil": "961", "olay": "Göç."}],
        "soy_agaci": {"baslik": "Soy ağacı", "aciklama": "Sade.", "kok": {"ad": "Dede", "cocuklar": [{"ad": "Baba", "kol": "bozok", "cocuklar": [{"ad": "Torun", "not": "yaklaşık 1029", "kaynak": [1], "kol": "<x>"}]}]}},
        "gorseller": [], "kaynakca": [{"yazar": "Y", "ad": "Madde", "adres": "https://a.org/m", "yayin": "Ans."}]}


def onayla(k, **degisen):
    """Onaylanmış konu: içerik değiştirilir, sonra imza atılır."""
    k = dict(k, **degisen)
    return dict(k, onay_imzasi=uret.konu_imzasi(k))


KONU = onayla(KONU)


class V12(unittest.TestCase):
    """Web güncellemesi V1.2: oynatıcı, kapaklar, site haritası, yayın kilidi, ölçüm."""

    def kur(self, ayar=AYAR, konular=None, bugun="2026-12-17", taslaklar=None, veri=None):
        veri = veri or {"videolar": {"v1": {"baslik": "Bir", "tarih": "2026-12-01T22:30:00+00:00", "aciklama": "a", "short": False},
                                     "v2": {"baslik": "İki", "tarih": "2026-12-05T10:00:00+00:00", "aciklama": "b", "short": True}},
                        "listeler": {"PL1": ["v1", "v2"]}, "son_dogrulama": "2026-12-17T09:00:00+00:00"}
        site = uret.Site(ayar, veri, {"yayinlar": []}, None, konular, bugun, taslaklar)
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        h = Path(t.name) / "y"
        uret.yaz(site, h)
        return site, h

    def oku(self, h, yol):
        return (h / yol).read_text("utf-8")

    def test_oynatici_otomatik_baslatmaz(self):
        js = (uret.KLASOR / "kaynak/site.js").read_text("utf-8")
        self.assertNotIn("autoplay=1", js)
        self.assertNotRegex(js, r'allow = "[^"]*autoplay')
        self.assertIn("youtube-nocookie.com/embed/", js)
        _, h = self.kur()
        sayfa = self.oku(h, "video/v1/index.html")
        self.assertIn('class="ipucu" hidden', sayfa)
        self.assertIn('href="https://www.youtube.com/watch?v=v1"', sayfa)
        self.assertNotIn("autoplay", sayfa)

    def test_kapaklar_kucuk_boyutla_ve_oncelikli(self):
        _, h = self.kur()
        ana = self.oku(h, "index.html")
        ilk = re.search(r'<div class="uzunlar">(.*?)</div>', ana).group(1)
        self.assertIn("mqdefault.jpg 320w", ilk)
        self.assertIn("hqdefault.jpg 480w", ilk)
        self.assertIn("sddefault.jpg 640w", ilk)
        self.assertNotIn('loading="lazy"', ilk.split("</a>")[0])
        self.assertIn('fetchpriority="high"', self.oku(h, "video/v1/index.html"))
        tarih = self.oku(h, "videolar/index.html")
        self.assertIn('srcset=', tarih)

    def test_site_haritasi_tarihleri_gercek_icerikten(self):
        site, h = self.kur(konular=[KONU])
        harita = self.oku(h, "sitemap.xml")
        tarihler = dict(re.findall(r"<loc>https://ornek.com/([^<]*)</loc><lastmod>([^<]+)</lastmod>", harita))
        self.assertEqual(tarihler["video/v1/"], "2026-12-01")
        self.assertEqual(tarihler[""], "2026-12-05")
        self.assertEqual(tarihler["seri/s/"], "2026-12-05")
        self.assertEqual(tarihler["konu/k/"], "2026-12-12")
        for sabit in ("gizlilik/", "iletisim/", "nasil-hazirliyoruz/", "is-birligi/"):
            self.assertIn(f"<loc>https://ornek.com/{sabit}</loc></url>", harita, "güvenilir tarihi olmayan sayfaya tahmin yazılmaz")
        _, h2 = self.kur(konular=[KONU], bugun="2027-03-01")
        self.assertEqual(harita, self.oku(h2, "sitemap.xml"), "derleme günü değişince harita değişmemeli")

    def test_404_kanonik_degil_dizine_girmez(self):
        _, h = self.kur()
        sayfa = self.oku(h, "404.html")
        self.assertNotIn('rel="canonical"', sayfa)
        self.assertIn('name="robots" content="noindex"', sayfa)
        self.assertNotIn("404.html", self.oku(h, "sitemap.xml"))

    def test_yayin_kilidi(self):
        kilitli = [onayla(KONU, slug="taslak", durum="taslak"), onayla(KONU, slug="gelecek", yayin="2027-01-03"),
                   onayla(KONU, slug="videosuz", videolar=["yok"]), onayla(KONU, slug="bos", videolar=[])]
        _, h = self.kur(konular=kilitli)
        for k in kilitli:
            self.assertFalse((h / "konu" / k["slug"]).exists(), k["slug"])
        self.assertFalse((h / "konular").exists())
        for f in h.rglob("*"):
            if f.is_file() and f.suffix in (".html", ".xml", ".txt"):
                metin = f.read_text("utf-8")
                for k in kilitli:
                    self.assertNotIn(f"/konu/{k['slug']}/", metin, f)
        self.assertNotIn("/konular/", self.oku(h, "index.html"))

    def test_konu_sayfasi(self):
        _, h = self.kur(konular=[KONU])
        sayfa = self.oku(h, "konu/k/index.html")
        self.assertIn("<b>Kısa</b> cevap &lt;b&gt;x&lt;/b&gt;", sayfa)
        self.assertIn('href="/dosya/konu.css"', sayfa)
        self.assertNotIn("konu.css", self.oku(h, "index.html"))
        self.assertIn('<a href="https://a.org/x" rel="noopener">bak</a>', sayfa)
        self.assertIn('<span class="not">yaklaşık 1029</span> <sup class="kn">[<a href="#kaynak-1">1</a>]</sup>', sayfa)
        self.assertIn('<li class="kol-bozok"><span class="ad">Baba</span>', sayfa)  # Oğuz kolu rengi
        self.assertIn('<li><span class="ad">Torun</span>', sayfa)  # tanınmayan kol adı sınıf olarak yazılmaz
        self.assertNotIn('href="javascript', sayfa)
        self.assertIn('<ul class="agac"><li><span class="ad">Dede</span><ul><li class="kol-bozok"><span class="ad">Baba</span><ul><li>', sayfa)
        ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', sayfa).group(1))
        self.assertEqual((ld["@type"], ld["dateModified"], ld["publisher"]["@type"]), ("Article", "2026-12-12", "Organization"))
        self.assertIn('href="/video/v1/"', sayfa)
        self.assertIn('href="/konu/k/"', self.oku(h, "video/v1/index.html"))
        self.assertIn('href="/konu/k/"', self.oku(h, "konular/index.html"))
        self.assertIn('<a href="/konular/">Konular</a>', self.oku(h, "index.html"))

    def test_taslak_yalniz_yerel_onizleme(self):
        _, h = self.kur(taslaklar=[dict(KONU, slug="t", durum="taslak")])
        sayfa = self.oku(h, "taslak/t/index.html")
        self.assertIn('content="noindex"', sayfa)
        self.assertIn("TASLAK", sayfa)
        self.assertNotIn("taslak", self.oku(h, "sitemap.xml"))
        self.assertNotIn("/konular/", self.oku(h, "index.html"))

    def test_konu_yazilarina_dogrudan_baglanti(self):
        kok = Path(uret.__file__).parent
        oku = lambda ad: json.loads((kok / ad).read_text("utf-8"))
        konular = [json.loads(p.read_text("utf-8")) for p in sorted((kok / "konular").glob("*.json"))]
        s = uret.Site(oku("ayarlar.json"), oku("veri.json"), oku("takvim.json"), konular=konular)
        self.assertTrue(s.konular)
        for k in s.konular:
            bag = f'href="/konu/{k["slug"]}/"'
            self.assertIn(bag, s.anasayfa())
            for seri in s.seriler:
                self.assertEqual(bag in s.seri(seri), bool(set(k["videolar"]) & set(seri["videolar"])))
            for d in s.konular:
                if d is not k:
                    self.assertIn(bag, s.konu(d))
        self.assertNotIn("konu-kutusu", uret.Site(oku("ayarlar.json"), oku("veri.json"), oku("takvim.json")).anasayfa())

    def test_depodaki_konular_yayinlanabilir(self):
        """Herkese açık depoya yalnız onaylı ve yayınlanmış konular girer; taslaklar depo dışında tutulur."""
        site = uret.Site(uret.oku("ayarlar.json"), uret.oku("veri.json"), {"yayinlar": []})
        for k in uret.konulari_oku(uret.KLASOR / "konular"):
            self.assertEqual(k.get("durum"), "onayli", k.get("slug"))
            self.assertEqual(k.get("onay_imzasi"), uret.konu_imzasi(k), f"{k.get('slug')}: onaydan sonra değişmiş")
            self.assertTrue(all(v in site.v for v in k["videolar"]), k.get("slug"))

    def test_olcum_yalniz_anahtarla(self):
        _, h = self.kur()
        self.assertNotIn("cloudflareinsights", "".join(f.read_text("utf-8") for f in h.rglob("*.html")))
        self.assertIn("ziyaretçi takibi yok", self.oku(h, "gizlilik/index.html"))
        _, h = self.kur(ayar=dict(AYAR, cloudflare_analytics="'><script>x</script>"))
        self.assertNotIn("cloudflareinsights", self.oku(h, "index.html"))
        _, h = self.kur(ayar=dict(AYAR, cloudflare_analytics="0123456789abcdef0123456789abcdef"))
        ana = self.oku(h, "index.html")
        self.assertRegex(ana, r'<script defer src="https://static.cloudflareinsights.com/beacon.min.js" data-cf-beacon=\'\{"token": "0123456789abcdef0123456789abcdef"\}\'></script></body>')
        gizlilik = self.oku(h, "gizlilik/index.html")
        self.assertIn("Cloudflare Web Analytics", gizlilik)
        self.assertIn("çerez kullanmaz", gizlilik)
        self.assertNotIn("ziyaretçi takibi yok", gizlilik)


class YayinKilidi(unittest.TestCase):
    """ChatGPT değerlendirmesi (17 Ara): yayın kilidinin yedi riski."""
    VERI = {"videolar": {"v1": {"baslik": "Bir", "tarih": "2026-12-01T22:30:00+00:00", "aciklama": "a", "short": False}},
            "listeler": {"PL1": ["v1"]}, "son_dogrulama": "2026-12-17T09:00:00+00:00"}

    def site(self, veri=None, konular=(KONU,), bugun="2026-12-17"):
        return uret.Site(AYAR, veri or self.VERI, {"yayinlar": []}, None, list(konular), bugun)

    def uu(self, *kimlikler):
        return '"numVideosText":{"runs":[{"text":"%d"}]}' % len(kimlikler) + "".join(f'"contentId":"{k}"' for k in kimlikler)

    def test_gizlenen_video_konuyu_kaldirir(self):
        self.assertEqual(len(self.site().konular), 1)
        for kod in (401, 403, 404):
            veri, _ = guncelle.guncelle(AYAR, self.VERI, getir({"channel_id": akis(), "list=UU1": "", "playlist_id": akis(), "oembed": http(kod)}))
            self.assertNotIn("v1", veri["videolar"], kod)
            self.assertEqual(self.site(veri).konular, [], kod)

    def test_liste_disina_alinan_video_konuyu_kaldirir_geri_acilinca_doner(self):
        a, b = "aaaaaaaaaaa", "bbbbbbbbbbb"  # yükleme listesindeki kimlikler 11 karakter
        veri = {**self.VERI, "videolar": {a: self.VERI["videolar"]["v1"]}}
        konu = onayla(KONU, videolar=[a])
        tablo = {"channel_id": akis((b, "İki", True)), "playlist_id": akis(), "oembed": "{}"}
        veri, _ = guncelle.guncelle(AYAR, veri, getir({**tablo, "list=UU1": self.uu(b)}))
        self.assertTrue(veri["videolar"][a]["liste_disi"], "oEmbed açık dese de tam listede yoksa liste dışı")
        self.assertEqual(self.site(veri, (konu,)).konular, [])
        eksik, _ = guncelle.guncelle(AYAR, veri, getir({**tablo, "list=UU1": self.uu(b, a).replace('"2"', '"3"')}))
        self.assertTrue(eksik["videolar"][a]["liste_disi"], "eksik okunan liste işareti değiştirmez")
        veri, _ = guncelle.guncelle(AYAR, veri, getir({**tablo, "list=UU1": self.uu(b, a)}))
        self.assertNotIn("liste_disi", veri["videolar"][a])
        self.assertEqual(len(self.site(veri, (konu,)).konular), 1)

    def test_youtube_okunamazsa_eski_veriyle_yeni_konu_acilmaz(self):
        veri, uyari = guncelle.guncelle(AYAR, self.VERI, getir({"youtube.com": http(500)}))
        self.assertEqual(veri["son_dogrulama"], self.VERI["son_dogrulama"])
        self.assertTrue(uyari)
        yeni = onayla(KONU, slug="yeni", yayin="2026-12-19")
        site = self.site(veri, (KONU, yeni), bugun="2026-12-20")
        self.assertEqual([k["slug"] for k in site.konular], ["k"], "doğrulamadan önce yayınlanmış konu kalır, sonrası beklemede")
        veri["son_dogrulama"] = "2026-12-19T21:30:00+00:00"  # Türkiye saatiyle 20 Aralık
        self.assertEqual([k["slug"] for k in self.site(veri, (KONU, yeni), bugun="2026-12-20").konular], ["yeni", "k"])
        eski_veri = {k: v for k, v in self.VERI.items() if k != "son_dogrulama"}
        self.assertEqual(self.site(eski_veri).konular, [], "hiç doğrulanmamış veriyle konu açılmaz")

    def test_adres_cakismasi_ve_gecersiz_adres_derlemeyi_durdurur(self):
        for konular in ((KONU, KONU), (onayla(KONU, slug="Türk Devleti"),), (onayla(KONU, slug="../x"),)):
            with self.assertRaises(ValueError):
                self.site(konular=konular)

    def test_onaydan_sonra_degisen_metin_yayinlanmaz(self):
        degisik = dict(KONU, kisa_cevap=KONU["kisa_cevap"] + " Ek cümle.")
        self.assertEqual(self.site(konular=(degisik,)).konular, [])
        self.assertEqual(self.site(konular=(dict(KONU, onay_imzasi=None),)).konular, [])
        self.assertEqual(len(self.site(konular=(onayla(degisik),)).konular), 1, "yeniden onaylanınca açılır")

    def test_eski_derleme_ciktisi_temizlenir(self):
        with tempfile.TemporaryDirectory() as t:
            h = Path(t) / "y"
            uret.yaz(self.site(), h)
            self.assertTrue((h / "konu/k/index.html").exists())
            (h / "taslak/eski").mkdir(parents=True)
            (h / "taslak/eski/index.html").write_text("eski taslak", "utf-8")
            uret.yaz(self.site(konular=()), h)
            self.assertFalse((h / "konu").exists())
            self.assertFalse((h / "taslak").exists())

    def test_taslak_klasoru_depo_icinde_olamaz(self):
        with self.assertRaises(ValueError):
            uret.taslak_klasoru(uret.KLASOR / "konular")
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(uret.taslak_klasoru(t), Path(t).resolve())
        self.assertIsNone(uret.taslak_klasoru(""))

    def test_git_gecmisinde_onaysiz_konu_yok(self):
        """Herkese açık depo geçmişinde onaysız ya da imzası tutmayan konu dosyası hiç olmamalı."""
        import subprocess
        try:
            commitler = subprocess.run(["git", "log", "--all", "--format=%H", "--", "konular"], cwd=uret.KLASOR,
                                       capture_output=True, text=True, check=True).stdout.split()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git yok")
        for c in commitler:
            dosyalar = subprocess.run(["git", "ls-tree", "-r", "--name-only", c, "konular"], cwd=uret.KLASOR,
                                      capture_output=True, text=True).stdout.split()
            for f in dosyalar:
                k = json.loads(subprocess.run(["git", "show", f"{c}:{f}"], cwd=uret.KLASOR, capture_output=True).stdout.decode("utf-8"))
                self.assertEqual((k.get("durum"), k.get("onay_imzasi")), ("onayli", uret.konu_imzasi(k)), f"{c[:7]} {f}")

    def test_aciklama_degisince_tarih_kaydedilir(self):
        simdi = guncelle.datetime(2026, 12, 20, 8, tzinfo=guncelle.timezone.utc)
        tablo = {"list=UU1": "", "playlist_id": akis(), "oembed": "{}"}
        ayni, _ = guncelle.guncelle(AYAR, self.VERI, getir({**tablo, "channel_id": akis(("v1", "Bir", False))}), simdi)
        self.assertNotIn("degisti", ayni["videolar"]["v1"])
        degisen, _ = guncelle.guncelle(AYAR, self.VERI, getir({**tablo, "channel_id": akis(("v1", "Bir (yeni ad)", False))}), simdi)
        self.assertEqual(degisen["videolar"]["v1"]["degisti"], "2026-12-20")
        sonra, _ = guncelle.guncelle(AYAR, degisen, getir({**tablo, "channel_id": akis(("v1", "Bir (yeni ad)", False))}))
        self.assertEqual(sonra["videolar"]["v1"]["degisti"], "2026-12-20", "değişmeyen video tarihini korur")
        self.assertEqual(self.site(degisen).son_degisim("video/v1/"), "2026-12-20")
        self.assertEqual(self.site(degisen).son_degisim("gizlilik/"), None)

    def test_tam_liste_sayiyla_dogrulanir(self):
        self.assertEqual(guncelle.tam_liste(self.uu("aaaaaaaaaaa", "bbbbbbbbbbb")), ["aaaaaaaaaaa", "bbbbbbbbbbb"])
        self.assertIsNone(guncelle.tam_liste(self.uu("aaaaaaaaaaa", "bbbbbbbbbbb").replace('"2"', '"3"')))
        self.assertIsNone(guncelle.tam_liste('"contentId":"aaaaaaaaaaa"'))
        self.assertIsNone(guncelle.tam_liste(""))


if __name__ == "__main__":
    unittest.main()
