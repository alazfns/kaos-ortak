"""Ofis servisi testleri için yardımcılar: sahte panel (gerçek imza doğrulamasıyla), sahte kapı, senaryo modeli.

Hiçbiri gerçek bir sisteme bağlanmaz. Telefon numaraları ve firmalar örnektir.
"""
from __future__ import annotations

import hashlib
import hmac
import http.server
import json
import os
import re
import sys
import tempfile
import threading
import time
import uuid

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Testler gerçek masaüstüne selam dosyası bırakmasın (selam.py bu klasöre yazar).
os.environ["KAOS_SELAM_KLASORU"] = tempfile.mkdtemp(prefix="kaos-selam-test-")
sys.path.insert(0, KOK)
sys.path.insert(0, os.path.join(os.path.dirname(KOK), "cekirdek"))

from kaos_cekirdek import ModelKatmani, SahteModel  # noqa: E402
from kaos_cekirdek.model import Cevap, cagri  # noqa: E402

from kaos_ofis.ayarlar import OfisAyari  # noqa: E402

YETKILI_WA = "+900000000001"   # örnek, gerçek numara değil
KIMLIK_RE = re.compile(r"^[A-Za-z0-9._:-]{1,100}$")
UUID_RE = re.compile(r"^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")


def H(anahtar: str, metin: str) -> str:
    return hmac.new(anahtar.encode("utf-8"), metin.encode("utf-8"), hashlib.sha256).hexdigest()


class SahtePanel:
    """Panelin cihaz uçlarını aynı kurallarla taklit eder: imza, nesil, saat penceresi, olay/satır doğrulaması."""

    def __init__(self):
        self.sir = "test-panel-sirri"
        self.ofis = "ofis-" + uuid.uuid4().hex[:8]
        self.nesil, self.nesil_min = 1, 1
        self.kod = "ABCD-EFGH"
        self.aktivasyon: str | None = None      # doluysa eşleştirme bu kodu da ister (uzaktan kurulum)
        self.aktivasyon_hakki = 5
        self.makine: str | None = None          # eşleşen bilgisayarın izi (makine kilidi)
        self.makine_redleri = 0
        self.saat_kaymasi = 0.0
        self.bozuk = 0                 # sıradaki kaç istek 503 dönsün
        self.komut_kuyrugu: list[dict] = []
        self.askida = False
        self.deneme = False            # yönetici ofisi "deneme ofisi" diye işaretlediyse eşleşme cevabı True taşır
        self.kalpler: list[dict] = []
        self.olaylar: dict[str, dict] = {}
        self.mesajlar: dict[str, dict] = {}
        self.istek_sayisi = {"kalp": 0, "olaylar": 0, "mesajlar": 0, "zaman": 0, "esle": 0}
        self._kilit = threading.Lock()
        panel = self

        class Isleyici(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _yaz(self, durum: int, govde: dict | None):
                ham = json.dumps(govde or {}).encode("utf-8")
                self.send_response(durum)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(ham)))
                self.end_headers()
                self.wfile.write(ham)

            def do_GET(self):
                if self.path == "/api/zaman":
                    panel.istek_sayisi["zaman"] += 1
                    return self._yaz(200, {"zaman": int(panel.simdi())})
                self._yaz(404, None)

            def do_POST(self):
                govde = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                with panel._kilit:
                    durum, cevap = panel.isle(self.path, self.headers, govde)
                self._yaz(durum, cevap)

        self.sunucu = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Isleyici)
        self.url = f"http://127.0.0.1:{self.sunucu.server_address[1]}"
        threading.Thread(target=self.sunucu.serve_forever, daemon=True).start()

    def kapat(self) -> None:
        self.sunucu.shutdown()
        self.sunucu.server_close()

    def simdi(self) -> float:
        return time.time() + self.saat_kaymasi

    def anahtar(self, nesil: int) -> str:
        return H(self.sir, f"cihaz:{self.ofis}:{nesil}")

    def isle(self, yol: str, b, govde: bytes) -> tuple[int, dict | None]:
        if yol == "/api/cihaz/esle":
            self.istek_sayisi["esle"] += 1
            j = json.loads(govde.decode("utf-8"))
            if j.get("kod") != self.kod:
                return 404, None
            if self.aktivasyon:
                if not j.get("aktivasyon"):
                    return 403, {"hata": "aktivasyon_gerekli"}
                if j["aktivasyon"] != self.aktivasyon:
                    self.aktivasyon_hakki -= 1
                    if self.aktivasyon_hakki <= 0:
                        self.kod = None
                    return 403, {"hata": "aktivasyon", "kalan": max(0, self.aktivasyon_hakki)}
            self.kod = None                       # tek kullanımlık
            self.makine = (j.get("cihaz") or {}).get("makine")
            self.nesil = max(self.nesil + 1, self.nesil_min)
            self.nesil_min = self.nesil
            self.cihaz = j.get("cihaz")
            return 200, {"ofis": self.ofis, "ad": "Örnek Ofis (test)", "nesil": self.nesil,
                         "gate": {"url": "https://kapi.ornek.test", "anahtar": "g" * 64},
                         "model": {"url": "https://model.ornek.test", "belirtec": f"{self.ofis}.{self.nesil}.{'m' * 64}"},
                         "panel": {"url": self.url, "anahtar": self.anahtar(self.nesil)}, "deneme": self.deneme}
        uc = yol.rsplit("/", 1)[-1]
        if uc not in ("kalp", "olaylar", "mesajlar"):
            return 404, None
        self.istek_sayisi[uc] += 1
        if self.bozuk > 0:
            self.bozuk -= 1
            return 503, {"hata": "sunucu"}
        nesil_b, zaman_b, imza = b.get("X-KAOS-Nesil") or "", b.get("X-KAOS-Zaman") or "", (b.get("X-KAOS-Imza") or "").lower()
        if b.get("X-KAOS-Ofis") != self.ofis or not nesil_b.isdigit() or not zaman_b.isdigit():
            return 401, {"hata": "kimlik"}
        t = int(self.simdi())
        if abs(t - int(zaman_b)) > 300:
            return 401, {"hata": "zaman", "zaman": t}
        makine_b = b.get("X-KAOS-Makine") or ""
        beklenen = H(self.anahtar(int(nesil_b)), f"POST\n{yol}\n{zaman_b}\n{hashlib.sha256(govde).hexdigest()}" +
                     (f"\n{makine_b}" if makine_b else ""))
        if not hmac.compare_digest(imza, beklenen) or int(nesil_b) > self.nesil:
            return 401, {"hata": "kimlik"}
        if int(nesil_b) < self.nesil_min:
            return 403, {"hata": "iptal"}
        if self.makine and makine_b != self.makine:
            self.makine_redleri += 1
            return 403, {"hata": "makine"}
        if not self.makine and makine_b:
            self.makine = makine_b                # kilitten önce eşleşmiş ofis: ilk görülen iz kaydedilir
        j = json.loads(govde.decode("utf-8"))
        if uc == "kalp":
            self.kalpler.append(j)
            komutlar, self.son_iletilen = list(self.komut_kuyrugu), list(self.komut_kuyrugu)
            return 200, {"zaman": t, "ofis_durumu": "askida" if self.askida else "etkin", "komutlar": komutlar}
        if uc == "olaylar":
            alinan, reddedilen = [], []
            for o in j.get("olaylar") or []:
                kimlik = o.get("id")
                if not isinstance(kimlik, str) or not KIMLIK_RE.match(kimlik):
                    reddedilen.append({"id": kimlik[:100] if isinstance(kimlik, str) else None, "neden": "kimlik"})
                    continue
                if kimlik in self.olaylar:
                    alinan.append(kimlik)
                    continue
                veri = o.get("veri") or {}
                if o.get("tur") == "komut" and not UUID_RE.match(str(veri.get("id") or "").lower()):
                    reddedilen.append({"id": kimlik, "neden": "komut_id"})
                    continue
                if o.get("tur") in ("gorev", "adim") and not o.get("gorev"):
                    reddedilen.append({"id": kimlik, "neden": "gorev"})
                    continue
                self.olaylar[kimlik] = o
                alinan.append(kimlik)
                if o.get("tur") == "komut":   # sonucu gelen komut artık iletilmez
                    self.komut_kuyrugu = [k for k in self.komut_kuyrugu if k["id"] != veri.get("id")]
            return 200, {"alinan": alinan, "reddedilen": reddedilen}
        anahtar = j.get("anahtar")
        if not isinstance(anahtar, str) or not KIMLIK_RE.match(anahtar) or j.get("yon") not in ("gelen", "giden") \
                or not isinstance(j.get("metin"), str) or not j["metin"]:
            return 400, {"hata": "istek"}
        yeni = anahtar not in self.mesajlar
        if yeni:
            self.mesajlar[anahtar] = j
        return 200, {"tamam": True, "yeni": yeni}

    def turler(self) -> list[str]:
        return [o["tur"] for o in self.olaylar.values()]


class SahteKapi:
    """KapiIstemci ile aynı arayüz; ağ yok. Testler `mesaj_ver` / `komut_ver` ile panelden gelen trafiği taklit eder."""
    son: "SahteKapi | None" = None

    def __init__(self, taban_url, ofis, anahtar, nesil=0, mesaj_geldi=None, komut_geldi=None, baglanti_degisti=None,
                 log=print, saat_farki=None, ekran_geldi=None):
        self.taban_url, self.ofis, self.anahtar, self.nesil = taban_url, ofis, anahtar, nesil
        self.mesaj_geldi, self.komut_geldi, self.baglanti_degisti = mesaj_geldi, komut_geldi, baglanti_degisti
        self.ekran_geldi = ekran_geldi
        self.kareler: list[dict] = []
        self.bagli = threading.Event()
        self.olaylar: list[tuple[str, dict]] = []
        self.soylenen: list[dict] = []
        self.durumlar: list[tuple[str, str]] = []
        self.cevaplar: list[tuple[str, str, str]] = []
        SahteKapi.son = self

    def baslat(self):
        self.bagli.set()
        self.baglanti_degisti(True)

    def durdur(self):
        self.bagli.clear()

    def olay(self, tur, veri):
        self.olaylar.append((tur, veri))
        return True

    def soyle(self, kimlik, tur, gorev, metin):
        self.soylenen.append({"id": kimlik, "tur": tur, "gorev": gorev, "metin": metin})

    def kare_gonder(self, nesne):
        if not self.bagli.is_set():
            return False
        self.kareler.append(nesne)
        return True

    def ekran_ver(self, ac: bool):
        """Kapıdan gelen {"t":"ekran","ac":bool} çerçevesi."""
        self.ekran_geldi(ac)

    def durum(self, kimlik, durum):
        self.durumlar.append((kimlik, durum))

    def cevap(self, kimlik, metin, sonuc="answered"):
        self.cevaplar.append((kimlik, metin, sonuc))

    def mesaj_ver(self, kimlik: str, metin: str):
        """Gerçek istemcinin mesaj iş parçacığının yaptığını yapar."""
        r = self.mesaj_geldi(kimlik, metin)
        if not r:
            return r
        if r.get("cevap") is not None:
            self.cevap(kimlik, str(r["cevap"]), "failed" if r.get("sonuc") == "failed" else "answered")
        elif r.get("durum") in ("accepted", "running", "waiting"):
            self.durum(kimlik, r["durum"])
        return r

    def komut_ver(self, kimlik: str, ad: str, gorev: str | None = None):
        return self.komut_geldi(kimlik, ad, gorev)


class Senaryo:
    """Model yerine geçer; bağlama bakarak davranır: fiş kalemi kanıtlanmadıysa kaydı ister (engel yüzünden
    çalışmadıysa yeniden), kanıtlandıysa işi kapatır. 'nasılsın' sohbettir."""

    def __init__(self, firma="ORNEK-A", donem="2026"):
        self.firma, self.donem = firma, donem
        self.belge, self.tutar = "TST-0001", 250.0
        self.tur: dict[str, int] = {}
        self.cagri_sayisi = 0

    def __call__(self, istek):
        self.cagri_sayisi += 1
        if istek.profil == "siniflandirma":
            mesaj = istek.mesaj.split("Gelen mesaj:\n", 1)[-1].casefold()
            return Cevap(cagrilar=[cagri("sinif", tur="sohbet" if "nasılsın" in mesaj else "is")])
        gorev = str(istek.etiket.get("gorev"))
        self.tur[gorev] = self.tur.get(gorev, 0) + 1
        kanitli = any(s.startswith("- f1 [") and "kanıt var" in s for s in istek.mesaj.splitlines())
        if not kanitli:
            return Cevap(metin="Faturayı deftere işliyorum.", cagrilar=[
                cagri("hedef_belirle", firma=self.firma, donem=self.donem),
                cagri("kalem_ekle", kalem="f1", baslik="Test faturası", tur="yazma"),
                cagri("deneme_fis_kaydet", kalem="f1", belge_no=self.belge, tarih=f"{self.donem}-02-01", hesap="770",
                      karsi_hesap="320", tutar=self.tutar)])
        return Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaynak belge"),
                               cagri("bitir", ozet="Kayıt yapıldı ve defterden doğrulandı.")])

    def katman(self) -> ModelKatmani:
        return ModelKatmani({"muhakeme": [SahteModel(self, "senaryo")], "siniflandirma": [SahteModel(self, "senaryo")]})


def ofis_kur(panel: SahtePanel, **ek) -> str:
    """Eşleşmiş bir ofisin veri klasörünü hazırlar (ofis.json + korumalı kimlik). Klasör yolu döner."""
    dizin = tempfile.mkdtemp(prefix="kaos-ofis-test-")
    a = OfisAyari.oku(dizin)
    a.ofis, a.ad, a.nesil = panel.ofis, "Örnek Ofis (test)", panel.nesil
    a.panel_url, a.gate_url, a.model_url = panel.url, "ws://127.0.0.1:9", "http://127.0.0.1:9"
    a.eklentiler = {"sistem": {}, "deneme_defteri": {}}
    a.program = "deneme_defteri"
    for k, v in ek.items():
        setattr(a, k, v)
    a.kimlik_yaz({"panel_anahtar": panel.anahtar(panel.nesil), "gate_anahtar": "g" * 64, "model_belirtec": "test-belirtec"})
    a.yaz()
    return dizin


def bekle(kosul, sure: float = 10.0, aralik: float = 0.02) -> bool:
    son = time.time() + sure
    while time.time() < son:
        if kosul():
            return True
        time.sleep(aralik)
    return bool(kosul())
