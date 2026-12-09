"""Denetçi testleri: "bitti" denmiş iş gerçekten bitti mi? Sahte model + sahte program; canlı sisteme dokunmaz."""
from __future__ import annotations

import json
import unittest

from yardimci import YETKILI, kur
from test_kabul import kaydet_ve_bitir

from kaos_cekirdek import SahteModel
from kaos_cekirdek import denetci as DN
from kaos_cekirdek import depo as D


def is_ver(c, msg="m1"):
    return c.kapi.gelen(msg, YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]


def gonder(c):
    c.outbox_gonder(lambda to, text, channel: "uzak-1")


def kodlar(s):
    return {b["kod"] for b in s["bulgular"]}


def biten_is():
    c, p = kur(SahteModel(kaydet_ve_bitir()))
    tid = is_ver(c)
    c.isci().bir_kez()
    assert c.depo.gorev(tid)["status"] == D.COMPLETED
    return c, p, tid


class DenetciTestleri(unittest.TestCase):
    def test_gercekten_biten_is_bitti_sayilir(self):
        c, _, tid = biten_is()
        gonder(c)
        s = DN.denetle(c.depo)[0]
        self.assertEqual(s["hukum"], DN.BITTI)
        self.assertEqual(s["iddia"], D.COMPLETED)
        self.assertFalse(kodlar(s) & {k for k, (ciddiyet, _) in DN.BULGULAR.items() if ciddiyet == DN.KRITIK})

    def test_sonuc_mesaji_kuyrukta_kalirsa_once_bekler_sonra_supheli(self):
        c, _, tid = biten_is()
        s = DN.denetle(c.depo)[0]
        self.assertEqual(s["hukum"], DN.BITTI)
        self.assertIn("sonuc_bekliyor", kodlar(s))
        s = DN.denetle(c.depo, simdi=D.simdi() + DN.TESLIM_BEKLEME_SN + 60)[0]
        self.assertEqual(s["hukum"], DN.SUPHELI)
        self.assertIn("sonuc_gitmedi", kodlar(s))

    def test_kanitsiz_tamam_kalem_supheli(self):
        c, _, tid = biten_is()
        gonder(c)
        c.depo.x("UPDATE task_items SET evidence=NULL WHERE task_id=?", tid)
        s = DN.denetle(c.depo)[0]
        self.assertEqual(s["hukum"], DN.SUPHELI)
        self.assertEqual(s["ayrinti"]["kanitsiz_kalem"], ["f1"])

    def test_geri_okunmamis_yazma_supheli(self):
        c, _, tid = biten_is()
        gonder(c)
        c.depo.x("UPDATE side_effects SET state='belirsiz' WHERE task_id=?", tid)
        s = DN.denetle(c.depo)[0]
        self.assertEqual(s["hukum"], DN.SUPHELI)
        self.assertTrue({"belirsiz_yazma", "dogrulanmamis_yazma"} <= kodlar(s))

    def test_kalemsiz_bitti_supheli(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        c.depo.durum_yaz(tid, D.COMPLETED)
        s = DN.denetle(c.depo)[0]
        self.assertEqual(s["hukum"], DN.SUPHELI)
        self.assertIn("kalem_yok", kodlar(s))

    def test_kismi_is_eksik_acik_kalem_sayilir(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        for kid, sinif in (("a", D.TAMAM), ("b", D.UYGULANACAK), ("c", D.UYGULANACAK)):
            c.depo.x("INSERT INTO task_items(task_id,item_id,title,kind,klass,evidence) VALUES(?,?,?,?,?,?)",
                     tid, kid, kid, "okuma", sinif, '{"okuma": "x"}' if sinif == D.TAMAM else None)
        c.depo.durum_yaz(tid, D.PARTIAL)
        s = DN.denetle(c.depo)[0]
        self.assertEqual(s["hukum"], DN.EKSIK)
        self.assertEqual({b["kod"]: b["sayi"] for b in s["bulgular"]}["acik_kalem"], 2)

    def test_acik_is_suresi_dolunca_geciken(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        self.assertEqual(DN.denetle(c.depo), [])
        s = DN.denetle(c.depo, simdi=D.simdi() + DN.GECIKME_SN + 1)[0]
        self.assertEqual((s["gorev"], s["hukum"]), (tid, DN.GECIKEN))

    def test_kayit_saklanir_degismeyen_yeniden_yazilmaz(self):
        c, _, tid = biten_is()
        DN.denetle(c.depo)
        self.assertEqual(DN.denetle(c.depo), [])        # değişiklik yok: yeni satır yok
        gonder(c)
        self.assertEqual(len(DN.denetle(c.depo)), 1)   # teslim oldu: hüküm ayrıntısı değişti
        gecmis = c.depo.q("SELECT verdict, findings FROM audit_log WHERE task_id=? ORDER BY id", tid)
        self.assertEqual(len(gecmis), 2)
        self.assertIn("sonuc_bekliyor", gecmis[0]["findings"])
        self.assertNotIn("sonuc_bekliyor", gecmis[1]["findings"])
        self.assertEqual(c.depo.q1("SELECT COUNT(*) n FROM audits")["n"], 1)

    def test_denetci_ise_dokunmaz(self):
        c, _, tid = biten_is()
        once = [dict(r) for r in c.depo.q("SELECT * FROM tasks")], [dict(r) for r in c.depo.q("SELECT * FROM task_items")]
        DN.denetle(c.depo, simdi=D.simdi() + 10 ** 6)
        sonra = [dict(r) for r in c.depo.q("SELECT * FROM tasks")], [dict(r) for r in c.depo.q("SELECT * FROM task_items")]
        self.assertEqual(once, sonra)

    def test_merkeze_gidecek_bulgular_icerik_tasimaz(self):
        c, _, tid = biten_is()
        c.depo.x("UPDATE task_items SET evidence=NULL WHERE task_id=?", tid)
        s = DN.denetle(c.depo)[0]
        metin = json.dumps(s["bulgular"])
        self.assertNotIn("f1", metin)
        self.assertNotIn("A-1", metin)
        self.assertTrue(all(set(b) == {"kod", "sayi"} and b["kod"] in DN.BULGULAR for b in s["bulgular"]))

    def test_ozet_dikkat_isteyenleri_listeler(self):
        c, _, tid = biten_is()
        c.depo.x("UPDATE task_items SET evidence=NULL WHERE task_id=?", tid)
        DN.denetle(c.depo)
        o = DN.ozet(c.depo)
        self.assertEqual(o["sayim"][DN.SUPHELI], 1)
        self.assertEqual(o["dikkat"][0]["gorev"], tid)


if __name__ == "__main__":
    unittest.main()
