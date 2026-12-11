"""Durma bildirimi: personel işi bitirmeden durunca kalıcı durma kaydı yazılır, denetçi o iş için hemen çalışır,
tetikçi "model durdu/yarım bıraktı" sınıfında işi beklemeden sürdürür. Frenler (DENK §10) aynen geçerlidir.
Sahte model + sahte program; canlı sisteme dokunmaz."""
from __future__ import annotations

import time
import unittest
from contextlib import contextmanager

from yardimci import YETKILI, kur, outbox
from test_kabul import kaydet_ve_bitir

from kaos_cekirdek import SahteModel, komut_uygula
from kaos_cekirdek import denetci as DN
from kaos_cekirdek import depo as D
from kaos_cekirdek import tetikci as T
from kaos_cekirdek.model import KOTA, Cevap, ModelHatasi, cagri

DK = 60.0
BOS = Cevap(metin="")


def is_ver(c, msg="m1"):
    return c.kapi.gelen(msg, YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]


def durmalar(c, tid):
    return [(r["code"], r["source"]) for r in c.depo.q("SELECT * FROM stops WHERE task_id=? ORDER BY id", tid)]


def kayitlar(c, tid):
    return [(r["action"], r["n"], r["result"]) for r in c.depo.q("SELECT * FROM triggers WHERE task_id=? ORDER BY id", tid)]


class DurmaKaydi(unittest.TestCase):
    def test_bos_cevapla_duran_is_kaydedilir_aninda_surdurulur_ve_biter(self):
        c, p = kur(SahteModel([BOS, BOS, BOS] + kaydet_ve_bitir()))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        s = c.depo.q1("SELECT * FROM stops WHERE task_id=?", tid)
        self.assertEqual((s["code"], s["source"], s["step"]), ("model_durdu", "cekirdek", 3))
        self.assertIsNone(s["handled_at"])
        y = c.durmalari_isle()                                                  # dakikalık turu beklemeden
        self.assertEqual([(x["eylem"], x["sira"], x["sonuc"]) for x in y], [(T.SURDUR, 1, T.YAPILDI)])
        self.assertIsNotNone(c.depo.q1("SELECT handled_at FROM stops WHERE task_id=?", tid)["handled_at"])
        self.assertEqual(c.depo.gorev(tid)["status"], D.RUNNING)
        d = c.depo.q1("SELECT * FROM audit_log WHERE task_id=? ORDER BY id DESC", tid)
        self.assertEqual(d["verdict"], DN.TAKILDI)                              # denetçi o iş için hemen çalıştı
        self.assertIn('"durma_model_durdu"', d["findings"])
        self.assertEqual(c.durmalari_isle(), [])                                # bildirim bir kez işlenir
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)

    def test_ayni_yerde_ikinci_durmada_bekler_hak_bitince_vazgecer_tek_haber(self):
        c, _ = kur(SahteModel(lambda _i: BOS))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.durmalari_isle()[0]["sonuc"], T.YAPILDI)             # 1/2: hemen
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)                  # aynı yerde, değişmemiş durumla
        self.assertEqual(c.durmalari_isle(), [])                                # ikincisi beklemeden sürdürülmez
        self.assertEqual(T.calistir(c.depo, c.ayar), [])                        # bekle_sn (10 dk) dolmadan dokunulmaz
        c.depo.x("UPDATE tasks SET updated_at=updated_at-?, started_at=started_at-? WHERE id=?",
                 11 * DK, 11 * DK, tid)                                         # 11 dk geçmiş gibi
        c.depo.x("UPDATE triggers SET at=at-? WHERE task_id=?", 11 * DK, tid)
        self.assertEqual(T.calistir(c.depo, c.ayar)[0]["sira"], 2)              # 2/2: yedek tur, bekledikten sonra
        c.isci().bir_kez()
        y = c.durmalari_isle()
        self.assertEqual([(x["sira"], x["sonuc"]) for x in y], [(2, T.VAZGECTI)])   # hak bitti: insana bırakıldı
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(T.calistir(c.depo, c.ayar, D.simdi() + 600 * DK), [])
        self.assertEqual(len([m for m in outbox(c) if "kez yeniden denedim" in m[1]]), 1)
        self.assertEqual(kayitlar(c, tid), [(T.SURDUR, 1, T.YAPILDI), (T.SURDUR, 2, T.YAPILDI), (T.SURDUR, 2, T.VAZGECTI)])
        self.assertEqual([k for k, _ in durmalar(c, tid)], ["model_durdu"] * 3)
        self.assertLessEqual(c.depo.gorev(tid)["model_calls"], 9)

    def test_kota_sebebiyle_durmada_aninda_surdurme_yok_kayit_tek(self):
        c, _ = kur(SahteModel(lambda _i: ModelHatasi(KOTA, "kota doldu")))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_EXTERNAL)
        self.assertEqual(durmalar(c, tid), [("kota", "cekirdek")])
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_EXTERNAL)
        c.depo.x("UPDATE tasks SET wait_until=0 WHERE id=?", tid)               # bekleme doldu, yine kota
        c.isci().bir_kez()
        self.assertEqual(durmalar(c, tid), [("kota", "cekirdek")])              # aynı sebep, aynı yer: yeniden yazılmaz
        self.assertEqual(kayitlar(c, tid), [])

    def test_bilgi_beklerken_durma_kaydi_var_aninda_surdurme_yok(self):
        soran = [Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                                 cagri("soru_sor", soru="Fatura A-1 hangi hesaba?", kalemler=["f1"])])]
        c, _ = kur(SahteModel(soran))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)
        self.assertEqual(durmalar(c, tid), [("bilgi_bekleniyor", "cekirdek")])
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)

    def test_arac_hatasiyla_duran_is_aninda_surdurulmez(self):
        c, _ = kur(SahteModel(lambda _i: Cevap(cagrilar=[cagri("hesap_plani_oku", kalem="k1", hata=True)])))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        self.assertEqual(durmalar(c, tid), [("arac_hatasi", "cekirdek")])
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)                  # dakikalık turun beklemesine kalır

    def test_tavana_dayanan_durma_aninda_surdurulmez(self):
        c, _ = kur(SahteModel(lambda _i: BOS), en_fazla_model_cagrisi=2)
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(durmalar(c, tid), [("cagri_tavani", "cekirdek")])
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)


class IsciIsParcacigi(unittest.TestCase):
    def test_calisan_iscide_bildirim_kendiliginden_islenir(self):
        c, p = kur(SahteModel([BOS, BOS, BOS] + kaydet_ve_bitir()))
        tid = is_ver(c)
        c.isciyi_baslat(bekleme_sn=0.05)
        self.addCleanup(c.durdur)
        son = time.time() + 10
        while time.time() < son and c.depo.gorev(tid)["status"] != D.COMPLETED:
            time.sleep(0.05)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)              # dakikalık tur hiç çalışmadı
        self.assertEqual(kayitlar(c, tid), [(T.SURDUR, 1, T.YAPILDI)])
        self.assertEqual(p.yazma_sayisi, 1)


class ModelinBildirimi(unittest.TestCase):
    def test_model_yarim_kaldi_derse_hemen_durur_ve_aninda_surdurulur(self):
        bildir = Cevap(cagrilar=[cagri("durum_bildir", sebep="yarim_kaldi", kalem="f9", aciklama="ORNEK-A 2. satırda kaldım")])
        c, _ = kur(SahteModel([bildir] + kaydet_ve_bitir()))
        tid = is_ver(c)
        c.isci().bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual((g["status"], g["model_calls"]), (D.STUCK, 1))         # iki boş tur daha harcanmadı
        s = c.depo.q1("SELECT * FROM stops WHERE task_id=?", tid)
        self.assertEqual((s["code"], s["source"], s["item"]), ("model_durdu", "model", None))   # olmayan kalem yazılmaz
        self.assertIn("2. satırda", s["note"])                                  # açıklama yalnız ofiste kalır
        self.assertEqual(c.durmalari_isle()[0]["sonuc"], T.YAPILDI)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)

    def test_model_dis_bekleme_derse_aninda_surdurme_yok(self):
        c, _ = kur(SahteModel([Cevap(cagrilar=[cagri("durum_bildir", sebep="dis_bekleme")])]))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        self.assertEqual(durmalar(c, tid), [("dis_bekleme", "model")])
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)

    def test_modelin_bildirimi_cekirdegin_sinifini_yukseltmez(self):
        # Araç hep hata veriyor; model "yarım kaldı" dese de çekirdek araç hatası görür: anında sürdürme yok.
        hatali = Cevap(cagrilar=[cagri("hesap_plani_oku", kalem="k1", hata=True)])
        senaryo = [hatali, hatali, Cevap(cagrilar=[cagri("hesap_plani_oku", kalem="k1", hata=True),
                                                    cagri("durum_bildir", sebep="yarim_kaldi")])]
        c, _ = kur(SahteModel(senaryo))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        self.assertEqual(durmalar(c, tid), [("arac_hatasi", "model")])
        self.assertEqual(c.durmalari_isle(), [])

    def test_ilerleme_olan_turda_bildirim_isi_durdurmaz(self):
        ilerleyen = Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                                    cagri("durum_bildir", sebep="teknik_engel")])
        kaydet = Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])
        c, _ = kur(SahteModel([ilerleyen, kaydet, kaydet_ve_bitir()[1]]))
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(durmalar(c, tid), [("teknik_engel", "model")])        # kayıt kalır, yetki/karar değişmez
        self.assertEqual(c.durmalari_isle(), [])


class Sinirlar(unittest.TestCase):
    def test_bekletilen_iptal_edilen_ve_durdurulan_ofiste_dokunulmaz(self):
        for komut in ("gorev_duraklat", "gorev_iptal", "ofis_durdur"):
            with self.subTest(komut=komut):
                c, _ = kur(SahteModel(lambda _i: BOS))
                tid = is_ver(c)
                c.isci().bir_kez()
                durum = D.STUCK if komut == "ofis_durdur" else None
                komut_uygula(c.depo, "k1", komut, None if komut == "ofis_durdur" else tid, "panel")
                self.assertEqual(c.durmalari_isle(), [])
                self.assertEqual(kayitlar(c, tid), [])
                self.assertEqual(c.depo.gorev(tid)["status"],
                                 durum or {"gorev_duraklat": D.PAUSED, "gorev_iptal": D.CANCELLED}[komut])

    def test_tetikci_kapaliyken_ya_da_anlik_kapaliyken_aninda_surdurme_yok(self):
        for ayar in ({"acik": False}, {"anlik": False}):
            with self.subTest(ayar=ayar):
                c, _ = kur(SahteModel(lambda _i: BOS), tetikci=ayar)
                tid = is_ver(c)
                c.isci().bir_kez()
                self.assertEqual(c.durmalari_isle(), [])
                self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
                self.assertEqual(c.depo.q1("SELECT verdict FROM audits WHERE task_id=?", tid)["verdict"], DN.TAKILDI)  # denetim sürer

    def test_yalniz_izle_kipinde_aninda_surdurme_programa_yazmaz(self):
        c, p = kur(SahteModel([BOS, BOS, BOS] + kaydet_ve_bitir()), yalniz_izle=True)
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.durmalari_isle()[0]["sonuc"], T.YAPILDI)
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(c.depo.q1("SELECT state FROM side_effects WHERE task_id=?", tid)["state"], "yapardim")


class Yaris(unittest.TestCase):
    """Tetikçi kararıyla yetkilinin beklet/iptal komutu arasındaki yarış: komut kazanır."""

    def _araya_gir(self, c, tid, komut):
        asil = c.depo.islem
        ilk = {"oldu": False}

        @contextmanager
        def islem():
            if not ilk["oldu"]:
                ilk["oldu"] = True
                diger = D.Depo(c.db_yolu)                                       # başka bağlantı: panel komutu
                komut_uygula(diger, "k-yaris", komut, tid, "panel")
                diger.kapat()
            with asil() as db:
                yield db

        c.depo.islem = islem

    def test_dakikalik_turda_bekletilen_is_surdurulmez(self):
        for komut, durum in (("gorev_duraklat", D.PAUSED), ("gorev_iptal", D.CANCELLED)):
            with self.subTest(komut=komut):
                c, _ = kur(SahteModel([]))
                tid = is_ver(c)
                c.depo.x("UPDATE tasks SET status=?, started_at=?, updated_at=? WHERE id=?", D.STUCK, D.simdi(), D.simdi(), tid)
                DN.denetle(c.depo)
                self._araya_gir(c, tid, komut)
                self.assertEqual(T.calistir(c.depo, c.ayar, D.simdi() + 11 * DK), [])
                self.assertEqual(c.depo.gorev(tid)["status"], durum)
                self.assertEqual(kayitlar(c, tid), [])

    def test_bayat_satirla_yeniden_baslatma_durumu_ezmez(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        c.depo.x("UPDATE tasks SET status=?, started_at=?, updated_at=? WHERE id=?", D.STUCK, D.simdi(), D.simdi(), tid)
        bayat = c.depo.gorev(tid)
        komut_uygula(c.depo, "k1", "gorev_duraklat", tid, "panel")
        self.assertEqual(T._surdur(c.depo, bayat, 1, 2, D.simdi()), "")
        self.assertEqual(c.depo.gorev(tid)["status"], D.PAUSED)

    def test_anlik_yolda_bekletilen_is_surdurulmez(self):
        c, _ = kur(SahteModel(lambda _i: BOS))
        tid = is_ver(c)
        c.isci().bir_kez()
        self._araya_gir(c, tid, "gorev_duraklat")
        self.assertEqual(c.durmalari_isle(), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.PAUSED)
        self.assertEqual(kayitlar(c, tid), [])


if __name__ == "__main__":
    unittest.main()
