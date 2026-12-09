"""İlk hafta "yalnız izle" kipi: programa yazma yok, dışarı mesaj yok, "yapardım" raporu var. Sahte program, canlı hiçbir şey yok."""
from __future__ import annotations

import json
import unittest

from yardimci import YETKILI, SahteProgram, kur, outbox

from kaos_cekirdek import SahteModel
from kaos_cekirdek import depo as D
from kaos_cekirdek.model import Cevap, cagri


def yazmayi_dene():
    return [
        Cevap(cagrilar=[cagri("hedef_belirle", firma="ORNEK LTD"),
                        cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                        cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")]),
        Cevap(cagrilar=[cagri("bitir", ozet="Fatura işlendi.")]),
    ]


class YalnizIzleTestleri(unittest.TestCase):
    def _kos(self, **ek):
        c, p = kur(SahteModel(yazmayi_dene()), **ek)
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]
        c.isci().bir_kez()
        return c, p, tid

    def test_yazma_araci_programa_yazmaz_yapardim_kaydi_olusur(self):
        c, p, tid = self._kos(yalniz_izle=True)
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(p.fisler, {})
        satir = c.depo.q1("SELECT * FROM side_effects WHERE task_id=?", tid)
        self.assertEqual(satir["state"], "yapardim")
        kayit = json.loads(satir["result"])
        self.assertEqual((kayit["arac"], kayit["girdi"]["belge_no"], kayit["programda_zaten_var"]), ("fis_kaydet", "A-1", False))
        k = c.depo.kalem(tid, "f1")
        self.assertEqual(k["klass"], D.YETKILIDE)       # "tamamlandı" sayılmaz
        self.assertIn("yapardim", k["evidence"])
        self.assertNotEqual(c.depo.gorev(tid)["status"], D.COMPLETED)

    def test_kapanis_raporu_yapardim_listesini_icerir(self):
        c, p, tid = self._kos(yalniz_izle=True)
        self.assertEqual(c.depo.gorev(tid)["status"], D.PARTIAL)
        metin = " ".join(t for _, t in outbox(c))
        self.assertIn("hiçbir şey yazmadım", metin)
        self.assertIn("fis_kaydet (f1)", metin)
        self.assertIn("belge_no=A-1", metin)

    def test_kapaliyken_eskisi_gibi_yazar(self):
        c, p, tid = self._kos()
        self.assertEqual(p.yazma_sayisi, 1)
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM side_effects WHERE state='yapardim'")["c"], 0)

    def test_programda_zaten_varsa_rapor_bunu_soyler(self):
        c, p = kur(SahteModel(yazmayi_dene()), yalniz_izle=True)
        p.fisler["A-1"] = {"fis_no": "F0001", "belge_no": "A-1", "tutar": 1200.0, "hesap": "770"}
        tid = c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertIn("programda zaten var", " ".join(t for _, t in outbox(c)))

    def test_dogrudan_arac_cagrisi_da_ayni_gecitten_gecer(self):
        # Reçeteler ve yoklama da _calistir kullanır: atlanabilir yol yok.
        c, p = kur(SahteModel([]), yalniz_izle=True)
        tid = c.kapi.gelen("m1", YETKILI, "fatura işle", ["f.pdf"])["gorev"]
        i = c.isci()
        i.sahiplen()
        c.depo.x("UPDATE tasks SET status=? WHERE id=?", D.RUNNING, tid)
        i._cekirdek_araci(tid, "hedef_belirle", {"firma": "ORNEK LTD"})
        for yoklama in (False, True):
            r = i._calistir(tid, "fis_kaydet", {"kalem": "f1", "belge_no": "B-2", "tutar": 5.0, "hesap": "770"}, yoklama=yoklama)
            self.assertEqual(r["durum"], "yalniz_izle_yazilmadi")
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM side_effects WHERE state='yapardim'")["c"], 1)   # tekilleşir

    def test_okuma_araclari_calisir(self):
        c, _ = kur(SahteModel([]), yalniz_izle=True)
        tid = c.kapi.gelen("m1", YETKILI, "fatura işle", ["f.pdf"])["gorev"]
        i = c.isci()
        i.sahiplen()
        c.depo.x("UPDATE tasks SET status=? WHERE id=?", D.RUNNING, tid)
        r = i._calistir(tid, "hesap_plani_oku", {"kalem": "k1"})
        self.assertEqual(r["hal"], "completed")
        self.assertIn("770", r["sonuc"]["hesaplar"])

    def test_yetkili_olmayan_aliciya_mesaj_gitmez_yetkiliye_gider(self):
        c, _ = kur(SahteModel([]), yalniz_izle=True)
        c.depo.outbox_ekle("k1", None, YETKILI, "whatsapp", "bilgi", "yetkiliye rapor")
        c.depo.outbox_ekle("k2", None, "+900000000777", "whatsapp", "bilgi", "müşteriye mesaj")
        gidenler = []
        c.outbox_gonder(lambda kanal, alici, metin: gidenler.append((alici, metin)) or "uzak-1")
        self.assertEqual(gidenler, [(YETKILI, "yetkiliye rapor")])
        durum = {m["key"]: m["state"] for m in c.depo.q("SELECT key, state FROM outbox")}
        self.assertEqual(durum, {"k1": "gonderildi", "k2": "yalniz_izle_tutuldu"})

    def test_kapaliyken_mesaj_kisiti_yok(self):
        c, _ = kur(SahteModel([]))
        c.depo.outbox_ekle("k2", None, "+900000000777", "whatsapp", "bilgi", "mesaj")
        gidenler = []
        c.outbox_gonder(lambda kanal, alici, metin: gidenler.append(alici) or "u")
        self.assertEqual(gidenler, ["+900000000777"])


if __name__ == "__main__":
    unittest.main()
