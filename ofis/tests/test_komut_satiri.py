"""Komut satırı (python -m kaos_ofis ...), ayar dosyası ve eklenti denetimi.

Kurulumda elle kullanılan komutlar burada sınanır: eşleştirme, durum, acil durdurma, tanı, kapatma, eklenti denetimi.
Sahte panel gerçek panelle aynı imza kuralını uygular; hiçbir test gerçek bir sisteme bağlanmaz.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

from yardimci import SahteKapi, SahtePanel, Senaryo, bekle, ofis_kur

from kaos_cekirdek import depo as D

from kaos_ofis import __main__ as komut
from kaos_ofis import eklenti
from kaos_ofis import makine
from kaos_ofis import servis as S
from kaos_ofis.ayarlar import OfisAyari, guvenli_adres
from kaos_ofis.sifre import KimlikHatasi

EKLENTI_DIZINI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eklentiler")


def kos(*arg: str) -> tuple[int, str, str]:
    """(çıkış kodu, standart çıktı, hata çıktısı)."""
    cikti, hata = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(cikti), contextlib.redirect_stderr(hata):
        kod = komut.main(list(arg))
    return kod, cikti.getvalue(), hata.getvalue()


class Taban(unittest.TestCase):
    def setUp(self):
        self.panel = SahtePanel()
        self.addCleanup(self.panel.kapat)

    def bos_dizin(self) -> str:
        return tempfile.mkdtemp(prefix="kaos-ofis-test-")

    def servis(self, dizin: str) -> S.Servis:
        s = S.Servis(dizin, log=lambda _m: None, model=Senaryo().katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(s.birak)
        return s


class Esleme(Taban):
    def test_esle_ayari_kurar_kimligi_korur_anahtari_hicbir_yere_yazmaz(self):
        d = self.bos_dizin()
        kod, cikti, hata = kos("esle", "--panel", self.panel.url + "/", "--kod", "ABCD-EFGH", "--program", "luca",
                               "--cihaz-adi", "ORNEK-PC", "--dizin", d)
        self.assertEqual(kod, 0, hata)
        a = OfisAyari.oku(d)
        self.assertTrue(a.eslesti())
        self.assertEqual((a.ofis, a.nesil, a.program), (self.panel.ofis, self.panel.nesil, "luca"))
        self.assertEqual(a.panel_url, self.panel.url, "sondaki / atılır")
        self.assertEqual(self.panel.cihaz["ad"], "ORNEK-PC")
        anahtar = self.panel.anahtar(self.panel.nesil)
        self.assertEqual(a.kimlik()["panel_anahtar"], anahtar)
        # anahtar ne ekrana ne ayar dosyasına düşer
        with open(a.ayar_yolu, encoding="utf-8") as f:
            ayar_metni = f.read()
        for yer in (cikti, hata, ayar_metni):
            self.assertNotIn(anahtar, yer)
            self.assertNotIn("g" * 64, yer)
        if os.name == "nt":
            with open(a.kimlik_yolu, "rb") as f:
                self.assertNotIn(anahtar.encode(), f.read(), "kimlik dosyası düz metin değil")
            self.assertIn("Windows korumasıyla", cikti)

    def test_esle_sifresiz_adresi_yanlis_kodu_ve_eksik_bilgiyi_reddeder(self):
        d = self.bos_dizin()
        kod, _, hata = kos("esle", "--panel", "http://panel.ornek.test", "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 1)
        self.assertIn("https://", hata)
        self.assertEqual(self.panel.istek_sayisi["esle"], 0, "şifresiz adrese kod gönderilmez")
        kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "YANLIS-KOD", "--dizin", d)
        self.assertEqual(kod, 1)
        self.assertFalse(OfisAyari.oku(d).eslesti())
        kod, _, hata = kos("esle", "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 1)
        self.assertIn("panel adresi gerekli", hata)

    def test_esle_servis_calisirken_reddedilir(self):
        d = ofis_kur(self.panel)
        s = self.servis(d)
        s.cekirdek.tek_surec_kilidi()          # çalışan servisin tuttuğu süreç kilidi
        self.addCleanup(s.cekirdek.kilidi_birak)
        kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 1)
        self.assertIn("servis çalışıyor", hata)
        self.assertEqual(self.panel.istek_sayisi["esle"], 0, "kod harcanmaz")

    def test_iptal_edilen_ofis_devam_ettirilemez_yeniden_esleme_acar(self):
        d = ofis_kur(self.panel)
        s = self.servis(d)
        s._iptal()
        self.assertTrue(s.cekirdek.depo.ofis_durdu())
        kod, _, hata = kos("ofis-devam", "--dizin", d)
        self.assertEqual(kod, 1)
        self.assertIn("iptal", hata)
        self.assertTrue(s.cekirdek.depo.ofis_durdu(), "iptal yerelden kaldırılamaz")
        kod, cikti, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 0, hata)
        self.assertFalse(s.cekirdek.depo.ofis_durdu(), "yeni eşleştirme iptali kapatır")
        self.assertEqual(OfisAyari.oku(d).nesil, self.panel.nesil)

    def test_elle_durdurulan_ofis_yeniden_eslemede_durdurulmus_kalir(self):
        d = ofis_kur(self.panel)
        self.servis(d)
        self.assertEqual(kos("ofis-durdur", "--dizin", d)[0], 0)
        kod, cikti, _ = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 0)
        self.assertIn("durdurulmuş durumda", cikti, "yetkilinin elle durdurması eşleştirmeyle kalkmaz")


class DurumVeDurdurma(Taban):
    def test_ofis_durdur_ve_devam_merkez_olmadan_calisir_durumda_gorunur(self):
        d = ofis_kur(self.panel)
        s = self.servis(d)
        self.panel.kapat()                      # merkez yok
        self.panel.kapat = lambda: None
        kod, cikti, _ = kos("ofis-durdur", "--dizin", d)
        self.assertEqual(kod, 0)
        self.assertIn("ofis durduruldu", cikti)
        self.assertTrue(s.cekirdek.depo.ofis_durdu())
        kod, cikti, _ = kos("durum", "--dizin", d)
        self.assertEqual(kod, 0)
        self.assertIn("DURDURULDU", cikti)
        self.assertIn("ÇALIŞMIYOR", cikti)
        self.assertIn("0 niyet", cikti)
        self.assertEqual(kos("ofis-devam", "--dizin", d)[0], 0)
        self.assertFalse(s.cekirdek.depo.ofis_durdu())
        self.assertIn("çalışıyor", kos("durum", "--dizin", d)[1])
        # yerelden verilen komut da kayda geçer: servis çalışınca panele bildirilir
        kaynaklar = [r["source"] for r in s.cekirdek.depo.q("SELECT source FROM office_commands")]
        self.assertEqual(kaynaklar, ["yerel", "yerel"])

    def test_durum_eslesmemis_ve_deposuz_klasorde_hata_vermez(self):
        d = self.bos_dizin()
        kod, cikti, _ = kos("durum", "--dizin", d)
        self.assertEqual(kod, 0)
        self.assertIn("eşleştirilmemiş", cikti)
        self.assertIn("henüz yok", cikti)
        kod, _, hata = kos("ofis-durdur", "--dizin", d)
        self.assertEqual(kod, 1)
        self.assertIn("iş deposu henüz yok", hata)

    def test_kapat_calisan_servisi_duzgunce_kapatir(self):
        d = ofis_kur(self.panel)
        self.assertEqual(kos("kapat", "--dizin", d)[1].strip(), "Servis çalışmıyor.")
        s = self.servis(d)
        t = threading.Thread(target=s.calistir, daemon=True)
        t.start()
        self.assertTrue(bekle(lambda: S.calisiyor_mu(OfisAyari.oku(d))))
        self.assertIn("çalışıyor", kos("durum", "--dizin", d)[1])
        kod, cikti, hata = kos("kapat", "--dizin", d, "--bekle", "30")
        self.assertEqual(kod, 0, hata)
        self.assertIn("Servis kapandı.", cikti)
        t.join(10)
        self.assertFalse(t.is_alive())

    def test_eslesmemis_bilgisayarda_servis_acik_bir_hata_ile_baslamaz(self):
        kod, _, hata = kos("calistir", "--dizin", self.bos_dizin())
        self.assertEqual(kod, 1)
        self.assertIn("eşleştirilmemiş", hata)


class Tani(Taban):
    def test_tani_json_verir_sir_ve_anahtar_yazdirmaz(self):
        d = ofis_kur(self.panel)
        kod, cikti, hata = kos("tani", "--json", "--dizin", d)
        self.assertIn(kod, (0, 1))
        satirlar = json.loads(cikti)
        adlar = [x["ad"] for x in satirlar]
        for beklenen in ("surum", "servis"):
            self.assertIn(beklenen, adlar)
        self.assertTrue(all(x["hal"] in ("iyi", "uyari", "kotu", "bilgi") for x in satirlar))
        self.assertNotIn(self.panel.anahtar(self.panel.nesil), cikti + hata)
        self.assertNotIn("test-belirtec", cikti + hata)
        # Ulaşılamayan model geçidi "iyi" görünmez.
        model = next((x for x in satirlar if "model" in x["ad"]), None)
        self.assertIsNotNone(model, adlar)
        self.assertNotEqual(model["hal"], "iyi")
        self.assertEqual(kod, 1, "model geçidine ulaşılamıyorsa tanı sorun bildirir")


class EklentiDenetimi(Taban):
    def yaz(self, ad: str, govde: str) -> str:
        yol = os.path.join(self.bos_dizin(), ad + ".py")
        with open(yol, "w", encoding="utf-8") as f:
            f.write(govde)
        return yol

    def test_ornek_eklenti_sozlesmeye_uyar(self):
        kod, cikti, _ = kos("eklenti-denetle", os.path.join(EKLENTI_DIZINI, "deneme_defteri.py"))
        self.assertEqual(kod, 0, cikti)
        self.assertIn("deneme_fis_kaydet", cikti)
        self.assertIn("Tanım sözleşmeye uyuyor", cikti)

    def test_yarim_tanimli_yazma_araci_yuklenmez(self):
        yol = self.yaz("yarim", (
            "from kaos_cekirdek import AracTanimi\n"
            "def kur(ortam):\n"
            "    return {'araclar': [AracTanimi(ad='fis_yaz', aciklama='Programa fiş yazar (örnek).',\n"
            "            sema={'type': 'object', 'properties': {'no': {'type': 'string'}}, 'required': ['no', 'tutar']},\n"
            "            yan_etki='yazma', yurut=lambda g: {'tamam': True})]}\n"))
        kod, cikti, _ = kos("eklenti-denetle", yol)
        self.assertEqual(kod, 1)
        self.assertIn("anahtar, ara ve geri_oku", cikti)
        self.assertIn("zorunlu alan şemada yok: tutar", cikti)
        self.assertIn("YÜKLENMEZ", cikti)

    def test_cokmus_ya_da_adi_cakisan_eklenti_servisi_dusurmez(self):
        cok = self.yaz("cokuk", "def kur(ortam):\n    raise RuntimeError('lisans dosyası yok')\n")
        kod, cikti, _ = kos("eklenti-denetle", cok)
        self.assertEqual(kod, 1)
        self.assertIn("yüklenemedi (RuntimeError", cikti)
        # çekirdek aracıyla ya da başka eklentiyle aynı adı taşıyan araç reddedilir; öbür eklentiler yüklenir
        cakisan = self.yaz("cakisan", (
            "from kaos_cekirdek import AracTanimi\n"
            "def kur(ortam):\n"
            "    def a(ad):\n"
            "        return AracTanimi(ad=ad, aciklama='Örnek okuma aracı (test).', sema={'type': 'object', 'properties': {}},\n"
            "                          yan_etki='okuma', yurut=lambda g: {})\n"
            "    return {'araclar': [a('bitir'), a('deneme_fis_ara')]}\n"))
        e = eklenti.yukle({"deneme_defteri": {}, "cakisan": {}, "olmayan": {}},
                          [os.path.dirname(cakisan), EKLENTI_DIZINI],
                          {"ayar": None, "veri_dizini": self.bos_dizin(), "calisma_klasoru": self.bos_dizin(), "log": lambda _m: None},
                          lambda _m: None)
        self.assertEqual(e.yuklenen, ["deneme_defteri"])
        metin = " | ".join(e.hatalar)
        self.assertIn("bitir: çekirdek aracıyla aynı ad", metin)
        self.assertIn("deneme_fis_ara: aynı adlı araç zaten var", metin)
        self.assertIn("olmayan: eklenti dosyası bulunamadı", metin)


class Ayarlar(unittest.TestCase):
    def test_anahtar_tasiyan_adres_sifreli_olmali(self):
        for adres in ("https://panel.ornek.test", "wss://kapi.ornek.test/x", "http://127.0.0.1:8787", "ws://localhost:8789",
                      "http://[::1]:8787"):
            self.assertTrue(guvenli_adres(adres), adres)
        for adres in ("http://panel.ornek.test", "ws://kapi.ornek.test", "ftp://ornek.test", "panel.ornek.test", "", None,
                      "http://127.0.0.1.ornek.test", "https://"):
            self.assertFalse(guvenli_adres(adres), adres)

    def test_model_adresi_v1_ile_de_onsuz_da_yazilabilir(self):
        a = OfisAyari(dizin=".")
        for yazilan in ("https://model.ornek.test", "https://model.ornek.test/", "https://model.ornek.test/v1",
                        "https://model.ornek.test/v1/"):
            a.model_url = yazilan
            self.assertEqual(a.model_tabani(), "https://model.ornek.test/v1")
        a.model_url = ""
        self.assertEqual(a.model_tabani(), "")

    def test_bilinmeyen_alan_korunur_eksik_alt_alan_tamamlanir_whatsapp_kapaliyken_yetkili_sayilmaz(self):
        d = tempfile.mkdtemp(prefix="kaos-ofis-test-")
        with open(os.path.join(d, "ofis.json"), "w", encoding="utf-8") as f:
            json.dump({"ofis": "ofis-1", "nesil": "3", "gelecek_surum_alani": {"x": 1}, "whatsapp": {"yetkililer": ["+900000000001"]},
                       "cekirdek": {"en_fazla_model_cagrisi": 25, "bilinmeyen": 1, "office_id": "ezilemez"}}, f)
        a = OfisAyari.oku(d)
        self.assertEqual(a.nesil, 3)
        self.assertEqual(a.whatsapp["acik"], False, "yazılmayan alt alan varsayılanla gelir")
        self.assertEqual(a.whatsapp_yetkilileri(), [], "bağlayıcı kapalıyken WhatsApp numarası yetkili sayılmaz")
        c = a.cekirdek_ayari()
        self.assertEqual(c.yetkililer, {"panel"})
        self.assertEqual((c.office_id, c.en_fazla_model_cagrisi), ("ofis-1", 25))
        a.whatsapp["acik"] = True
        self.assertEqual(a.cekirdek_ayari().yetkililer, {"panel", "+900000000001"})
        a.yaz()
        with open(os.path.join(d, "ofis.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["gelecek_surum_alani"], {"x": 1}, "tanınmayan alan silinmez")
        self.assertFalse(a.eslesti(), "kimlik dosyası yokken eşleşmiş sayılmaz")

    def test_yalniz_izle_bayragi_ofis_json_den_cekirdege_gecer_varsayilan_kapali(self):
        d = tempfile.mkdtemp(prefix="kaos-ofis-test-")
        self.assertFalse(OfisAyari.oku(d).cekirdek_ayari().yalniz_izle, "ayar yokken kapalı")
        with open(os.path.join(d, "ofis.json"), "w", encoding="utf-8") as f:
            json.dump({"ofis": "ofis-1", "yalniz_izle": True, "cekirdek": {"yalniz_izle": False}}, f)
        a = OfisAyari.oku(d)
        self.assertTrue(a.yalniz_izle)
        self.assertTrue(a.cekirdek_ayari().yalniz_izle, "cekirdek bölümü bayrağı kapatamaz")
        a.yaz()
        with open(os.path.join(d, "ofis.json"), encoding="utf-8") as f:
            self.assertIs(json.load(f)["yalniz_izle"], True, "yazılırken bayrak korunur")


class AktivasyonVeMakineKilidi(Taban):
    """Uzaktan kurulumun aktivasyon kodu ve kimliğin eşleştiği bilgisayara kilitlenmesi."""

    def setUp(self):
        super().setUp()
        self.kaynak = ["test:bilgisayar-A"]
        yama = mock.patch.object(makine, "_kaynaklar", lambda: list(self.kaynak))
        yama.start()
        self.addCleanup(yama.stop)

    def test_aktivasyon_kodu_isteyen_kurulum_kodsuz_ve_yanlis_kodla_eslesmez(self):
        d = self.bos_dizin()
        self.panel.aktivasyon = "482913"
        kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 3, "aktivasyon kodu gerekli: kurulum penceresi bu çıkış koduyla sorar")
        self.assertIn("aktivasyon kodu istiyor", hata)
        self.assertFalse(OfisAyari.oku(d).eslesti())
        kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--aktivasyon", "111111", "--dizin", d)
        self.assertEqual(kod, 4)
        self.assertIn("yanlış", hata)
        self.assertIn("kalan deneme: 4", hata)
        self.assertFalse(OfisAyari.oku(d).eslesti())
        self.assertNotIn("482913", hata)
        kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--aktivasyon", " 482913 ", "--dizin", d)
        self.assertEqual(kod, 0, hata)
        self.assertTrue(OfisAyari.oku(d).eslesti())

    def test_aktivasyon_deneme_hakki_bitince_kod_olur(self):
        d = self.bos_dizin()
        self.panel.aktivasyon, self.panel.aktivasyon_hakki = "482913", 2
        for _ in range(2):
            kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--aktivasyon", "000000", "--dizin", d)
            self.assertEqual(kod, 4)
        self.assertIn("deneme hakkı bitti", hata)
        kod, _, _ = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--aktivasyon", "482913", "--dizin", d)
        self.assertEqual(kod, 1, "hak bitince doğru kod da kabul edilmez; merkez yeni bağlantı üretir")

    def test_esleme_bilgisayarin_izini_panele_ve_kimlige_yazar_ham_kaynak_gitmez(self):
        d = self.bos_dizin()
        kod, cikti, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 0, hata)
        iz = makine.parmak()
        self.assertTrue(makine.gecerli(iz))
        self.assertEqual(self.panel.cihaz["makine"], iz)
        self.assertEqual(self.panel.makine, iz)
        self.assertEqual(OfisAyari.oku(d).kimlik()["makine"], iz)
        self.assertIn("bu bilgisayara kilitlendi", cikti)
        self.assertNotIn("bilgisayar-A", json.dumps(self.panel.cihaz), "panele yalnız özet gider")
        with open(OfisAyari.oku(d).ayar_yolu, encoding="utf-8") as f:
            self.assertNotIn(iz, f.read(), "iz ayar dosyasına değil korumalı kimliğe yazılır")

    def test_baska_bilgisayara_tasinan_kimlik_acilmaz_servis_baslamaz(self):
        d = self.bos_dizin()
        self.assertEqual(kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)[0], 0)
        self.assertEqual(self.servis(d).panel.makine, makine.parmak())
        self.kaynak = ["test:bilgisayar-B"]              # aynı dosyalar, başka bilgisayar
        with self.assertRaises(KimlikHatasi) as h:
            OfisAyari.oku(d).kimlik()
        self.assertIn("başka bir bilgisayarda eşleştirilmiş", str(h.exception))
        with self.assertRaises(S.ServisHatasi):
            S.Servis(d, log=lambda _m: None, model=Senaryo().katman(), kapi_sinifi=SahteKapi)
        kod, _, hata = kos("tani", "--dizin", d, "--json")
        self.assertIn("başka bir bilgisayarda", hata)

    def test_panel_baska_izle_gelen_istegi_reddeder_ofis_kalici_durur(self):
        d = self.bos_dizin()
        self.assertEqual(kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)[0], 0)
        s = self.servis(d)
        self.assertTrue(s.panel_adimi(), "eşleşen bilgisayardan gelen istek kabul edilir")
        # Anahtar bu bilgisayardan çıkarılıp başka yerde kullanılıyor: iz farklı (ya da hiç yok) gider.
        s.panel.makine = "f" * 64
        s._kalp_iste.set()
        self.assertFalse(s.panel_adimi())
        self.assertEqual(s.panel_durumu["hata"], S.IPTAL)
        self.assertEqual(self.panel.makine_redleri, 1)
        self.assertTrue(s.cekirdek.depo.ofis_durdu(), "kilitli kimliği başka bilgisayar kullanamaz")
        s.panel.makine = ""
        s._kalp_iste.set()
        self.assertFalse(s.panel_adimi(), "kilitli ofiste izsiz istek de reddedilir")
        self.assertEqual(self.panel.makine_redleri, 2)

    def test_kilitten_once_kurulmus_ofis_ilk_calismada_bu_bilgisayara_kilitlenir(self):
        d = ofis_kur(self.panel)                         # kimlikte iz yok (eski kurulum)
        self.assertIsNone(self.panel.makine)
        s = self.servis(d)
        iz = makine.parmak()
        self.assertEqual(s.panel.makine, iz)
        self.assertEqual(OfisAyari.oku(d).kimlik()["makine"], iz, "iz kimliğe işlendi")
        s._kalp_iste.set()
        self.assertTrue(s.panel_adimi())
        self.assertEqual(self.panel.makine, iz, "panel ilk gördüğü izi kaydeder")


if __name__ == "__main__":
    unittest.main()
