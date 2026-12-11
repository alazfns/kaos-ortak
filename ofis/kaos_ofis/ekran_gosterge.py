"""Ofis ekranında görünür işaret: panelden ekran izlenirken bildirim alanında (saat yanında) bir simge durur.

Akış başlarken simge eklenir ve bir kez balon bildirimi çıkar ("KAOS: ekran panelden izleniyor"); akış durunca simge
kalkar. KVKK: ofisteki kişi izlendiğini görebilmelidir. Gösterge kurulamazsa ekran.py kare yollamaz (`gosterge_yok`).

Yalnız standart kütüphane + ctypes (Shell_NotifyIconW). Simge, kendi mesaj döngüsü olan ayrı bir iş parçacığındaki
gizli (hiç gösterilmeyen) bir pencereye bağlıdır. Gezgin yeniden başlarsa ("TaskbarCreated") simge yeniden eklenir.
Bu iş parçacığındaki her hata yakalanır ve günlüğe yazılır; ofis servisini düşürmez.
"""
from __future__ import annotations

import ctypes
import os
import threading
from ctypes import wintypes
from typing import Callable

BASLIK = "KAOS"
BALON = "KAOS: ekran panelden izleniyor"
IPUCU = "KAOS: ekran panelden izleniyor (yalnız görüntü)"

_WM_DESTROY, _WM_CLOSE, _WM_USER = 0x0002, 0x0010, 0x0400
_NIM_ADD, _NIM_MODIFY, _NIM_DELETE, _NIM_SETVERSION = 0, 1, 2, 4
_NIF_MESSAGE, _NIF_ICON, _NIF_TIP, _NIF_INFO, _NIF_SHOWTIP = 0x01, 0x02, 0x04, 0x10, 0x80
_NIIF_WARNING = 0x02
_IDI_WARNING = 32515
_SIMGE_ID = 1

_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class _WNDCLASSEXW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("style", wintypes.UINT), ("lpfnWndProc", _WNDPROC),
                ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON), ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR), ("hIconSm", wintypes.HICON)]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT), ("uFlags", wintypes.UINT),
                ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HICON), ("szTip", wintypes.WCHAR * 128),
                ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD), ("szInfo", wintypes.WCHAR * 256),
                ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64), ("dwInfoFlags", wintypes.DWORD),
                ("guidItem", ctypes.c_ubyte * 16), ("hBalloonIcon", wintypes.HICON)]


def _api():
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    sh = ctypes.WinDLL("shell32", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetModuleHandleW.argtypes, k32.GetModuleHandleW.restype = [wintypes.LPCWSTR], wintypes.HMODULE
    u32.RegisterClassExW.argtypes, u32.RegisterClassExW.restype = [ctypes.POINTER(_WNDCLASSEXW)], wintypes.ATOM
    u32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
                                    wintypes.HINSTANCE, wintypes.LPVOID]
    u32.CreateWindowExW.restype = wintypes.HWND
    u32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.DefWindowProcW.restype = _LRESULT
    u32.DestroyWindow.argtypes = [wintypes.HWND]
    u32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u32.PostQuitMessage.argtypes = [ctypes.c_int]
    u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    u32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    u32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    u32.DispatchMessageW.restype = _LRESULT
    u32.LoadIconW.argtypes, u32.LoadIconW.restype = [wintypes.HINSTANCE, wintypes.LPVOID], wintypes.HICON
    u32.RegisterWindowMessageW.argtypes, u32.RegisterWindowMessageW.restype = [wintypes.LPCWSTR], wintypes.UINT
    sh.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
    sh.Shell_NotifyIconW.restype = wintypes.BOOL
    return u32, sh, k32


class TepsiGostergesi:
    """goster() simgeyi ekler ve balonu bir kez çıkarır (kurulduysa True); kaldir() simgeyi kaldırır.
    `calisiyor`: simge şu an duruyor mu (iş parçacığı beklenmedik biçimde biterse False olur)."""

    def __init__(self, log: Callable[[str], None] = print, bekleme_sn: float = 5.0):
        self.log, self.bekleme_sn = log, bekleme_sn
        self._kilit = threading.Lock()
        self._is: threading.Thread | None = None
        self._hwnd = None
        self._hazir = threading.Event()
        self._basarili = False

    @property
    def calisiyor(self) -> bool:
        with self._kilit:
            return self._basarili and self._is is not None and self._is.is_alive()

    def goster(self) -> bool:
        if os.name != "nt":
            self.log("[ekran] gösterge yalnız Windows'ta")
            return False
        with self._kilit:
            if self._is is not None and self._is.is_alive():
                return self._basarili
            self._hazir.clear()
            self._basarili, self._hwnd = False, None
            self._is = threading.Thread(target=self._calis, name="ofis-ekran-gosterge", daemon=True)
            self._is.start()
        if not self._hazir.wait(self.bekleme_sn):
            self.log("[ekran] gösterge zamanında kurulamadı")
            self.kaldir()
            return False
        return self._basarili

    def kaldir(self) -> None:
        with self._kilit:
            is_, hwnd = self._is, self._hwnd
        if is_ is None:
            return
        try:
            if hwnd:
                u32, _, _ = _api()
                u32.PostMessageW(hwnd, _WM_CLOSE, 0, 0)
        except Exception as e:
            self.log(f"[ekran] gösterge kaldırma isteği: {e!r}")
        is_.join(self.bekleme_sn)
        if is_.is_alive():
            self.log("[ekran] gösterge iş parçacığı zamanında bitmedi")
        with self._kilit:
            if self._is is is_:
                self._is, self._hwnd, self._basarili = None, None, False

    # ------------------------------------------------------------------ gösterge iş parçacığı
    def _calis(self) -> None:
        sinif = f"KaosEkranGosterge{threading.get_ident()}"
        u32 = hinst = None
        try:
            u32, sh, k32 = _api()
            hinst = k32.GetModuleHandleW(None)
            taskbar = u32.RegisterWindowMessageW("TaskbarCreated")
            geri_cagri = _WM_USER + 1
            simge = u32.LoadIconW(None, ctypes.c_void_p(_IDI_WARNING))

            def nid(bayrak: int, balon: bool = False) -> _NOTIFYICONDATAW:
                n = _NOTIFYICONDATAW()
                n.cbSize = ctypes.sizeof(_NOTIFYICONDATAW)
                n.hWnd, n.uID, n.uFlags = hwnd_kutu[0], _SIMGE_ID, bayrak
                n.uCallbackMessage, n.hIcon, n.szTip = geri_cagri, simge, IPUCU
                if balon:
                    n.szInfo, n.szInfoTitle, n.dwInfoFlags = BALON, BASLIK, _NIIF_WARNING
                return n

            def ekle(balon: bool) -> bool:
                n = nid(_NIF_MESSAGE | _NIF_ICON | _NIF_TIP | _NIF_SHOWTIP | (_NIF_INFO if balon else 0), balon)
                if not sh.Shell_NotifyIconW(_NIM_ADD, ctypes.byref(n)):
                    return False
                n.uVersion = 4                                          # NOTIFYICON_VERSION_4
                sh.Shell_NotifyIconW(_NIM_SETVERSION, ctypes.byref(n))
                return True

            def wndproc(hwnd, msg, wp, lp):
                try:
                    if msg == _WM_DESTROY:
                        sh.Shell_NotifyIconW(_NIM_DELETE, ctypes.byref(nid(0)))
                        u32.PostQuitMessage(0)
                        return 0
                    if taskbar and msg == taskbar:                       # gezgin yeniden başladı: simge geri gelsin
                        if not ekle(False):
                            self.log("[ekran] gösterge gezgin yeniden başlayınca eklenemedi")
                        return 0
                except Exception as e:
                    self.log(f"[ekran] gösterge pencere işleyicisi: {e!r}")
                return u32.DefWindowProcW(hwnd, msg, wp, lp)

            hwnd_kutu = [None]
            self._wndproc = _WNDPROC(wndproc)                            # çöpe gitmesin
            wc = _WNDCLASSEXW()
            wc.cbSize = ctypes.sizeof(_WNDCLASSEXW)
            wc.lpfnWndProc, wc.hInstance, wc.lpszClassName = self._wndproc, hinst, sinif
            if not u32.RegisterClassExW(ctypes.byref(wc)):
                raise OSError(ctypes.get_last_error(), "RegisterClassExW")
            hwnd = u32.CreateWindowExW(0, sinif, "KAOS ekran göstergesi", 0, 0, 0, 0, 0, None, None, hinst, None)
            if not hwnd:
                raise OSError(ctypes.get_last_error(), "CreateWindowExW")
            hwnd_kutu[0] = hwnd
            if not ekle(True):
                u32.DestroyWindow(hwnd)
                raise OSError(ctypes.get_last_error(), "Shell_NotifyIconW")
            with self._kilit:
                self._hwnd, self._basarili = hwnd, True
            self._hazir.set()
            msg = wintypes.MSG()
            while u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u32.TranslateMessage(ctypes.byref(msg))
                u32.DispatchMessageW(ctypes.byref(msg))
        except Exception as e:
            self.log(f"[ekran] gösterge kurulamadı: {e!r}")
        finally:
            with self._kilit:
                self._basarili = False
            self._hazir.set()
            try:
                if u32 is not None:
                    u32.UnregisterClassW(sinif, hinst)
            except Exception:
                pass
