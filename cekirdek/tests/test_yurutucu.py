"""Hizmet ↔ masaüstü yürütücü köprüsü testleri (yurutucu.py, ARAC-SOZLESMESI.md bölüm 10).

Gerçek soketler (127.0.0.1, port 0), gerçek alt süreç ve kill. Sahte program; Luca/ETA'ya, gerçek modele
dokunmaz. Buradaki başarı gerçek Windows hizmeti + ayrı kullanıcı oturumu başarısı değildir.

Bu dosya `--alt-yurutucu` ile betik olarak da çalışır: öldürme testlerindeki yürütücü süreci budur.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from collections import Counter
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client
from unittest import mock

from yardimci import YETKILI, siniflandirici

from kaos_cekirdek import (Ayar, AracKaydi, AracTanimi, Cekirdek, Engellendi, Kaynak, MasaustuYok, ModelKatmani,
                           SahteModel, SonucBelirsiz, Suruyor, TekrarDenenebilir)
from kaos_cekirdek import araclar as araclar_mod
from kaos_cekirdek import depo as D
from kaos_cekirdek import dongu as dongu_mod
from kaos_cekirdek.araclar import AracHatasi, ZamanAsimi
from kaos_cekirdek.dongu import Isci
from kaos_cekirdek.model import Cevap, cagri
from kaos_cekirdek.yurutucu import (Yurutucu, YurutucuSunucu, _Gunluk, baglami_tasi, cagri_baglami,
                                    masaustu_kilitli_mi, oturum_kimligi, uzak_sarmala)

KAPSAM = ("ornek-pc", 1)          # örnek cihaz adı, gerçek değil
ALT_KAPSAM = ("ornek-alt-pc", 1)
FIS_SEMA = {"type": "object", "properties": {"belge_no": {"type": "string"}, "tutar": {"type": "string"},
                                             "hesap": {"type": "string"}},
            "required": ["belge_no", "tutar", "hesap"]}


def kosul_bekle(kosul, sure: float = 10.0, aralik: float = 0.01) -> bool:
    son = time.monotonic() + sure
    while time.monotonic() < son:
        if kosul():
            return True
        time.sleep(aralik)
    return kosul()


def hal_firlat(g: dict) -> None:
    hal = g.get("hal")
    if hal == "in_progress":
        raise Suruyor("islem-7", "12/40", "numaralanıyor", 4.5)
    if hal == "retryable_error":
        raise TekrarDenenebilir("program meşgul", 12.0)
    if hal == "blocked":
        raise Engellendi("bu belge tipi desteklenmiyor")
    if hal == "genel_ret":
        raise AracHatasi("program kapalı")
    if hal == "outcome_unknown":
        raise SonucBelirsiz("kaydettim dedi, doğrulanamadı")
    if hal == "zaman_asimi":
        raise ZamanAsimi("program donmuş")
    if hal == "masaustu_yok":
        raise MasaustuYok("Luca penceresi yok")
    if hal == "beklenmeyen":
        raise RuntimeError("COM hatası")


# =========================================================================== yerel sahne (aynı süreç)
class Sahne:
    """Yürütücünün yerelde çalıştırdığı sahte masaüstü programı."""

    def __init__(self):
        self.kilit = threading.Lock()
        self.sayac: Counter = Counter()
        self.defter: dict[str, dict] = {}
        self.aktif = None
        self.engel = threading.Event()        # serbest bırakılana kadar bekleyen araçlar için
        self.icerde = threading.Event()       # bekleyen araç başladı
        self.aktif_sayi: Counter = Counter()
        self.en_cok: Counter = Counter()
        self.araliklar: list[tuple[float, float]] = []
        self.bariyer = threading.Barrier(2, timeout=5)

    def say(self, ad: str) -> None:
        with self.kilit:
            self.sayac[ad] += 1

    def kayit(self) -> AracKaydi:
        s = self

        def oku(g):
            s.say("oku")
            hal_firlat(g)
            return {"hesaplar": ["770", "153", "320"]}

        def yaz(g):
            s.say("yaz")
            hal_firlat(g)
            with s.kilit:
                no = f"F{len(s.defter) + 1:04d}"
                s.defter[g["belge_no"]] = {"fis_no": no, "firma": s.aktif, **g}
            return {"fis_no": no}

        def bekleyen_yaz(g):
            s.say("bekleyen_yaz:" + g["belge_no"])
            s.icerde.set()
            if not s.engel.wait(10):
                raise Engellendi("engel kalkmadı")
            return {"tamam": True, "belge_no": g["belge_no"]}

        def bekleyen_oku(g):
            s.say("bekleyen_oku")
            s.engel.wait(10)
            return {"tamam": True}

        def sirali(kaynak):
            def f(g):
                s.say("sirali:" + kaynak)
                with s.kilit:
                    s.aktif_sayi[kaynak] += 1
                    s.en_cok[kaynak] = max(s.en_cok[kaynak], s.aktif_sayi[kaynak])
                    bas = time.monotonic()
                if g.get("bariyer"):
                    s.bariyer.wait()
                else:
                    time.sleep(0.15)   # kaynağı tutar; sıralama bozuksa örtüşme görülür
                with s.kilit:
                    s.aktif_sayi[kaynak] -= 1
                    s.araliklar.append((bas, time.monotonic()))
                return {"kaynak": kaynak}
            return f

        bos_sema = {"type": "object", "properties": {"hal": {"type": "string"}}}
        bn_sema = {"type": "object", "properties": {"belge_no": {"type": "string"}}, "required": ["belge_no"]}
        araclar = [
            AracTanimi("oku", "Hesap planını okur.", bos_sema, "okuma", oku, masaustu=True),
            AracTanimi("yaz", "Fiş kaydeder.", {**FIS_SEMA, "properties": {**FIS_SEMA["properties"],
                                                                           "hal": {"type": "string"}}},
                       "yazma", yaz, anahtar=lambda g: g["belge_no"],
                       ara=lambda g: s.defter.get(g["belge_no"]),
                       geri_oku=lambda g, _s: dict(s.defter[g["belge_no"]]) if g["belge_no"] in s.defter else None,
                       kaynak="luca", masaustu=True),
            AracTanimi("bekleyen_yaz", "Engel kalkana kadar yazar.", bn_sema, "yazma", bekleyen_yaz,
                       anahtar=lambda g: g["belge_no"], ara=lambda g: None, geri_oku=lambda g, r: r,
                       kaynak="luca", masaustu=True, zaman_asimi=30),
            AracTanimi("yavas_yaz", "Süresinde dönmeyen yazma.", bn_sema, "yazma", bekleyen_yaz,
                       anahtar=lambda g: g["belge_no"], ara=lambda g: None, geri_oku=lambda g, r: r,
                       masaustu=True, zaman_asimi=0.3),
            AracTanimi("yavas_oku", "Süresinde dönmeyen okuma.", {"type": "object"}, "okuma", bekleyen_oku,
                       masaustu=True, zaman_asimi=0.3),
            AracTanimi("sirada_yaz", "Kaynak beklerken süresi dolan yazma.", bn_sema, "yazma", yaz,
                       anahtar=lambda g: g["belge_no"], ara=lambda g: None, geri_oku=lambda g, r: r,
                       kaynak="luca", masaustu=True, zaman_asimi=0.3),
            AracTanimi("luca_islem", "Luca okuması.", {"type": "object"}, "okuma", sirali("luca"),
                       kaynak="luca", masaustu=True),
            AracTanimi("eta_islem", "ETA okuması.", {"type": "object"}, "okuma", sirali("eta"),
                       kaynak="eta", masaustu=True),
            AracTanimi("yerel", "Hizmette çalışan araç.", {"type": "object"}, "okuma", lambda g: {"yerel": True}),
        ]
        kaynaklar = [Kaynak("luca", lambda: {"firma": s.aktif} if s.aktif else None,
                            lambda h: setattr(s, "aktif", h["firma"]), masaustu=True)]
        return AracKaydi(araclar, kaynaklar)


class KopruTesti(unittest.TestCase):
    def setUp(self):
        self.dizin = tempfile.mkdtemp(prefix="kaos-yurutucu-")
        self.addCleanup(shutil.rmtree, self.dizin, True)
        self.authkey = os.urandom(32)
        self.surecler: list[subprocess.Popen] = []
        self.addCleanup(self._surecleri_oldur)

    def _surecleri_oldur(self):
        for p in self.surecler:
            if p.poll() is None:
                p.kill()
            try:
                p.wait(10)
            except Exception:
                pass

    def sunucu(self, **kw) -> YurutucuSunucu:
        ayar = dict(kalp_sn=0.2, kalp_zaman_asimi=1.5, yeniden_baglanma_sn=3.0, pay_sn=0.3, iptal_bekle_sn=2.0,
                    log=lambda _m: None)
        ayar.update(kw)
        s = YurutucuSunucu(self.authkey, **ayar).baslat()
        self.addCleanup(s.durdur)
        return s

    def yurutucu(self, kayit, s, gunluk="gunluk.db", bekle=True, authkey=None, kapsam=KAPSAM, **kw) -> Yurutucu:
        ayar = dict(cihaz=kapsam[0], oturum=kapsam[1], kilit_algila=lambda: False, yeniden_dene_sn=0.05,
                    log=lambda _m: None)
        ayar.update(kw)
        y = Yurutucu(kayit, s.adres, authkey or self.authkey, os.path.join(self.dizin, gunluk), **ayar).baslat()
        self.addCleanup(y.durdur)
        if bekle:
            self.assertTrue(s.baglanti_bekle(kapsam, 5), "yürütücü bağlanmadı")
        return y

    def arka_planda(self, fn) -> tuple[threading.Thread, dict]:
        kutu: dict = {}

        def calis():
            try:
                kutu["sonuc"] = fn()
            except BaseException as h:
                kutu["hata"] = h

        t = threading.Thread(target=calis, daemon=True)
        t.start()
        return t, kutu

    # ------------------------------------------------------------------ alt süreç
    def alt_dizin(self) -> str:
        d = os.path.join(self.dizin, "program")
        os.makedirs(d, exist_ok=True)
        return d

    def alt_baslat(self, s: YurutucuSunucu) -> subprocess.Popen:
        hata = open(os.path.join(self.dizin, f"alt-{len(self.surecler)}.log"), "wb")
        self.addCleanup(hata.close)
        p = subprocess.Popen([sys.executable, "-B", os.path.abspath(__file__), "--alt-yurutucu", str(s.adres[1]),
                              self.authkey.hex(), os.path.join(self.dizin, "alt-gunluk.db"), self.alt_dizin()],
                             cwd=os.path.dirname(os.path.abspath(__file__)), stdout=subprocess.DEVNULL, stderr=hata)
        self.surecler.append(p)
        self.assertTrue(s.baglanti_bekle(ALT_KAPSAM, 20), "alt süreç yürütücüsü bağlanmadı")
        return p

    def alt_yurut_sayisi(self) -> int:
        try:
            with open(os.path.join(self.alt_dizin(), "yurut.txt"), encoding="utf-8") as f:
                return len(f.read().splitlines())
        except FileNotFoundError:
            return 0

    def alt_defter(self) -> dict:
        try:
            with open(os.path.join(self.alt_dizin(), "defter.json"), encoding="utf-8") as f:
                return json.load(f)
        except (FileNotFoundError, PermissionError, ValueError):
            return {}   # yazılırken (os.replace) okunduysa boş say

    def alt_yazdi_ve_asili(self) -> bool:
        """Araç çağrıldı ve program kaydı diske yazdı; araç şimdi cevap vermeden asılı."""
        return self.alt_yurut_sayisi() == 1 and len(self.alt_defter()) == 1


# =========================================================================== 1. sonuç ve beş hâl
class SonucTasimaTestleri(KopruTesti):
    def test_okuma_ve_yazma_uzak_calisir_bes_hal_ve_istisnalar_tasinir(self):
        sahne = Sahne()
        s = self.sunucu()
        self.yurutucu(sahne.kayit(), s)
        yerel_kayit = sahne.kayit()
        uzak = uzak_sarmala(yerel_kayit, s)

        self.assertEqual(uzak.get("oku").yurut({}), {"hesaplar": ["770", "153", "320"]})
        girdi = {"belge_no": "A-1", "tutar": "1234.555875", "hesap": "770"}
        yaz = uzak.get("yaz")
        self.assertIsNone(yaz.ara(girdi))
        sonuc = yaz.yurut(girdi)
        self.assertEqual(sonuc, {"fis_no": "F0001"})
        self.assertEqual(yaz.geri_oku(girdi, sonuc)["tutar"], "1234.555875")   # ondalık metin olduğu gibi
        self.assertEqual(yaz.anahtar(girdi), "A-1")                              # anahtar yereldir
        self.assertEqual(sahne.sayac["yaz"], 1)

        # beş hâl: completed yukarıda; diğer dördü ve yan istisnalar
        with self.assertRaises(Suruyor) as cm:
            uzak.get("oku").yurut({"hal": "in_progress"})
        self.assertEqual((cm.exception.islem, cm.exception.ilerleme, cm.exception.gozlem, cm.exception.sonra_sn),
                         ("islem-7", "12/40", "numaralanıyor", 4.5))
        with self.assertRaises(TekrarDenenebilir) as cm:
            uzak.get("oku").yurut({"hal": "retryable_error"})
        self.assertEqual(cm.exception.sonra_sn, 12.0)
        with self.assertRaises(Engellendi) as cm:
            uzak.get("oku").yurut({"hal": "blocked"})
        self.assertIn("desteklenmiyor", str(cm.exception))
        with self.assertRaises(Engellendi):
            uzak.get("oku").yurut({"hal": "genel_ret"})
        for hal in ("outcome_unknown", "zaman_asimi"):
            with self.assertRaises(SonucBelirsiz):
                yaz.yurut({**girdi, "belge_no": "B-" + hal, "hal": hal})
        with self.assertRaises(MasaustuYok):
            uzak.get("oku").yurut({"hal": "masaustu_yok"})
        # beklenmeyen hata: yazmada "bilmiyorum", okumada ret
        with self.assertRaises(SonucBelirsiz):
            yaz.yurut({**girdi, "belge_no": "C-1", "hal": "beklenmeyen"})
        with self.assertRaises(Engellendi):
            uzak.get("oku").yurut({"hal": "beklenmeyen"})
        # şemaya uymayan girdi yürütücüde de çalıştırılmaz
        with self.assertRaises(Engellendi):
            yaz.yurut({"belge_no": "D-1"})

        # kaynak: hedef_oku / hedef_sec uzak, esit yerel
        k = uzak.kaynaklar["luca"]
        self.assertIsNone(k.hedef_oku())
        k.hedef_sec({"firma": "ORNEK-A"})
        self.assertEqual(sahne.aktif, "ORNEK-A")
        self.assertTrue(k.uyuyor({"firma": "ORNEK-A"}))
        # masaustu=False araca dokunulmaz
        self.assertIs(uzak.get("yerel"), yerel_kayit.get("yerel"))
        self.assertIsNot(uzak.get("oku").yurut, yerel_kayit.get("oku").yurut)
        self.assertEqual(uzak.get("yerel").yurut({}), {"yerel": True})


# =========================================================================== 2. en çok bir kez
class EnCokBirKezTestleri(KopruTesti):
    def test_ayni_komut_id_iki_kez_arac_bir_kez_calisir(self):
        sahne = Sahne()
        s = self.sunucu()
        y = self.yurutucu(sahne.kayit(), s)
        girdi = {"belge_no": "A-1", "tutar": "10.00", "hesap": "770"}
        r1 = s.cagir("yaz", "yurut", girdi, yazma=True, kaynak="luca", komut_id="k-1")
        r2 = s.cagir("yaz", "yurut", girdi, yazma=True, kaynak="luca", komut_id="k-1")
        self.assertEqual(r1, r2)
        self.assertEqual(sahne.sayac["yaz"], 1)
        # yürütücü yeniden başlasa da günlük kalıcıdır
        y.durdur()
        self.yurutucu(sahne.kayit(), s)
        self.assertEqual(s.cagir("yaz", "yurut", girdi, yazma=True, kaynak="luca", komut_id="k-1"), r1)
        self.assertEqual(sahne.sayac["yaz"], 1)


# =========================================================================== 3. yazma ortasında ölüm
class OlumTestleri(KopruTesti):
    def test_yazma_sirasinda_yurutucu_oldurulur_belirsiz_ve_ikinci_kez_calismaz(self):
        s = self.sunucu(yeniden_baglanma_sn=1.0)
        p = self.alt_baslat(s)
        open(os.path.join(self.alt_dizin(), "asili"), "w").close()   # araç yazar ve cevap vermeden asılı kalır
        girdi = {"belge_no": "A-1", "tutar": "10.00", "hesap": "770"}
        t, kutu = self.arka_planda(lambda: s.cagir("fis_kaydet", "yurut", girdi, yazma=True, zaman_asimi=30,
                                                   kapsam=ALT_KAPSAM, komut_id="k-olu"))
        self.assertTrue(kosul_bekle(self.alt_yazdi_ve_asili, 15), "araç başlamadı")
        p.kill()
        p.wait(10)
        t.join(15)
        self.assertFalse(t.is_alive())
        self.assertIsInstance(kutu.get("hata"), SonucBelirsiz, kutu)
        self.assertEqual(s.sayaclar["yeniden_gonderilen"], 0)

        os.remove(os.path.join(self.alt_dizin(), "asili"))
        self.alt_baslat(s)   # yürütücü yeniden başlar (aynı günlük)
        d = s.durum_sor(ALT_KAPSAM, "k-olu")
        self.assertEqual(d["durum"], "yarim")
        self.assertEqual(d["cevap"]["hal"], "outcome_unknown")
        with self.assertRaises(SonucBelirsiz):     # aynı komut yeniden gelse de çalışmaz
            s.cagir("fis_kaydet", "yurut", girdi, yazma=True, zaman_asimi=30, kapsam=ALT_KAPSAM, komut_id="k-olu")
        self.assertEqual(self.alt_yurut_sayisi(), 1)
        self.assertEqual(len(self.alt_defter()), 1)


# =========================================================================== 4-5. kopmalar
class KopmaTestleri(KopruTesti):
    def test_cevap_yolda_kaybolur_durum_sorgusu_kayitli_cevabi_getirir(self):
        sahne = Sahne()
        s = self.sunucu(yeniden_baglanma_sn=5.0)
        kutu_y: dict = {}

        def koparan(g):
            sahne.say("koparan")
            kutu_y["y"].baglantiyi_kopar(yeniden_baglan=False)   # cevap gitmeden bağlantı kopar
            return {"fis_no": "F0001"}

        kayit = AracKaydi([AracTanimi("koparan", "Kayıt yapar.", {"type": "object"}, "yazma", koparan,
                                      anahtar=lambda g: "x", ara=lambda g: None, geri_oku=lambda g, r: r,
                                      masaustu=True)])
        kutu_y["y"] = y = self.yurutucu(kayit, s)
        t, kutu = self.arka_planda(lambda: s.cagir("koparan", "yurut", {}, yazma=True, komut_id="k-kayip"))
        self.assertTrue(kosul_bekle(lambda: not s.bagli_mi(KAPSAM), 5))
        self.assertTrue(kosul_bekle(lambda: (y.gunluk.getir("k-kayip") or {}).get("durum") == "bitti", 5))
        y.yeniden_baglan()
        t.join(10)
        self.assertEqual(kutu.get("sonuc"), {"fis_no": "F0001"}, kutu)
        self.assertEqual(sahne.sayac["koparan"], 1)
        self.assertGreaterEqual(s.sayaclar["durum_sorgusu"], 1)
        self.assertEqual(s.sayaclar["yeniden_gonderilen"], 0)
        self.assertEqual(s.sayaclar["gonderilen"], 1)

    def test_komut_ulasmadan_kopma_yok_der_guvenle_yeniden_gonderilir(self):
        sahne = Sahne()
        s = self.sunucu(yeniden_baglanma_sn=5.0)
        # Sahte yürütücü: tanıtır, komutu alır ve kaydetmeden kapanır (komut gerçek yürütücüye hiç ulaşmadı).
        sahte = Client(s.adres, authkey=self.authkey)
        sahte.send_bytes(json.dumps({"tip": "merhaba", "cihaz": KAPSAM[0], "oturum": KAPSAM[1], "araclar": ["yaz"],
                                     "kaynaklar": ["luca"], "masaustu_kilitli": False}).encode())
        self.assertTrue(s.baglanti_bekle(KAPSAM, 5))
        girdi = {"belge_no": "A-1", "tutar": "10.00", "hesap": "770"}
        t, kutu = self.arka_planda(lambda: s.cagir("yaz", "yurut", girdi, yazma=True, kaynak="luca",
                                                   komut_id="k-yolda"))
        while True:
            self.assertTrue(sahte.poll(5))
            if json.loads(sahte.recv_bytes())["tip"] == "komut":
                break
        sahte.close()
        self.assertTrue(kosul_bekle(lambda: not s.bagli_mi(KAPSAM), 5))
        self.yurutucu(sahne.kayit(), s)   # gerçek yürütücü gelir: komutu hiç görmemiştir
        t.join(10)
        self.assertEqual(kutu.get("sonuc"), {"fis_no": "F0001"}, kutu)
        self.assertEqual(sahne.sayac["yaz"], 1)
        self.assertEqual(s.sayaclar["yeniden_gonderilen"], 1)


# =========================================================================== 6, 13, 14. masaüstü yok / kilitli / kalp
class MasaustuYokTestleri(KopruTesti):
    def test_yurutucu_yokken_masaustu_yok_gelince_calisir(self):
        sahne = Sahne()
        s = self.sunucu()
        uzak = uzak_sarmala(sahne.kayit(), s)
        with self.assertRaises(MasaustuYok):
            uzak.get("oku").yurut({})
        with self.assertRaises(MasaustuYok):
            uzak.get("yaz").yurut({"belge_no": "A-1", "tutar": "1.00", "hesap": "770"})
        self.assertEqual(sum(sahne.sayac.values()), 0)
        self.yurutucu(sahne.kayit(), s)
        self.assertEqual(uzak.get("oku").yurut({})["hesaplar"][0], "770")

    def test_oturum_kilitliyse_masaustu_yok_sahte_basari_yok(self):
        sahne = Sahne()
        kilit = {"v": False}
        s = self.sunucu()
        self.yurutucu(sahne.kayit(), s, kilit_algila=lambda: kilit["v"])
        uzak = uzak_sarmala(sahne.kayit(), s)
        kilit["v"] = True
        # hizmet henüz bilmese bile yürütücü kendisi reddeder; her iki yolda sonuç MasaustuYok
        with self.assertRaises(MasaustuYok) as cm:
            uzak.get("oku").yurut({})
        self.assertIn("kilitli", str(cm.exception))
        self.assertTrue(s.bekle(lambda: s.oturumlar() and s.oturumlar()[0]["kilitli"], 3))
        with self.assertRaises(MasaustuYok) as cm:
            uzak.get("yaz").yurut({"belge_no": "A-1", "tutar": "1.00", "hesap": "770"})
        self.assertIn("oturum kilitli", str(cm.exception))
        self.assertEqual(sum(sahne.sayac.values()), 0)
        kilit["v"] = False
        self.assertTrue(s.bekle(lambda: s.oturumlar() and not s.oturumlar()[0]["kilitli"], 3))
        self.assertEqual(uzak.get("oku").yurut({})["hesaplar"][0], "770")

    def test_cevap_vermeyen_yurutucu_kalp_atisiyla_dusurulur(self):
        s = self.sunucu(kalp_sn=0.2, kalp_zaman_asimi=1.0)
        sahte = Client(s.adres, authkey=self.authkey)   # tanıtır, sonra hiç cevap vermez (donmuş süreç)
        self.addCleanup(sahte.close)
        sahte.send_bytes(json.dumps({"tip": "merhaba", "cihaz": KAPSAM[0], "oturum": KAPSAM[1],
                                     "araclar": ["oku"], "kaynaklar": []}).encode())
        self.assertTrue(s.baglanti_bekle(KAPSAM, 5))
        bas = time.monotonic()
        self.assertTrue(kosul_bekle(lambda: not s.bagli_mi(KAPSAM), 5))
        self.assertLess(time.monotonic() - bas, 3.0)
        with self.assertRaises(MasaustuYok):
            s.cagir("oku", "yurut", {})

    def test_windows_oturum_ve_kilit_algisi_calisir(self):
        self.assertIsInstance(oturum_kimligi(), int)
        self.assertGreaterEqual(oturum_kimligi(), 0)
        self.assertIsInstance(masaustu_kilitli_mi(), bool)


# =========================================================================== 7. kilit nesli
class KilitNesliTestleri(KopruTesti):
    def test_eskimis_nesil_reddedilir_yeni_nesil_calisir_yeniden_baslatmada_hatirlanir(self):
        sahne = Sahne()
        s = self.sunucu()
        y = self.yurutucu(sahne.kayit(), s)
        yaz = uzak_sarmala(sahne.kayit(), s).get("yaz")

        def g(no):
            return {"belge_no": no, "tutar": "1.00", "hesap": "770"}

        with cagri_baglami(gorev="t1", kaynak="luca", kilit_nesli=5):
            yaz.yurut(g("A-1"))
        with cagri_baglami(gorev="t0", kaynak="luca", kilit_nesli=4):
            with self.assertRaises(Engellendi) as cm:
                yaz.yurut(g("A-2"))
            self.assertIn("eskimiş nesil", str(cm.exception))
            self.assertIsNone(yaz.ara(g("A-2")))          # okuma eski nesille de serbest
        with cagri_baglami(gorev="t1", kaynak="luca", kilit_nesli=5):   # eşit nesil kabul
            yaz.yurut(g("A-3"))
        self.assertEqual(sorted(sahne.defter), ["A-1", "A-3"])

        y.durdur()
        self.yurutucu(sahne.kayit(), s)
        with cagri_baglami(gorev="t0", kaynak="luca", kilit_nesli=4):
            with self.assertRaises(Engellendi):
                yaz.yurut(g("A-4"))
        with cagri_baglami(gorev="t2", kaynak="luca", kilit_nesli=6):
            yaz.yurut(g("A-5"))
        with cagri_baglami(gorev="t1", kaynak="luca", kilit_nesli=5):
            with self.assertRaises(Engellendi):
                yaz.yurut(g("A-6"))
        # başka kaynağın nesli bu kaynağa uygulanmaz; bağlam yoksa komut nesilsiz gider (denetim yok)
        with cagri_baglami(gorev="t0", kaynak="eta", kilit_nesli=1):
            yaz.yurut(g("A-7"))
        yaz.yurut(g("A-8"))
        self.assertEqual(sorted(sahne.defter), ["A-1", "A-3", "A-5", "A-7", "A-8"])
        self.assertEqual(sahne.sayac["yaz"], 5)


# =========================================================================== 8. zaman aşımı
class ZamanAsimiTestleri(KopruTesti):
    def test_yazmada_belirsiz_yeniden_gonderilmez_okumada_tekrar_denenebilir(self):
        sahne = Sahne()
        s = self.sunucu(pay_sn=0.3)
        y = self.yurutucu(sahne.kayit(), s)
        uzak = uzak_sarmala(sahne.kayit(), s)
        with self.assertRaises(SonucBelirsiz):
            uzak.get("yavas_yaz").yurut({"belge_no": "Z-1"})
        with self.assertRaises(TekrarDenenebilir):
            uzak.get("yavas_oku").yurut({})
        sahne.engel.set()
        self.assertTrue(kosul_bekle(lambda: not y._isler, 5))
        self.assertEqual(sahne.sayac["bekleyen_yaz:Z-1"], 1)
        self.assertEqual(s.sayaclar["gonderilen"], 2)
        self.assertEqual(s.sayaclar["yeniden_gonderilen"], 0)

    def test_kaynak_beklerken_suresi_dolan_yazma_iptal_edilir_hic_yazilmaz(self):
        sahne = Sahne()
        s = self.sunucu(pay_sn=0.3)
        self.yurutucu(sahne.kayit(), s)
        uzak = uzak_sarmala(sahne.kayit(), s)
        t, kutu = self.arka_planda(lambda: uzak.get("bekleyen_yaz").yurut({"belge_no": "A-1"}))
        self.assertTrue(sahne.icerde.wait(5))
        with self.assertRaises(TekrarDenenebilir) as cm:   # luca meşgul; başlamadan iptal ACK'i geldi
            uzak.get("sirada_yaz").yurut({"belge_no": "B-1", "tutar": "1.00", "hesap": "770"})
        self.assertIn("iptal", str(cm.exception))
        sahne.engel.set()
        t.join(10)
        self.assertEqual(kutu.get("sonuc"), {"tamam": True, "belge_no": "A-1"})
        self.assertEqual(sahne.sayac["yaz"], 0)


# =========================================================================== 9. iptal
class IptalTestleri(KopruTesti):
    def test_baslamamis_komut_iptal_edilir_baslamis_kesilmez(self):
        sahne = Sahne()
        s = self.sunucu()
        self.yurutucu(sahne.kayit(), s)
        ta, ka = self.arka_planda(lambda: s.cagir("bekleyen_yaz", "yurut", {"belge_no": "A"}, yazma=True,
                                                  kaynak="luca", zaman_asimi=30, komut_id="k-a"))
        self.assertTrue(sahne.icerde.wait(5))
        tb, kb = self.arka_planda(lambda: s.cagir("bekleyen_yaz", "yurut", {"belge_no": "B"}, yazma=True,
                                                  kaynak="luca", zaman_asimi=30, komut_id="k-b"))
        self.assertTrue(kosul_bekle(lambda: s.durum_sor(KAPSAM, "k-b")["durum"] == "calisiyor", 5))
        self.assertEqual(s.iptal(KAPSAM, "k-b")["durum"], "baslamadi_iptal")
        tb.join(5)
        self.assertIsInstance(kb.get("hata"), Engellendi, kb)
        self.assertEqual(s.iptal(KAPSAM, "k-a")["durum"], "calisiyor")
        self.assertTrue(ta.is_alive())          # başlamış araç kesilmedi
        sahne.engel.set()
        ta.join(10)
        self.assertEqual(ka.get("sonuc"), {"tamam": True, "belge_no": "A"})
        self.assertEqual(sahne.sayac["bekleyen_yaz:A"], 1)
        self.assertEqual(sahne.sayac["bekleyen_yaz:B"], 0)
        self.assertEqual(s.iptal(KAPSAM, "k-a")["durum"], "bitti")
        self.assertEqual(s.iptal(KAPSAM, "hic-yok")["durum"], "yok")


# =========================================================================== 10. eşzamanlılık
class EszamanlilikTestleri(KopruTesti):
    def test_ayni_kaynaga_iki_komut_sirayla_farkli_kaynaklar_paralel(self):
        sahne = Sahne()
        s = self.sunucu()
        self.yurutucu(sahne.kayit(), s)
        uzak = uzak_sarmala(sahne.kayit(), s)
        isler = [self.arka_planda(lambda: uzak.get("luca_islem").yurut({})) for _ in range(3)]
        for t, k in isler:
            t.join(10)
            self.assertEqual(k.get("sonuc"), {"kaynak": "luca"}, k)
        self.assertEqual(sahne.en_cok["luca"], 1)
        araliklar = sorted(sahne.araliklar)
        for (_, bitis), (sonraki, _) in zip(araliklar, araliklar[1:]):
            self.assertLessEqual(bitis, sonraki)
        # farklı kaynaklar aynı anda: ikisi de bariyerde buluşmazsa (sıralı olsalardı) BrokenBarrierError
        a = self.arka_planda(lambda: uzak.get("luca_islem").yurut({"bariyer": True}))
        b = self.arka_planda(lambda: uzak.get("eta_islem").yurut({"bariyer": True}))
        for t, k in (a, b):
            t.join(10)
            self.assertIn("sonuc", k, k)


# =========================================================================== 11. kimlik doğrulama
class KimlikTestleri(KopruTesti):
    def test_yanlis_authkey_reddedilir(self):
        sahne = Sahne()
        s = self.sunucu()
        with self.assertRaises(AuthenticationError):
            Client(s.adres, authkey=b"yanlis-anahtar")
        self.assertTrue(s.bekle(lambda: s.sayaclar["reddedilen_baglanti"] >= 1, 5))
        self.yurutucu(sahne.kayit(), s, bekle=False, authkey=b"yanlis-anahtar", gunluk="yanlis.db")
        self.assertTrue(s.bekle(lambda: s.sayaclar["reddedilen_baglanti"] >= 2, 5))
        self.assertFalse(s.bagli_mi())
        self.assertEqual(s.oturumlar(), [])
        self.yurutucu(sahne.kayit(), s, kapsam=("ornek-pc-2", 2))
        self.assertEqual([(o["cihaz"], o["oturum"]) for o in s.oturumlar()], [("ornek-pc-2", 2)])

    def test_ayni_oturumdan_ikinci_yurutucu_eskisini_kapatir(self):
        s = self.sunucu()
        merhaba = json.dumps({"tip": "merhaba", "cihaz": KAPSAM[0], "oturum": KAPSAM[1], "araclar": [],
                              "kaynaklar": []}).encode()
        eski = Client(s.adres, authkey=self.authkey)
        self.addCleanup(eski.close)
        eski.send_bytes(merhaba)
        self.assertTrue(s.baglanti_bekle(KAPSAM, 5))
        yeni = Client(s.adres, authkey=self.authkey)
        self.addCleanup(yeni.close)
        yeni.send_bytes(merhaba)

        def eski_kapandi():
            try:
                while eski.poll(0.05):
                    eski.recv_bytes()
                return False
            except (EOFError, OSError):
                return True

        self.assertTrue(kosul_bekle(eski_kapandi, 5), "eski bağlantı kapatılmadı")
        self.assertTrue(s.baglanti_bekle(KAPSAM, 5))
        self.assertEqual(len(s.oturumlar()), 1)


# =========================================================================== günlük saklama
class GunlukTestleri(unittest.TestCase):
    def test_acilista_yarim_kalan_belirsiz_baslamamis_unutulur_eski_kayit_silinir(self):
        d = tempfile.mkdtemp(prefix="kaos-gunluk-")
        self.addCleanup(shutil.rmtree, d, True)
        yol = os.path.join(d, "g.db")
        g = _Gunluk(yol, 14)
        for kid, durum in (("basladi-1", "basladi"), ("alindi-1", "alindi"), ("bitti-eski", "bitti"),
                           ("bitti-yeni", "bitti")):
            g.ekle(kid, durum, {"arac": "x", "islem": "yurut"}, True, None,
                   {"hal": "completed"} if durum == "bitti" else None)
        g.db.execute("UPDATE komutlar SET guncel_at=? WHERE komut_id='bitti-eski'", (time.time() - 15 * 86400,))
        g.kapat()
        g = _Gunluk(yol, 14)
        self.addCleanup(g.kapat)
        self.assertEqual(g.getir("basladi-1")["durum"], "yarim")
        self.assertEqual(g.getir("basladi-1")["cevap"]["hal"], "outcome_unknown")
        self.assertIsNone(g.getir("alindi-1"))
        self.assertIsNone(g.getir("bitti-eski"))
        self.assertEqual(g.getir("bitti-yeni")["durum"], "bitti")


# =========================================================================== 12. çekirdeğin gerçek döngüsü
def cekirdek_kur(muhakeme, kayit, db, **ayar_ek) -> Cekirdek:
    ayar = Ayar(office_id="ornek-ofis", yetkililer={YETKILI}, **ayar_ek)
    model = ModelKatmani({"muhakeme": [muhakeme], "siniflandirma": [SahteModel(siniflandirici, "sinif")]})
    return Cekirdek(db, ayar, model, kayit, log=lambda _m: None)


class CekirdekUctanUcaTestleri(KopruTesti):
    def test_sarmalanmis_kayit_cekirdek_dongusunde_calisir_nesil_tasinir(self):
        sahne = Sahne()
        s = self.sunucu()
        y = self.yurutucu(sahne.kayit(), s)
        senaryo = [
            Cevap(cagrilar=[cagri("hedef_belirle", firma="ORNEK-A"),
                            cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                            cagri("yaz", kalem="f1", belge_no="A-1", tutar="1200.00", hesap="770")]),
            Cevap(cagrilar=[cagri("bitir", ozet="Kaydedildi.")]),
        ]
        c = cekirdek_kur(SahteModel(senaryo), uzak_sarmala(sahne.kayit(), s), os.path.join(self.dizin, "is.db"))
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f.pdf"])["gorev"]
        c.isci().bir_kez()   # yamasız: bağlam taşıma artık çekirdeğin kendi kodunda (araclar.sureli, Isci._calistir)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(sahne.sayac["yaz"], 1)
        self.assertEqual(sahne.defter["A-1"]["firma"], "ORNEK-A")
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects")["state"], "dogrulandi")
        satirlar = y.gunluk.db.execute("SELECT arac, islem, kilit_nesli, gorev, durum FROM komutlar "
                                       "ORDER BY alindi_at").fetchall()
        yaz_islemleri = [r["islem"] for r in satirlar if r["arac"] == "yaz"]
        self.assertEqual(yaz_islemleri, ["ara", "yurut", "geri_oku"])   # niyet → ara → yürüt → geri oku
        self.assertIn("hedef_sec", [r["islem"] for r in satirlar if r["arac"] == "luca"])
        for r in satirlar:
            self.assertEqual((r["kilit_nesli"], r["gorev"], r["durum"]), (1, tid, "bitti"), dict(r))

    def test_yazma_ortasinda_yurutucu_olurse_gorev_cift_yazmaz_belirsiz_kalir(self):
        s = self.sunucu(yeniden_baglanma_sn=1.0)
        p = self.alt_baslat(s)
        open(os.path.join(self.alt_dizin(), "asili"), "w").close()
        uzak = uzak_sarmala(alt_kayit(None), s)    # hizmet tarafı: aynı tanımlar, işlevler uzak
        yaz = Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar="1200.00", hesap="770")])
        c = cekirdek_kur(SahteModel([yaz]), uzak, os.path.join(self.dizin, "is.db"), ilerlemesiz_tur_siniri=1)
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f.pdf"])["gorev"]
        t, kutu = self.arka_planda(lambda: c.isci().bir_kez())
        self.assertTrue(kosul_bekle(self.alt_yazdi_ve_asili, 15), "yazma başlamadı")
        p.kill()
        p.wait(10)
        t.join(30)
        self.assertFalse(t.is_alive())
        self.assertNotIn("hata", kutu, kutu)
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects")["state"], "belirsiz")
        self.assertNotEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        izler = " ".join(r["calls"] for r in c.depo.q("SELECT calls FROM steps WHERE task_id=?", tid))
        self.assertIn("outcome_unknown", izler)
        self.assertEqual(self.alt_yurut_sayisi(), 1)

        # Yürütücü geri gelir, model aynı yazmayı yeniden ister: çekirdek düğmeye basmaz, programı okur.
        os.remove(os.path.join(self.alt_dizin(), "asili"))
        self.alt_baslat(s)
        c.kapi.gelen("m2", YETKILI, "devam")
        c.model.profiller["muhakeme"] = [SahteModel([yaz, Cevap(cagrilar=[cagri("bitir", ozet="Kaydedildi.")])])]
        c.isci().bir_kez()
        self.assertEqual(self.alt_yurut_sayisi(), 1, "aynı fiş ikinci kez yazıldı")
        self.assertEqual(len(self.alt_defter()), 1)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)


# =========================================================================== alt süreç yürütücüsü
def alt_kayit(dizin: str | None) -> AracKaydi:
    """Dosya tabanlı sahte program (süreç ölse de kalır). dizin=None: hizmet tarafı için yalnız tanım."""
    def yol(ad):
        return os.path.join(dizin, ad)

    def defter() -> dict:
        try:
            with open(yol("defter.json"), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}

    def kaydet(g):
        with open(yol("yurut.txt"), "a", encoding="utf-8") as f:
            f.write("1\n")
            f.flush()
            os.fsync(f.fileno())
        d = defter()
        d[g["belge_no"]] = {"fis_no": f"F{len(d) + 1:04d}", **g}
        with open(yol("defter.tmp"), "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(yol("defter.tmp"), yol("defter.json"))
        if os.path.exists(yol("asili")):
            threading.Event().wait()   # program kaydetti ama cevap vermeden asılı kaldı
        return {"fis_no": d[g["belge_no"]]["fis_no"]}

    def geri_oku(g, _s):
        k = defter().get(g["belge_no"])
        return dict(k) if k and k["tutar"] == g["tutar"] else None

    fis = AracTanimi("fis_kaydet", "Belgeyi programa fiş olarak kaydeder.", FIS_SEMA, "yazma",
                     kaydet if dizin else (lambda g: None), anahtar=lambda g: g["belge_no"],
                     ara=(lambda g: defter().get(g["belge_no"])) if dizin else (lambda g: None),
                     geri_oku=geri_oku if dizin else (lambda g, s: None), zaman_asimi=30, masaustu=True)
    return AracKaydi([fis])


def alt_surec_main(argv: list[str]) -> None:
    port, anahtar, gunluk, dizin = int(argv[0]), bytes.fromhex(argv[1]), argv[2], argv[3]
    Yurutucu(alt_kayit(dizin), ("127.0.0.1", port), anahtar, gunluk, cihaz=ALT_KAPSAM[0], oturum=ALT_KAPSAM[1],
             kilit_algila=lambda: False, yeniden_dene_sn=0.05, log=lambda _m: None).calistir()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--alt-yurutucu":
        alt_surec_main(sys.argv[2:])
    else:
        unittest.main()
