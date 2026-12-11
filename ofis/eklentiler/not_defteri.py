"""Not defteri: zincirin gerçek bir masaüstü programını sürdüğünü muhasebe programı olmadan göstermek için deneme eklentisi.

Güvenli tasarım (11 Aralık 2026 olayından sonra): Windows 11 Not Defteri önceki oturumun sekmelerini geri açabiliyor; eski
sürüm "yeni boş pencere" sanıp kullanıcının açık bir sekmesini okumuştu. Bu sürüm Not Defteri penceresinin İÇERİĞİNE hiç
dokunmaz:

  not_defteri_yaz    (yazma)  Metni KENDİ oluşturduğu dosyaya yazar (veri klasöründe `deneme/KAOS-deneme-<rastgele>.txt`),
                              dosyayı `notepad.exe <yol>` ile açar ve pencereyi başlıktaki bu dosya adından doğrular.
  not_defteri_oku    (okuma)  Ekrandan değil, diskteki KENDİ dosyasından okur.
  not_defteri_kapat  (yazma)  Yalnız bu aracın açtığı, hâlâ kendi dosyasını gösteren, değiştirilmemiş, tek belgeli (klasik)
                              pencereyi kapatır. Sekmeli Not Defteri'nde (Windows 11) pencere kapatılmaz: başka sekmeler olabilir.

Kurallar: hiçbir pencereye metin gönderilmez (WM_SETTEXT yok), hiçbir pencereden metin okunmaz (WM_GETTEXT yok), tuş ve tıklama
yok. Pencere aramak için yalnız Not Defteri pencerelerinin başlığı kendi rastgele dosya adımızla KARŞILAŞTIRILIR; başka
başlıklar ne saklanır ne döndürülür ne günlüğe yazılır. Doğrulama tutmazsa hiçbir pencereye dokunulmadan açık bir hata döner.
Okunan ve yazılan dosya yalnız `deneme/` altındaki, adı kalıba uyan kendi dosyamızdır (durum dosyası değiştirilse bile başka
dosya okunmaz).

Araçlar kullanıcının açık masaüstüne ihtiyaç duyar (masaustu=True): oturum kapalı/kilitliyken çalıştırılmaz.

Etkinleştirme: panel ofisi "deneme ofisi" olarak işaretlerse eşleşmede kendiliğinden yüklenir (ofis.json `deneme_ofisi`);
ayrıca elle `ofis.json` `eklentiler` bölümüne `"not_defteri": {}` eklenebilir. Varsayılan yüklü değildir.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import threading
import time

from kaos_cekirdek import AracTanimi, Kaynak
from kaos_cekirdek.araclar import AracHatasi, Engellendi, TekrarDenenebilir

KAYNAK = "not_defteri"
EN_COK_KARAKTER = 2000
KLASOR = "deneme"
DURUM_DOSYASI = "durum.json"
AD_RE = re.compile(r"^KAOS-deneme-[0-9a-f]{12}\.txt$")
PENCERE_BEKLE_SN = 15.0
_kilit = threading.RLock()


# =========================================================================== masaüstü (Win32)
class WinMasaustu:
    """Gerçek Windows bağları. Yalnız şunları yapar: Not Defteri'ni dosya yoluyla başlatmak, `Notepad` sınıfındaki görünür
    üst pencerelerin başlığını okumak, bir pencerenin klasik (tek belgeli) olup olmadığına bakmak ve WM_CLOSE göndermek.
    Pencere içeriğine dokunan hiçbir çağrı yoktur."""

    WM_CLOSE = 0x0010

    def __init__(self):
        if os.name != "nt":
            raise AracHatasi("Not Defteri aracı yalnız Windows'ta çalışır")
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        self.u = u = ctypes.WinDLL("user32", use_last_error=True)
        self.enum_cb = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        u.EnumWindows.argtypes = [self.enum_cb, wintypes.LPARAM]
        u.EnumChildWindows.argtypes = [wintypes.HWND, self.enum_cb, wintypes.LPARAM]
        u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetParent.argtypes = [wintypes.HWND]
        u.GetParent.restype = wintypes.HWND
        u.IsWindow.argtypes = [wintypes.HWND]
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]

    def _sinif(self, h: int) -> str:
        b = self.ctypes.create_unicode_buffer(256)
        self.u.GetClassNameW(h, b, 256)
        return b.value

    def baslik(self, h: int) -> str:
        b = self.ctypes.create_unicode_buffer(512)
        self.u.GetWindowTextW(h, b, 512)
        return b.value

    def baslat(self, yol: str) -> None:
        kok = os.environ.get("SystemRoot") or r"C:\Windows"
        exe = os.path.join(kok, "System32", "notepad.exe")
        try:
            subprocess.Popen([exe if os.path.isfile(exe) else "notepad.exe", yol], close_fds=True)
        except OSError as h:
            raise TekrarDenenebilir(f"Not Defteri başlatılamadı: {h}", 30.0)

    def pencereler(self) -> list[int]:
        """Görünür Not Defteri üst pencereleri (Windows 10 ve 11'de sınıf adı `Notepad`)."""
        sonuc: list[int] = []

        def cb(h, _l):
            if self._sinif(h) == "Notepad" and self.u.IsWindowVisible(h):
                sonuc.append(int(h))
            return True
        self.u.EnumWindows(self.enum_cb(cb), 0)
        return sonuc

    def var_mi(self, h: int) -> bool:
        return bool(h) and bool(self.u.IsWindow(h)) and self._sinif(h) == "Notepad"

    def klasik_mi(self, h: int) -> bool:
        """Klasik (tek belgeli) Not Defteri: doğrudan çocuğu `Edit` sınıfında. Sekmeli Not Defteri'nde (Windows 11) bu yoktur."""
        bulundu = []

        def cb(c, _l):
            if self._sinif(c) == "Edit" and int(self.u.GetParent(c) or 0) == int(h):
                bulundu.append(c)
                return False
            return True
        self.u.EnumChildWindows(h, self.enum_cb(cb), 0)
        return bool(bulundu)

    def kapat(self, h: int) -> None:
        self.u.PostMessageW(h, self.WM_CLOSE, 0, 0)


# =========================================================================== dosya ve durum
def _duz(m: str) -> str:
    """Satır sonu farkı karşılaştırmayı bozmasın."""
    return m.replace("\r\n", "\n").replace("\r", "\n")


def baslik_bizim_mi(baslik: str, ad: str) -> bool:
    """Başlık bu dosyayı mı gösteriyor? ('KAOS-deneme-…txt - Not Defteri'; uzantı gizliyse uzantısız; değişmişse başta '*').
    Dosya adı rastgele olduğundan başka bir belgenin başlığı buna uymaz."""
    kok = re.escape(ad[:-4])
    return bool(re.match(rf"^\*?\s*{kok}(\.txt)?\s+[-\u2013\u2014]\s", baslik or "", re.IGNORECASE))


class Durum:
    """Eklentinin kendi dosyası ve (varsa) onu gösteren pencere. `deneme/durum.json` içinde kalıcıdır."""

    def __init__(self, veri_dizini: str, masaustu=None):
        self.klasor = os.path.join(os.path.abspath(veri_dizini), KLASOR)
        self.masaustu = masaustu            # testler sahte nesne verir; verilmezse ilk kullanımda WinMasaustu
        self.dosya = ""                     # yalnız ad (kalıba uyan)
        self.hwnd = 0
        self.yeni = False                   # pencere bizim başlatmamızla mı belirdi
        self._yukle()

    def m(self):
        if self.masaustu is None:
            self.masaustu = WinMasaustu()
        return self.masaustu

    def _durum_yolu(self) -> str:
        return os.path.join(self.klasor, DURUM_DOSYASI)

    def _yukle(self) -> None:
        try:
            with open(self._durum_yolu(), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        ad = str(d.get("dosya") or "")
        if AD_RE.match(ad):
            self.dosya = ad
            self.hwnd = int(d.get("hwnd") or 0)
            self.yeni = bool(d.get("yeni"))

    def kaydet(self) -> None:
        os.makedirs(self.klasor, exist_ok=True)
        gecici = self._durum_yolu() + ".yeni"
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump({"dosya": self.dosya, "hwnd": self.hwnd, "yeni": self.yeni}, f)
        os.replace(gecici, self._durum_yolu())

    def yol(self, ad: str | None = None) -> str:
        """Yalnız kendi klasörümüzdeki, adı kalıba uyan dosya. Başka her şey reddedilir."""
        ad = ad if ad is not None else self.dosya
        if not AD_RE.match(ad or ""):
            raise Engellendi("henüz deneme dosyası yok (önce not_defteri_yaz)")
        yol = os.path.join(self.klasor, ad)
        if os.path.dirname(os.path.realpath(yol)) != os.path.realpath(self.klasor):
            raise Engellendi("deneme dosyası kendi klasörünün dışını gösteriyor; okunmadı")
        return yol

    def dosya_oku(self) -> str:
        yol = self.yol()
        try:
            with open(yol, "rb") as f:
                ham = f.read(EN_COK_KARAKTER * 4 + 8)
        except OSError:
            raise Engellendi("deneme dosyası diskte yok (silinmiş olabilir)")
        return ham.decode("utf-8", "replace")

    def dosya_yaz(self, metin: str) -> str:
        os.makedirs(self.klasor, exist_ok=True)
        ad = f"KAOS-deneme-{secrets.token_hex(6)}.txt"
        yol = self.yol(ad)
        gecici = yol + ".yeni"
        with open(gecici, "w", encoding="utf-8", newline="") as f:
            f.write(metin)
        os.replace(gecici, yol)
        return ad

    def bizim_pencere(self) -> int:
        """Kayıtlı pencere hâlâ var ve başlığı hâlâ bizim dosyamızı mı gösteriyor? Değilse 0."""
        h = self.hwnd
        if not h or not self.dosya:
            return 0
        m = self.m()
        if not m.var_mi(h) or not baslik_bizim_mi(m.baslik(h), self.dosya):
            return 0
        return h

    def pencere_bul(self, once: set, bekle_sn: float) -> int:
        """Başlattıktan sonra başlığı kendi dosya adımızı gösteren Not Defteri penceresini bekler."""
        m = self.m()
        son = time.monotonic() + bekle_sn
        while True:
            for h in m.pencereler():
                if baslik_bizim_mi(m.baslik(h), self.dosya):
                    self.hwnd, self.yeni = h, h not in once
                    return h
            if time.monotonic() >= son:
                return 0
            time.sleep(0.25)


# =========================================================================== eklenti
def kur(ortam: dict) -> dict:
    return kur_(ortam)


def kur_(ortam: dict, masaustu=None, pencere_bekle_sn: float = PENCERE_BEKLE_SN) -> dict:
    d = Durum(ortam["veri_dizini"], masaustu)

    def gecerli_metin(g: dict) -> str:
        m = g.get("metin")
        if not isinstance(m, str) or not m.strip():
            raise Engellendi("metin boş olamaz")
        if len(m) > EN_COK_KARAKTER:
            raise Engellendi(f"metin en çok {EN_COK_KARAKTER} karakter olabilir (gelen: {len(m)})")
        if "\x00" in m:
            raise Engellendi("metin geçersiz karakter içeriyor")
        return m

    def yaz(g: dict) -> dict:
        m = gecerli_metin(g)
        with _kilit:
            once = set(d.m().pencereler())
            d.dosya, d.hwnd, d.yeni = d.dosya_yaz(m), 0, False
            d.kaydet()
            d.m().baslat(d.yol())
            if not d.pencere_bul(once, pencere_bekle_sn):
                raise Engellendi(f"Not Defteri penceresi dosya adıyla ({d.dosya}) doğrulanamadı; hiçbir pencereye "
                                 "dokunulmadı. Metin yalnız aracın kendi dosyasında duruyor.")
            d.kaydet()
            return {"dosya": d.dosya, "yazilan_karakter": len(m), "pencere_dogrulandi": True}

    def ara(g: dict):
        """Aynı metin kendi dosyamızda zaten yazılı ve hâlâ ekranda gösteriliyorsa yeniden açılmaz."""
        with _kilit:
            try:
                if _duz(d.dosya_oku()) != _duz(str(g.get("metin") or "")) or not d.bizim_pencere():
                    return None
            except AracHatasi:
                return None
            return {"dosya": d.dosya, "yazilan_karakter": len(str(g.get("metin"))), "pencere_dogrulandi": True}

    def geri_oku(g: dict, _sonuc):
        """Kanıt diskten okunur (ekrandan değil): kendi dosyamızdaki metin yazılmak istenenle aynı mı?"""
        with _kilit:
            try:
                okunan = d.dosya_oku()
            except AracHatasi:
                return None
        if _duz(okunan) != _duz(str(g.get("metin") or "")):
            return None
        return {"dosya": d.dosya, "yazilan_karakter": len(okunan), "geri_okundu": True}

    def oku(_g: dict) -> dict:
        with _kilit:
            metin = d.dosya_oku()
        return {"dosya": d.dosya, "metin": metin, "karakter": len(metin)}

    def kapat(_g: dict) -> dict:
        with _kilit:
            if not d.hwnd or not d.m().var_mi(d.hwnd):
                if d.hwnd:
                    d.hwnd, d.yeni = 0, False
                    d.kaydet()
                return {"kapandi": True, "pencere_vardi": False}
            m = d.m()
            baslik = m.baslik(d.hwnd)
            if not baslik_bizim_mi(baslik, d.dosya):
                raise Engellendi("pencere artık aracın dosyasını göstermiyor (başka sekme ya da belge açık); kapatılmadı")
            if baslik.lstrip().startswith("*"):
                raise Engellendi("pencerede kaydedilmemiş değişiklik var; kullanıcının değişikliğine dokunmamak için kapatılmadı")
            if not d.yeni:
                raise Engellendi("pencere aracın başlattığı yeni bir pencere değil; kapatılmadı")
            if not m.klasik_mi(d.hwnd):
                raise Engellendi("sekmeli Not Defteri (Windows 11): pencerede başka sekmeler olabilir, kapatılmadı. "
                                 "Deneme dosyası kendi sekmesinde açık kalır; elle kapatılabilir")
            h = d.hwnd
            m.kapat(h)
            son = time.monotonic() + 6.0
            while time.monotonic() < son:
                if not m.var_mi(h):
                    d.hwnd, d.yeni = 0, False
                    d.kaydet()
                    return {"kapandi": True, "pencere_vardi": True}
                time.sleep(0.2)
        raise TekrarDenenebilir("Not Defteri penceresi kapanmadı", 15.0)

    def kapat_ara(_g: dict):
        with _kilit:
            return None if (d.hwnd and d.m().var_mi(d.hwnd)) else {"kapandi": True, "pencere_vardi": False}

    def kapat_geri_oku(_g: dict, _s):
        with _kilit:
            return None if (d.hwnd and d.m().var_mi(d.hwnd)) else {"kapandi": True}

    ek = (" Yalnız aracın kendi deneme dosyasına dokunur; başka pencere ya da sekmeye yazmaz, onları okumaz "
          "(deneme eklentisi).")
    araclar = [
        AracTanimi(ad="not_defteri_yaz",
                   aciklama="Verilen metni aracın kendi deneme dosyasına yazar ve dosyayı Windows Not Defteri'nde açar; "
                            "pencereyi dosya adından doğrular, metni diskten geri okur." + ek,
                   sema={"type": "object", "properties": {"metin": {"type": "string",
                                                                    "description": f"yazılacak metin, en çok {EN_COK_KARAKTER} karakter"}},
                         "required": ["metin"]},
                   yan_etki="yazma", yurut=yaz,
                   anahtar=lambda g: f"{_ozet(str(g.get('metin') or ''))}:{int(time.time() // 60)}",
                   ara=ara, geri_oku=geri_oku, kaynak=KAYNAK, hedefsiz=True, masaustu=True, zaman_asimi=60),
        AracTanimi(ad="not_defteri_oku",
                   aciklama="Aracın en son yazdığı deneme dosyasının metnini diskten okur (ekrandan okumaz)." + ek,
                   sema={"type": "object", "properties": {}}, yan_etki="okuma", yurut=oku, kaynak=KAYNAK, hedefsiz=True,
                   masaustu=True, zaman_asimi=20),
        AracTanimi(ad="not_defteri_kapat",
                   aciklama="Aracın açtığı Not Defteri penceresini, yalnız hâlâ kendi dosyasını gösteren tek belgeli "
                            "pencereyse kapatır; sekmeli Not Defteri'nde kapatmaz." + ek,
                   sema={"type": "object", "properties": {}}, yan_etki="yazma", yurut=kapat,
                   anahtar=lambda _g: f"kapat:{int(time.time() // 60)}", ara=kapat_ara, geri_oku=kapat_geri_oku,
                   kaynak=KAYNAK, hedefsiz=True, masaustu=True, zaman_asimi=30),
    ]
    for a in araclar:          # testler sahte masaüstünü servis içinden de verebilsin
        a.yurut.durum = d
    return {
        "kaynaklar": [Kaynak(ad=KAYNAK, hedef_oku=lambda: {"program": "not_defteri"}, hedef_sec=lambda _h: None,
                             esit=lambda okunan, _h: bool(okunan), masaustu=True)],
        "araclar": araclar,
        "saglik": lambda: {"program": "not_defteri", "durum": "hazir"},
    }


def _ozet(m: str) -> str:
    import hashlib
    return hashlib.sha1(_duz(m).encode("utf-8")).hexdigest()[:16]
