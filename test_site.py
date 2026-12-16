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
        s, _ = guncelle.guncelle(AYAR, s, getir({"channel_id": akis((b, "Yeni", True)), "playlist_id": akis(), "oembed": "{}"}))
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


if __name__ == "__main__":
    unittest.main()
