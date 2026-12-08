"""Kendi dışındaki bir sebeple duran iş: masaüstü oturumu yok, yedek model yazamıyor, bekleme istendi.

Ortak kural: hiç denenmemiş bir çağrı "başarısız tekrar" sayılmaz; engel kalkınca aynı çağrı yinelenir.
Masaüstünü bekleyen iş, masaüstü dönene kadar model çağrısı harcamaz, "takıldı"ya düşmez, süre tavanını tüketmez.
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest

from yardimci import YETKILI, SahteProgram, outbox, siniflandirici

from kaos_cekirdek import Ayar, AracKaydi, AracTanimi, Cekirdek, MasaustuYok, ModelKatmani, SahteModel
from kaos_cekirdek import depo as D
from kaos_cekirdek.model import KOTA, Cevap, ModelHatasi, cagri


def yaz():
    return Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                           cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])


def bitir():
    return Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaynak belge"),
                           cagri("bitir", ozet="Faturanız kaydedildi.")])


class Masa:
    """Sınanan masaüstü: `var` servis kancasının cevabıdır; `arac_reddeder` aracın kendisinin masaüstü bulamamasıdır."""

    def __init__(self, var: bool = True):
        self.var = var
        self.arac_reddeder = False
        self.soruldu = 0

    def hazir(self) -> bool:
        self.soruldu += 1
        return self.var


def kur(model_listesi, masa: Masa | None = None, kanca: bool = True, yedek=None, **ayar_ek):
    """Masaüstü aracı (`masaustu=True`) olan bir çekirdek. Dönen: (çekirdek, program, ana sahte model)."""
    p = SahteProgram()
    masa = masa or Masa()

    def kaydet(g):
        if masa.arac_reddeder:
            raise MasaustuYok("program penceresi bulunamadı")
        return p.kaydet(g)

    fis = AracTanimi(
        ad="fis_kaydet", aciklama="Belgeyi programa fiş olarak kaydeder.",
        sema={"type": "object", "properties": {"belge_no": {"type": "string"}, "tutar": {"type": "number"},
                                               "hesap": {"type": "string"}},
              "required": ["belge_no", "tutar", "hesap"]},
        yan_etki="yazma", yurut=kaydet, anahtar=lambda g: g["belge_no"], ara=lambda g: p.fisler.get(g["belge_no"]),
        geri_oku=lambda g, _s: dict(p.fisler[g["belge_no"]]) if g["belge_no"] in p.fisler else None,
        masaustu=True)
    ana = SahteModel(model_listesi, ad="ana")
    model = ModelKatmani({"muhakeme": [ana] + ([yedek] if yedek else []),
                          "siniflandirma": [SahteModel(siniflandirici, "sinif")]})
    db = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
    c = Cekirdek(db, Ayar(office_id="ornek-ofis", yetkililer={YETKILI}, **ayar_ek), model, AracKaydi([fis]),
                 log=lambda _m: None, masaustu_hazir=masa.hazir if kanca else None)
    return c, p, ana


def is_ver(c) -> str:
    return c.kapi.gelen("m1", YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]


def suresini_doldur(c, tid: str) -> None:
    c.depo.x("UPDATE tasks SET wait_until=0 WHERE id=?", tid)


def son_sonuc(c, tid: str, arac: str = "fis_kaydet") -> dict:
    adim = json.loads(c.depo.q1("SELECT calls FROM steps WHERE task_id=? AND model<>'' ORDER BY n DESC LIMIT 1", tid)["calls"])
    return next(x["sonuc"] for x in adim if x["arac"] == arac)


class MasaustuBeklemesi(unittest.TestCase):
    def test_masaustu_yokken_arac_calismaz_is_bekler_model_harcanmaz_donunce_biter(self):
        masa = Masa(var=False)
        c, p, ana = kur([yaz(), yaz()], masa)
        tid = is_ver(c)
        isci = c.isci()
        isci.bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual((g["status"], g["wait_kind"]), (D.WAITING_EXTERNAL, D.BEKLEME_MASAUSTU))
        self.assertEqual(p.yazma_sayisi, 0, "masaüstü yokken araç hiç çalıştırılmaz")
        self.assertEqual(son_sonuc(c, tid), {"hata": "kullanıcı oturumu kapalı ya da kilitli", "hal": "blocked",
                                             "yetenek": "masaustu_yok", "denenmedi": True})
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM side_effects")["c"], 0, "yazma niyeti bile açılmaz")
        self.assertEqual(outbox(c), [("kabul", outbox(c)[0][1])], "ilk dakikada yetkiliye bekleme mesajı gitmez")

        # Gece boyunca: süre dolsa da iş uyandırılmaz, model çağrılmaz, ilerlemesiz tur sayılmaz.
        for _ in range(8):
            suresini_doldur(c, tid)
            self.assertIsNone(isci.bir_kez())
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.WAITING_EXTERNAL)
        self.assertEqual((len(ana.istekler), g["model_calls"], g["no_progress"]), (1, 1, 0))
        bilgi = [m for m in outbox(c) if m[0] == "bilgi"]
        self.assertEqual(len(bilgi), 1, "yetkiliye bir kez haber verilir")
        self.assertIn("kilitli", bilgi[0][1])

        # Oturum açıldı: iş kendiliğinden, aynı çağrıyla sürer ve tek kayıtla biter.
        masa.var = True
        isci.bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.COMPLETED, g["last_note"])
        self.assertIsNone(g["wait_kind"])
        self.assertEqual(p.yazma_sayisi, 1)
        self.assertEqual(len(ana.istekler), 2, "bekleme boyunca tek çağrı, dönüşte tek çağrı")
        self.assertIn("yeniden kullanılabilir", ana.istekler[1].mesaj, "model masaüstünün döndüğünü bağlamda görür")

    def test_masaustu_donunce_sure_dolmasi_beklenmez_kisa_kopmada_mesaj_gitmez(self):
        masa = Masa(var=False)
        c, p, _ = kur([yaz(), yaz(), bitir()], masa)
        tid = is_ver(c)
        isci = c.isci()
        isci.bir_kez()
        self.assertGreater(c.depo.gorev(tid)["wait_until"], D.simdi() + 30, "bekleme süresi henüz dolmadı")
        masa.var = True
        isci.bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", "sonuc"], "kısa kopmada bekleme mesajı gitmez")
        self.assertEqual(p.yazma_sayisi, 1)

    def test_masaustu_beklemesi_sure_tavanini_tuketmez(self):
        masa = Masa(var=False)
        c, p, _ = kur([yaz(), yaz(), bitir()], masa, en_fazla_sure_sn=3600.0)
        tid = is_ver(c)
        isci = c.isci()
        isci.bir_kez()
        # İş on saat önce başlamış ve o zamandan beri masaüstünü bekliyor olsun.
        on_saat = 10 * 3600.0
        c.depo.x("UPDATE tasks SET started_at=started_at-?, updated_at=updated_at-?, wait_until=wait_until-? WHERE id=?",
                 on_saat, on_saat, on_saat, tid)
        self.assertIsNone(isci.bir_kez(), "masaüstü yokken süre tavanı da işletilmez")
        masa.var = True
        isci.bir_kez()
        g = c.depo.gorev(tid)
        self.assertEqual(g["status"], D.COMPLETED, g["last_note"])
        self.assertLess(D.simdi() - g["started_at"], 60.0, "beklenen süre çalışma süresinden düşülür")

    def test_arac_masaustu_yok_der_servis_var_derse_is_sonsuza_dek_beklemez(self):
        """Araç kendi sebebiyle masaüstü bulamıyor ama oturum açık: bu sıradan bir engeldir, iş görünür şekilde durur."""
        for kanca in (True, False):
            with self.subTest(kanca=kanca):
                masa = Masa(var=True)
                masa.arac_reddeder = True
                c, p, ana = kur([yaz(), yaz(), yaz(), yaz()], masa, kanca=kanca)
                tid = is_ver(c)
                isci = c.isci()
                for _ in range(6):
                    isci.bir_kez()
                    suresini_doldur(c, tid)
                    if c.depo.gorev(tid)["status"] == D.STUCK:
                        break
                g = c.depo.gorev(tid)
                self.assertEqual(g["status"], D.STUCK, g["last_note"])
                self.assertIsNone(g["wait_kind"])
                self.assertEqual(p.yazma_sayisi, 0)
                self.assertNotIn("denenmedi", son_sonuc(c, tid))
                self.assertLessEqual(len(ana.istekler), 4)
                self.assertIn("takildi", [k for k, _ in outbox(c)])

    def test_kanca_durum_veremezse_eski_davranisa_dusulur(self):
        masa = Masa()

        def bozuk():
            raise OSError("oturum bilgisi okunamadı")

        c, p, _ = kur([yaz(), bitir()], masa)
        c.masaustu_hazir = bozuk
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED, "durum bilinmiyorsa araç denenir")
        self.assertEqual(p.yazma_sayisi, 1)

    def test_yoklamasi_suren_is_de_masaustunu_bekler(self):
        """Uzun süren işlem yoklanırken oturum kilitlenirse yoklama masaüstü dönene kadar durur."""
        from kaos_cekirdek import Suruyor
        masa = Masa(var=True)
        durum = {"baslatma": 0, "yoklama": 0, "kayit": None}

        def gonder(_g):
            durum["baslatma"] += 1
            raise Suruyor("islem-1", "0/3", "gönderim başladı", sonra_sn=30)

        def izle(g, _islem):
            durum["yoklama"] += 1
            durum["kayit"] = {"no": g["belge_no"], "durum": "gönderildi"}
            return durum["kayit"]

        arac = AracTanimi(ad="toplu_gonder", aciklama="Uzun süren gönderim.",
                          sema={"type": "object", "properties": {"belge_no": {"type": "string"}}, "required": ["belge_no"]},
                          yan_etki="yazma", yurut=gonder, izle=izle, anahtar=lambda g: g["belge_no"],
                          ara=lambda _g: durum["kayit"], geri_oku=lambda _g, _s: durum["kayit"],
                          yeniden_denenebilir=False, masaustu=True)
        model = SahteModel([Cevap(cagrilar=[cagri("kalem_ekle", kalem="g1", baslik="Gönderim", tur="yazma"),
                                            cagri("toplu_gonder", kalem="g1", belge_no="BR-1")])], ad="ana")
        db = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
        c = Cekirdek(db, Ayar(office_id="ornek-ofis", yetkililer={YETKILI}),
                     ModelKatmani({"muhakeme": [model], "siniflandirma": [SahteModel(siniflandirici, "sinif")]}),
                     AracKaydi([arac]), log=lambda _m: None, masaustu_hazir=masa.hazir)
        tid = is_ver(c)
        isci = c.isci()
        isci.bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_EXTERNAL)
        self.assertIsNone(c.depo.gorev(tid)["wait_kind"], "süren işlem masaüstü beklemesi değildir")
        masa.var = False
        suresini_doldur(c, tid)
        isci.bir_kez()                                  # yoklama turu: masaüstü yok
        g = c.depo.gorev(tid)
        self.assertEqual((g["status"], g["wait_kind"]), (D.WAITING_EXTERNAL, D.BEKLEME_MASAUSTU))
        self.assertEqual(durum["yoklama"], 0)
        self.assertIsNotNone(g["poll"], "yoklanacak işlem unutulmaz")
        suresini_doldur(c, tid)
        self.assertIsNone(isci.bir_kez())
        masa.var = True
        isci.bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED, c.depo.gorev(tid)["last_note"])
        self.assertEqual((durum["baslatma"], durum["yoklama"]), (1, 1), "gönderim yeniden başlatılmaz")
        self.assertEqual(len(model.istekler), 1, "yoklama ve bekleme boyunca model çağrılmaz")


class DenenmemisCagri(unittest.TestCase):
    def test_yedek_model_iki_kez_yazamayinca_ana_model_ayni_cagriyi_yapabilir(self):
        yedek = SahteModel([yaz(), yaz()], ad="yedek")   # kabul testinden geçmemiş yedek: yazamaz
        c, p, _ = kur([ModelHatasi(KOTA, "429"), ModelHatasi(KOTA, "429")], yedek=yedek)
        tid = is_ver(c)
        isci = c.isci()
        for _ in range(2):
            isci.bir_kez()
            self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_EXTERNAL)
            self.assertIn("denenmedi", son_sonuc(c, tid))
            suresini_doldur(c, tid)
        self.assertEqual(p.yazma_sayisi, 0)
        c.model.profiller["muhakeme"] = [SahteModel([yaz(), bitir()], ad="ana")]   # ana model geri geldi
        isci.bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED, c.depo.gorev(tid)["last_note"])
        self.assertEqual(p.yazma_sayisi, 1, "ana model aynı girdiyle yazabilmeli")

    def test_bekleme_yuzunden_calismayan_cagri_sonradan_calisir(self):
        """Model iki tur üst üste önce 'bekle' sonra kaydı ister: kayıt denenmemiştir, üçüncü turda çalışmalıdır."""
        bekle_ve_yaz = Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                                       cagri("bekle", sebep="program açılıyor", saniye=5),
                                       cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")])
        c, p, _ = kur([bekle_ve_yaz, bekle_ve_yaz, yaz(), bitir()])
        tid = is_ver(c)
        isci = c.isci()
        for _ in range(2):
            isci.bir_kez()
            self.assertEqual(son_sonuc(c, tid), {"hata": "bekleme istendi, çalıştırılmadı", "denenmedi": True})
            suresini_doldur(c, tid)
        isci.bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED, c.depo.gorev(tid)["last_note"])
        self.assertEqual(p.yazma_sayisi, 1)

    def test_gercekten_denenip_ayni_sonucu_veren_cagri_yine_engellenir(self):
        """Kural gevşemedi: çalışıp iki kez aynı hatayı veren çağrı üçüncü kez çalıştırılmaz."""
        def hep_hata(_g):
            raise ValueError("program hata verdi")

        arac = AracTanimi(ad="oku", aciklama="okur", sema={"type": "object", "properties": {}}, yan_etki="okuma",
                          yurut=hep_hata)
        cag = Cevap(cagrilar=[cagri("kalem_ekle", kalem="k1", baslik="Okuma", tur="okuma"), cagri("oku", kalem="k1")])
        model = SahteModel([cag, cag, cag], ad="ana")
        db = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
        c = Cekirdek(db, Ayar(office_id="ornek-ofis", yetkililer={YETKILI}, ilerlemesiz_tur_siniri=5),
                     ModelKatmani({"muhakeme": [model], "siniflandirma": [SahteModel(siniflandirici, "sinif")]}),
                     AracKaydi([arac]), log=lambda _m: None)
        tid = is_ver(c)
        c.isci().bir_kez()
        sonuclar = [x["sonuc"].get("hata", "") for s in c.depo.q("SELECT calls FROM steps WHERE task_id=? ORDER BY n", tid)
                    for x in json.loads(s["calls"] or "[]") if x["arac"] == "oku"]
        self.assertEqual(len(sonuclar), 3)
        self.assertEqual(sonuclar[0], sonuclar[1])
        self.assertIn("iki kez aynı sonucu verdi", sonuclar[2])


if __name__ == "__main__":
    unittest.main()
