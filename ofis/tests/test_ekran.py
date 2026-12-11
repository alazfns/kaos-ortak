"""Ekran izleme: izin işareti, komutlar, kare akışı, sınırlar, durdurma. Sahte kapı ve sahte yakalayıcı kullanılır;
gerçek ekran yakalama ayrı bir (Windows'a özgü) testte denenir."""
from __future__ import annotations

import base64
import json
import os
import struct
import unittest
import uuid

from yardimci import SahteKapi, SahtePanel, Senaryo, bekle, ofis_kur

from kaos_ofis import ekran as E
from kaos_ofis import servis as S
from kaos_ofis.kapi_istemci import KapiIstemci


class SahteGosterge:
    """Ofis ekranındaki işaretin yerine: kaç kez gösterildi/kaldırıldı, şu an duruyor mu."""

    def __init__(self, kurulur: bool = True):
        self.kurulur, self.calisiyor = kurulur, False
        self.gosterim = self.kaldirma = 0

    def goster(self) -> bool:
        self.gosterim += 1
        self.calisiyor = self.kurulur
        return self.kurulur

    def kaldir(self) -> None:
        self.kaldirma += 1
        self.calisiyor = False


class Taban(unittest.TestCase):
    def setUp(self):
        self.panel = SahtePanel()
        self.addCleanup(self.panel.kapat)
        self.gunluk: list[str] = []
        self.dizin = ofis_kur(self.panel)
        self.s = S.Servis(self.dizin, log=self.gunluk.append, model=Senaryo().katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(self.s.birak)
        self.addCleanup(self.s.ekran.durdur)
        self.kapi = SahteKapi.son
        self.kapi.bagli.set()
        self.s.tur()
        self.yakalama = 0
        self.icerik = lambda n: b"\xff\xd8JPEG-" + str(n).encode() + b"\xff\xd9"
        self.s.ekran._yakala = self._yakala
        self.s.ekran.aralik = 0.03
        self.gosterge = self.s.ekran._gosterge = SahteGosterge()

    def _yakala(self):
        self.yakalama += 1
        return self.icerik(self.yakalama), 640, 360

    def komut(self, ad: str):
        return self.kapi.komut_ver(str(uuid.uuid4()), ad)

    def kareler(self):
        return [k for k in self.kapi.kareler if "b64" in k]


class Izin(Taban):
    def test_izin_kapaliyken_kare_yok_hata_cercevesi_var(self):
        self.assertFalse(self.s.durum()["ekran_izni"], "varsayılan kapalı")
        self.kapi.ekran_ver(True)
        self.assertEqual(self.kapi.kareler, [{"t": "kare", "hata": "izin_kapali"}])
        self.assertEqual(self.yakalama, 0, "izin yokken ekrana hiç bakılmaz")
        self.assertFalse(self.s.ekran.acik)

    def test_komutlar_isareti_kalici_degistirir_ve_kalpte_gorunur(self):
        self.assertEqual(self.komut("ekran_izin_ac"), (True, "ekran izleme izni açıldı"))
        self.assertTrue(self.s.durum()["ekran_izni"])
        self.assertEqual(self.komut("ekran_izin_ac"), (True, "ekran izleme izni zaten açık"))
        # kalıcı: servis yeniden başlasa da işaret sürer
        s2 = S.Servis(self.dizin, log=self.gunluk.append, model=Senaryo().katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(s2.birak)
        self.assertTrue(s2.durum()["ekran_izni"])
        self.assertTrue(s2.ekran_izni())
        self.s.tur()
        self.assertTrue(self.s.panel_adimi())
        self.assertIs(self.panel.kalpler[-1]["durum"]["ekran_izni"], True)

        self.assertEqual(self.komut("ekran_izin_kapat"), (True, "ekran izleme izni kapatıldı"))
        self.assertEqual(self.komut("ekran_izin_kapat"), (True, "ekran izleme izni zaten kapalı"))
        self.assertFalse(self.s.durum()["ekran_izni"])
        self.assertFalse(S.Servis(self.dizin, log=self.gunluk.append, model=Senaryo().katman(), kapi_sinifi=SahteKapi).ekran_izni())
        self.s.tur()
        self.assertTrue(self.s.panel_adimi())
        self.assertIs(self.panel.kalpler[-1]["durum"]["ekran_izni"], False)
        # sonuçlar panele komut olayı olarak da gider
        self.s.tur()
        self.s.panel_adimi()
        sonuclar = [o["veri"]["sonuc"] for o in self.panel.olaylar.values() if o["tur"] == "komut"]
        self.assertIn("ekran izleme izni açıldı", sonuclar)
        self.assertIn("ekran izleme izni kapatıldı", sonuclar)


class Akis(Taban):
    def setUp(self):
        super().setUp()
        self.komut("ekran_izin_ac")

    def test_izin_aciksa_kare_gelir_cerceve_sinirinda_ac_false_ile_durur(self):
        self.kapi.ekran_ver(True)
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 3, 5), self.gunluk)
        k = self.kareler()
        self.assertEqual([x["n"] for x in k[:3]], [1, 2, 3])
        self.assertEqual({x["w"] for x in k}, {640})
        self.assertEqual({x["h"] for x in k}, {360})
        self.assertTrue(base64.b64decode(k[0]["b64"]).startswith(b"\xff\xd8"))
        for x in k:
            self.assertLessEqual(len(json.dumps(x, ensure_ascii=False)), E.CERCEVE_SINIRI)
        self.kapi.ekran_ver(False)
        self.assertTrue(bekle(lambda: not self.s.ekran._calisiyor, 3))
        n = len(self.kareler())
        import time
        time.sleep(0.3)
        self.assertEqual(len(self.kareler()), n, "ac:false sonrası kare gelmez")

    def test_ekran_degismediyse_yollanmaz_ama_en_gec_aralikta_yollanir(self):
        import time
        self.s.ekran._yakala = lambda: (b"\xff\xd8SABIT\xff\xd9", 640, 360)
        self.s.ekran.en_gec = 0.4
        self.kapi.ekran_ver(True)
        time.sleep(1.3)
        self.kapi.ekran_ver(False)
        n = len(self.kareler())
        self.assertTrue(2 <= n <= 5, f"değişmeyen ekranda seyrek kare beklenir, gelen: {n}")

    def test_sure_dolunca_kendiliginden_durur_yenileme_uzatir(self):
        import time
        self.s.ekran.sure = 0.4
        self.kapi.ekran_ver(True)
        time.sleep(0.25)
        self.kapi.ekran_ver(True)                 # izleyen sekme yeniledi: süre uzar
        time.sleep(0.3)
        self.assertTrue(self.s.ekran.acik, "yenilenince akış sürer")
        self.assertTrue(bekle(lambda: not self.s.ekran._calisiyor, 3), "yenilenmezse durur")
        n = len(self.kareler())
        time.sleep(0.3)
        self.assertEqual(len(self.kareler()), n)

    def test_kapi_kopunca_durur(self):
        self.kapi.ekran_ver(True)
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 1, 3))
        self.kapi.bagli.clear()
        self.s._kapi_degisti(False)
        self.assertTrue(bekle(lambda: not self.s.ekran._calisiyor, 3))

    def test_izin_akis_surerken_kapatilirsa_durur(self):
        self.kapi.ekran_ver(True)
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 1, 3))
        self.komut("ekran_izin_kapat")
        self.assertTrue(bekle(lambda: not self.s.ekran._calisiyor, 3))
        self.assertFalse(self.s.ekran.acik)

    def test_masaustu_yoksa_hata_cercevesi_ve_durur(self):
        def yok():
            raise E.EkranHatasi("ekran kilitli")
        self.s.ekran._yakala = yok
        self.kapi.ekran_ver(True)
        self.assertTrue(bekle(lambda: {"t": "kare", "hata": "masaustu_yok"} in self.kapi.kareler, 3))
        self.assertTrue(bekle(lambda: not self.s.ekran._calisiyor, 3))
        self.assertEqual(self.kareler(), [])

    def test_sinira_sigmayan_kare_yollanmaz(self):
        self.s.ekran._yakala = lambda: (b"x" * 300_000, 640, 360)      # base64 ~400 000 karakter: çerçeve sınırını aşar
        self.kapi.ekran_ver(True)
        self.assertTrue(bekle(lambda: {"t": "kare", "hata": "kare_buyuk"} in self.kapi.kareler, 3))
        self.assertEqual(self.kareler(), [])


class _Yalin(unittest.TestCase):
    """Servissiz EkranAkisi: sahte gönderici, izin ve yakalayıcı."""

    def setUp(self):
        self.giden: list[dict] = []
        self.izinli = True
        self.yakalama = 0
        self.gunluk: list[str] = []
        self.gosterge = SahteGosterge()
        self.akis = self.yeni()
        self.addCleanup(self.akis.kapat)

    def yeni(self, **kw):
        kw.setdefault("aralik", 0.2)
        kw.setdefault("gosterge", self.gosterge)
        return E.EkranAkisi(self._gonder, lambda: self.izinli, self.gunluk.append, yakala=self._yakala, **kw)

    def _gonder(self, kare):
        self.giden.append(kare)
        return True

    def _yakala(self):
        self.yakalama += 1
        return b"\xff\xd8K" + str(self.yakalama).encode() + b"\xff\xd9", 640, 360

    def kareler(self):
        return [k for k in self.giden if "b64" in k]


class BeklemesizDongu(_Yalin):
    def test_kapat_hemen_ardindan_ac_kare_seli_uretmez(self):
        """kapat() `_uyan`ı kurar; döngü fark etmeden ac() gelirse olay hiç temizlenmiyordu: bekleme her turda hemen
        dönüp CPU'yu dolduruyor, kare seli üretiyordu. Kareler arası en az `aralik` her koşulda korunmalı."""
        import time
        self.akis.ac()
        self.assertTrue(bekle(lambda: self.yakalama >= 1, 3))
        self.akis.kapat()
        self.akis.ac()                               # döngü uyanmadan yeniden açıldı (yarış)
        self.akis._uyan.set()                        # yarışın sonucunu kesinleştir: olay kurulu, akış açık
        t = time.monotonic()
        time.sleep(1.0)
        n = self.yakalama
        gecen = time.monotonic() - t
        self.assertLessEqual(n, gecen / 0.2 + 3, f"{gecen:.2f} sn'de {n} yakalama: bekleme işlemiyor")

    def test_ardisik_kapat_ac_en_az_araligi_bozmaz(self):
        import time
        zamanlar: list[float] = []
        eski = self._yakala
        self.akis._yakala = lambda: (zamanlar.append(time.monotonic()), eski())[1]
        self.akis.ac()
        bitis = time.monotonic() + 1.0
        while time.monotonic() < bitis:
            self.akis.kapat()
            self.akis.ac()
            time.sleep(0.01)
        araliklar = [b - a for a, b in zip(zamanlar, zamanlar[1:])]
        self.assertTrue(araliklar, "en az iki yakalama beklenir")
        self.assertGreaterEqual(min(araliklar), 0.2 - 0.02, araliklar)


class IzinGonderimOncesi(_Yalin):
    def test_yakalama_sirasinda_izin_kapanirsa_kare_gitmez(self):
        """İzin yakalamadan önce açıktı, yakalama sürerken kapatıldı: kare gönderilmeden hemen önce izin yeniden sorulur."""
        eski = self._yakala

        def yakala_ve_izni_kapat():
            sonuc = eski()
            self.izinli = False                       # panelden `ekran_izin_kapat` tam bu anda geldi
            return sonuc
        self.akis._yakala = yakala_ve_izni_kapat
        self.akis.ac()
        self.assertTrue(bekle(lambda: {"t": "kare", "hata": "izin_kapali"} in self.giden, 3), self.giden)
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        self.assertEqual(self.yakalama, 1)
        self.assertEqual(self.kareler(), [], "izin kapandıktan sonra kare gitmez")

    def test_yakalama_sirasinda_kapatilirsa_kare_gitmez(self):
        eski = self._yakala
        self.akis._yakala = lambda: (self.akis.kapat(), eski())[1]
        self.akis.ac()
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        self.assertEqual(self.kareler(), [])


class Gosterge(_Yalin):
    def test_akis_acikken_gosterge_durur_kapaninca_kalkar(self):
        self.akis.ac()
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 2, 3))
        self.assertEqual(self.gosterge.gosterim, 1, "yenilemeler yeni balon çıkarmaz")
        self.assertTrue(self.gosterge.calisiyor)
        self.akis.ac()                                # sekme yeniledi
        self.akis.kapat()
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        self.assertFalse(self.gosterge.calisiyor, "akış durunca simge kalkar")
        self.assertEqual(self.gosterge.kaldirma, 1)

    def test_gosterge_kurulamazsa_kare_yok_hata_cercevesi_var(self):
        self.gosterge.kurulur = False
        self.akis.ac()
        self.assertTrue(bekle(lambda: {"t": "kare", "hata": "gosterge_yok"} in self.giden, 3), self.giden)
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        self.assertEqual(self.yakalama, 0, "gösterge yokken ekrana hiç bakılmaz")
        self.assertEqual(self.kareler(), [])
        self.assertTrue(any("gösterge" in g for g in self.gunluk), self.gunluk)

    def test_gosterge_istisna_atarsa_akis_cokmez_kare_yok(self):
        def patla():
            raise OSError("Shell_NotifyIconW")
        self.gosterge.goster = patla
        self.akis.ac()
        self.assertTrue(bekle(lambda: {"t": "kare", "hata": "gosterge_yok"} in self.giden, 3))
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        self.assertTrue(any("Shell_NotifyIconW" in g for g in self.gunluk), self.gunluk)
        # sonraki istek yeniden dener; gösterge düzelince akış çalışır
        del self.gosterge.goster
        self.akis.ac()
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 1, 3))

    def test_gosterge_akis_surerken_duserse_kare_kesilir(self):
        self.akis.ac()
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 1, 3))
        self.gosterge.calisiyor = False               # simge iş parçacığı beklenmedik biçimde bitti
        self.assertTrue(bekle(lambda: {"t": "kare", "hata": "gosterge_yok"} in self.giden, 3))
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        n = len(self.kareler())
        import time
        time.sleep(0.5)
        self.assertEqual(len(self.kareler()), n)

    def test_kaldirma_hatasi_akisi_bozmaz(self):
        def patla():
            raise RuntimeError("kaldırılamadı")
        self.gosterge.kaldir = patla
        self.akis.ac()
        self.assertTrue(bekle(lambda: len(self.kareler()) >= 1, 3))
        self.akis.kapat()
        self.assertTrue(bekle(lambda: not self.akis._calisiyor, 3))
        self.assertTrue(any("kaldırılamadı" in g for g in self.gunluk), self.gunluk)

    def test_varsayilan_gosterge_tepsi_simgesidir(self):
        from kaos_ofis.ekran_gosterge import TepsiGostergesi
        a = E.EkranAkisi(self._gonder, lambda: True, self.gunluk.append, yakala=self._yakala)
        self.assertIsInstance(a._gosterge, TepsiGostergesi)


class _SahteSoket:
    def __init__(self, gelen: bytes):
        self.gelen, self.giden = gelen, bytearray()

    def recv(self, _n):
        v, self.gelen = self.gelen, b""
        return v

    def sendall(self, b):
        self.giden += b

    def close(self):
        pass


def _sunucu_cercevesi(nesne: dict) -> bytes:
    yuk = json.dumps(nesne).encode()
    return bytes([0x81, len(yuk)]) + yuk


class KapiCercevesi(unittest.TestCase):
    def test_ekran_cercevesi_kimliksiz_islenir_kare_buyuk_cerceve_olarak_gider(self):
        gelen = []
        k = KapiIstemci("ws://127.0.0.1:9", "ofis", "anahtar", 1, ekran_geldi=gelen.append, log=lambda _m: None)
        k._sock = _SahteSoket(_sunucu_cercevesi({"t": "ekran", "ac": True}) + _sunucu_cercevesi({"t": "ekran", "ac": False})
                              + _sunucu_cercevesi({"t": "ekran", "ac": "evet"}))
        with self.assertRaises(EOFError):
            k._oku()
        self.assertEqual(gelen, [True, False], "geçersiz ac değeri yok sayılır")

        self.assertFalse(k.kare_gonder({"t": "kare"}), "bağlı değilken yollanmaz")
        k.bagli.set()
        kare = {"t": "kare", "b64": "A" * 390_000, "w": 1280, "h": 720, "n": 1}
        self.assertTrue(k.kare_gonder(kare))
        b = bytes(k._sock.giden)
        self.assertEqual(b[0], 0x81)
        self.assertEqual(b[1] & 0x7F, 127)                                # 64 bit uzunluk
        n = struct.unpack("!Q", b[2:10])[0]
        maske, yuk = b[10:14], b[14:14 + n]
        self.assertEqual(json.loads(bytes(x ^ maske[i & 3] for i, x in enumerate(yuk))), kare)


@unittest.skipUnless(os.name == "nt", "ekran yakalama yalnız Windows'ta")
class GercekYakalama(unittest.TestCase):
    def test_jpeg_gelir_ve_b64_siniri_korunur(self):
        try:
            veri, w, h = E.yakala_jpeg()
        except E.EkranHatasi as h:
            self.skipTest(f"bu oturumda ekran yakalanamıyor: {h}")
        self.assertTrue(veri.startswith(b"\xff\xd8") and veri.endswith(b"\xff\xd9"))
        self.assertLessEqual(w, 1280)
        self.assertLessEqual(len(base64.b64encode(veri)), E.B64_SINIRI)
        dar, w2, _ = E.yakala_jpeg(en_cok_b64=12_000)                     # sığdırmak için kalite/boyut düşer
        self.assertLessEqual(len(base64.b64encode(dar)), 12_000)
        self.assertLessEqual(w2, w)


if __name__ == "__main__":
    unittest.main()
