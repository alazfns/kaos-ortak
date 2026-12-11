"""Not Defteri deneme aracı ve deneme ofisi.

Gerçek Not Defteri BURADA AÇILMAZ ve hiçbir gerçek pencereye dokunulmaz: masaüstü, pencereleri bir sözlükte tutan sahte
bir nesnedir. Gerçek deneme temiz bir yan bilgisayarda yapılır (ofis/README.md).

Sınananlar: araç yalnız kendi dosyasını yazar/okur; pencereyi yalnız başlıktaki kendi dosya adından tanır; Windows 11'in geri
açtığı başka sekmelere/pencerelere dokunmaz; doğrulama tutmazsa hiçbir şey yapmadan hata verir; deneme ofisi işareti
panelden eşleşmeyle iner ve yalnız bu aracı + ortak kuralları açar; yetkisiz gönderen, ofis_durdur ve yalnız izle aracı
durdurur; araç girdisi/çıktısı merkeze gitmez.
"""
from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
import uuid

from yardimci import SahteKapi, SahtePanel, bekle, ofis_kur

from kaos_cekirdek import ModelKatmani, SahteModel
from kaos_cekirdek import depo as D
from kaos_cekirdek.araclar import AracHatasi, Engellendi
from kaos_cekirdek.model import GECICI, Cevap, ModelHatasi, cagri

from kaos_ofis import eklenti
from kaos_ofis import servis as S
from kaos_ofis.ayarlar import DENEME_IS_TANIMI, ORTAK_KURALLAR, OfisAyari
from test_komut_satiri import kos

EKLENTI_DIZINI = os.path.join(S.KURULUM_DIZINI, "eklentiler")
EKLENTI_YOLU = os.path.join(EKLENTI_DIZINI, "not_defteri.py")
SIR_BASLIGI = ".env - Not Defteri"            # kullanıcının açık bıraktığı (örnek) gizli sekme
SIR_ICERIK = "ORNEK_ANAHTAR=bunu-kimse-gormemeli"


def modul():
    spec = importlib.util.spec_from_file_location(f"nd_test_{uuid.uuid4().hex[:6]}", EKLENTI_YOLU)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class SahteMasaustu:
    """Not Defteri pencerelerinin taklidi: hwnd -> başlık. İçerik API'si YOKTUR (araç içeriğe dokunmamalı).

    davranis:
      yeni_pencere  : dosya yeni, tek belgeli (klasik) bir pencerede açılır
      yeni_sekmeli  : dosya yeni bir sekmeli pencerede açılır (Win11; geri açılmış başka sekmeler olabilir)
      mevcut_sekme  : dosya var olan bir pencerede yeni sekme olarak açılır (o pencerenin başlığı bizim dosyaya döner)
      hic           : hiçbir pencere belirmez
      baska_baslik  : yeni pencere belirir ama başlığı bizim dosyayı göstermez (ör. geri yüklenen oturum)
    """

    def __init__(self, davranis="yeni_pencere", uzantili=True):
        self.davranis, self.uzantili = davranis, uzantili
        self.p: dict[int, str] = {}
        self.klasik: set[int] = set()
        self.cagrilar: list[tuple] = []
        self.kapanir = True
        self._n = 100

    def ekle(self, baslik: str, klasik=False) -> int:
        self._n += 1
        self.p[self._n] = baslik
        if klasik:
            self.klasik.add(self._n)
        return self._n

    def baslat(self, yol: str) -> None:
        self.cagrilar.append(("baslat", yol))
        ad = os.path.basename(yol)
        baslik = (ad if self.uzantili else ad[:-4]) + " - Not Defteri"
        if self.davranis == "yeni_pencere":
            self.ekle(baslik, klasik=True)
        elif self.davranis == "yeni_sekmeli":
            self.ekle(baslik, klasik=False)
        elif self.davranis == "mevcut_sekme":
            h = next(iter(self.p))
            self.p[h] = baslik
        elif self.davranis == "baska_baslik":
            self.ekle("Adsız - Not Defteri", klasik=True)

    def pencereler(self):
        self.cagrilar.append(("pencereler",))
        return list(self.p)

    def baslik(self, h):
        return self.p.get(h, "")

    def var_mi(self, h):
        return h in self.p

    def klasik_mi(self, h):
        return h in self.klasik

    def kapat(self, h):
        self.cagrilar.append(("kapat", h))
        if self.kapanir:
            self.p.pop(h, None)

    def kapatilan(self):
        return [c[1] for c in self.cagrilar if c[0] == "kapat"]


# =========================================================================== araç (doğrudan)
class Arac(unittest.TestCase):
    def kur(self, masaustu, veri=None):
        self.veri = veri or tempfile.mkdtemp(prefix="kaos-nd-")
        self.m = modul()
        r = self.m.kur_({"veri_dizini": self.veri}, masaustu, pencere_bekle_sn=0.3)
        return {a.ad: a for a in r["araclar"]}

    def test_sozlesmeye_uyar_eklenti_denetle_gecer(self):
        veri = tempfile.mkdtemp(prefix="kaos-nd-")
        e = eklenti.yukle({"not_defteri": {}}, [EKLENTI_DIZINI], {"veri_dizini": veri, "calisma_klasoru": veri, "log": print},
                          log=lambda _m: None)
        self.assertEqual((e.hatalar, e.uyarilar), ([], []))
        ad = {a.ad: a for a in e.araclar}
        self.assertEqual({k: a.yan_etki for k, a in ad.items()},
                         {"not_defteri_yaz": "yazma", "not_defteri_oku": "okuma", "not_defteri_kapat": "yazma"})
        self.assertTrue(all(a.masaustu and a.kaynak == "not_defteri" for a in ad.values()))
        kod, cikti, _ = kos("eklenti-denetle", EKLENTI_YOLU)
        self.assertEqual(kod, 0, cikti)
        self.assertIn("Tanım sözleşmeye uyuyor: 3 araç, 1 kaynak", cikti)

    def test_yalniz_kendi_dosyasina_yazar_pencereyi_dosya_adindan_dogrular(self):
        ms = SahteMasaustu()
        sir = ms.ekle(SIR_BASLIGI)                       # kullanıcının açık penceresi
        a = self.kur(ms)
        metin = "Merhaba\nikinci satır çğış"
        r = a["not_defteri_yaz"].yurut({"metin": metin})
        self.assertTrue(r["pencere_dogrulandi"])
        self.assertRegex(r["dosya"], r"^KAOS-deneme-[0-9a-f]{12}\.txt$")
        yol = os.path.join(self.veri, "deneme", r["dosya"])
        self.assertEqual(ms.cagrilar[1], ("baslat", yol), "notepad.exe yalnız kendi dosyasının yoluyla başlatılır")
        with open(yol, encoding="utf-8") as f:
            self.assertEqual(f.read(), metin)
        self.assertEqual(a["not_defteri_yaz"].geri_oku({"metin": metin}, r)["geri_okundu"], True)
        self.assertIsNone(a["not_defteri_yaz"].geri_oku({"metin": "başka"}, r))
        o = a["not_defteri_oku"].yurut({})
        self.assertEqual((o["metin"], o["dosya"]), (metin, r["dosya"]))
        self.assertEqual(ms.p[sir], SIR_BASLIGI, "kullanıcının penceresine dokunulmadı")
        self.assertEqual(ms.kapatilan(), [])
        self.assertNotIn(".env", json.dumps([r, o], ensure_ascii=False))
        # uzantılar gizliyken (klasik Not Defteri başlığı uzantısız) de tanır
        ms2 = SahteMasaustu(uzantili=False)
        self.assertTrue(self.kur(ms2)["not_defteri_yaz"].yurut({"metin": "x"})["pencere_dogrulandi"])

    def test_win11_oturum_geri_yuklemesi_sir_sekmesini_ne_okur_ne_kapatir(self):
        # Olayın tekrarı: Not Defteri dosyamızı, kullanıcının .env sekmesinin bulunduğu var olan pencerede yeni sekme açar.
        ms = SahteMasaustu(davranis="mevcut_sekme")
        h = ms.ekle(SIR_BASLIGI)
        a = self.kur(ms)
        r = a["not_defteri_yaz"].yurut({"metin": "deneme"})
        o = a["not_defteri_oku"].yurut({})
        self.assertEqual(o["metin"], "deneme", "okuma ekrandan değil kendi dosyasından")
        self.assertNotIn(SIR_ICERIK, json.dumps([r, o]))
        with self.assertRaises(Engellendi) as hata:
            a["not_defteri_kapat"].yurut({})
        self.assertIn("yeni bir pencere değil", str(hata.exception))
        self.assertIn(h, ms.p, "kullanıcının penceresi kapatılmadı")
        self.assertEqual(ms.kapatilan(), [])

    def test_dogrulama_tutmazsa_hicbir_seye_dokunmadan_hata(self):
        for davranis in ("hic", "baska_baslik"):
            ms = SahteMasaustu(davranis=davranis)
            sir = ms.ekle(SIR_BASLIGI, klasik=True)
            a = self.kur(ms)
            with self.assertRaises(Engellendi, msg=davranis) as hata:
                a["not_defteri_yaz"].yurut({"metin": "deneme"})
            self.assertIn("doğrulanamadı", str(hata.exception))
            self.assertEqual(ms.kapatilan(), [], davranis)
            self.assertEqual(a["not_defteri_kapat"].yurut({}), {"kapandi": True, "pencere_vardi": False})
            self.assertEqual(ms.kapatilan(), [], "doğrulanmamış pencere kapatılmaz")
            self.assertIn(sir, ms.p)

    def test_kapat_yalniz_yeni_klasik_degismemis_kendi_penceresini_kapatir(self):
        ms = SahteMasaustu()
        ms.ekle(SIR_BASLIGI, klasik=True)
        a = self.kur(ms)
        a["not_defteri_yaz"].yurut({"metin": "deneme"})
        bizim = max(ms.p)
        # kullanıcı metni değiştirdi: başlık '*' ile başlar
        ms.p[bizim] = "*" + ms.p[bizim]
        with self.assertRaises(Engellendi):
            a["not_defteri_kapat"].yurut({})
        ms.p[bizim] = ms.p[bizim][1:]
        # pencere başka belge gösteriyor
        eski = ms.p[bizim]
        ms.p[bizim] = "notlar.txt - Not Defteri"
        with self.assertRaises(Engellendi):
            a["not_defteri_kapat"].yurut({})
        ms.p[bizim] = eski
        self.assertEqual(ms.kapatilan(), [])
        self.assertEqual(a["not_defteri_kapat"].yurut({}), {"kapandi": True, "pencere_vardi": True})
        self.assertEqual(ms.kapatilan(), [bizim], "yalnız kendi penceresi")
        self.assertEqual(a["not_defteri_kapat"].geri_oku({}, None), {"kapandi": True})

    def test_sekmeli_pencere_kapatilmaz(self):
        ms = SahteMasaustu(davranis="yeni_sekmeli")
        a = self.kur(ms)
        a["not_defteri_yaz"].yurut({"metin": "deneme"})
        with self.assertRaises(Engellendi) as hata:
            a["not_defteri_kapat"].yurut({})
        self.assertIn("sekmeli", str(hata.exception))
        self.assertEqual(ms.kapatilan(), [])

    def test_metin_denetimi_ve_uzunluk_siniri_masaustune_dokunmadan(self):
        ms = SahteMasaustu()
        a = self.kur(ms)
        for kotu in ({"metin": ""}, {"metin": "   "}, {"metin": "a" * 2001}, {}, {"metin": 5}, {"metin": "a\x00b"}):
            with self.assertRaises(Engellendi, msg=str(kotu)[:30]):
                a["not_defteri_yaz"].yurut(kotu)
        self.assertEqual(ms.cagrilar, [], "geçersiz girdide masaüstüne hiç bakılmaz")
        self.assertTrue(a["not_defteri_yaz"].yurut({"metin": "a" * 2000})["pencere_dogrulandi"])

    def test_durum_dosyasi_degistirilse_de_disaridaki_dosya_okunmaz(self):
        veri = tempfile.mkdtemp(prefix="kaos-nd-")
        with open(os.path.join(veri, ".env"), "w", encoding="utf-8") as f:
            f.write(SIR_ICERIK)
        os.makedirs(os.path.join(veri, "deneme"))
        for sahte_ad in ("../.env", "..\\.env", ".env", "KAOS-deneme-zzzzzzzzzzzz.txt", "KAOS-deneme-0123456789ab.txt/../../.env"):
            with open(os.path.join(veri, "deneme", "durum.json"), "w", encoding="utf-8") as f:
                json.dump({"dosya": sahte_ad, "hwnd": 1, "yeni": True}, f)
            a = self.kur(SahteMasaustu(), veri=veri)
            with self.assertRaises(AracHatasi, msg=sahte_ad) as h:
                a["not_defteri_oku"].yurut({})
            self.assertNotIn(SIR_ICERIK, str(h.exception))

    def test_ara_ayni_metin_ekrandaysa_yeniden_acmaz(self):
        ms = SahteMasaustu()
        a = self.kur(ms)
        self.assertIsNone(a["not_defteri_yaz"].ara({"metin": "x"}), "dosya yokken kayıt yok")
        a["not_defteri_yaz"].yurut({"metin": "x"})
        self.assertIsNotNone(a["not_defteri_yaz"].ara({"metin": "x"}))
        self.assertIsNone(a["not_defteri_yaz"].ara({"metin": "y"}))


# =========================================================================== deneme ofisi (servis)
class NotSenaryosu:
    """Model taklidi: 'not defteri' içeren mesaj iştir; muhakeme not_defteri_yaz çağırır, kanıt gelince bitirir."""

    def __init__(self, metin="KAOS deneme yazısı"):
        self.metin = metin
        self.istekler = []
        self.sohbet_hatasi = False

    def __call__(self, istek):
        self.istekler.append(istek)
        if istek.profil == "siniflandirma":
            gelen = istek.mesaj.split("Gelen mesaj:\n", 1)[-1].split("\nEk sayısı", 1)[0]
            soru = gelen.rstrip().endswith("?")
            return Cevap(cagrilar=[cagri("sinif", tur="sohbet" if soru else "is")])
        if not istek.araclar:          # panel sohbeti: araçsız tek tur
            if self.sohbet_hatasi:
                raise ModelHatasi(GECICI, "geçit kapalı")
            return Cevap(metin="Buradayım; Not Defteri aracım hazır.")
        satir = next((s for s in istek.mesaj.splitlines() if s.startswith("- n1 [")), "")
        if "kanıt var" in satir:
            return Cevap(cagrilar=[cagri("kalem_sinifla", kalem="n1", sinif=5, dayanak="dosyadan geri okundu"),
                                   cagri("bitir", ozet="Not Defteri'ne yazıldı.")])
        if "sınıf 4" in satir:
            return Cevap(cagrilar=[cagri("bitir", ozet="Yalnız izle: yazılmadı.")])
        return Cevap(cagrilar=[cagri("kalem_ekle", kalem="n1", baslik="Not Defteri'ne yaz", tur="yazma"),
                               cagri("not_defteri_yaz", kalem="n1", metin=self.metin)])

    def katman(self) -> ModelKatmani:
        return ModelKatmani({"muhakeme": [SahteModel(self, "senaryo")], "siniflandirma": [SahteModel(self, "senaryo")]})


class DenemeOfisi(unittest.TestCase):
    def setUp(self):
        self.panel = SahtePanel()
        self.addCleanup(self.panel.kapat)

    def esle(self, deneme: bool, dizin: str | None = None) -> str:
        d = dizin or tempfile.mkdtemp(prefix="kaos-ofis-test-")
        self.panel.deneme = deneme
        self.panel.kod = "ABCD-EFGH"
        kod, _, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)
        self.assertEqual(kod, 0, hata)
        return d

    def servis(self, dizin: str, senaryo=None, **ek) -> S.Servis:
        if ek:
            a = OfisAyari.oku(dizin)
            for k, v in ek.items():
                setattr(a, k, v)
            a.yaz()
        self.senaryo = senaryo or NotSenaryosu()
        s = S.Servis(dizin, log=lambda _m: None, model=self.senaryo.katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(s.birak)
        s.masaustu = lambda: (True, "test")       # gerçek oturum durumuna bakılmasın
        self.kapi = SahteKapi.son
        self.kapi.bagli.set()
        s.tur()
        if "not_defteri_yaz" in s.cekirdek.araclar.araclar:
            self.ms = SahteMasaustu()
            s.cekirdek.araclar.get("not_defteri_yaz").yurut.durum.masaustu = self.ms
        return s

    def calis(self, s: S.Servis, n: int = 10) -> None:
        isci = s.cekirdek.isci()
        for _ in range(n):
            if isci.bir_kez() is None:
                break

    def test_isaret_eslesmeyle_iner_ve_yalniz_bu_araci_ve_ortak_kurallari_acar(self):
        d = self.esle(deneme=True)
        a = OfisAyari.oku(d)
        self.assertTrue(a.deneme_ofisi)
        with open(a.ayar_yolu, encoding="utf-8") as f:
            self.assertTrue(json.load(f)["deneme_ofisi"], "işaret ofis.json'da görünür, denetlenebilir")
        self.assertNotIn("not_defteri", a.eklentiler, "ofis.json'un eklenti listesi elle düzenlenmez")
        s = self.servis(d)
        self.assertIn("not_defteri", s.eklentiler.yuklenen)
        self.assertEqual(set(s.eklentiler.yuklenen), {"sistem", "not_defteri"}, "başka hiçbir eklenti açılmaz")
        self.assertTrue(s.c_ayar.kural_surumu.startswith("ortak:"))
        self.assertIn("[DENK §5]", s.c_ayar.kurallar["genel"])
        self.assertEqual(s.c_ayar.ek_is_tanimi, DENEME_IS_TANIMI)
        satirlar = s.tani_calistir()
        self.assertTrue(any(x["ad"] == "deneme_ofisi" and x["deger"] is True for x in satirlar))

    def test_isaret_aktivasyon_kodlu_uzaktan_kurulum_yolundan_da_iner(self):
        """Uzaktan kurulum: eşleşme aktivasyon kodu ister ve bilgisayara kilitlenir; deneme işareti bu yoldan da gelir."""
        d = tempfile.mkdtemp(prefix="kaos-ofis-test-")
        self.panel.deneme, self.panel.kod, self.panel.aktivasyon = True, "ABCD-EFGH", "482913"
        self.assertEqual(kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)[0], 3,
                         "kodsuz eşleşmez (aktivasyon gerekli)")
        self.assertFalse(os.path.exists(os.path.join(d, "ofis.json")) and OfisAyari.oku(d).deneme_ofisi)
        kod, cikti, hata = kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--aktivasyon", "482913",
                               "--dizin", d)
        self.assertEqual(kod, 0, hata)
        self.assertIn("DENEME OFİSİ", cikti)
        a = OfisAyari.oku(d)
        self.assertTrue(a.deneme_ofisi)
        self.assertIn("not_defteri", a.eklenti_listesi())
        self.assertTrue(a.kurallar()[1].startswith("ortak:"))

    def test_isaret_kalkinca_yeniden_eslesmede_kapanir_normal_ofis_etkilenmez(self):
        d = self.esle(deneme=True)
        self.esle(deneme=False, dizin=d)
        a = OfisAyari.oku(d)
        self.assertFalse(a.deneme_ofisi)
        self.assertEqual(a.eklenti_listesi(), {"sistem": {}})
        self.assertEqual(a.kurallar(), ("", ""), "normal ofiste dosya yoksa kural yok")
        self.assertEqual(a.cekirdek_ayari().ek_is_tanimi, "")
        # eski panel (alan yok) ya da 'true' olmayan değer: kapalı
        self.panel.deneme = "evet"
        self.panel.kod = "ABCD-EFGH"
        self.assertEqual(kos("esle", "--panel", self.panel.url, "--kod", "ABCD-EFGH", "--dizin", d)[0], 0)
        self.assertFalse(OfisAyari.oku(d).deneme_ofisi)

    def test_ofise_ozel_kural_dosyasi_once_gelir_yerel_kapatma_korunur(self):
        d = self.esle(deneme=True)
        with open(os.path.join(d, "kurallar.md"), "w", encoding="utf-8") as f:
            f.write("Ofise özel örnek kural.")
        a = OfisAyari.oku(d)
        self.assertEqual(a.kurallar(), ("Ofise özel örnek kural.", ""))
        a.eklentiler = {"sistem": {}, "not_defteri": {"kapali": True}}
        a.yaz()
        s = self.servis(d)
        self.assertNotIn("not_defteri", s.eklentiler.yuklenen)

    def test_ortak_kurallar_kaynakli_ve_musteriye_ozgu_bilgi_icermez(self):
        with open(ORTAK_KURALLAR, encoding="utf-8") as f:
            ham = f.read()
        d = json.loads(ham)
        maddeler = [s for s in d["genel"].splitlines() if s[:1].isdigit()]
        self.assertGreaterEqual(len(maddeler), 10)
        for m in maddeler:
            self.assertRegex(m, r"\[(DENK|LUCA) §\d+(, §\d+)*(; (DENK|LUCA) §\d+)*\]$", m)
        for yasak in ("DENK K.A.O.S", "Dijital Personel", "+90", "VKN:", "TCKN:", "@", "http"):
            self.assertNotIn(yasak, d["genel"])

    def test_panelden_mesaj_arac_cagrisina_kadar_ucuca_ve_merkeze_icerik_gitmez(self):
        d = self.esle(deneme=True)
        s = self.servis(d)
        sinif = [i for i in self.senaryo.istekler if i.profil == "siniflandirma"]
        mid = str(uuid.uuid4())
        self.kapi.mesaj_ver(mid, "Not defterini aç ve KAOS deneme yazısı yaz")
        self.assertEqual(self.kapi.durumlar, [(mid, "accepted")])
        sinif = [i for i in self.senaryo.istekler if i.profil == "siniflandirma"]
        self.assertIn(DENEME_IS_TANIMI, json.dumps(sinif[-1].araclar[0].sema, ensure_ascii=False),
                      "sınıflandırıcı Not Defteri isteğinin iş olduğunu bilir")
        self.calis(s)
        s.tur()
        tid = self.kapi.soylenen[0]["gorev"]
        self.assertEqual(s.cekirdek.depo.gorev(tid)["status"], D.COMPLETED)
        baslat = [c for c in self.ms.cagrilar if c[0] == "baslat"]
        self.assertEqual(len(baslat), 1)
        self.assertTrue(baslat[0][1].startswith(os.path.join(d, "deneme", "KAOS-deneme-")))
        with open(baslat[0][1], encoding="utf-8") as f:
            self.assertEqual(f.read(), "KAOS deneme yazısı")
        adim_kurali = s.cekirdek.depo.q1("SELECT rules FROM steps WHERE task_id=? ORDER BY n LIMIT 1", tid)["rules"]
        self.assertTrue(adim_kurali.startswith("ortak:"), "adım hangi ortak kural sürümüyle yapıldığını taşır")
        self.assertIn("[DENK §10]", self.senaryo.istekler[-1].sistem)
        # merkeze: araç adı ve hal gider; metin ve dosya adı gitmez
        self.assertTrue(s.panel_adimi())
        canli = json.dumps(self.kapi.olaylar, ensure_ascii=False)
        kalici = json.dumps(list(self.panel.olaylar.values()), ensure_ascii=False)
        self.assertIn("not_defteri_yaz", kalici)
        for yer in (canli, kalici):
            self.assertNotIn("KAOS deneme yazısı", yer)
            self.assertNotIn("KAOS-deneme-", yer)

    def test_yetkisiz_gonderen_araci_calistiramaz(self):
        d = self.esle(deneme=True)
        s = self.servis(d)
        r = s._kapi().gelen("wa:1", "+900000000099", "Not defterini aç ve yaz", channel="whatsapp")
        self.assertEqual(r["karar"], "yetkisiz")
        self.calis(s)
        self.assertEqual(self.ms.cagrilar, [])
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 0)

    def test_ofis_durdur_araci_durdurur_devam_surdurur(self):
        d = self.esle(deneme=True)
        s = self.servis(d)
        self.kapi.komut_ver(str(uuid.uuid4()), "ofis_durdur")
        self.kapi.mesaj_ver(str(uuid.uuid4()), "Not defterini aç ve KAOS deneme yazısı yaz")
        self.calis(s)
        self.assertEqual([c for c in self.ms.cagrilar if c[0] == "baslat"], [], "durdurulmuş ofiste araç çalışmaz")
        self.kapi.komut_ver(str(uuid.uuid4()), "ofis_devam")
        self.calis(s)
        self.assertEqual(len([c for c in self.ms.cagrilar if c[0] == "baslat"]), 1)

    def test_yalniz_izle_araci_calistirmaz(self):
        d = self.esle(deneme=True)
        s = self.servis(d, yalniz_izle=True)
        self.kapi.mesaj_ver(str(uuid.uuid4()), "Not defterini aç ve KAOS deneme yazısı yaz")
        self.calis(s)
        self.assertEqual([c for c in self.ms.cagrilar if c[0] == "baslat"], [], "yalnız izle: Not Defteri açılmaz")
        self.assertFalse(os.path.isdir(os.path.join(d, "deneme")) and
                         any(n.startswith("KAOS-deneme-") for n in os.listdir(os.path.join(d, "deneme"))))
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM side_effects WHERE state='yapardim' "
                                            "AND tool='not_defteri_yaz'")["c"], 1)

    def test_panel_sohbeti_duz_soru_modelin_cevabiyla_sohbete_doner(self):
        d = self.esle(deneme=True)
        s = self.servis(d)
        mid = str(uuid.uuid4())
        r = self.kapi.mesaj_ver(mid, "Durumun nasıl, hangi araçların var?")
        self.assertEqual(r["sonuc"], "answered")
        self.assertEqual(self.kapi.cevaplar, [(mid, "Buradayım; Not Defteri aracım hazır.", "answered")])
        istek = self.senaryo.istekler[-1]
        self.assertEqual((istek.profil, istek.araclar), ("muhakeme", []), "sohbet araçsızdır")
        self.assertIn("not_defteri_yaz", istek.mesaj, "model ofisin durumunu ve araçlarını bilir")
        self.assertIn("[DENK §1]", istek.sistem)
        self.assertEqual(s.cekirdek.depo.q1("SELECT COUNT(*) c FROM tasks")["c"], 0, "sohbet görev açmaz")
        self.assertEqual(self.ms.cagrilar, [])
        # panel sohbet kaydına iki satır: yöneticinin sorusu ve cevap
        self.assertTrue(s.panel_adimi())
        self.assertEqual(self.panel.mesajlar[mid]["yon"], "gelen")
        self.assertEqual(self.panel.mesajlar["cevap:" + mid]["metin"], "Buradayım; Not Defteri aracım hazır.")
        # model yoksa açık hata döner, sessiz kalınmaz
        self.senaryo.sohbet_hatasi = True
        r = self.kapi.mesaj_ver(str(uuid.uuid4()), "Orada mısın?")
        self.assertEqual(r["sonuc"], "failed")
        self.assertIn("model geçidine ulaşılamadı", r["cevap"])

    def test_normal_ofiste_sohbet_eskisi_gibi_sabit_cevap(self):
        d = self.esle(deneme=False)
        s = self.servis(d)
        r = self.kapi.mesaj_ver(str(uuid.uuid4()), "Durumun nasıl?")
        self.assertEqual(r["cevap"], "Bu mesaj iş olarak değerlendirilmedi; işlem yapılmadı.")
        self.assertFalse(any(i.profil == "muhakeme" for i in self.senaryo.istekler))

    def test_normal_ofiste_arac_yok(self):
        d = ofis_kur(self.panel)
        s = S.Servis(d, log=lambda _m: None, model=NotSenaryosu().katman(), kapi_sinifi=SahteKapi)
        self.addCleanup(s.birak)
        self.assertNotIn("not_defteri_yaz", s.cekirdek.araclar.araclar)
        self.assertEqual(s.c_ayar.kurallar, "")


if __name__ == "__main__":
    unittest.main()
