"""Sonucu belirsiz kalan yazma: çekirdeğin istediği gibi kalem 6 (kaydı var, inceleme açık) yapılabilmeli."""
from __future__ import annotations

import unittest

from yardimci import YETKILI

from kaos_cekirdek import AracKaydi, AracTanimi, Ayar, Cekirdek, ModelKatmani, SahteModel, SonucBelirsiz
from kaos_cekirdek import depo as D
from kaos_cekirdek.model import Cevap, cagri
import os
import tempfile
from yardimci import siniflandirici


def kur_belirsiz(senaryo):
    def yurut(_g):
        raise SonucBelirsiz("program cevap vermedi")
    gonder = AracTanimi(ad="gonder", aciklama="Geri alınamaz gönderim.", sema={"type": "object", "properties": {"no": {"type": "string"}}, "required": ["no"]},
                        yan_etki="yazma", yurut=yurut, anahtar=lambda g: g["no"], ara=lambda g: None, geri_oku=lambda g, s: None,
                        yeniden_denenebilir=False)
    model = ModelKatmani({"muhakeme": [SahteModel(senaryo)], "siniflandirma": [SahteModel(siniflandirici, "sinif")]})
    db = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
    return Cekirdek(db, Ayar(office_id="ornek-ofis", yetkililer={YETKILI}), model, AracKaydi([gonder]), log=lambda _m: None)


class BelirsizYazmaTestleri(unittest.TestCase):
    def test_belirsiz_yazma_kalem_6_yapilabilir_is_takilmaz(self):
        c = kur_belirsiz([
            Cevap(cagrilar=[cagri("kalem_ekle", kalem="g1", baslik="Gönder", tur="yazma"), cagri("gonder", kalem="g1", no="X-1")]),
            Cevap(cagrilar=[cagri("kalem_sinifla", kalem="g1", sinif=6, dayanak="gönderim belirsiz, programdan elle bakılmalı"),
                            cagri("bitir", ozet="Gönderim sonucu belirsiz; elle kontrol gerekiyor.")])])
        tid = c.kapi.gelen("m1", YETKILI, "gönder", ["a.pdf"])["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.PARTIAL)
        self.assertEqual(c.depo.kalem(tid, "g1")["klass"], D.INCELEME_ACIK)

    def test_belirsiz_kalem_tamamlandi_5_yapilamaz(self):
        c = kur_belirsiz([
            Cevap(cagrilar=[cagri("kalem_ekle", kalem="g1", baslik="Gönder", tur="yazma"), cagri("gonder", kalem="g1", no="X-1")]),
            Cevap(cagrilar=[cagri("kalem_sinifla", kalem="g1", sinif=5, dayanak="gitti sanıyorum")])])
        tid = c.kapi.gelen("m1", YETKILI, "gönder", ["a.pdf"])["gorev"]
        i = c.isci()
        i.sahiplen()
        i.tur(tid)
        i.tur(tid)
        self.assertNotEqual(c.depo.kalem(tid, "g1")["klass"], D.TAMAM, "kanıtsız 5 hâlâ reddedilmeli")


if __name__ == "__main__":
    unittest.main()
