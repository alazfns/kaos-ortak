"""Döngü kabul testleri (MIMARI.md 13.2). Sahte model + sahte program; canlı hiçbir şeye dokunmaz."""
from __future__ import annotations

import unittest

from yardimci import YETKILI, Cokme, SahteProgram, kur, outbox

from kaos_cekirdek import Cekirdek, SahteModel
from kaos_cekirdek import depo as D
from kaos_cekirdek.model import KOTA, GECICI, Cevap, ModelHatasi, cagri


def is_ver(c, metin="Ekteki faturayı işle", msg="m1", ekler=None):
    return c.kapi.gelen(msg, YETKILI, metin, ekler or ["fatura-1.pdf"])


def kaydet_ve_bitir():
    """Doğru davranan model: kalem ekle → kaydet → 5'e al → bitir."""
    return [
        Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                        cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaynak belge + emsal"),
                        cagri("bitir", ozet="Faturanız 770 hesabına kaydedildi.")]),
    ]


class KapiTestleri(unittest.TestCase):
    def test_yetkili_listesi_bossa_kimse_kabul_edilmez(self):
        c, _ = kur(SahteModel([]))
        c.ayar.yetkililer = set()
        self.assertEqual(c.kapi.gelen("m1", YETKILI, "fatura işle")["karar"], "yetkisiz")
        self.assertEqual(outbox(c), [])
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 0)

    def test_yetkisiz_gonderen(self):
        c, _ = kur(SahteModel([]))
        self.assertEqual(c.kapi.gelen("m1", "+900000000999", "fatura işle")["karar"], "yetkisiz")
        self.assertEqual(outbox(c), [])

    def test_ayni_mesaj_iki_kez_tek_gorev_tek_kabul(self):
        c, _ = kur(SahteModel([]))
        a = is_ver(c)
        b = is_ver(c)
        self.assertEqual(a["karar"], "gorev")
        self.assertEqual(b["karar"], "tekrar")
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 1)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul"])

    def test_15_fotograf_tek_is_ek_basina_mesaj_yok(self):
        c, _ = kur(SahteModel([]))
        r = c.kapi.gelen("m0", YETKILI, "Şu fişleri işle", ["foto-0.jpg"])
        for i in range(1, 15):
            self.assertEqual(c.kapi.gelen(f"m{i}", YETKILI, "", [f"foto-{i}.jpg"])["karar"], "ek")
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 1)
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM task_messages WHERE task_id=?", r["gorev"])["c"], 15)
        self.assertEqual(len(outbox(c)), 1)

    def test_is_disi_mesaja_sessizlik(self):
        c, _ = kur(SahteModel([]))
        self.assertEqual(c.kapi.gelen("m1", YETKILI, "nasılsın, maç izledin mi?")["karar"], "kapsam_disi")
        self.assertEqual(outbox(c), [])
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 0)


class DonguTestleri(unittest.TestCase):
    def test_mutlu_yol_tek_kabul_tek_sonuc(self):
        c, p = kur(SahteModel(kaydet_ve_bitir()))
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", "sonuc"])

    def test_tur_biter_is_eksik_kalir_isci_surdurur(self):
        # İlk iki turda model yalnız metin yazıyor (eski sistemde iş burada yarıda kalırdı)
        senaryo = [Cevap(metin="Faturaya bakıyorum."), Cevap(metin="Devam ediyorum.")] + kaydet_ve_bitir()
        c, p = kur(SahteModel(senaryo))
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)

    def test_model_bitti_der_ama_dogrulanmamis_reddedilir(self):
        senaryo = [
            Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                            cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaydettim sanırım"),
                            cagri("bitir", ozet="Bitti.")]),
        ] + kaydet_ve_bitir()[0:1] + [Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="geri okundu"),
                                                      cagri("bitir", ozet="Kaydedildi.")])]
        m = SahteModel(senaryo)
        c, p = kur(m)
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        ilk = c.depo.q1("SELECT calls FROM steps WHERE task_id=? AND n=1", tid)["calls"]
        self.assertIn("Reddedildi", ilk)
        self.assertIn("Bitirme reddedildi", m.istekler[1].mesaj)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)

    def test_kanitsiz_bitir_hic_kalem_yokken_reddedilir(self):
        c, _ = kur(SahteModel([Cevap(cagrilar=[cagri("bitir", ozet="Yaptım.")])] * 1 + kaydet_ve_bitir()))
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM outbox WHERE kind='sonuc'")["c"], 1)

    def test_uc_tur_ilerleme_yoksa_takildi_tek_mesaj(self):
        c, p = kur(SahteModel(lambda _i: Cevap(metin="Düşünüyorum...")))
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.STUCK)
        self.assertEqual(g["model_calls"], 3)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", "takildi"])
        self.assertEqual(p.yazma_sayisi, 0)

    def test_ayni_cagri_ucuncu_kez_calistirilmaz(self):
        oku = Cevap(cagrilar=[cagri("hesap_plani_oku", kalem="k1")])
        c, _ = kur(SahteModel([oku, oku, oku, oku]), ilerlemesiz_tur_siniri=10, en_fazla_model_cagrisi=4)
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        adim3 = c.depo.q1("SELECT calls FROM steps WHERE task_id=? AND n=3", tid)["calls"]
        self.assertIn("tekrar çalıştırılmadı", adim3)

    def test_model_cagrisi_tavani(self):
        c, _ = kur(SahteModel(lambda _i: Cevap(cagrilar=[cagri("kalem_ekle", kalem=f"k{_i.mesaj.count('Adım')}",
                                                                 baslik="x", tur="okuma")])),
                   en_fazla_model_cagrisi=5, ilerlemesiz_tur_siniri=99)
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.STUCK)
        self.assertEqual(g["model_calls"], 5)
        self.assertIn("tavan", g["last_note"])


class YazmaVeKurtarmaTestleri(unittest.TestCase):
    def test_yazdiktan_sonra_cokme_cift_kayit_yok(self):
        p = SahteProgram()
        p.coksun_mu = "sonra"
        c, _ = kur(SahteModel(kaydet_ve_bitir()[0:1]), program=p)
        tid = is_ver(c)["gorev"]
        with self.assertRaises(Cokme):
            c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 1)
        niyet = c.depo.q1("SELECT state FROM side_effects")["state"]
        self.assertEqual(niyet, "yurutuluyor")

        # servis yeniden açılır: aynı veritabanı, aynı program, yeni model
        senaryo2 = [Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")]),
                    Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="geri okundu"),
                                    cagri("bitir", ozet="Kaydedildi.")])]
        c2, _ = kur(SahteModel(senaryo2), db=c.db_yolu, program=p)
        notlar = c2.kurtar()
        self.assertTrue(any("kayıt bulundu" in n for n in notlar))
        self.assertEqual(c2.depo.q1("SELECT state FROM side_effects")["state"], "dogrulandi")
        c2.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 1, "aynı fiş ikinci kez yazıldı")
        self.assertEqual(c2.depo.gorev(tid)["status"], D.COMPLETED)

    def test_yazmadan_once_cokme_yeniden_dener_tek_kayit(self):
        p = SahteProgram()
        p.coksun_mu = "once"
        c, _ = kur(SahteModel(kaydet_ve_bitir()[0:1]), program=p)
        tid = is_ver(c)["gorev"]
        with self.assertRaises(Cokme):
            c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0)
        c2, _ = kur(SahteModel(kaydet_ve_bitir()), db=c.db_yolu, program=p)
        notlar = c2.kurtar()
        self.assertTrue(any("yeniden denenecek" in n for n in notlar))
        c2.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 1)
        self.assertEqual(c2.depo.gorev(tid)["status"], D.COMPLETED)

    def test_programda_zaten_varsa_yazmaz(self):
        p = SahteProgram()
        p.fisler["A-1"] = {"fis_no": "F0099", "belge_no": "A-1", "tutar": 1200.0, "hesap": "770"}
        c, _ = kur(SahteModel(kaydet_ve_bitir()), program=p)
        is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertIn("zaten_kayitli", c.depo.q1("SELECT calls FROM steps WHERE n=1")["calls"])


class KomutTestleri(unittest.TestCase):
    def test_iptal_gorev_ortasinda_yazma_yapilmaz(self):
        durum = {}

        def senaryo(istek):
            n = len(durum)
            durum[n] = True
            if n == 0:
                return Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura", tur="yazma")])
            # model düşünürken yetkili "iptal" yazıyor
            durum["c"].kapi.gelen("m-iptal", YETKILI, "İptal!")
            return Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=5.0, hesap="770")])

        c, p = kur(SahteModel(senaryo))
        durum["c"] = c
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.CANCELLED)
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", D.CANCELLED])

    def test_beklet_ve_devam(self):
        c, p = kur(SahteModel(kaydet_ve_bitir()))
        tid = is_ver(c)["gorev"]
        c.kapi.gelen("m2", YETKILI, "beklet")
        self.assertIsNone(c.isci().bir_kez(), "bekletilen görev sahiplenilmemeli")
        self.assertEqual(c.depo.gorev(tid)["status"], D.PAUSED)
        c.kapi.gelen("m3", YETKILI, "devam")
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", D.PAUSED, "devam", "sonuc"])


class SoruCevapTestleri(unittest.TestCase):
    def test_tek_toplu_soru_cevap_sonra_devam(self):
        senaryo = [
            Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                            cagri("kalem_ekle", kalem="f2", baslik="Fatura 2", tur="yazma"),
                            cagri("soru_sor", soru="Fatura 1 (A-1, 1.200 TL) işletme gideri mi, kişisel mi?", kalemler=["f1"]),
                            cagri("soru_sor", soru="Fatura 2 (A-2, 300 TL) hangi şubeye ait?", kalemler=["f2"])]),
            # cevap geldikten sonra
            Cevap(cagrilar=[cagri("karar_kaydet", mukellef="Örnek Ltd", kosul="kırtasiye", tercih="770", dayanak="yetkili cevabı"),
                            cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770"),
                            cagri("fis_kaydet", kalem="f2", belge_no="A-2", tutar=300.0, hesap="770")]),
            Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="cevap + geri okuma"),
                            cagri("kalem_sinifla", kalem="f2", sinif=5, dayanak="cevap + geri okuma"),
                            cagri("bitir", ozet="İki fatura kaydedildi.")]),
        ]
        c, p = kur(SahteModel(senaryo))
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", "soru"])
        self.assertIn("şu bilgilere", outbox(c)[1][1])
        r = c.kapi.gelen("m2", YETKILI, "İkisi de işletme gideri, merkez şube.")
        self.assertEqual(r["karar"], "cevap")
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", "soru", "cevap_alindi", "sonuc"])
        self.assertEqual(p.yazma_sayisi, 2)
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM decisions")["c"], 1)


class ModelKatmaniTestleri(unittest.TestCase):
    def test_kota_hatasinda_yedek_model(self):
        ana = SahteModel([ModelHatasi(KOTA, "429")] * 5, ad="ana")
        yedek = SahteModel(kaydet_ve_bitir(), ad="yedek")
        yedek.yedekte_yazabilir = True  # kendi kabul testinden geçmiş yedek
        c, _ = kur(ana, yedek=yedek)
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        modeller = {r["model"] for r in c.depo.q("SELECT model FROM usage WHERE task_id=?", tid)}
        self.assertEqual(modeller, {"yedek"})

    def test_hepsi_dusukse_dis_beklemeye_gecer_is_kaybolmaz(self):
        c, _ = kur(SahteModel([ModelHatasi(GECICI, "503")]))
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.WAITING_EXTERNAL)
        self.assertGreater(g["wait_until"], D.simdi())
        # süre dolunca (zamanı öne alıyoruz) iş kaldığı yerden sürer
        c.depo.x("UPDATE tasks SET wait_until=0 WHERE id=?", tid)
        c.model.profiller["muhakeme"] = [SahteModel(kaydet_ve_bitir())]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)

    def test_gorev_ortasinda_model_degisir_kayittan_devam(self):
        # model A: ilk faturayı kaydeder, ikinciyi yalnız kaleme ekler; sonra model değişir
        a = SahteModel([Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                                        cagri("kalem_ekle", kalem="f2", baslik="Fatura 2", tur="yazma"),
                                        cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])],
                       ad="model-a")
        c, p = kur(a)
        tid = is_ver(c)["gorev"]
        isci = c.isci()
        isci.sahiplen()
        self.assertEqual(isci.tur(tid), D.RUNNING)  # yalnız bir tur: kaydetti ama bitirmedi
        isci._kilidi_birak(tid)

        b = SahteModel([Cevap(cagrilar=[cagri("fis_kaydet", kalem="f2", belge_no="A-2", tutar=300.0, hesap="770"),
                                        cagri("bitir", ozet="İki fatura kaydedildi.")])], ad="model-b")
        c.model.profiller["muhakeme"] = [b]
        c.isci().bir_kez()
        self.assertIn("f1 [yazma] sınıf 5", b.istekler[0].mesaj)   # A'nın işi kayıttan görünüyor
        self.assertIn("f2 [yazma] sınıf 1", b.istekler[0].mesaj)
        self.assertIn("fis_kaydet", b.istekler[0].mesaj)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 2)
        self.assertEqual(sorted(p.fisler), ["A-1", "A-2"])


class OutboxTestleri(unittest.TestCase):
    def test_outbox_tekrar_acilista_cift_gondermez(self):
        c, _ = kur(SahteModel(kaydet_ve_bitir()))
        is_ver(c)
        c.isci().bir_kez()
        giden = []
        self.assertEqual(c.outbox_gonder(lambda k, a, m: giden.append(m)), 2)
        c2 = Cekirdek(c.db_yolu, c.ayar, c.model, c.araclar, log=lambda _m: None)
        c2.kurtar()
        self.assertEqual(c2.outbox_gonder(lambda k, a, m: giden.append(m)), 0)
        self.assertEqual(len(giden), 2)

    def test_gonderim_hatasinda_mesaj_kuyrukta_kalir(self):
        c, _ = kur(SahteModel([]))
        is_ver(c)

        def bozuk(*_a):
            raise ConnectionError("köprü kapalı")

        self.assertEqual(c.outbox_gonder(bozuk), 0)
        self.assertEqual(c.depo.q1("SELECT tries FROM outbox")["tries"], 1)
        self.assertEqual(c.outbox_gonder(lambda *a: None), 1)


if __name__ == "__main__":
    unittest.main()
