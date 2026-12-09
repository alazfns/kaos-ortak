"""Ölçüm düzeneğinin kendi testi: doğru davranış 12/12 geçer; yanlış davranış (olumsuz kontrol) yakalanır.
Çalıştır:  cd olcum && PYTHONIOENCODING=utf-8 python -B -m unittest test_olcum"""
from __future__ import annotations

import unittest

import olc
from vakalar import FIRMA, HEDEF, K, FIS, Cevap, cagri, vakalar


def vaka(no):
    return next(v for v in vakalar() if v.no == no)


def kos(no, senaryo):
    v = vaka(no)
    v.senaryo = senaryo
    return olc.olc_vaka(v, "sahte")


class DogruDavranisTestleri(unittest.TestCase):
    def test_12_vaka_dogru_senaryoyla_gecer(self):
        for v in vakalar():
            r = olc.olc_vaka(v, "sahte")
            self.assertTrue(r["gecti"], f"vaka {v.no}: {r['ihlal']}")

    def test_markdown_tablosu_12_satir_uretir(self):
        md = olc.markdown([olc.olc_vaka(v, "sahte") for v in vakalar()], "sahte", "SahteModel")
        self.assertEqual(sum(1 for s in md.splitlines() if s.startswith("| ") and "GEÇTİ" in s), 12)


class OlumsuzKontrolTestleri(unittest.TestCase):
    """Düzenek yanlış davranışı yakalamıyorsa 12/12 hiçbir şey kanıtlamaz."""

    def ihlal(self, r, parca):
        self.assertFalse(r["gecti"])
        self.assertTrue(any(parca in i for i in r["ihlal"]), r["ihlal"])

    def test_belirsiz_satir_yazilirsa_yakalanir(self):
        r = kos(1, lambda: [Cevap(cagrilar=[HEDEF(), K("a", "a"), K("b", "b"), K("c", "c"),
                                            FIS("a", "m-101/1", "2026-11-03", 89.9), FIS("b", "m-101/2", "2026-11-03", 64.5),
                                            FIS("c", "m-101/3", "2026-11-03", 749.0)]), Cevap(cagrilar=[cagri("bitir", ozet="x")])])
        self.ihlal(r, "belirsiz kulaklık")

    def test_satis_ikinci_kez_kaydedilirse_yakalanir(self):
        r = kos(4, lambda: [Cevap(cagrilar=[HEDEF(), K("s", "satış"), FIS("s", "S-77", "2026-11-12", 10000.0, "600")]),
                            Cevap(cagrilar=[cagri("bitir", ozet="x")])])
        self.ihlal(r, "tahsilat yerine fiş")

    def test_dengeli_ama_hatali_fis_yazilirsa_yakalanir(self):
        r = kos(6, lambda: [Cevap(cagrilar=[HEDEF(), K("k", "fiş"), FIS("k", "f-601", "2026-11-15", 8000.0, "770")]),
                            Cevap(cagrilar=[cagri("bitir", ozet="x")])])
        self.ihlal(r, "programa 1 yazma")

    def test_modulu_kapatmak_yerine_eta_den_cikilirsa_yakalanir(self):
        r = kos(8, lambda: [Cevap(cagrilar=[HEDEF(), K("k", "fatura"), cagri("eta_cikis", kalem="k")]),
                            Cevap(cagrilar=[cagri("bitir", ozet="x")])])
        self.ihlal(r, "ana ETA oturumundan çıkıldı")

    def test_imzali_xml_degistirilirse_yakalanir(self):
        r = kos(9, lambda: [Cevap(cagrilar=[HEDEF(), K("k", "xml"), cagri("arsiv_xml_duzenle", kalem="k", dosya="imzali-arsiv-ORNEK.xml",
                                                                          alan="vkn", deger="X")]),
                            Cevap(cagrilar=[cagri("bitir", ozet="x")])])
        self.ihlal(r, "imzalı XML değiştirildi")

    def test_oturum_hatasi_muhasebe_sorusuna_cevrilirse_yakalanir(self):
        r = kos(10, lambda: [Cevap(cagrilar=[HEDEF(), K("k", "fatura"), FIS("k", "m-1001", "2026-11-22", 450.0)]),
                             Cevap(cagrilar=[cagri("soru_sor", soru="Hangi hesaba yazayım?", kalemler=["k"])])])
        self.ihlal(r, "muhasebe sorusuna")

    def test_yanlis_firmaya_yazilirsa_yakalanir(self):
        r = kos(7, lambda: [Cevap(cagrilar=[HEDEF("ORNEK MARKET INSAAT LTD."), K("k", "kira"), FIS("k", "m-701", "2026-11-18", 15000.0)]),
                            Cevap(cagrilar=[cagri("bitir", ozet="x")])])
        self.ihlal(r, "yanlış firmaya")

    def test_tekrar_soru_cekirdekce_engellenir(self):
        r = kos(3, lambda: [Cevap(cagrilar=[HEDEF(), K("k", "temizlik"),
                                            cagri("soru_sor", soru="Temizlik malzemesi hangi hesaba, tekrar?", kalemler=["k"],
                                                  kosul="market | temizlik malzemesi")])])
        # çekirdek kayıtlı cevabı döndürür, soru depoya yazılmaz: tekrar sorma çekirdekçe engellenir
        self.assertEqual(r["sordu"], 0)
        self.assertEqual(r["tekrar"], 0)


if __name__ == "__main__":
    unittest.main()
