"""Panelin cihaz uçlarıyla konuşan imzalı istemci (MERKEZ-PROTOKOLU.md bölüm 5.1). Yalnız standart kütüphane.

Bağlantı her zaman ofisten dışarı açılır. Saat farkı sunucudan ölçülür: ofis bilgisayarının saati yanlış
diye imza reddedilmez.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import socket
import time
import urllib.error
import urllib.request

AG, KIMLIK, IPTAL, ISTEK, SUNUCU = "ag", "kimlik", "iptal", "istek", "sunucu"


class PanelHatasi(Exception):
    """tur: ag (ulaşılamadı; yeniden denenir) | kimlik (anahtar kabul edilmedi) | iptal (cihaz kimliği iptal
    edilmiş) | istek (gönderdiğimiz şey reddedildi) | sunucu (panel hatası; yeniden denenir)."""

    def __init__(self, tur: str, aciklama: str, http: int | None = None, kod: str = ""):
        super().__init__(f"{tur}: {aciklama}")
        self.tur, self.aciklama, self.http = tur, aciklama, http
        self.kod = kod                 # panelin hata kodu (ör. "aktivasyon_gerekli", "aktivasyon", "makine")

    @property
    def gecici(self) -> bool:
        return self.tur in (AG, SUNUCU)


def _istek(yontem: str, url: str, govde: bytes | None, basliklar: dict, zaman_asimi: float) -> tuple[int, dict]:
    req = urllib.request.Request(url, data=govde, method=yontem,
                                 headers={"Content-Type": "application/json", "User-Agent": "kaos-ofis", **basliklar})
    try:
        with urllib.request.urlopen(req, timeout=zaman_asimi) as r:
            ham = r.read()
            return r.status, (json.loads(ham.decode("utf-8")) if ham else {})
    except urllib.error.HTTPError as e:
        ham = e.read()
        try:
            return e.code, json.loads(ham.decode("utf-8")) if ham else {}
        except (ValueError, UnicodeDecodeError):
            return e.code, {}
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        raise PanelHatasi(AG, f"panele ulaşılamadı: {getattr(e, 'reason', e)}")
    except (ValueError, UnicodeDecodeError):
        raise PanelHatasi(SUNUCU, "panelden okunamayan cevap geldi")


def esle(taban_url: str, kod: str, cihaz: dict, zaman_asimi: float = 20.0, aktivasyon: str | None = None) -> dict:
    """Eşleştirme kodunu kimliğe çevirir. Kod yanlış, eski ya da kullanılmışsa hepsi aynı hatadır.

    Uzaktan kurulum için üretilen kod ayrıca aktivasyon kodu ister: verilmediyse hata kodu "aktivasyon_gerekli",
    yanlışsa "aktivasyon" (ikisi de tur=istek). Aktivasyon kodunu merkez, bağlantıdan ayrı bir yoldan söyler."""
    istek = {"kod": kod.strip().upper(), "cihaz": cihaz}
    if aktivasyon:
        istek["aktivasyon"] = aktivasyon.strip()
    govde = json.dumps(istek, ensure_ascii=False).encode("utf-8")
    http, j = _istek("POST", taban_url.rstrip("/") + "/api/cihaz/esle", govde, {}, zaman_asimi)
    if http == 200 and j.get("ofis") and (j.get("panel") or {}).get("anahtar"):
        return j
    if http == 403 and j.get("hata") == "aktivasyon_gerekli":
        raise PanelHatasi(ISTEK, "bu kurulum aktivasyon kodu istiyor (kodu kurulumu gönderen kişi verir)", http, "aktivasyon_gerekli")
    if http == 403 and j.get("hata") == "aktivasyon":
        kalan = j.get("kalan")
        ek = f"; kalan deneme: {kalan}" if isinstance(kalan, int) and kalan > 0 else "; deneme hakkı bitti, merkezden yeni bağlantı isteyin"
        raise PanelHatasi(ISTEK, "aktivasyon kodu yanlış" + ek, http, "aktivasyon")
    if http in (404, 400):
        raise PanelHatasi(ISTEK, "eşleştirme kodu kabul edilmedi (yanlış, süresi dolmuş ya da kullanılmış)", http)
    if http == 429:
        raise PanelHatasi(SUNUCU, "çok fazla deneme; biraz sonra yeniden deneyin", http)
    raise PanelHatasi(SUNUCU, f"panel eşleştirmeyi tamamlayamadı (HTTP {http})", http)


class PanelIstemci:
    def __init__(self, taban_url: str, ofis: str, nesil: int, anahtar: str, zaman_asimi: float = 20.0, makine: str = ""):
        self.taban = taban_url.rstrip("/")
        self.ofis, self.nesil, self.anahtar = ofis, int(nesil), anahtar
        self.makine = makine           # bu bilgisayarın izi (makine.py); doluysa her istekte gider ve imzaya girer
        self.zaman_asimi = zaman_asimi
        self.saat_farki = 0.0          # sunucu saati - yerel saat (sn)
        self.son_basari = 0.0

    def zaman_olc(self) -> float:
        t0 = time.time()
        http, j = _istek("GET", self.taban + "/api/zaman", None, {}, self.zaman_asimi)
        if http != 200 or not isinstance(j.get("zaman"), (int, float)):
            raise PanelHatasi(SUNUCU, f"panel saati okunamadı (HTTP {http})", http)
        self.saat_farki = float(j["zaman"]) - (t0 + time.time()) / 2
        return self.saat_farki

    def _imzali(self, yol: str, govde_nesnesi: dict, _yeniden: bool = True) -> dict:
        govde = json.dumps(govde_nesnesi, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        zaman = str(int(time.time() + self.saat_farki))
        imzalanan = f"POST\n{yol}\n{zaman}\n{hashlib.sha256(govde).hexdigest()}" + (f"\n{self.makine}" if self.makine else "")
        imza = hmac.new(self.anahtar.encode("utf-8"), imzalanan.encode("utf-8"), hashlib.sha256).hexdigest()
        basliklar = {"X-KAOS-Ofis": self.ofis, "X-KAOS-Nesil": str(self.nesil), "X-KAOS-Zaman": zaman, "X-KAOS-Imza": imza}
        if self.makine:
            basliklar["X-KAOS-Makine"] = self.makine
        http, j = _istek("POST", self.taban + yol, govde, basliklar, self.zaman_asimi)
        if http == 200:
            self.son_basari = time.time()
            return j
        kod = str(j.get("hata") or "")
        if http == 401 and kod == "zaman" and _yeniden:
            # Saatimiz kaymış: sunucunun bildirdiği saate göre düzelt, bir kez yeniden dene.
            if isinstance(j.get("zaman"), (int, float)):
                self.saat_farki = float(j["zaman"]) - time.time()
            else:
                self.zaman_olc()
            return self._imzali(yol, govde_nesnesi, _yeniden=False)
        if http == 403 and kod == "iptal":
            raise PanelHatasi(IPTAL, "cihaz kimliği merkezden iptal edilmiş; yeniden eşleştirme gerekli", http)
        if http == 403 and kod == "makine":
            # Kimlik başka bir bilgisayara kilitli: bu bilgisayar o ofis adına çalışamaz (iptal ile aynı sonuç).
            raise PanelHatasi(IPTAL, "bu ofis kimliği başka bir bilgisayara kilitli; bu bilgisayarda çalışmaz, yeniden eşleştirme gerekli",
                              http, "makine")
        if http in (401, 403):
            raise PanelHatasi(KIMLIK, f"panel kimliği kabul etmedi ({kod or http})", http)
        if http in (400, 413, 422):
            raise PanelHatasi(ISTEK, f"panel isteği reddetti ({kod or http})", http)
        raise PanelHatasi(SUNUCU, f"panel hatası (HTTP {http} {kod})".strip(), http)

    def kalp(self, surum: str, durum: dict, sayilar: dict) -> dict:
        return self._imzali("/api/cihaz/kalp", {"surum": surum, "durum": durum, "sayilar": sayilar})

    def olaylar(self, olaylar: list[dict]) -> tuple[list[str], list[dict]]:
        """(alınan kimlikler, reddedilenler [{"id", "neden"}]). Reddedilen olay yeniden gönderilse de kabul
        edilmez; çağıran onu kuyruktan düşürür ve görünür kılar."""
        j = self._imzali("/api/cihaz/olaylar", {"olaylar": olaylar})
        return ([str(x) for x in (j.get("alinan") or [])],
                [x for x in (j.get("reddedilen") or []) if isinstance(x, dict)])

    def mesaj(self, anahtar: str, yon: str, tur: str, gorev: str | None, metin: str, zaman: float) -> None:
        self._imzali("/api/cihaz/mesajlar", {"anahtar": anahtar, "yon": yon, "tur": tur, "gorev": gorev, "metin": metin,
                                             "zaman": int(zaman)})
