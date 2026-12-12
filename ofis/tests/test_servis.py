"""Ofis servisi: panelden gelen iş, canlı görünüm, panele kalıcı kayıt, komutlar, iptal, WhatsApp kanalı, yürütücü.

Sahte panel imzayı gerçek panelle aynı kuralla doğrular; kapı ağsız bir taklittir; model bir senaryodur.
"""
from __future__ import annotations

import json
import os
import threading
import time
import unittest
import uuid

from yardimci import YETKILI_WA, SahteKapi, SahtePanel, Senaryo, bekle, ofis_kur

from kaos_cekirdek import ModelKatmani, SahteModel
from kaos_cekirdek import depo as D
from kaos_cekirdek.cekirdek import BaskaSurecCalisiyor
from kaos_cekirdek.model import Cevap, cagri
from kaos_cekirdek.yurutucu import Yurutucu

from kaos_ofis import selam
from kaos_ofis import servis as S
from kaos_ofis.ayarlar import OfisAyari
from kaos_ofis.panel_istemci import IPTAL, SUNUCU, PanelHatasi


class Taban(unittest.TestCase):
    def setUp(self):
        self.panel = SahtePanel()
        self.addCleanup(self.panel.kapat)
        self.gunluk: list[str] = []

    def servis(self, ilk_tur: bool = True, **ek) -> S.Servis:
        self.dizin = ofis_kur(self.panel, **ek)
        self.senaryo = Senaryo()
        s = S.Servis(self.dizin, log=self.gunluk.append, model=self.senaryo.katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(s.birak)
        self.kapi = SahteKapi.son
        self.kapi.bagli.set()
        if ilk_tur:
            s.tur()   # calistir() açılışta bir tur atar; elle sürülen testlerde aynısı burada yapılır
        return s

    def calis(self, s: S.Servis) -> None:
        isci = s.cekirdek.isci()
        for _ in range(10):
            if isci.bir_kez() is None:
                break

    def fisler(self, s: S.Servis) -> list[dict]:
        kayit = s.cekirdek.araclar
        kayit.kaynaklar["deneme_defteri"].hedef_sec({"firma": "ORNEK-A", "donem": "2026"})
        return kayit.araclar["deneme_fis_listesi"].yurut({})["fisler"]


class PaneldenIs(Taban):
    def test_is_bastan_sona_canli_ve_kalici(self):
        s = self.servis()
        mid = str(uuid.uuid4())
        self.kapi.mesaj_ver(mid, "TST-0001 numaralı faturayı işle")
        self.assertEqual(self.kapi.durumlar, [(mid, "accepted")])
        self.calis(s)
        s.tur()

        # canlı yol: kabul ve sonuç mesajı, kararlı kimliklerle
        self.assertEqual([x["tur"] for x in self.kapi.soylenen], ["kabul", "sonuc"])
        for x in self.kapi.soylenen:
            self.assertEqual(str(uuid.UUID(x["id"])), x["id"], "kapı yalnız UUID kimlikli mesaj kabul eder")
        tid = self.kapi.soylenen[0]["gorev"]
        self.assertEqual(s.cekirdek.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(len(self.fisler(s)), 1)

        # canlı olaylar: panele giden olayla aynı biçim ({id, zaman, gorev, veri})
        turler = [t for t, _ in self.kapi.olaylar]
        for tur in ("adim", "kullanim", "gorev"):
            self.assertIn(tur, turler)
        adim = next(v for t, v in self.kapi.olaylar if t == "adim")
        self.assertEqual(set(adim), {"id", "zaman", "gorev", "veri"})
        self.assertEqual(adim["gorev"], tid)
        self.assertEqual(adim["veri"]["kaynak"], "model")
        self.assertIn({"ad": "deneme_fis_kaydet", "hal": "completed"}, adim["veri"]["araclar"])
        self.assertNotIn("not", adim["veri"], "canlı ayrıntı kapalıyken adım notu gitmez")
        son_gorev = [v for t, v in self.kapi.olaylar if t == "gorev"][-1]
        self.assertEqual(son_gorev["veri"]["durum"], D.COMPLETED)

        # kalıcı yol: sohbet satırları, olaylar, kalp atışı
        self.assertTrue(s.panel_adimi(), self.gunluk)
        m = self.panel.mesajlar
        self.assertEqual(m[mid]["yon"], "gelen")
        self.assertEqual(m[mid]["tur"], "yetkili")
        self.assertEqual(m[mid]["gorev"], tid)
        giden = sorted(x["tur"] for x in m.values() if x["yon"] == "giden")
        self.assertEqual(giden, ["kabul", "sonuc"])
        self.assertEqual({x["id"] for x in self.kapi.soylenen}, {k for k, x in m.items() if x["yon"] == "giden"},
                         "canlı ve kalıcı yol aynı kimliği kullanır: sekmede çift mesaj olmaz")
        self.assertEqual(s.sdb.olay_sayisi(), 0)
        self.assertEqual(s.sdb.mesaj_sayisi(), 0)
        gorev_olaylari = [o for o in self.panel.olaylar.values() if o["tur"] == "gorev"]
        self.assertEqual(gorev_olaylari[-1]["veri"]["durum"], D.COMPLETED)
        self.assertEqual(gorev_olaylari[-1]["veri"]["kalem"]["5"], 1)
        kalp = self.panel.kalpler[-1]
        self.assertEqual(kalp["durum"]["personel"], "calisiyor")
        self.assertEqual(kalp["durum"]["kapi"], "bagli")
        self.assertEqual(kalp["durum"]["whatsapp"], "yok")
        self.assertEqual(kalp["durum"]["muhasebe"], {"program": "deneme_defteri", "durum": "hazir"})
        self.assertEqual(kalp["sayilar"]["gorev.completed"], 1)
        self.assertTrue(all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in kalp["sayilar"].values()))

        # merkeze giden olaylarda içerik yok
        ham = json.dumps(list(self.panel.olaylar.values()), ensure_ascii=False)
        for yasak in ("TST-0001", "ORNEK-A", "250", "faturayı işle"):
            self.assertNotIn(yasak, ham)

    def test_canli_ayrinti_acikken_not_yalniz_canli_yolda(self):
        s = self.servis(canli_ayrinti=True)
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.calis(s)
        s.tur()
        adim = next(v for t, v in self.kapi.olaylar if t == "adim")
        self.assertEqual(adim["veri"]["not"], "Faturayı deftere işliyorum.")
        s.panel_adimi()
        kalici = next(o for o in self.panel.olaylar.values() if o["tur"] == "adim")
        self.assertNotIn("not", kalici["veri"], "adım notu panelde saklanmaz")

    def test_ayni_mesaj_yeniden_gelirse_tek_gorev_ayni_cevap(self):
        s = self.servis()
        mid = str(uuid.uuid4())
        self.kapi.mesaj_ver(mid, "TST-0001 numaralı faturayı işle")
        self.kapi.mesaj_ver(mid, "TST-0001 numaralı faturayı işle")   # kapı yeniden teslim etti
        self.assertEqual(self.kapi.durumlar, [(mid, "accepted"), (mid, "accepted")])
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 1)
        s.panel_adimi()
        self.assertEqual(sum(1 for x in self.panel.mesajlar.values() if x["yon"] == "gelen"), 1)

    def test_is_disi_mesaja_panelde_acik_cevap(self):
        s = self.servis()
        mid = str(uuid.uuid4())
        self.kapi.mesaj_ver(mid, "nasılsın")
        self.assertEqual(self.kapi.cevaplar, [(mid, "Bu mesaj iş olarak değerlendirilmedi; işlem yapılmadı.", "answered")])
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 0)
        self.kapi.mesaj_ver(mid, "nasılsın")   # yeniden teslimde aynı cevap
        self.assertEqual(len(self.kapi.cevaplar), 2)
        s.panel_adimi()
        self.assertEqual(self.panel.mesajlar["cevap:" + mid]["tur"], "sonuc")

    def test_panel_yetkisi_kapaliysa_basarisiz_cevap(self):
        s = self.servis(yetkililer=[])
        mid = str(uuid.uuid4())
        self.kapi.mesaj_ver(mid, "TST-0001 numaralı faturayı işle")
        self.assertEqual(self.kapi.cevaplar[0][2], "failed")
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 0)


    def test_denetci_biten_isi_dogrular_kaydi_panele_gider(self):
        s = self.servis()
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.calis(s)
        s.tur()                      # sonuç mesajı gider
        s._son_denetim = 0.0
        s.tur()                      # denetim turu
        tid = self.kapi.soylenen[0]["gorev"]
        kayit = s.cekirdek.depo.q1("SELECT * FROM audits WHERE task_id=?", tid)
        self.assertEqual((kayit["verdict"], kayit["claim"]), ("bitti", D.COMPLETED))
        self.assertTrue(s.panel_adimi(), self.gunluk)
        denetim = [o for o in self.panel.olaylar.values() if o["tur"] == "denetim"]
        self.assertEqual(len(denetim), 1)
        self.assertEqual(denetim[0]["gorev"], tid)
        self.assertEqual(denetim[0]["veri"]["sonuc"], "bitti")
        self.assertEqual(denetim[0]["veri"]["kalem"]["5"], 1)
        ham = json.dumps(denetim, ensure_ascii=False)
        for yasak in ("TST-0001", "ORNEK-A", "detail", "ayrinti"):
            self.assertNotIn(yasak, ham)
        # hüküm değişmedikçe yeni kayıt ve olay yok
        s._son_denetim = 0.0
        s.tur()
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) n FROM audit_log")["n"], 1)

    def test_tetikci_takilan_isi_surdurur_kaydi_panele_gider(self):
        s = self.servis()
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.calis(s)
        s.tur()
        tid = self.kapi.soylenen[0]["gorev"]
        depo = s.cekirdek.depo
        # İş takılmış ve 11 dakikadır öyle duruyormuş gibi: denetçi "takıldı" der, tetikçi kaldığı yerden sürdürür.
        depo.x("UPDATE tasks SET status=?, updated_at=? WHERE id=?", D.STUCK, D.simdi() - 660, tid)
        self.assertEqual(s.durum()["tetikci"], "acik")
        s._son_denetim = 0.0
        s.tur()
        kayit = depo.q1("SELECT * FROM triggers WHERE task_id=?", tid)
        self.assertEqual((kayit["verdict"], kayit["action"], kayit["n"], kayit["result"]), ("takildi", "surdur", 1, "yapildi"))
        self.assertIn(depo.gorev(tid)["status"], (D.RUNNING, D.COMPLETED))     # personel yeniden işin başında
        self.assertTrue(s.panel_adimi(), self.gunluk)
        tetik = [o for o in self.panel.olaylar.values() if o["tur"] == "tetik"]
        self.assertEqual(len(tetik), 1)
        self.assertEqual(tetik[0]["gorev"], tid)
        self.assertEqual(tetik[0]["veri"], {"hukum": "takildi", "eylem": "surdur", "sira": 1, "en_fazla": 2, "sonuc": "yapildi",
                                            "kaynak": "otomatik", "zaman": tetik[0]["veri"]["zaman"]})
        for yasak in ("TST-0001", "ORNEK-A", "Denetçi tetikledi"):
            self.assertNotIn(yasak, json.dumps(tetik, ensure_ascii=False))
        # panelden kapatılınca durum değişir ve tetikleme durur
        ok, _ = s.komut(str(uuid.uuid4()), "tetikci_kapat", None, "kapi")
        self.assertTrue(ok)
        self.assertEqual(s.durum()["tetikci"], "kapali")
        depo.x("UPDATE tasks SET status=?, updated_at=? WHERE id=?", D.STUCK, D.simdi() - 660, tid)
        depo.x("UPDATE triggers SET at=at-660")
        s._son_denetim = 0.0
        s.tur()
        self.assertEqual(depo.q1("SELECT COUNT(*) n FROM triggers")["n"], 1)
        self.assertEqual(depo.gorev(tid)["status"], D.STUCK)

    def test_durma_bildirimi_aninda_denetlenir_surdurulur_panele_yalniz_kod_gider(self):
        s = self.servis()
        asil = self.senaryo.__call__
        ilk = {"oldu": False}

        def bir_kez_durur(istek):
            if istek.profil == "muhakeme" and not ilk["oldu"]:
                ilk["oldu"] = True
                return Cevap(cagrilar=[cagri("durum_bildir", sebep="yarim_kaldi", aciklama="ORNEK-A TST-0001 gizli not")])
            return asil(istek)

        s.cekirdek.model = ModelKatmani({"muhakeme": [SahteModel(bir_kez_durur, "senaryo")],
                                         "siniflandirma": [SahteModel(asil, "senaryo")]})
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        isci = s.cekirdek.isci()
        isci.bir_kez()
        depo = s.cekirdek.depo
        tid = depo.q1("SELECT id FROM tasks")["id"]
        self.assertEqual(depo.gorev(tid)["status"], D.STUCK)
        y = s.cekirdek.durmalari_isle(isci.depo)                 # işçi iş parçacığının yaptığı: dakikalık turu beklemez
        self.assertEqual([(x["eylem"], x["sonuc"]) for x in y], [("surdur", "yapildi")])
        self.calis(s)
        self.assertEqual(depo.gorev(tid)["status"], D.COMPLETED)
        s.tur()
        self.assertTrue(s.panel_adimi(), self.gunluk)
        denetim = [o for o in self.panel.olaylar.values() if o["tur"] == "denetim"]
        self.assertEqual(denetim[0]["veri"]["sonuc"], "takildi")
        self.assertIn({"kod": "durma_model_durdu", "sayi": 1}, denetim[0]["veri"]["bulgular"])
        tetik = [o for o in self.panel.olaylar.values() if o["tur"] == "tetik"]
        self.assertEqual((tetik[0]["veri"]["eylem"], tetik[0]["veri"]["sonuc"]), ("surdur", "yapildi"))
        ham = json.dumps(list(self.panel.olaylar.values()), ensure_ascii=False)
        for yasak in ("gizli not", "ORNEK-A", "TST-0001", "durum_bildir_aciklama"):
            self.assertNotIn(yasak, ham)


class Komutlar(Taban):
    def test_kalp_cevabindaki_komut_bir_kez_uygulanir_sonucu_bildirilir(self):
        s = self.servis()
        kid = str(uuid.uuid4())
        self.panel.komut_kuyrugu.append({"id": kid, "ad": "ofis_durdur", "gorev": None})
        self.assertTrue(s.panel_adimi())
        self.assertTrue(s.cekirdek.depo.ofis_durdu())

        s.tur()   # komut kaydı olaya döner, durum değişikliği kalp ister
        komut = next(v for t, v in self.kapi.olaylar if t == "komut")
        self.assertEqual(komut["veri"], {"id": kid, "ad": "ofis_durdur", "ok": True,
                                         "sonuc": "ofis durduruldu: yeni adım başlamaz, programa yazılmaz", "kaynak": "kalp"})
        self.assertTrue(s.panel_adimi())
        self.assertEqual(self.panel.olaylar["c:" + kid]["veri"]["ok"], True)
        self.assertEqual(self.panel.komut_kuyrugu, [], "sonucu gelen komut yeniden iletilmez")
        self.assertEqual(self.panel.kalpler[-1]["durum"]["personel"], "durduruldu")

        # durdurulmuş ofis iş kabul eder ama başlatmaz
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.calis(s)
        self.assertEqual(self.fisler(s), [])

        # aynı komut kapıdan bir kez daha gelirse yeniden uygulanmaz, ilk sonuç döner
        self.assertEqual(self.kapi.komut_ver(kid, "ofis_durdur"), (True, "ofis durduruldu: yeni adım başlamaz, programa yazılmaz"))
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM office_commands")["c"], 1)

        ok, _ = self.kapi.komut_ver(str(uuid.uuid4()), "ofis_devam")
        self.assertTrue(ok)
        self.calis(s)
        self.assertEqual(len(self.fisler(s)), 1)

    def test_gorev_komutlari_ve_bilinmeyen_komut(self):
        s = self.servis()
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        tid = s.cekirdek.depo.q1("SELECT id FROM tasks")["id"]
        self.assertEqual(self.kapi.komut_ver(str(uuid.uuid4()), "gorev_iptal", tid), (True, "görev iptal edildi"))
        self.calis(s)
        self.assertEqual(self.fisler(s), [], "iptal edilen iş programa yazmaz")
        self.assertEqual(self.kapi.komut_ver(str(uuid.uuid4()), "her_seyi_sil"), (False, "bilinmeyen komut"))
        s.tur()
        s.panel_adimi()
        sonuclar = {o["veri"]["ad"]: o["veri"]["ok"] for o in self.panel.olaylar.values() if o["tur"] == "komut"}
        self.assertEqual(sonuclar, {"gorev_iptal": True, "her_seyi_sil": False})

    def test_tani_komutu_ozet_gonderir_icerik_gondermez(self):
        s = self.servis()
        ok, sonuc = self.kapi.komut_ver(str(uuid.uuid4()), "tani")
        self.assertTrue(ok)
        self.assertIn("tanı tamam", sonuc)
        s.tur()
        s.panel_adimi()
        ozet = next(o for o in self.panel.olaylar.values() if o["tur"] == "tani")["veri"]["ozet"]
        self.assertIn("toplam", ozet)
        self.assertNotIn("bilgisayar", ozet, "bilgisayar adı merkeze gitmez")
        for v in ozet.values():
            self.assertTrue(v is None or isinstance(v, (bool, int, float)) or (isinstance(v, str) and len(v) <= 24), v)


class PanelSorunlari(Taban):
    def test_panel_yokken_kuyruk_birikir_donunce_bir_kez_gider(self):
        s = self.servis()
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.calis(s)
        s.tur()
        self.panel.bozuk = 50
        self.assertFalse(s.panel_adimi())
        self.assertEqual(s.panel_durumu["hata"], SUNUCU)
        self.assertGreater(s.sdb.mesaj_sayisi(), 0)
        self.assertGreater(s.sdb.olay_sayisi(), 0)
        self.panel.bozuk = 0
        self.assertTrue(s.panel_adimi(), self.gunluk)
        self.assertEqual((s.sdb.mesaj_sayisi(), s.sdb.olay_sayisi()), (0, 0))
        self.assertEqual(len(self.panel.mesajlar), 3)
        self.assertIn("[panel] bağlantı yeniden kuruldu", self.gunluk)

    def test_reddedilen_olay_ve_satir_kuyrugu_tikamaz(self):
        s = self.servis()
        s.uretici.ekle("c:bozuk", "komut", {"id": "uuid-degil", "ad": "tani", "ok": True, "sonuc": ""})
        s.uretici.ekle("t:1", "tani", {"ozet": {"toplam": 1}})
        s.sdb.mesaj_ekle("gecersiz anahtar!", "giden", "sonuc", None, "metin")
        s.sdb.mesaj_ekle("gecerli", "giden", "sonuc", None, "metin")
        self.assertTrue(s.panel_adimi(), self.gunluk)
        self.assertEqual((s.sdb.mesaj_sayisi(), s.sdb.olay_sayisi()), (0, 0))
        self.assertIn("t:1", self.panel.olaylar)
        self.assertNotIn("c:bozuk", self.panel.olaylar)
        self.assertEqual(list(self.panel.mesajlar), ["gecerli"])
        self.assertTrue(any("olay reddedildi" in x for x in self.gunluk))
        self.assertTrue(any("sohbet satırı reddedildi" in x for x in self.gunluk))

    def test_saati_kaymis_bilgisayar_imzayi_duzeltir(self):
        self.panel.saat_kaymasi = 5000.0
        s = self.servis()
        self.assertTrue(s.panel_adimi(), self.gunluk)
        self.assertEqual(len(self.panel.kalpler), 1)
        self.assertAlmostEqual(s.panel.saat_farki, 5000.0, delta=5.0)

    def test_iptal_edilen_cihaz_ofisi_kalici_durdurur(self):
        s = self.servis()
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.panel.nesil, self.panel.nesil_min = 2, 2     # sahip cihazı iptal etti ya da başka bilgisayar eşleşti
        self.assertFalse(s.panel_adimi())
        self.assertEqual(s.panel_durumu["hata"], IPTAL)
        self.assertTrue(s.cekirdek.depo.ofis_durdu())
        self.assertEqual(s.cekirdek.depo.ofis_durumu("iptal"), "1")
        self.calis(s)
        self.assertEqual(self.fisler(s), [], "iptal edilen cihaz programa yazmaz")
        self.assertTrue(any("İPTAL EDİLDİ" in x for x in self.gunluk))
        # servis yeniden başlasa da durdurma sürer
        s2 = S.Servis(self.dizin, log=self.gunluk.append, model=self.senaryo.katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(s2.birak)
        self.assertEqual(s2.durum()["personel"], "durduruldu")

    def test_kimlik_reddi_ofisi_durdurmaz(self):
        s = self.servis()
        s.panel.anahtar = "f" * 64   # bozuk anahtar: iptal değil, kimlik hatası
        self.assertFalse(s.panel_adimi())
        self.assertEqual(s.panel_durumu["hata"], "kimlik")
        self.assertFalse(s.cekirdek.depo.ofis_durdu())

    def test_olaylar_toplu_gider_her_adimda_istek_atilmaz(self):
        s = self.servis()
        self.assertTrue(s.panel_adimi())                    # açılış kalbi
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        s._olay_son = time.time()
        tid = s.cekirdek.depo.q1("SELECT id FROM tasks")["id"]
        s.cekirdek.isci().sahiplen()                        # görev RUNNING: süren iş
        s.tur()
        self.assertGreater(s.sdb.olay_sayisi(), 0)
        once = self.panel.istek_sayisi["olaylar"]
        self.assertTrue(s.panel_adimi())
        self.assertEqual(self.panel.istek_sayisi["olaylar"], once, "süren işin olayları aralık dolmadan gönderilmez")
        s.cekirdek.depo.durum_yaz(tid, D.STUCK, "model hatası")
        s.tur()                                             # iş durdu: bekletilmez
        self.assertTrue(s.panel_adimi())
        self.assertEqual(self.panel.istek_sayisi["olaylar"], once + 1)
        self.assertEqual(s.sdb.olay_sayisi(), 0)


class WhatsAppKanali(Taban):
    def kopru_klasoru(self) -> str:
        import tempfile
        k = tempfile.mkdtemp(prefix="kaos-kopru-test-")
        for alt in ("agent-inbox", "agent-outbox", "agent-processed"):
            os.makedirs(os.path.join(k, alt))
        with open(os.path.join(k, "status.json"), "w", encoding="utf-8") as f:
            json.dump({"state": "ready", "updated_at": time.time()}, f)
        return k

    def gelen_yaz(self, kopru: str, kimlik: str, telefon: str, metin: str, chat: str | None = None) -> None:
        ad = f"{int(time.time() * 1000)}-{kimlik}.json"
        with open(os.path.join(kopru, "agent-inbox", ad), "w", encoding="utf-8") as f:
            json.dump({"id": kimlik, "phone": telefon, "chat_id": chat or f"{telefon}@s.whatsapp.net", "body": metin,
                       "received_at": time.time() + 1}, f)

    def test_whatsapp_isi_kopru_klasorunden_gelir_cevap_klasore_gider(self):
        kopru = self.kopru_klasoru()
        s = self.servis(whatsapp={"acik": True, "dizin": kopru, "yetkililer": [YETKILI_WA]})
        self.gelen_yaz(kopru, "wa1", "900000000001", "TST-0001 numaralı faturayı işle")
        self.gelen_yaz(kopru, "wa2", "900000000002", "TST-0002 numaralı faturayı işle")              # yetkisiz numara
        self.gelen_yaz(kopru, "wa3", "900000000001", "TST-0003 numaralı faturayı işle", "12345@g.us")  # grup
        self.assertEqual(s.kopru_turu(), 2, "grup mesajı hiç işlenmez; yetkisiz mesaj kapıda reddedilir")
        self.assertEqual(s.kopru_turu(), 0, "aynı dosya ikinci kez işlenmez")
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 1)
        self.calis(s)
        s.tur()

        giden = sorted(os.listdir(os.path.join(kopru, "agent-outbox")))
        self.assertEqual(len(giden), 2, "kabul ve sonuç")
        with open(os.path.join(kopru, "agent-outbox", giden[0]), encoding="utf-8") as f:
            g = json.load(f)
        self.assertEqual(g["phone"], "900000000001")
        self.assertEqual(g["chat_id"], "900000000001@s.whatsapp.net")
        self.assertTrue(g["body"])
        self.assertEqual(self.kapi.soylenen, [], "WhatsApp işinin mesajı panel sohbetine düşmez")
        s.panel_adimi()
        self.assertEqual(self.panel.mesajlar, {}, "WhatsApp sohbet metni merkeze gitmez")
        self.assertEqual(self.panel.kalpler[-1]["durum"]["whatsapp"], "hazir")
        self.assertIn("gorev", self.panel.turler(), "işin durumu (içeriksiz) panelde görünür")

    def test_baglayici_kapaliyken_whatsapp_mesaji_kuyrukta_kalir_uydurma_teslim_yok(self):
        s = self.servis(whatsapp={"acik": False, "dizin": "", "yetkililer": []}, yetkililer=["panel", YETKILI_WA])
        s.cekirdek.kapi.gelen("wa:elle", YETKILI_WA, "TST-0001 numaralı faturayı işle", channel="whatsapp")
        for _ in range(3):
            s._outbox_sonra = 0.0
            s.tur()
        satirlar = s.cekirdek.depo.q("SELECT state, tries FROM outbox")
        self.assertEqual([r["state"] for r in satirlar], ["kuyrukta"])
        self.assertEqual(satirlar[0]["tries"], 3)
        self.assertGreater(s._outbox_bekle, 1.0, "kapalı kanala her saniye yeniden denenmez")
        self.assertEqual(s.sayilar()["outbox_bekleyen"], 1)


class Yasam(Taban):
    def test_kapat_dosyasi_servisi_duzgunce_kapatir_kilit_duser(self):
        s = self.servis()
        ayar = OfisAyari.oku(self.dizin)
        self.assertFalse(S.calisiyor_mu(ayar))
        t = threading.Thread(target=s.calistir, daemon=True)
        t.start()
        self.assertTrue(bekle(lambda: len(self.panel.kalpler) >= 1), self.gunluk)
        self.assertTrue(S.calisiyor_mu(ayar))
        ikinci = S.Servis(self.dizin, log=self.gunluk.append, model=self.senaryo.katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(ikinci.birak)
        with self.assertRaises(BaskaSurecCalisiyor):   # ikinci kopya aynı veri klasöründe başlamaz
            ikinci.calistir()
        self.kapi = s.kapi   # sahte kapı kaydı ikinci nesneye kaymasın
        mid = str(uuid.uuid4())
        self.kapi.mesaj_ver(mid, "TST-0001 numaralı faturayı işle")
        self.assertTrue(bekle(lambda: any(x["tur"] == "sonuc" for x in self.panel.mesajlar.values()), 20), self.gunluk)
        with open(os.path.join(self.dizin, S.KAPAT_DOSYASI), "w") as f:
            f.write("x")
        t.join(20)
        self.assertFalse(t.is_alive(), "servis kapanmalıydı")
        self.assertFalse(S.calisiyor_mu(ayar), "süreç kilidi bırakılmalı")
        self.assertFalse(os.path.exists(os.path.join(self.dizin, S.KAPAT_DOSYASI)))
        self.assertIn("[servis] kapandı", self.gunluk)

    def test_yurutucu_kipinde_masaustu_araci_kullanici_oturumunda_calisir(self):
        s = self.servis(masaustu={"kip": "yurutucu"}, eklentiler={"sistem": {}, "deneme_defteri": {"masaustu": True}})
        self.assertIsNotNone(s.ysunucu)
        ayar = OfisAyari.oku(self.dizin)
        t = threading.Thread(target=s.calistir, daemon=True)
        t.start()
        self.assertTrue(bekle(lambda: S.yurutucu_bilgisi(self.dizin) is not None), self.gunluk)
        self.assertEqual(s.durum()["masaustu"], "yok", "yürütücü bağlanmadan masaüstü var denmez")

        # Yürütücü olmadan verilen iş programa yazamaz, sahte başarı da üretmez.
        self.kapi.mesaj_ver(str(uuid.uuid4()), "TST-0001 numaralı faturayı işle")
        self.assertTrue(bekle(lambda: s._depo().q1("SELECT status FROM tasks")["status"] == D.WAITING_EXTERNAL, 20), self.gunluk)
        self.assertEqual(s._depo().q1("SELECT COUNT(*) c FROM side_effects WHERE state='dogrulandi'")["c"], 0)
        self.assertEqual(s._depo().q1("SELECT wait_kind FROM tasks")["wait_kind"], D.BEKLEME_MASAUSTU)
        cagri = self.senaryo.cagri_sayisi
        time.sleep(2.5)
        self.assertEqual(self.senaryo.cagri_sayisi, cagri, "oturum yokken model çağrısı harcanmaz")

        # Kullanıcı oturumundaki yürütücü: aynı eklentiyi kendi tarafında yükler ve servise bağlanır.
        anahtar, port = S.yurutucu_bilgisi(self.dizin)
        _, ek = S.eklentileri_yukle(ayar, ayar.cekirdek_ayari(), lambda _m: None)
        from kaos_cekirdek import AracKaydi
        kayit = AracKaydi([a for a in ek.araclar if a.masaustu], [k for k in ek.kaynaklar if k.masaustu])
        y = Yurutucu(kayit, ("127.0.0.1", port), anahtar, os.path.join(self.dizin, "yurutucu-test.db"),
                     kilit_algila=lambda: False, log=lambda _m: None).baslat()
        self.addCleanup(y.durdur)
        self.assertTrue(bekle(lambda: s.durum()["masaustu"] == "var"), self.gunluk)

        # Kimse "devam" demeden: oturum gelince iş kendiliğinden kaldığı yerden sürer.
        tid = s._depo().q1("SELECT id FROM tasks")["id"]
        self.assertTrue(bekle(lambda: s._depo().gorev(tid)["status"] == D.COMPLETED, 30),
                        (s._depo().gorev(tid)["status"], s._depo().gorev(tid)["last_note"], self.gunluk))
        fisler = kayit.araclar["deneme_fis_listesi"].yurut({})["fisler"]
        self.assertEqual([f["belge_no"] for f in fisler], ["TST-0001"])
        self.assertTrue(y.bosta())

        with open(os.path.join(self.dizin, S.KAPAT_DOSYASI), "w") as f:
            f.write("x")
        t.join(20)
        self.assertFalse(t.is_alive())


class MasaustuSelami(Taban):
    def klasor(self) -> str:
        import tempfile
        return tempfile.mkdtemp(prefix="kaos-selam-")

    def test_deneme_ofisinde_ilk_panel_turunda_bir_kez_yazilir(self):
        s = self.servis(deneme_ofisi=True)
        s.selam_klasoru = k = self.klasor()
        yol = os.path.join(k, selam.DOSYA_ADI)
        self.assertTrue(s.panel_adimi(), self.gunluk)
        with open(yol, encoding="utf-8-sig") as f:
            icerik = f.read()
        self.assertTrue(icerik.startswith(selam.ISARET))
        self.assertIn("Örnek Ofis (test)", icerik)
        self.assertIn("[selam] masaüstüne bırakıldı: KAOS-Merhaba.txt", self.gunluk)
        os.remove(yol)
        self.assertTrue(s.panel_adimi())
        self.assertFalse(os.path.exists(yol), "aynı çalışmada ikinci kez yazılmaz")

    def test_panel_yokken_yazilmaz_baglaninca_yazilir(self):
        s = self.servis(deneme_ofisi=True)
        s.selam_klasoru = k = self.klasor()
        self.panel.bozuk = 50
        self.assertFalse(s.panel_adimi())
        self.assertEqual(os.listdir(k), [])
        self.panel.bozuk = 0
        self.assertTrue(s.panel_adimi(), self.gunluk)
        self.assertEqual(os.listdir(k), [selam.DOSYA_ADI])

    def test_gercek_ofiste_varsayilan_kapali_ayarla_acilir(self):
        s = self.servis()
        s.selam_klasoru = k = self.klasor()
        self.assertTrue(s.panel_adimi())
        self.assertEqual(os.listdir(k), [])
        s2 = self.servis(masaustu_selam=True)
        s2.selam_klasoru = k2 = self.klasor()
        self.assertTrue(s2.panel_adimi())
        self.assertEqual(os.listdir(k2), [selam.DOSYA_ADI])

    def test_deneme_ofisinde_ayarla_kapatilir(self):
        s = self.servis(deneme_ofisi=True, masaustu_selam=False)
        s.selam_klasoru = k = self.klasor()
        self.assertTrue(s.panel_adimi())
        self.assertEqual(os.listdir(k), [])

    def test_kullanicinin_ayni_adli_dosyasina_dokunulmaz(self):
        s = self.servis(deneme_ofisi=True)
        s.selam_klasoru = k = self.klasor()
        yol = os.path.join(k, selam.DOSYA_ADI)
        with open(yol, "w", encoding="utf-8") as f:
            f.write("kullanıcının kendi notu\n")
        self.assertTrue(s.panel_adimi(), "selam yazılamasa da panel turu başarılı")
        with open(yol, encoding="utf-8") as f:
            self.assertEqual(f.read(), "kullanıcının kendi notu\n")
        self.assertTrue(any(g.startswith("[selam] bırakılmadı: masaüstünde aynı adlı") for g in self.gunluk))

    def test_kendi_eski_dosyasinin_ustune_yazar(self):
        k = self.klasor()
        selam.birak("eski", k)
        yol = selam.birak("yeni", k)
        with open(yol, encoding="utf-8-sig") as f:
            self.assertIn("(yeni)", f.read())
        self.assertEqual(os.listdir(k), [selam.DOSYA_ADI], "geçici dosya kalmaz")

    def test_klasor_yoksa_acik_hata(self):
        with self.assertRaises(selam.SelamHatasi):
            selam.birak("x", os.path.join(self.klasor(), "yok"))


if __name__ == "__main__":
    unittest.main()
