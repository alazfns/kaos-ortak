"""Ekran görüntüsü akışı: panelden uzaktan İZLEME (yalnız görüntü; fare ve klavye kontrolü yok).

Sözleşme: mimari/MERKEZ-PROTOKOLU.md bölüm 3 (ekran / kare çerçeveleri).

  kapı → ofis  {"t":"ekran","ac":true|false}
  ofis → kapı  {"t":"kare","b64":"<JPEG base64>","w":..,"h":..,"n":sıra}  ya da  {"t":"kare","hata":"izin_kapali"|"masaustu_yok"|"kare_buyuk"|"gosterge_yok"}

`ac:true` her geldiğinde süre 30 sn uzar; `ac:false`, süre dolması ya da kapı kopması akışı durdurur. İzin ofiste kalıcı bir
işarettir (varsayılan kapalı); izin kapalıyken hiçbir kare yakalanmaz. Yakalama kapı okuyucu iş parçacığını bloklamaz:
ayrı bir iş parçacığında çalışır. Akış açıkken ofis ekranında görünür bir işaret durur (bildirim alanı simgesi + başta
bir balon, ekran_gosterge.py); işaret kurulamazsa kare yollanmaz (`gosterge_yok`).

Yakalama yalnız standart kütüphane + ctypes: GDI (StretchBlt) ile birincil ekran, GDI+ ile JPEG. Servis kullanıcı
oturumunda çalışmıyorsa (oturum 0) ya da ekran kilitliyse `masaustu_yok` döner.
"""
from __future__ import annotations

import base64
import ctypes
import hashlib
import json
import os
import threading
import time
import uuid
from ctypes import wintypes
from typing import Callable

AKIS_SURESI_SN = 30.0       # son "ac:true"dan sonra en çok bu kadar kare yollanır
KARE_ARALIGI_SN = 1.5
EN_GEC_SN = 6.0             # ekran değişmese de en geç bu sürede bir kare
EN_GENISLIK = 1280
KALITE = 50
CERCEVE_SINIRI = 400_000    # tüm JSON metni bu kadar karakteri geçmez
B64_SINIRI = 380_000        # b64 alanı için pay (JSON alanları ve kaçışlar sığsın)


class EkranHatasi(Exception):
    """Yakalama yapılamadı. `kod`: panele giden hata adı."""

    def __init__(self, mesaj: str, kod: str = "masaustu_yok"):
        super().__init__(mesaj)
        self.kod = kod


# =========================================================================== Windows yakalama (GDI + GDI+)
_gdip = None          # GDI+ başlatıldı mı: (gdiplus, jpeg_clsid, kalite_guid)
_gdip_kilidi = threading.Lock()
_dpi_denendi = False


def _guid(metin: str):
    return (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID(metin).bytes_le)


def _dpi_bilinci() -> None:
    """Ekran ölçüleri gerçek piksel olsun (yüzde 125-150 ölçekte bulanık/kırpık görüntü olmasın). Bir kez denenir."""
    global _dpi_denendi
    if _dpi_denendi:
        return
    _dpi_denendi = True
    try:
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        if u32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):      # PER_MONITOR_AWARE_V2
            return
    except Exception:
        pass
    try:
        if ctypes.WinDLL("shcore").SetProcessDpiAwareness(2) == 0:
            return
    except Exception:
        pass
    try:
        ctypes.WinDLL("user32").SetProcessDPIAware()
    except Exception:
        pass


def _gdip_hazirla():
    global _gdip
    with _gdip_kilidi:
        if _gdip is not None:
            return _gdip

        class BaslangicGirdisi(ctypes.Structure):
            _fields_ = [("surum", ctypes.c_uint32), ("hata_cagrisi", ctypes.c_void_p),
                        ("arka_is_yok", wintypes.BOOL), ("dis_kodek_yok", wintypes.BOOL)]

        g = ctypes.WinDLL("gdiplus")
        g.GdiplusStartup.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(BaslangicGirdisi), ctypes.c_void_p]
        g.GdipCreateBitmapFromHBITMAP.argtypes = [wintypes.HBITMAP, wintypes.HPALETTE, ctypes.POINTER(ctypes.c_void_p)]
        g.GdipSaveImageToStream.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
        g.GdipDisposeImage.argtypes = [ctypes.c_void_p]
        belirtec = ctypes.c_void_p()
        girdi = BaslangicGirdisi(1, None, False, False)
        if g.GdiplusStartup(ctypes.byref(belirtec), ctypes.byref(girdi), None) != 0:
            raise EkranHatasi("GDI+ başlatılamadı")
        _gdip = (g, _guid("557CF401-1A04-11D3-9A73-0000F81EF32E"), _guid("1D5BE4B5-FA4A-452D-9CDD-5DB35105E7EB"))
        return _gdip


class _EncParam(ctypes.Structure):
    _fields_ = [("guid", ctypes.c_ubyte * 16), ("adet", ctypes.c_ulong), ("tur", ctypes.c_ulong), ("deger", ctypes.c_void_p)]


class _EncParams(ctypes.Structure):
    _fields_ = [("adet", ctypes.c_ulong), ("p", _EncParam * 1)]


def _jpeg_kaydet(bmp, kalite: int) -> bytes:
    """GDI+ bitmap'ini bellekte (IStream) JPEG olarak kaydeder; diske hiçbir şey yazılmaz."""
    g, jpeg_clsid, kalite_guid = _gdip_hazirla()
    ole = ctypes.WinDLL("ole32")
    ole.CreateStreamOnHGlobal.argtypes = [ctypes.c_void_p, wintypes.BOOL, ctypes.POINTER(ctypes.c_void_p)]
    ole.GetHGlobalFromStream.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    k32 = ctypes.WinDLL("kernel32")
    k32.GlobalLock.argtypes = [ctypes.c_void_p]
    k32.GlobalLock.restype = ctypes.c_void_p
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    pstm = ctypes.c_void_p()
    if ole.CreateStreamOnHGlobal(None, True, ctypes.byref(pstm)) != 0 or not pstm.value:
        raise EkranHatasi("bellek akışı açılamadı")
    vt = ctypes.cast(ctypes.cast(pstm, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
    seek = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.c_longlong, ctypes.c_ulong,
                              ctypes.POINTER(ctypes.c_ulonglong))(vt[5])        # IStream::Seek
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])        # IUnknown::Release
    try:
        deger = ctypes.c_ulong(int(kalite))
        ep = _EncParams(1)
        ep.p[0].guid[:] = bytes(kalite_guid)
        ep.p[0].adet, ep.p[0].tur, ep.p[0].deger = 1, 4, ctypes.cast(ctypes.byref(deger), ctypes.c_void_p).value
        if g.GdipSaveImageToStream(bmp, pstm, ctypes.byref(jpeg_clsid), ctypes.byref(ep)) != 0:
            raise EkranHatasi("JPEG kaydedilemedi")
        yazilan = ctypes.c_ulonglong(0)
        if seek(pstm, 0, 1, ctypes.byref(yazilan)) != 0:                       # STREAM_SEEK_CUR: yazılan bayt sayısı
            raise EkranHatasi("JPEG boyutu okunamadı")
        hg = ctypes.c_void_p()
        if ole.GetHGlobalFromStream(pstm, ctypes.byref(hg)) != 0:
            raise EkranHatasi("JPEG belleği okunamadı")
        isaret = k32.GlobalLock(hg)
        if not isaret:
            raise EkranHatasi("JPEG belleği kilitlenemedi")
        try:
            return ctypes.string_at(isaret, int(yazilan.value))
        finally:
            k32.GlobalUnlock(hg)
    finally:
        release(pstm)


def _ekrani_al(genislik: int):
    """Birincil ekranı `genislik` pikseli aşmayacak biçimde küçülterek GDI+ bitmap'ine alır. (bitmap, w, h) döner."""
    _dpi_bilinci()
    u32, g32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)
    u32.GetDC.argtypes, u32.GetDC.restype = [wintypes.HWND], wintypes.HDC
    u32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    g32.CreateCompatibleDC.argtypes, g32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
    g32.CreateCompatibleBitmap.argtypes, g32.CreateCompatibleBitmap.restype = [wintypes.HDC, ctypes.c_int, ctypes.c_int], wintypes.HBITMAP
    g32.SelectObject.argtypes, g32.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
    g32.SetStretchBltMode.argtypes = [wintypes.HDC, ctypes.c_int]
    g32.SetBrushOrgEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    g32.StretchBlt.argtypes = [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.DWORD]
    g32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    g32.DeleteDC.argtypes = [wintypes.HDC]
    sw, sh = u32.GetSystemMetrics(0), u32.GetSystemMetrics(1)
    if sw <= 0 or sh <= 0:
        raise EkranHatasi("ekran ölçüsü okunamadı")
    ow = min(sw, int(genislik))
    oh = max(1, round(sh * ow / sw))
    g, _, _ = _gdip_hazirla()
    sdc = u32.GetDC(None)
    if not sdc:
        raise EkranHatasi("ekran bağlamı alınamadı")
    mdc = hbm = eski = None
    try:
        mdc = g32.CreateCompatibleDC(sdc)
        hbm = g32.CreateCompatibleBitmap(sdc, ow, oh)
        if not mdc or not hbm:
            raise EkranHatasi("bellek bitmap'i oluşturulamadı")
        eski = g32.SelectObject(mdc, hbm)
        g32.SetStretchBltMode(mdc, 4)                      # HALFTONE: küçültmede yumuşak sonuç
        g32.SetBrushOrgEx(mdc, 0, 0, None)
        if not g32.StretchBlt(mdc, 0, 0, ow, oh, sdc, 0, 0, sw, sh, 0x00CC0020 | 0x40000000):   # SRCCOPY | CAPTUREBLT
            raise EkranHatasi("ekran kopyalanamadı")
        g32.SelectObject(mdc, eski)
        eski = None
        bmp = ctypes.c_void_p()
        if g.GdipCreateBitmapFromHBITMAP(hbm, None, ctypes.byref(bmp)) != 0 or not bmp.value:
            raise EkranHatasi("GDI+ bitmap'i oluşturulamadı")
        return bmp, ow, oh
    finally:
        if eski is not None and mdc:
            g32.SelectObject(mdc, eski)
        if hbm:
            g32.DeleteObject(hbm)
        if mdc:
            g32.DeleteDC(mdc)
        u32.ReleaseDC(None, sdc)


def yakala_jpeg(en_genislik: int = EN_GENISLIK, kalite: int = KALITE, en_cok_b64: int = B64_SINIRI) -> tuple[bytes, int, int]:
    """Birincil ekranın JPEG görüntüsü: (bayt, genişlik, yükseklik). base64'ü `en_cok_b64` karakteri geçmez:
    sığmazsa önce kalite, sonra boyut düşürülür. Yakalanamazsa EkranHatasi('masaustu_yok')."""
    if os.name != "nt":
        raise EkranHatasi("ekran yakalama yalnız Windows'ta")
    try:
        from kaos_cekirdek.yurutucu import masaustu_kilitli_mi, oturum_kimligi
        if oturum_kimligi() == 0:
            raise EkranHatasi("servis oturum 0'da: kullanıcı masaüstüne erişemez")
        if masaustu_kilitli_mi():
            raise EkranHatasi("ekran kilitli")
    except EkranHatasi:
        raise
    except Exception:
        pass          # oturum bilgisi okunamadıysa yakalamayı yine dene
    g, _, _ = _gdip_hazirla()
    genislik = int(en_genislik)
    while True:
        bmp, w, h = _ekrani_al(genislik)
        try:
            for k in (kalite, 40, 30, 20, 12):
                if k > kalite:
                    continue
                veri = _jpeg_kaydet(bmp, k)
                if (len(veri) + 2) // 3 * 4 <= en_cok_b64:
                    return veri, w, h
        finally:
            g.GdipDisposeImage(bmp)
        if genislik <= 320:
            raise EkranHatasi("görüntü sınıra sığdırılamadı", "kare_buyuk")
        genislik = int(genislik * 0.75)


# =========================================================================== akış döngüsü
class EkranAkisi:
    """Panelin izlediği süre boyunca ~1,5 sn'de bir kare yollar.

    gonder(kare: dict) -> bool   kapıya çerçeve yollar; bağlantı yoksa False (akış durur)
    izin() -> bool               ekran izleme izni açık mı (her yakalamadan önce ve her gönderimden hemen önce sorulur)
    yakala() -> (jpeg, w, h)     testlerde sahte yakalayıcı verilebilir
    gosterge                     ofis ekranındaki görünür işaret: goster() -> bool, kaldir(), calisiyor (bool).
                                 None ise Windows bildirim alanı simgesi (ekran_gosterge.TepsiGostergesi) kullanılır.
                                 Gösterge kurulamazsa ya da akış sürerken düşerse kare yollanmaz: `gosterge_yok`.

    Kareler arası en az `aralik` her koşulda korunur (kapat/ac yarışı ya da akışın yeniden başlaması dahil).
    """

    def __init__(self, gonder: Callable[[dict], bool], izin: Callable[[], bool], log: Callable[[str], None] = print,
                 yakala: Callable[[], tuple[bytes, int, int]] = yakala_jpeg, aralik: float = KARE_ARALIGI_SN,
                 sure: float = AKIS_SURESI_SN, en_gec: float = EN_GEC_SN, gosterge=None):
        self._gonder, self._izin, self.log, self._yakala = gonder, izin, log, yakala
        self.aralik, self.sure, self.en_gec = aralik, sure, en_gec
        if gosterge is None:
            from .ekran_gosterge import TepsiGostergesi
            gosterge = TepsiGostergesi(log)
        self._gosterge = gosterge
        self._kilit = threading.Lock()
        self._uyan = threading.Event()
        self._bitis = 0.0            # bu zamana (monotonic) kadar akış sürer; 0 = durdu
        self._calisiyor = False
        self._son_yakalama = float("-inf")
        self._n = 0

    @property
    def acik(self) -> bool:
        with self._kilit:
            return self._calisiyor and time.monotonic() < self._bitis

    def ac(self) -> None:
        """Kapıdan `ekran ac:true` geldi (kapı okuyucu iş parçacığından çağrılır; bloklamaz)."""
        if not self._izinli():
            self._hata("izin_kapali")
            return
        with self._kilit:
            self._bitis = time.monotonic() + self.sure
            if self._calisiyor:
                return
            self._calisiyor = True
        threading.Thread(target=self._dongu, name="ofis-ekran", daemon=True).start()

    def kapat(self) -> None:
        """`ac:false`, izin kapatma ya da kapı kopması: akış durur."""
        with self._kilit:
            self._bitis = 0.0
        self._uyan.set()

    durdur = kapat

    def _izinli(self) -> bool:
        try:
            return bool(self._izin())
        except Exception:
            return False

    def _hata(self, kod: str) -> None:
        try:
            self._gonder({"t": "kare", "hata": kod})
        except Exception:
            pass

    def _suruyor(self) -> bool:
        with self._kilit:
            return time.monotonic() < self._bitis

    def _aralik_bekle(self) -> bool:
        """Son yakalamadan bu yana en az `aralik` geçene kadar bekler. Akış bu sırada kapanırsa False.
        `_uyan` her uyanışta temizlenir: kurulu kalmış bir olay beklemeyi asla sıfıra indirmez."""
        while True:
            with self._kilit:
                simdi = time.monotonic()
                if simdi >= self._bitis:
                    return False
                kalan = self._son_yakalama + self.aralik - simdi
            if kalan <= 0:
                return True
            self._uyan.wait(kalan)
            self._uyan.clear()

    def _gosterge_kur(self) -> bool:
        try:
            if self._gosterge.goster():
                return True
            self.log("[ekran] gösterge kurulamadı: kare yollanmaz")
        except Exception as e:
            self.log(f"[ekran] gösterge hatası: {e!r}")
        return False

    def _gosterge_kaldir(self) -> None:
        try:
            self._gosterge.kaldir()
        except Exception as e:
            self.log(f"[ekran] gösterge kaldırılamadı: {e!r}")

    def _gosterge_duruyor(self) -> bool:
        try:
            return bool(getattr(self._gosterge, "calisiyor", True))
        except Exception:
            return False

    def _dongu(self) -> None:
        try:
            while True:
                hatali = self._tur()
                # Çıkış kararı ve `_calisiyor` aynı kilitte: araya giren `ac()` ya bu döngüyü sürdürür ya yenisini açar.
                with self._kilit:
                    if hatali or time.monotonic() >= self._bitis:
                        self._calisiyor = False
                        if hatali:                 # hatayla çıktı: yeniden `ac:true` başlatır
                            self._bitis = 0.0
                        return
                # kapanırken yeniden `ac:true` geldi: aynı iş parçacığında sürer (iki döngü hiç üst üste binmez)
        except BaseException:
            with self._kilit:
                self._calisiyor = False
                self._bitis = 0.0
            raise

    def _tur(self) -> bool:
        """Göstergeyi kurar, akış sürdükçe kare yollar, göstergeyi kaldırır. Hatayla bittiyse True."""
        if not self._gosterge_kur():
            self._gosterge_kaldir()
            self._hata("gosterge_yok")
            return True
        son_ozet, son_gonderim = None, float("-inf")
        try:
            while True:
                if not self._aralik_bekle():
                    return False
                if not self._izinli():
                    self._hata("izin_kapali")
                    return True
                t0 = time.monotonic()
                with self._kilit:
                    self._son_yakalama = t0
                try:
                    jpeg, w, h = self._yakala()
                except EkranHatasi as e:
                    self.log(f"[ekran] yakalanamadı: {e}")
                    self._hata(e.kod)
                    return True
                except Exception as e:
                    self.log(f"[ekran] yakalama hatası: {e!r}")
                    self._hata("masaustu_yok")
                    return True
                ozet = hashlib.md5(jpeg).digest()
                if ozet != son_ozet or t0 - son_gonderim >= self.en_gec:
                    kare = {"t": "kare", "b64": base64.b64encode(jpeg).decode("ascii"), "w": int(w), "h": int(h), "n": self._n + 1}
                    if len(json.dumps(kare, ensure_ascii=False)) > CERCEVE_SINIRI:
                        self.log("[ekran] kare sınırı aştı, yollanmadı")
                        self._hata("kare_buyuk")
                        return True
                    # Gönderimden hemen önce: izin yakalama sırasında kapatıldıysa, akış kapandıysa ya da gösterge
                    # düştüyse bu kare gitmez.
                    if not self._izinli():
                        self._hata("izin_kapali")
                        return True
                    if not self._suruyor():
                        return False
                    if not self._gosterge_duruyor():
                        self.log("[ekran] gösterge düştü: akış durdu")
                        self._hata("gosterge_yok")
                        return True
                    if not self._gonder(kare):
                        return True                # kapı bağlı değil
                    self._n += 1
                    son_ozet, son_gonderim = ozet, t0
        finally:
            self._gosterge_kaldir()
