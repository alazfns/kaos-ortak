"""Saha kabul testleri: Ediz tarafının incelemesinde (EDIZ.md, madde 12) istenen senaryolar.

Sahte model + sahte program. Gerçek Luca/ETA'ya, gerçek modele ve gerçek WhatsApp'a dokunmaz;
buradaki başarı canlı muhasebe başarısı değildir.
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import time
import unittest

from yardimci import YETKILI, Cokme, SahteProgram, kur, outbox, siniflandirici
from test_degerlendirme import ubl

from kaos_cekirdek import (Ayar, AracKaydi, AracTanimi, BaskaSurecCalisiyor, Cekirdek, Kaynak, MasaustuYok,
                           ModelKatmani, SahteModel, Suruyor, TeslimBelirsiz)
from kaos_cekirdek import depo as D
from kaos_cekirdek.araclar import SahiplikKaybi, sema_hatasi, sema_uydur
from kaos_cekirdek.model import KOTA, Cevap, ModelHatasi, cagri
from kaos_cekirdek.recete import efatura_recetesi, satir_kosulu
from kaos_cekirdek.standart import standart_araclar

FIS_SEMA = {"type": "object", "properties": {"belge_no": {"type": "string"}, "tutar": {"type": "number"},
                                             "hesap": {"type": "string"}},
            "required": ["belge_no", "tutar", "hesap"]}


def kur2(muhakeme, kayit, db=None, receteler=None, **ayar_ek):
    db = db or os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
    ayar = Ayar(office_id="ornek-ofis", yetkililer={YETKILI}, **ayar_ek)
    zincir = muhakeme if isinstance(muhakeme, list) else [muhakeme]
    model = ModelKatmani({"muhakeme": zincir, "siniflandirma": [SahteModel(siniflandirici, "sinif")]})
    return Cekirdek(db, ayar, model, kayit, log=lambda _m: None, receteler=receteler)


def gorev_no(istek) -> str:
    return istek.mesaj.split("\n", 1)[0].replace("# Görev ", "").strip()


def uyandir(c, tid):
    c.depo.x("UPDATE tasks SET wait_until=0 WHERE id=?", tid)


# =========================================================================== uygulama kilidi ve firma
class SahteETA:
    """Tek oturumlu program: aynı anda tek firma açık. Kayıt, o an açık olan firmaya düşer."""

    def __init__(self):
        self.aktif = None
        self.defter: dict[str, dict] = {}
        self.yazma_sayisi = 0

    def hedef_oku(self):
        return {"firma": self.aktif} if self.aktif else None

    def hedef_sec(self, h):
        self.aktif = h["firma"]

    def kaydet(self, g):
        self.yazma_sayisi += 1
        self.defter.setdefault(self.aktif, {})[g["belge_no"]] = dict(g)
        return {"firma": self.aktif}

    def ara(self, g):
        return self.defter.get(self.aktif, {}).get(g["belge_no"])


def eta_kayit(p: SahteETA, ara_kancasi=None) -> AracKaydi:
    def ara(g):
        if ara_kancasi:
            ara_kancasi()
        return p.ara(g)

    fis = AracTanimi(ad="fis_kaydet", aciklama="Fiş kaydeder.", sema=FIS_SEMA, yan_etki="yazma", yurut=p.kaydet,
                     anahtar=lambda g: g["belge_no"], ara=ara, geri_oku=lambda g, _s: p.ara(g), kaynak="eta")
    return AracKaydi([fis], kaynaklar=[Kaynak("eta", p.hedef_oku, p.hedef_sec)])


class UygulamaKilidiTestleri(unittest.TestCase):
    def test_iki_gorev_ayni_programda_farkli_firma_kayitlar_karismaz(self):
        p = SahteETA()
        adim: dict[str, int] = {}

        def senaryo(istek):
            tid = gorev_no(istek)
            n = adim[tid] = adim.get(tid, -1) + 1
            if "FIRMA-A" in istek.mesaj:
                if n == 0:  # ilk fişi yaz, sonra uzun işlem bekliyormuş gibi araya gir
                    return Cevap(cagrilar=[cagri("hedef_belirle", firma="FIRMA-A"),
                                           cagri("kalem_ekle", kalem="a1", baslik="A-1", tur="yazma"),
                                           cagri("kalem_ekle", kalem="a2", baslik="A-2", tur="yazma"),
                                           cagri("fis_kaydet", kalem="a1", belge_no="A-1", tutar=10.0, hesap="770"),
                                           cagri("bekle", sebep="numaralama sürüyor", saniye=60)])
                return Cevap(cagrilar=[cagri("fis_kaydet", kalem="a2", belge_no="A-2", tutar=20.0, hesap="770"),
                                       cagri("bitir", ozet="A bitti.")])
            return Cevap(cagrilar=[cagri("hedef_belirle", firma="FIRMA-B"),
                                   cagri("fis_kaydet", kalem="b1", belge_no="B-1", tutar=5.0, hesap="770"),
                                   cagri("bitir", ozet="B bitti.")])

        c = kur2(SahteModel(senaryo), eta_kayit(p))
        a = c.kapi.gelen("m1", YETKILI, "FIRMA-A fişlerini işle", ["a.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(a)["status"], D.WAITING_EXTERNAL)   # bekle: takılma değil
        b = c.kapi.gelen("m2", YETKILI, "FIRMA-B fişini işle", ["b.pdf"])["gorev"]
        c.isci().bir_kez()                                                 # araya giren görev firmayı değiştirir
        self.assertEqual(c.depo.gorev(b)["status"], D.COMPLETED)
        self.assertEqual(p.aktif, "FIRMA-B")
        uyandir(c, a)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(a)["status"], D.COMPLETED)
        self.assertEqual(sorted(p.defter["FIRMA-A"]), ["A-1", "A-2"])
        self.assertEqual(sorted(p.defter["FIRMA-B"]), ["B-1"])

    def test_program_baska_gorevdeyken_ikinci_gorev_yazmaz_bekler(self):
        p = SahteETA()

        def senaryo(istek):
            if "FIRMA-A" in istek.mesaj:
                return Cevap(cagrilar=[cagri("hedef_belirle", firma="FIRMA-A"),
                                       cagri("kalem_ekle", kalem="a2", baslik="A-2", tur="yazma"),
                                       cagri("fis_kaydet", kalem="a1", belge_no="A-1", tutar=10.0, hesap="770")])
            return Cevap(cagrilar=[cagri("hedef_belirle", firma="FIRMA-B"),
                                   cagri("fis_kaydet", kalem="b1", belge_no="B-1", tutar=5.0, hesap="770")])

        c = kur2(SahteModel(senaryo), eta_kayit(p))
        a = c.kapi.gelen("m1", YETKILI, "FIRMA-A fişlerini işle", ["a.pdf"])["gorev"]
        b = c.kapi.gelen("m2", YETKILI, "FIRMA-B fişini işle", ["b.pdf"])["gorev"]
        i1 = c.isci()
        self.assertEqual(i1.sahiplen(), a)
        self.assertEqual(i1.tur(a), D.RUNNING)          # A programı tutuyor, işi sürüyor
        c.isci().bir_kez()                               # ikinci işçi B'yi alır
        gb = c.depo.gorev(b)
        self.assertEqual(gb["status"], D.WAITING_EXTERNAL)
        self.assertIn("başka bir görevde", gb["last_note"])
        self.assertNotIn("FIRMA-B", p.defter)
        self.assertEqual(p.aktif, "FIRMA-A")
        i1._kilidi_birak(a)

    def test_kilidi_dusen_eski_isci_yazamaz(self):
        p = SahteETA()
        c = kur2(SahteModel([]), eta_kayit(p))
        a = c.kapi.gelen("m1", YETKILI, "FIRMA-A fişlerini işle", ["a.pdf"])["gorev"]
        eski, yeni = c.isci(), c.isci()
        eski.sahiplen()
        c.depo.x("UPDATE tasks SET status=? WHERE id=?", D.RUNNING, a)
        eski._cekirdek_araci(a, "hedef_belirle", {"firma": "FIRMA-A"})
        r = eski._calistir(a, "fis_kaydet", {"kalem": "a1", "belge_no": "A-1", "tutar": 1.0, "hesap": "770"})
        self.assertEqual(r["hal"], "completed")
        # eski işçi takıldı, kilitlerinin süresi doldu, görevi yeni işçi devraldı
        c.depo.x("UPDATE tasks SET lock_until=0 WHERE id=?", a)
        c.depo.x("UPDATE app_locks SET until=0")
        self.assertEqual(yeni.sahiplen(), a)
        yeni._calistir(a, "fis_kaydet", {"kalem": "a2", "belge_no": "A-2", "tutar": 2.0, "hesap": "770"})
        nesil = c.depo.q1("SELECT gen, owner FROM app_locks WHERE resource='eta'")
        self.assertEqual((nesil["gen"], nesil["owner"]), (2, yeni.ad))
        with self.assertRaises(SahiplikKaybi):            # uyanan eski işçi hiçbir şey yazamaz
            eski._calistir(a, "fis_kaydet", {"kalem": "a3", "belge_no": "A-3", "tutar": 3.0, "hesap": "770"})
        self.assertEqual(sorted(p.defter["FIRMA-A"]), ["A-1", "A-2"])

    def test_kilit_yazmadan_hemen_once_dustuyse_dugmeye_basilmaz(self):
        p = SahteETA()
        durum = {}

        def devral():   # mükerrer kontrolü sürerken kilit başka işçiye geçiyor
            if durum.get("yap"):
                durum["yap"] = False
                durum["c"].depo.x("UPDATE tasks SET lock_owner='baska-isci' WHERE id=?", durum["a"])

        c = kur2(SahteModel([]), eta_kayit(p, devral))
        a = c.kapi.gelen("m1", YETKILI, "FIRMA-A fişlerini işle", ["a.pdf"])["gorev"]
        durum.update(c=c, a=a)
        i = c.isci()
        i.sahiplen()
        c.depo.x("UPDATE tasks SET status=? WHERE id=?", D.RUNNING, a)
        i._cekirdek_araci(a, "hedef_belirle", {"firma": "FIRMA-A"})
        durum["yap"] = True
        with self.assertRaises(SahiplikKaybi):
            i._calistir(a, "fis_kaydet", {"kalem": "a1", "belge_no": "A-1", "tutar": 1.0, "hesap": "770"})
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects")["state"], "niyet")


# =========================================================================== uzun süren işlem
class Gonderim:
    """Geri alınamayan, uzun süren gönderim (berat/bildirim taklidi)."""

    def __init__(self, adim: int, olculebilir: bool = True):
        self.adim, self.olculebilir = adim, olculebilir
        self.baslatma = 0
        self.yoklama = 0
        self.kayit = None

    def yurut(self, g):
        self.baslatma += 1
        raise Suruyor("islem-1", f"0/{self.adim}" if self.olculebilir else "", "gönderim başladı", sonra_sn=30)

    def izle(self, g, islem):
        self.yoklama += 1
        if self.yoklama < self.adim:
            raise Suruyor(islem, f"{self.yoklama}/{self.adim}" if self.olculebilir else "", "gönderiliyor", sonra_sn=30)
        self.kayit = {"no": g["belge_no"], "durum": "gönderildi"}
        return self.kayit

    def arac(self, **ek) -> AracTanimi:
        return AracTanimi(ad="berat_gonder", aciklama="Beratı gönderir.",
                          sema={"type": "object", "properties": {"belge_no": {"type": "string"}}, "required": ["belge_no"]},
                          yan_etki="yazma", yurut=self.yurut, izle=self.izle, anahtar=lambda g: g["belge_no"],
                          ara=lambda g: self.kayit, geri_oku=lambda g, _s: self.kayit, yeniden_denenebilir=False, **ek)


GONDER = [Cevap(cagrilar=[cagri("kalem_ekle", kalem="b1", baslik="Berat", tur="yazma"),
                          cagri("berat_gonder", kalem="b1", belge_no="BR-1")])]


class UzunIslemTestleri(unittest.TestCase):
    def _kos(self, c, tid, en_fazla=100):
        for _ in range(en_fazla):
            c.isci().bir_kez()
            g = c.depo.gorev(tid)
            if g["status"] != D.WAITING_EXTERNAL:
                return g
            uyandir(c, tid)
        self.fail("işlem bitmedi")

    def test_uzun_gonderim_takilma_sayilmaz_model_harcamaz_bitince_hemen_surer(self):
        for olculebilir in (True, False):   # ilerleme ölçülemese de (hep aynı durum) takılma sayılmaz
            gon = Gonderim(adim=40, olculebilir=olculebilir)
            m = SahteModel(list(GONDER))
            c = kur2(m, AracKaydi([gon.arac()]))
            tid = c.kapi.gelen("m1", YETKILI, "Beratı gönder", ["berat.zip"])["gorev"]
            g = self._kos(c, tid)
            self.assertEqual(g["status"], D.COMPLETED, olculebilir)
            self.assertEqual(gon.baslatma, 1, "gönderim yeniden başlatıldı")
            self.assertEqual(gon.yoklama, 40)
            self.assertEqual(g["model_calls"], 1, "yoklama model çağrısı harcadı")
            self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM steps WHERE task_id=?", tid)["c"], 2)
            self.assertEqual([k for k, _ in outbox(c)], ["kabul", "sonuc"])

    def test_islem_tavani_asilirsa_gorunur_sekilde_durur_yeniden_gondermez(self):
        gon = Gonderim(adim=10 ** 6)
        c = kur2(SahteModel(list(GONDER)), AracKaydi([gon.arac(surec_tavani_sn=600)]))
        tid = c.kapi.gelen("m1", YETKILI, "Beratı gönder", ["berat.zip"])["gorev"]
        c.isci().bir_kez()
        # işlem 10 dakikalık tavandan eski sayılsın
        c.depo.x("UPDATE tasks SET wait_until=0, poll=json_set(poll, '$.ilk', ?) WHERE id=?", time.time() - 700, tid)
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.STUCK)
        self.assertIn("bitmedi", g["last_note"])
        self.assertEqual(gon.baslatma, 1)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", "takildi"])

    def test_geri_alinamayan_gonderim_yarida_kalirsa_yeniden_gonderilmez(self):
        durum = {"n": 0}

        def yurut(g):
            durum["n"] += 1
            raise Cokme("gönderim sırasında süreç öldü")

        arac = AracTanimi(ad="berat_gonder", aciklama="Beratı gönderir.",
                          sema={"type": "object", "properties": {"belge_no": {"type": "string"}}, "required": ["belge_no"]},
                          yan_etki="yazma", yurut=yurut, anahtar=lambda g: g["belge_no"], ara=lambda g: None,
                          geri_oku=lambda g, s: None, yeniden_denenebilir=False)
        c = kur2(SahteModel(list(GONDER)), AracKaydi([arac]))
        tid = c.kapi.gelen("m1", YETKILI, "Beratı gönder", ["berat.zip"])["gorev"]
        with self.assertRaises(Cokme):
            c.isci().bir_kez()
        c2 = kur2(SahteModel(list(GONDER)), AracKaydi([arac]), db=c.db_yolu)
        notlar = c2.kurtar()
        self.assertTrue(any("elle bakılmalı" in n for n in notlar), notlar)
        self.assertEqual(c2.depo.q1("SELECT state FROM side_effects")["state"], "belirsiz")
        c2.isci().bir_kez()
        self.assertEqual(durum["n"], 1, "geri alınamayan gönderim ikinci kez yapıldı")
        izler = " ".join(r["calls"] for r in c2.depo.q("SELECT calls FROM steps WHERE task_id=?", tid))
        self.assertIn("outcome_unknown", izler)


# =========================================================================== belirsiz yazma
class BelirsizYazmaTestleri(unittest.TestCase):
    def _kayip_arac(self, durum):
        def yurut(g):   # program "kaydettim" diyor ama kayıt geri okunamıyor
            durum["n"] = durum.get("n", 0) + 1
            return {"fis_no": "F1"}

        return AracTanimi(ad="fis_kaydet", aciklama="Fiş kaydeder.", sema=FIS_SEMA, yan_etki="yazma", yurut=yurut,
                          anahtar=lambda g: g["belge_no"], ara=lambda g: None, geri_oku=lambda g, s: None)

    def test_kota_hatasi_ve_belirsiz_yazma_birlikte_model_degisimi_yeniden_yazdirmaz(self):
        durum = {}
        yaz = Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])
        ana = SahteModel([yaz] + [ModelHatasi(KOTA, "429")] * 5, ad="ana")
        yedek = SahteModel([Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])] * 2,
                           ad="yedek")
        yedek.yedekte_yazabilir = True
        c = kur2([ana, yedek], AracKaydi([self._kayip_arac(durum)]), ilerlemesiz_tur_siniri=3)
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(durum["n"], 1, "belirsiz yazma başka modelle yeniden yapıldı")
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects")["state"], "belirsiz")
        self.assertGreaterEqual(len(yedek.istekler), 1)
        self.assertNotEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        izler = " ".join(r["calls"] for r in c.depo.q("SELECT calls FROM steps WHERE task_id=?", tid))
        self.assertIn("outcome_unknown", izler)

    def test_suresinde_donmeyen_yazma_belirsizdir_yeniden_yazilmaz(self):
        p = SahteProgram()

        def yavas(g):
            time.sleep(0.4)
            return p.kaydet(g)

        arac = AracTanimi(ad="fis_kaydet", aciklama="Fiş kaydeder.", sema=FIS_SEMA, yan_etki="yazma", yurut=yavas,
                          anahtar=lambda g: g["belge_no"], ara=lambda g: p.fisler.get(g["belge_no"]),
                          geri_oku=lambda g, _s: p.fisler.get(g["belge_no"]), zaman_asimi=0.1)
        yaz = Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])
        c = kur2(SahteModel([yaz]), AracKaydi([arac]), ilerlemesiz_tur_siniri=1)
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects")["state"], "belirsiz")
        time.sleep(0.6)   # arka planda kalan çağrı bu arada kaydı yazdı
        self.assertEqual(p.yazma_sayisi, 1)
        # yeniden denendiğinde düğmeye basılmaz: önce program okunur, kayıt bulunur
        c.kapi.gelen("m2", YETKILI, "devam")
        c.model.profiller["muhakeme"] = [SahteModel([yaz, Cevap(cagrilar=[cagri("bitir", ozet="Kaydedildi.")])])]
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 1)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)


# =========================================================================== kapı, komut, kalıcılık
class KaliciDurumTestleri(unittest.TestCase):
    def test_iptal_ve_bekletme_yeniden_baslatmadan_sonra_kalir(self):
        c, p = kur(SahteModel([]))
        iptal = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        c.kapi.gelen("m2", YETKILI, "iptal")
        c2, _ = kur(SahteModel(lambda _i: Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1.0,
                                                               hesap="770")])), db=c.db_yolu, program=p)
        bekleyen = c2.kapi.gelen("m3", YETKILI, "Şu fişi işle", ["f2.pdf"])["gorev"]
        c2.kapi.gelen("m4", YETKILI, "beklet")
        c3, _ = kur(SahteModel(lambda _i: Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1.0,
                                                               hesap="770")])), db=c.db_yolu, program=p)
        c3.kurtar()
        self.assertIsNone(c3.isci().bir_kez())
        self.assertEqual(c3.depo.gorev(iptal)["status"], D.CANCELLED)
        self.assertEqual(c3.depo.gorev(bekleyen)["status"], D.PAUSED)
        self.assertEqual(p.yazma_sayisi, 0)

    def test_dur_model_dusunurken_gelirse_yeni_arac_baslamaz(self):
        durum = {}

        def senaryo(_istek):
            durum["c"].kapi.gelen("m-dur", YETKILI, "dur")
            return Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=5.0, hesap="770"),
                                   cagri("fis_kaydet", kalem="f2", belge_no="A-2", tutar=6.0, hesap="770")])

        c, p = kur(SahteModel(senaryo))
        durum["c"] = c
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.PAUSED)
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertIn("durduruldu", c.depo.q1("SELECT calls FROM steps WHERE task_id=?", tid)["calls"])

    def test_masaustu_yoksa_sahte_basari_yok_is_bekler(self):
        def yurut(_g):
            raise MasaustuYok("Windows oturumu kilitli")

        arac = AracTanimi(ad="fis_kaydet", aciklama="Fiş kaydeder.", sema=FIS_SEMA, yan_etki="yazma", yurut=yurut,
                          anahtar=lambda g: g["belge_no"], ara=lambda g: None, geri_oku=lambda g, s: None)
        yaz = Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1.0, hesap="770")])
        c = kur2(SahteModel([yaz]), AracKaydi([arac]))
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f.pdf"])["gorev"]
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.WAITING_EXTERNAL)
        self.assertIn("masaüstü", g["last_note"])
        self.assertIn("masaustu_yok", c.depo.q1("SELECT calls FROM steps WHERE task_id=?", tid)["calls"])
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects")["state"], "niyet")
        self.assertEqual([k for k, _ in outbox(c)], ["kabul"])

    def test_semaya_uymayan_girdi_araci_calistirmaz(self):
        bozuk = Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar="bin iki yüz", hesap="770"),
                                cagri("fis_kaydet", belge_no="A-2", tutar=5.0, hesap="770"),
                                cagri("kalem_sinifla", kalem="f1", sinif=9, dayanak="x")])
        c, p = kur(SahteModel([bozuk]), ilerlemesiz_tur_siniri=1)
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        c.isci().bir_kez()
        izler = c.depo.q1("SELECT calls FROM steps WHERE task_id=?", tid)["calls"]
        self.assertEqual(izler.count("şemaya uymuyor"), 3)
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM side_effects")["c"], 0)
        self.assertIsNone(sema_hatasi(FIS_SEMA, {"belge_no": "A", "tutar": 5, "hesap": "770"}))
        self.assertIn("sayı", sema_hatasi(FIS_SEMA, {"belge_no": "A", "tutar": True, "hesap": "770"}))

    def test_metin_olarak_gelen_sayi_semaya_uydurulur(self):
        # Workers AI'daki model tam sayıyı metin yolluyor ("5"); kayıpsız çevrim yapılır, belirsiz olan çevrilmez.
        sema = {"type": "object", "properties": {"sinif": {"type": "integer"}, "tutar": {"type": "number"},
                                                 "acik": {"type": "boolean"}, "ad": {"type": "string"},
                                                 "liste": {"type": "array", "items": {"type": "integer"}}}}
        g = sema_uydur(sema, {"sinif": "5", "tutar": "12.50", "acik": "true", "ad": "770", "liste": ["1", 2]})
        self.assertEqual(g, {"sinif": 5, "tutar": 12.5, "acik": True, "ad": "770", "liste": [1, 2]})
        self.assertIsNone(sema_hatasi(sema, g))
        for bozuk in ("beş", "5.0", "1e3", "", "5 TL"):
            self.assertEqual(sema_uydur(sema, {"sinif": bozuk}), {"sinif": bozuk})
            self.assertIn("tam sayı", sema_hatasi(sema, sema_uydur(sema, {"sinif": bozuk})))
        self.assertEqual(sema_uydur(sema, {"tutar": "1.234,50"}), {"tutar": "1.234,50"})

    def test_yetkilide_sinifi_cevapsiz_verilemez(self):
        m = SahteModel([Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura", tur="yazma"),
                                        cagri("kalem_sinifla", kalem="f1", sinif=4, dayanak="yetkili halleder"),
                                        cagri("bitir", ozet="Yetkiliye bıraktım.")])])
        c, _ = kur(m, ilerlemesiz_tur_siniri=1)
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertIn("Reddedildi: 4. sınıf", c.depo.q1("SELECT calls FROM steps WHERE task_id=?", tid)["calls"])
        self.assertEqual(c.depo.kalem(tid, "f1")["klass"], D.ARASTIRILACAK)
        self.assertNotIn(c.depo.gorev(tid)["status"], (D.COMPLETED, D.PARTIAL))

    def test_ayni_veritabaninda_ikinci_surec_baslamaz(self):
        c, _ = kur(SahteModel([]))
        c.tek_surec_kilidi()
        c2, _ = kur(SahteModel([]), db=c.db_yolu)
        try:
            with self.assertRaises(BaskaSurecCalisiyor):
                c2.tek_surec_kilidi()
        finally:
            c._kilit_dosyasi.close()


# =========================================================================== bildirim teslimi
class TeslimTestleri(unittest.TestCase):
    def test_ack_kaybi_teslim_belirsiz_kor_tekrar_yok(self):
        c, _ = kur(SahteModel([]))
        c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])
        giden = []

        def kopuk(kanal, alici, metin, anahtar):
            giden.append(anahtar)
            raise TeslimBelirsiz("köprü cevap vermeden bağlantı koptu")

        self.assertEqual(c.outbox_gonder(kopuk), 0)
        self.assertEqual(c.outbox_gonder(kopuk), 0)
        self.assertEqual(len(giden), 1, "teslimi belirsiz mesaj körlemesine yeniden gönderildi")
        self.assertEqual(c.durum()["teslim_belirsiz"], 1)
        # köprü mesaj kimliğiyle sorgulanınca: gitmiş
        self.assertTrue(any("gitmiş" in n for n in c.teslim_uzlastir(lambda _k: "wamid-ornek-1")))
        r = c.depo.q1("SELECT state, remote_id FROM outbox")
        self.assertEqual((r["state"], r["remote_id"]), ("gonderildi", "wamid-ornek-1"))

    def test_gonderim_ortasinda_cokme_yeniden_gondermez_sorguyla_kapanir(self):
        c, _ = kur(SahteModel([]))
        c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])

        def olum(*_a):
            raise Cokme("gönderim sırasında süreç öldü")

        with self.assertRaises(Cokme):
            c.outbox_gonder(olum)
        c2, _ = kur(SahteModel([]), db=c.db_yolu)
        self.assertTrue(any("teslimi belirsiz" in n for n in c2.kurtar()))
        giden = []
        self.assertEqual(c2.outbox_gonder(lambda *a: giden.append(a)), 0)
        self.assertEqual(giden, [])
        c2.teslim_uzlastir(lambda _k: False)   # köprü: bu anahtar bana hiç gelmedi
        self.assertEqual(c2.outbox_gonder(lambda *a: giden.append(a)), 1)
        self.assertEqual(len(giden), 1)

    def test_yanitlanan_soru_modele_gitmeden_dogru_goreve_baglanir(self):
        sor = [Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura", tur="yazma"),
                               cagri("soru_sor", soru="Fatura A-1 hangi hesaba?", kalemler=["f1"])])]
        c, _ = kur(SahteModel(sor))
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        c.isci().bir_kez()
        c.outbox_gonder(lambda kanal, alici, metin, anahtar: "wamid-" + anahtar)
        sinif = c.model.profiller["siniflandirma"][0]
        once = len(sinif.istekler)
        soru_id = c.depo.q1("SELECT remote_id FROM outbox WHERE kind='soru'")["remote_id"]
        r = c.kapi.gelen("m2", YETKILI, "770", yanit_id=soru_id)
        self.assertEqual((r["karar"], r["gorev"]), ("cevap", tid))
        self.assertEqual(len(sinif.istekler), once, "yanıt bağlantısı belliyken sınıflandırıcı çağrıldı")
        self.assertEqual(c.depo.q1("SELECT answer FROM questions")["answer"], "770")


    def test_iki_iste_acik_soru_varken_referanssiz_cevap_korlemesine_uygulanmaz(self):
        def sor(istek):
            return Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura", tur="yazma"),
                                   cagri("soru_sor", soru=f"{gorev_no(istek)}: hangi hesaba?", kalemler=["f1"])])

        c, _ = kur(SahteModel(sor), ek_penceresi_sn=0)
        a = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        c.isci().bir_kez()
        b = c.kapi.gelen("m2", YETKILI, "", ["f2.pdf"])["gorev"]   # yalnız ek: yeni iş
        c.isci().bir_kez()
        self.assertEqual({c.depo.gorev(a)["status"], c.depo.gorev(b)["status"]}, {D.WAITING_INFORMATION})
        c.outbox_gonder(lambda kanal, alici, metin, anahtar: "wamid-" + anahtar)
        r = c.kapi.gelen("m3", YETKILI, "770")
        self.assertEqual(r["karar"], "netlestirme")
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM questions WHERE answer IS NOT NULL")["c"], 0)
        self.assertEqual([k for k, _ in outbox(c)][-1], "netlestirme")
        # ilgili soruyu alıntılayarak cevap verince yalnız o işe bağlanır
        soru_a = c.depo.q1("SELECT remote_id FROM outbox WHERE kind='soru' AND task_id=?", a)["remote_id"]
        r = c.kapi.gelen("m4", YETKILI, "770", yanit_id=soru_a)
        self.assertEqual((r["karar"], r["gorev"]), ("cevap", a))
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM questions WHERE answer IS NOT NULL")["c"], 1)
        self.assertEqual(c.depo.gorev(b)["status"], D.WAITING_INFORMATION)


# =========================================================================== karar hafızası
class KararTestleri(unittest.TestCase):
    def test_duzeltilen_karar_eskisinin_yerine_gecer(self):
        c, _ = kur(SahteModel([]))
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["f1.pdf"])["gorev"]
        i = c.isci()
        i.sahiplen()
        i._cekirdek_araci(tid, "hedef_belirle", {"firma": "ORNEK LTD"})
        ilk = i._cekirdek_araci(tid, "karar_kaydet", {"mukellef": "ORNEK LTD", "kosul": "x | kırtasiye",
                                                      "tercih": "770", "dayanak": "yetkili cevabı"})
        son = i._cekirdek_araci(tid, "karar_kaydet", {"mukellef": "ORNEK LTD", "kosul": "x | kırtasiye",
                                                      "tercih": "740", "dayanak": "yetkili düzeltti"})
        i._cekirdek_araci(tid, "karar_kaydet", {"mukellef": "BASKA LTD", "kosul": "x | kırtasiye",
                                                "tercih": "760", "dayanak": "yetkili cevabı"})
        self.assertNotIn("yerine", ilk["durum"])
        self.assertIn("yerine geçti", son["durum"])
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM decisions")["c"], 3)   # eski silinmez, kapatılır
        gecerli = c.depo.q("SELECT choice FROM decisions WHERE taxpayer='ORNEK LTD' AND replaced_at IS NULL")
        self.assertEqual([r["choice"] for r in gecerli], ["740"])
        b = i.baglam(tid)
        self.assertIn("→ 740", b)
        self.assertNotIn("→ 770", b)
        self.assertEqual(c.depo.q1("SELECT authority FROM decisions WHERE choice='740'")["authority"], YETKILI)


# =========================================================================== hafıza: emsal ve önceki cevaplar
class HafizaTestleri(unittest.TestCase):
    def _gorev(self, c, firma, mid):
        tid = c.kapi.gelen(mid, YETKILI, f"{firma} faturasını işle", [f"{mid}.pdf"])["gorev"]
        i = c.isci()
        i.sahiplen()
        if firma:
            i._cekirdek_araci(tid, "hedef_belirle", {"firma": firma})
        return i, tid

    def _cevapla(self, c, tid, cevap):
        c.depo.x("UPDATE questions SET answer=?, answered_at=? WHERE task_id=?", cevap, D.simdi(), tid)

    def test_cevaplanan_soru_ayni_mukellefte_baska_iste_yeniden_sorulmaz(self):
        c, _ = kur(SahteModel([]))
        i, a = self._gorev(c, "ORNEK LTD", "m1")
        r = i._cekirdek_araci(a, "soru_sor", {"soru": "Market fişindeki temizlik malzemesi gider mi?", "kalemler": ["f1"],
                                              "kosul": "market | temizlik malzemesi"})
        self.assertIn("kaydedildi", r["durum"])
        self._cevapla(c, a, "770, işletme gideri")
        i, b = self._gorev(c, "ornek ltd", "m2")   # aynı mükellef, farklı yazım
        r = i._cekirdek_araci(b, "soru_sor", {"soru": "Bu fişteki temizlik ürünü nereye?", "kalemler": ["f2"],
                                              "kosul": "market | temizlik malzemesi"})
        self.assertIn("sorulmadı", r["durum"])
        self.assertEqual((r["cevap"], r["gorev"]), ("770, işletme gideri", a))
        self.assertIsNone(c.depo.q1("SELECT 1 FROM questions WHERE task_id=?", b), "aynı soru ikinci kez kaydedildi")
        self.assertIn("cevaplanmış 1 soru", i.baglam(b))

    def test_bir_mukellefin_cevabi_digerine_uygulanmaz(self):
        c, _ = kur(SahteModel([]))
        i, a = self._gorev(c, "ORNEK LTD", "m1")
        i._cekirdek_araci(a, "soru_sor", {"soru": "Altın alımı ne amaçlı?", "kalemler": ["f1"], "kosul": "kuyumcu | altın"})
        self._cevapla(c, a, "yatırım, 153 değil")
        i, b = self._gorev(c, "BASKA LTD", "m2")
        r = i._cekirdek_araci(b, "soru_sor", {"soru": "Altın alımı ne amaçlı?", "kalemler": ["f1"], "kosul": "kuyumcu | altın"})
        self.assertIn("kaydedildi", r["durum"])
        e = i._cekirdek_araci(b, "hafiza_ara", {"mukellef": "BASKA LTD", "arama": "altın"})
        self.assertEqual(e["sayi"], 0)
        self.assertIn("anlamına gelmez", e["not"])

    def test_mukellef_belli_degilse_onceki_cevap_aranmaz(self):
        c, _ = kur(SahteModel([]))
        i, a = self._gorev(c, "ORNEK LTD", "m1")
        i._cekirdek_araci(a, "soru_sor", {"soru": "Hangi hesap?", "kalemler": ["f1"]})
        self._cevapla(c, a, "770")
        i, b = self._gorev(c, None, "m2")
        r = i._cekirdek_araci(b, "soru_sor", {"soru": "Hangi hesap?", "kalemler": ["f1"]})
        self.assertIn("kaydedildi", r["durum"])

    def test_gecerli_karar_soruyu_karsilar_ve_kapsamini_tasir(self):
        c, _ = kur(SahteModel([]))
        i, a = self._gorev(c, "ORNEK LTD", "m1")
        i._cekirdek_araci(a, "karar_kaydet", {"mukellef": "ORNEK LTD", "kosul": "market | temizlik malzemesi", "tercih": "770",
                                              "dayanak": "yetkili cevabı", "belgeler": ["A-1 satır 2", "A-1 satır 3"]})
        i, b = self._gorev(c, "ORNEK LTD", "m2")
        r = i._cekirdek_araci(b, "soru_sor", {"soru": "Temizlik malzemesi?", "kalemler": ["f2"], "kosul": "market | temizlik malzemesi"})
        self.assertEqual((r["kaynak"], r["tercih"]), ("karar", "770"))
        self.assertEqual(r["belgeler"], ["A-1 satır 2", "A-1 satır 3"])
        self.assertIn("kapsadığı belgeler: A-1 satır 2", i.baglam(b))

    def test_hafiza_ara_yalniz_bu_mukellefi_ve_ofis_kararlarini_dondurur(self):
        c, _ = kur(SahteModel([]))
        i, a = self._gorev(c, "ORNEK LTD", "m1")
        i._cekirdek_araci(a, "karar_kaydet", {"mukellef": "ORNEK LTD", "kosul": "nakliye | hizmet", "tercih": "760", "dayanak": "y"})
        i._cekirdek_araci(a, "karar_kaydet", {"mukellef": "BASKA LTD", "kosul": "nakliye | hizmet", "tercih": "740", "dayanak": "y"})
        i._cekirdek_araci(a, "karar_kaydet", {"mukellef": "ORNEK LTD", "kosul": "kargo | nakliye", "tercih": "770", "dayanak": "y",
                                              "kapsam": "ofis"})
        i._cekirdek_araci(a, "karar_kaydet", {"mukellef": "ORNEK LTD", "kosul": "kırtasiye", "tercih": "770", "dayanak": "y"})
        e = i._cekirdek_araci(a, "hafiza_ara", {"mukellef": "ornek ltd", "arama": "nakliye"})
        self.assertEqual(sorted(b["tercih"] for b in e["bulunan"]), ["760", "770"])
        self.assertTrue(all(b["tur"] == "karar" for b in e["bulunan"]))
        # ofis geneli karar başka mükellefte de görünür, mükellefe özel olan görünmez
        e2 = i._cekirdek_araci(a, "hafiza_ara", {"mukellef": "BASKA LTD", "arama": "nakliye"})
        self.assertEqual(sorted(b["tercih"] for b in e2["bulunan"]), ["740", "770"])

    def test_hafiza_ara_dogrulanmis_kaydi_bulur(self):
        c, _ = kur(SahteModel([]))
        i, a = self._gorev(c, "ORNEK LTD", "m1")
        c.depo.x("INSERT INTO side_effects(key,task_id,item_id,tool,input,state,updated_at) VALUES(?,?,?,?,?,?,?)",
                 "k1", a, "f1", "fis_kaydet", '{"aciklama": "temizlik malzemesi", "hesap": "770"}', "dogrulandi", D.simdi())
        c.depo.x("INSERT INTO side_effects(key,task_id,item_id,tool,input,state,updated_at) VALUES(?,?,?,?,?,?,?)",
                 "k2", a, "f2", "fis_kaydet", '{"aciklama": "temizlik malzemesi", "hesap": "740"}', "belirsiz", D.simdi())
        e = i._cekirdek_araci(a, "hafiza_ara", {"mukellef": "ORNEK LTD", "arama": "temizlik"})
        self.assertEqual([(b["tur"], b["girdi"]["hesap"]) for b in e["bulunan"]], [("doğrulanmış kayıt", "770")])


# =========================================================================== şema geçişi
class GecisTestleri(unittest.TestCase):
    def test_eski_veritabani_veri_kaybetmeden_yukselir_yedegi_kalir(self):
        yol = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
        eski = sqlite3.connect(yol)
        eski.executescript("""
            CREATE TABLE tasks(id TEXT PRIMARY KEY, office_id TEXT, sender TEXT, channel TEXT, scope TEXT,
              status TEXT, created_at REAL, updated_at REAL, started_at REAL, lock_owner TEXT, lock_until REAL,
              no_progress INTEGER DEFAULT 0, model_calls INTEGER DEFAULT 0, max_calls INTEGER, max_seconds REAL,
              wait_until REAL, last_note TEXT, summary TEXT);
            CREATE TABLE decisions(id INTEGER PRIMARY KEY AUTOINCREMENT, taxpayer TEXT, condition TEXT, choice TEXT,
              basis TEXT, task_id TEXT, at REAL);
            CREATE TABLE outbox(key TEXT PRIMARY KEY, task_id TEXT, to_addr TEXT, channel TEXT, kind TEXT, text TEXT,
              state TEXT, created_at REAL, sent_at REAL, tries INTEGER DEFAULT 0);
            INSERT INTO tasks(id, status, scope) VALUES('g-eski', 'cancelled', 'eski iş');
            INSERT INTO decisions(taxpayer, condition, choice) VALUES('ORNEK LTD', 'kırtasiye', '770');
        """)
        eski.commit()
        eski.close()
        d = D.Depo(yol)
        self.assertEqual(d.q1("PRAGMA user_version")[0], D.SURUM)
        g = d.gorev("g-eski")
        self.assertEqual((g["status"], g["scope"], g["poll"], g["target"]), ("cancelled", "eski iş", None, None))
        k = d.q1("SELECT * FROM decisions")
        self.assertEqual((k["choice"], k["scope"], k["replaced_at"]), ("770", "mukellef", None))
        self.assertIn("gen", {r["name"] for r in d.q("PRAGMA table_info(app_locks)")})
        d.kapat()
        # yükseltmeden önceki hâl yanında duruyor: bozuk sürümde geri dönülecek dosya
        yedek = sqlite3.connect(yol + ".yedek-v0")
        self.assertEqual(yedek.execute("SELECT status FROM tasks").fetchone()[0], "cancelled")
        self.assertNotIn("poll", {r[1] for r in yedek.execute("PRAGMA table_info(tasks)")})
        yedek.close()
        # eski sürüm kod (yalnız eski sütunları bilen) yükseltilmiş veritabanını okuyup yazabiliyor
        eski = sqlite3.connect(yol)
        eski.execute("INSERT INTO tasks(id, status, scope) VALUES('g-eski-2', 'accepted', 'eski koddan')")
        eski.commit()
        self.assertEqual(eski.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 2)
        eski.close()
        D.Depo(yol).kapat()   # ikinci açılış yeniden yedek almaz, hata vermez


# =========================================================================== satır bazlı e-fatura reçetesi
class SatirliProgram:
    def __init__(self):
        self.fisler: dict[str, dict] = {}
        self.yazma_sayisi = 0

    def kaydet(self, g):
        self.yazma_sayisi += 1
        self.fisler[g["ettn"]] = {"belge_no": g["belge_no"], "satirlar": g["satirlar"], "odenecek": g["odenecek"]}
        return {"fis_no": f"F{len(self.fisler):04d}"}

    def arac(self) -> AracTanimi:
        satir = {"type": "object", "properties": {"sira": {"type": "string"}, "urun": {"type": "string"},
                                                  "hesap": {"type": "string"}, "tutar": {"type": "string"},
                                                  "miktar": {"type": "string"}, "dayanak": {"type": "string"}},
                 "required": ["sira", "hesap", "tutar"]}
        return AracTanimi(
            ad="fis_kaydet", aciklama="Faturayı satır satır fişe kaydeder.",
            sema={"type": "object", "properties": {"belge_no": {"type": "string"}, "ettn": {"type": "string"},
                                                   "satirlar": {"type": "array", "items": satir},
                                                   "vergiler": {"type": "array"}, "odenecek": {"type": "string"}},
                  "required": ["belge_no", "ettn", "satirlar", "odenecek"]},
            yan_etki="yazma", yurut=self.kaydet, anahtar=lambda g: g["ettn"], ara=lambda g: self.fisler.get(g["ettn"]),
            geri_oku=lambda g, _s: (self.fisler[g["ettn"]] if g["ettn"] in self.fisler
                                    and self.fisler[g["ettn"]]["satirlar"] == g["satirlar"] else None))


def emin_degil(_istek):
    return Cevap(cagrilar=[cagri("cevap", emin_degilim=True)])


class ReceteTestleri(unittest.TestCase):
    def _kur(self, model, emsal=None, **ayar):
        klasor = tempfile.mkdtemp(prefix="kaos-belge-")
        with open(os.path.join(klasor, "f1.xml"), "w", encoding="utf-8") as f:
            f.write(ubl())
        with open(os.path.join(klasor, "f2.xml"), "w", encoding="utf-8") as f:   # aynı satıcı, ikinci satır farklı ürün
            f.write(ubl().replace("ORN2026000000001", "ORN2026000000002")
                    .replace("00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002")
                    .replace("Ornek urun B", "Ornek urun C"))
        p = SatirliProgram()
        araclar = standart_araclar(klasor) + [p.arac()]
        if emsal:
            araclar.append(AracTanimi(ad="emsal_ara", aciklama="Aynı satıcının aynı satırı için önceki kayıtlar.",
                                      sema={"type": "object", "properties": {"mukellef": {"type": "string"},
                                                                             "satici": {"type": "string"},
                                                                             "urun": {"type": "string"},
                                                                             "yon": {"type": "string"}},
                                            "required": ["mukellef", "satici", "urun", "yon"]},
                                      yan_etki="okuma", yurut=lambda g: emsal.get(g["urun"], {"kapsam_tam": True, "emsaller": []})))
        ayar.setdefault("deneme_receteleri", True)
        c = kur2(model, AracKaydi(araclar), receteler=[efatura_recetesi()], calisma_klasoru=klasor, **ayar)
        return c, p

    def test_deneme_recetesi_gercek_ofiste_eslesmez(self):
        m = SahteModel(lambda _i: Cevap(metin="düşünüyorum"))
        c, p = self._kur(m, deneme_receteleri=False)
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f1.xml"])["gorev"]
        c.isci().bir_kez()
        self.assertIn('"ad": null', c.depo.gorev(tid)["recipe"])
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertFalse(efatura_recetesi().canli)

    def test_hesap_satir_satir_sorulur_tek_mesajla_karar_satir_kapsaminda_saklanir(self):
        m = SahteModel(emin_degil)
        c, p = self._kur(m)
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f1.xml"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)
        sorular = [t for k, t in outbox(c) if k == "soru"]
        self.assertEqual(len(sorular), 1)                      # iki satır, tek mesaj
        self.assertIn("Ornek urun A", sorular[0])
        self.assertIn("Ornek urun B", sorular[0])
        self.assertEqual(p.yazma_sayisi, 0)                    # öneri/cevap olmadan kayıt yok
        c.kapi.gelen("m2", YETKILI, "İkisi de 770")
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.COMPLETED)
        self.assertEqual(g["model_calls"], 2)                  # yalnız iki dar soru; adımları kod yürüttü
        fis = p.fisler["00000000-0000-0000-0000-000000000001"]
        self.assertEqual([(s["sira"], s["hesap"], s["tutar"]) for s in fis["satirlar"]],
                         [("1", "770", "1234.555875"), ("2", "770", "30.30")])   # ondalık metin, float değil
        kosullar = sorted(r["condition"] for r in c.depo.q("SELECT condition FROM decisions WHERE replaced_at IS NULL"))
        self.assertEqual(kosullar, [satir_kosulu("0000000000", "Ornek urun A"), satir_kosulu("0000000000", "Ornek urun B")])
        self.assertIn("recete:efatura@2/", c.depo.q1("SELECT model FROM steps WHERE task_id=?", tid)["model"])

        # aynı satıcının ikinci faturası: A satırı karardan gelir, C satırı için karar YOK (satıcıya genellenmez)
        once = len(m.istekler)
        tid2 = c.kapi.gelen("m3", YETKILI, "Bunu da işle", ["f2.xml"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid2)["status"], D.WAITING_INFORMATION)
        self.assertEqual(len(m.istekler) - once, 1)            # yalnız C satırı için tek dar soru
        yeni_soru = [t for k, t in outbox(c) if k == "soru"][-1]
        self.assertIn("Ornek urun C", yeni_soru)
        self.assertNotIn("Ornek urun A", yeni_soru)
        self.assertEqual(p.yazma_sayisi, 1)

    def test_emsal_yalniz_ayni_satir_icin_ve_tek_anlamliysa_kullanilir(self):
        m = SahteModel(emin_degil)
        kayit = lambda hesap, fis: {"hesap": hesap, "kaynak_fis": fis, "satir": "1", "tarih": "2026-11-03",
                                    "gerekce": "ticari mal alışı"}
        c, p = self._kur(m, emsal={
            "Ornek urun A": {"kapsam_tam": True, "emsaller": [kayit("153", "F0101"), kayit("153", "F0140")]},
            "Ornek urun B": {"kapsam_tam": True, "emsaller": [kayit("770", "F0102"), kayit("740", "F0150")]}})
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f1.xml"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)
        soru = [t for k, t in outbox(c) if k == "soru"][0]
        self.assertIn("Ornek urun B", soru)                    # çelişkili emsal: sorulur
        self.assertNotIn("Ornek urun A", soru)                 # tek anlamlı emsal: sorulmaz
        self.assertEqual(len(m.istekler), 1)
        c.kapi.gelen("m2", YETKILI, "740 olsun")
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        fis = p.fisler["00000000-0000-0000-0000-000000000001"]
        self.assertEqual([s["hesap"] for s in fis["satirlar"]], ["153", "740"])
        self.assertIn("emsal: fiş F0101", fis["satirlar"][0]["dayanak"])   # emsalin kaynak fişi kayıtta duruyor
        self.assertEqual(fis["satirlar"][0]["miktar"], "1.125")            # satır ayrıntısı işlem planında kaybolmuyor
        # emsalden gelen hesap kalıcı karar yapılmaz; karar yalnız yetkilinin cevabından doğar
        self.assertEqual([r["condition"] for r in c.depo.q("SELECT condition FROM decisions")],
                         [satir_kosulu("0000000000", "Ornek urun B")])


    def test_eksik_kapsamli_ya_da_kaynaksiz_emsal_kullanilmaz(self):
        m = SahteModel(emin_degil)
        c, p = self._kur(m, emsal={
            "Ornek urun A": {"kapsam_tam": False, "emsaller": [{"hesap": "153", "kaynak_fis": "F0101"}]},  # ilk sayfa
            "Ornek urun B": {"kapsam_tam": True, "emsaller": [{"hesap": "770"}]}})                          # kaynak fiş yok
        tid = c.kapi.gelen("m1", YETKILI, "Faturayı işle", ["f1.xml"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)
        soru = [t for k, t in outbox(c) if k == "soru"][0]
        self.assertIn("Ornek urun A", soru)
        self.assertIn("Ornek urun B", soru)
        self.assertEqual(p.yazma_sayisi, 0)


if __name__ == "__main__":
    unittest.main()
