"""Tetikçi testleri: denetçinin hükmüne göre personel kurallar dahilinde yeniden tetikleniyor mu?
Sahte model + sahte program; canlı sisteme dokunmaz."""
from __future__ import annotations

import unittest

from yardimci import YETKILI, kur, outbox
from test_kabul import kaydet_ve_bitir

from kaos_cekirdek import SahteModel, komut_uygula
from kaos_cekirdek import denetci as DN
from kaos_cekirdek import depo as D
from kaos_cekirdek import tetikci as T
from kaos_cekirdek.model import Cevap, cagri

DK = 60.0


def is_ver(c, msg="m1"):
    return c.kapi.gelen(msg, YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]


def gonder(c):
    c.outbox_gonder(lambda to, text, channel: "uzak-1")


def takilan_is(model=None, **ayar):
    c, p = kur(model or SahteModel([]), **ayar)
    tid = is_ver(c)
    c.depo.x("UPDATE tasks SET status=?, started_at=?, updated_at=? WHERE id=?", D.STUCK, D.simdi(), D.simdi(), tid)
    DN.denetle(c.depo)
    return c, p, tid


def kayitlar(c, tid):
    return [(r["verdict"], r["action"], r["n"], r["result"], r["source"])
            for r in c.depo.q("SELECT * FROM triggers WHERE task_id=? ORDER BY id", tid)]


class TetikciTestleri(unittest.TestCase):
    def test_takilan_is_bekleme_dolunca_surdurulur(self):
        c, _, tid = takilan_is()
        t = D.simdi()
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 5 * DK), [])            # 10 dk dolmadan dokunmaz
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        y = T.calistir(c.depo, c.ayar, t + 11 * DK)
        self.assertEqual([(x["eylem"], x["sira"], x["sonuc"]) for x in y], [(T.SURDUR, 1, T.YAPILDI)])
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.RUNNING)
        self.assertEqual(g["no_progress"], 0)
        self.assertIn("Denetçi tetikledi (1/2)", g["last_note"])
        self.assertEqual(kayitlar(c, tid), [(DN.TAKILDI, T.SURDUR, 1, T.YAPILDI, "otomatik")])

    def test_surdurulen_is_personelce_bitirilir(self):
        c, p, tid = takilan_is(SahteModel(kaydet_ve_bitir()))
        T.calistir(c.depo, c.ayar, D.simdi() + 11 * DK)
        c.isci().bir_kez()                                                     # tetiklenen işi döngü kendisi alır
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)
        gonder(c)
        self.assertEqual(DN.denetle(c.depo)[0]["hukum"], DN.BITTI)

    def test_deneme_hakki_bitince_vazgecer_ve_yetkiliye_bir_kez_haber_verir(self):
        c, _, tid = takilan_is()
        t = D.simdi()
        for n in (1, 2):
            t += 11 * DK
            self.assertEqual(T.calistir(c.depo, c.ayar, t)[0]["sonuc"], T.YAPILDI)
            c.depo.x("UPDATE tasks SET status=?, updated_at=? WHERE id=?", D.STUCK, t, tid)   # yine takıldı
        t += 11 * DK
        y = T.calistir(c.depo, c.ayar, t)
        self.assertEqual([(x["sira"], x["sonuc"]) for x in y], [(2, T.VAZGECTI)])
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)                 # artık insanın işi
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 60 * DK), [])
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 600 * DK), [])
        haber = [m for m in outbox(c) if "kez yeniden denedim" in m[1]]
        self.assertEqual(len(haber), 1)
        self.assertEqual([k[3] for k in kayitlar(c, tid)], [T.YAPILDI, T.YAPILDI, T.VAZGECTI])

    def test_tavana_dayanan_is_tetiklenmez(self):
        c, _, tid = takilan_is()
        c.depo.x("UPDATE tasks SET model_calls=40, max_calls=40 WHERE id=?", tid)
        y = T.calistir(c.depo, c.ayar, D.simdi() + 11 * DK)
        self.assertEqual([x["sonuc"] for x in y], [T.TAVAN])
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        self.assertEqual(T.calistir(c.depo, c.ayar, D.simdi() + 60 * DK), [])  # bir daha denenmez

    def test_sure_tavani_bekleyerek_tuketilmez_ama_asildiysa_tetiklenmez(self):
        c, _, tid = takilan_is()
        t = D.simdi()
        c.depo.x("UPDATE tasks SET started_at=?, updated_at=?, max_seconds=? WHERE id=?", t - 5 * 3600, t, 4 * 3600, tid)
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 11 * DK)[0]["sonuc"], T.TAVAN)
        c2, _, tid2 = takilan_is()
        c2.depo.x("UPDATE tasks SET started_at=?, updated_at=?, max_seconds=? WHERE id=?", t - 3600, t, 4 * 3600, tid2)
        self.assertEqual(T.calistir(c2.depo, c2.ayar, t + 10 * 3600)[0]["sonuc"], T.YAPILDI)   # 10 saat takılı bekledi
        g = c2.depo.gorev(tid2)
        self.assertLess((t + 10 * 3600) - g["started_at"], 4 * 3600)           # bekleme çalışma süresinden düşüldü

    def test_supheli_iste_kanitsiz_kalem_yeniden_dogrulatilir_ve_ikinci_kez_yazilmaz(self):
        yeniden = [Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")]),
                   Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="programdan geri okundu"),
                                   cagri("bitir", ozet="Kayıt programdan doğrulandı.")])]
        c, p = kur(SahteModel(kaydet_ve_bitir() + yeniden))
        tid = is_ver(c)
        c.isci().bir_kez()
        gonder(c)
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        c.depo.x("UPDATE task_items SET evidence=NULL WHERE task_id=?", tid)   # kanıt kaybolmuş gibi
        self.assertEqual(DN.denetle(c.depo)[0]["hukum"], DN.SUPHELI)
        y = T.calistir(c.depo, c.ayar, D.simdi() + 6 * DK)
        self.assertEqual([(x["eylem"], x["sonuc"]) for x in y], [(T.DOGRULAT, T.YAPILDI)])
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.RUNNING)
        self.assertEqual(c.depo.kalem(tid, "f1")["klass"], D.UYGULANACAK)
        self.assertIn("f1", g["last_note"])
        onceki_mesaj = len(outbox(c))
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)                                    # programa ikinci kez YAZILMADI
        self.assertEqual(len(outbox(c)), onceki_mesaj)                         # yetkiliye ikinci "bitti" mesajı gitmedi
        self.assertEqual(DN.denetle(c.depo)[0]["hukum"], DN.BITTI)

    def test_supheli_iste_personelin_duzeltebilecegi_eksik_yoksa_dokunulmaz(self):
        c, _ = kur(SahteModel(kaydet_ve_bitir()))
        tid = is_ver(c)
        c.isci().bir_kez()                                                     # sonuç mesajı hiç gönderilmedi
        t = D.simdi() + DN.TESLIM_BEKLEME_SN + 60
        self.assertEqual(DN.denetle(c.depo, simdi=t)[0]["hukum"], DN.SUPHELI)
        y = T.calistir(c.depo, c.ayar, t + 6 * DK)
        self.assertEqual([x["sonuc"] for x in y], [T.UYGUN_DEGIL])
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 60 * DK), [])

    def test_cevap_bekleyen_geciken_iste_yetkiliye_hatirlatilir(self):
        soran = [Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                                 cagri("soru_sor", soru="Fatura A-1 hangi hesaba?", kalemler=["f1"])])]
        c, _ = kur(SahteModel(soran))
        tid = is_ver(c)
        c.isci().bir_kez()
        gonder(c)
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)
        t = D.simdi() + 25 * 3600
        self.assertEqual(DN.denetle(c.depo, simdi=t)[0]["hukum"], DN.GECIKEN)
        y = T.calistir(c.depo, c.ayar, t)
        self.assertEqual([(x["eylem"], x["sira"], x["sonuc"]) for x in y], [(T.HATIRLAT, 1, T.YAPILDI)])
        hatirlatma = [m for m in outbox(c) if m[1].startswith("Hatırlatma")]
        self.assertEqual(len(hatirlatma), 1)
        self.assertIn("Fatura A-1 hangi hesaba?", hatirlatma[0][1])
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_INFORMATION)   # işin durumu değişmez
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 3600), [])             # günde bir
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 25 * 3600)[0]["sonuc"], T.YAPILDI)
        self.assertEqual(T.calistir(c.depo, c.ayar, t + 50 * 3600)[0]["sonuc"], T.VAZGECTI)
        self.assertEqual(len([m for m in outbox(c) if m[1].startswith("Hatırlatma")]), 2)

    def test_durdurulmus_ofiste_kapali_tetikcide_ve_kural_kapaliyken_calismaz(self):
        c, _, tid = takilan_is()
        t = D.simdi() + 11 * DK
        komut_uygula(c.depo, "k1", "ofis_durdur", kaynak="yerel")
        self.assertEqual(T.calistir(c.depo, c.ayar, t), [])
        komut_uygula(c.depo, "k2", "ofis_devam", kaynak="yerel")
        self.assertEqual(komut_uygula(c.depo, "k3", "tetikci_kapat", kaynak="panel"), (True, "tetikçi kapatıldı: denetim sürer, personel kendiliğinden yeniden tetiklenmez"))
        self.assertFalse(T.acik_mi(c.depo, c.ayar))
        self.assertEqual(T.calistir(c.depo, c.ayar, t), [])
        komut_uygula(c.depo, "k4", "tetikci_ac", kaynak="panel")
        c.ayar.tetikci = {"acik": False}
        self.assertEqual(T.calistir(c.depo, c.ayar, t), [])
        c.ayar.tetikci = {"takildi": {"eylem": "yok"}}
        self.assertEqual(T.calistir(c.depo, c.ayar, t), [])
        self.assertEqual(c.depo.gorev(tid)["status"], D.STUCK)
        c.ayar.tetikci = {}
        self.assertEqual(len(T.calistir(c.depo, c.ayar, t)), 1)

    def test_bayat_hukumde_ve_iptal_edilen_iste_dokunulmaz(self):
        c, _, tid = takilan_is()
        komut_uygula(c.depo, "k1", "gorev_iptal", tid, "panel")
        self.assertEqual(T.calistir(c.depo, c.ayar, D.simdi() + 11 * DK), [])  # hüküm kaydı "takıldı" ama iş iptal
        self.assertEqual(c.depo.gorev(tid)["status"], D.CANCELLED)
        self.assertEqual(kayitlar(c, tid), [])

    def test_kurallar_ofis_ayariyla_degisir_bozuk_deger_yok_sayilir(self):
        c, _ = kur(SahteModel([]), tetikci={"takildi": {"en_fazla": 1, "bekle_sn": 30, "eylem": "dogrulat"},
                                             "supheli": {"eylem": "yok"}, "geciken": {"en_fazla": 99}, "tur_basina": 0})
        k = T.kurallar(c.ayar)
        self.assertEqual(k[DN.TAKILDI], {"eylem": T.SURDUR, "en_fazla": 1, "bekle_sn": 30.0})  # uygunsuz eylem alınmadı
        self.assertEqual(k[DN.SUPHELI]["eylem"], T.YOK)
        self.assertEqual(k[DN.GECIKEN]["en_fazla"], 2)
        self.assertEqual(k["tur_basina"], 5)

    def test_panelden_elle_tetikleme_sinira_bakmaz_tavana_bakar(self):
        c, _, tid = takilan_is()
        self.assertEqual(komut_uygula(c.depo, "k1", "gorev_tetikle", tid, "panel"), (True, T.EYLEM_ADI[T.SURDUR]))
        self.assertEqual(c.depo.gorev(tid)["status"], D.RUNNING)
        self.assertEqual(kayitlar(c, tid), [(DN.TAKILDI, T.SURDUR, 1, T.YAPILDI, "panel")])
        self.assertEqual(komut_uygula(c.depo, "k1", "gorev_tetikle", tid, "panel")[0], True)   # aynı komut bir kez uygulanır
        self.assertEqual(len(kayitlar(c, tid)), 1)
        ok, sonuc = komut_uygula(c.depo, "k2", "gorev_tetikle", tid, "panel")                 # çalışan işte tetiklenecek şey yok
        self.assertFalse(ok)
        c.depo.x("UPDATE tasks SET status=?, model_calls=40, max_calls=40 WHERE id=?", D.STUCK, tid)
        ok, sonuc = komut_uygula(c.depo, "k3", "gorev_tetikle", tid, "panel")
        self.assertFalse(ok)
        self.assertIn("tavan", sonuc)
        self.assertEqual(komut_uygula(c.depo, "k4", "gorev_tetikle", "yok-boyle-is", "panel"), (False, "görev bulunamadı"))

    def test_bir_turda_en_fazla_bes_is_tetiklenir(self):
        c, _ = kur(SahteModel([]))
        for n in range(7):
            tid = is_ver(c, f"m{n}")
            c.depo.x("UPDATE tasks SET status=?, updated_at=? WHERE id=?", D.STUCK, D.simdi(), tid)
        DN.denetle(c.depo)
        t = D.simdi() + 11 * DK
        self.assertEqual(len(T.calistir(c.depo, c.ayar, t)), 5)
        self.assertEqual(len(T.calistir(c.depo, c.ayar, t)), 2)


if __name__ == "__main__":
    unittest.main()
