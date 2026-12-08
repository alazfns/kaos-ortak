"""Ofis kimliğinin (kapı, model ve panel anahtarları) diskte korunması.

Windows'ta DPAPI kullanılır: dosya başka bir bilgisayara kopyalanırsa (yedek, senkron klasörü, çalınan disk
görüntüsü) açılamaz. Varsayılan kapsam makinedir, çünkü eşleştirmeyi yapan kullanıcı ile servisi çalıştıran
hesap farklı olabilir; bu kapsamda aynı bilgisayardaki yönetici dosyayı açabilir. Bunu daraltan şey dosya
izinleridir (kur.ps1 klasörü yalnız SYSTEM, Administrators ve servis kullanıcısına açar).

Windows dışında (geliştirme ve test) koruma yoktur: dosya düz yazılır, yalnız sahibi okuyabilir.
"""
from __future__ import annotations

import json
import os

_KORUMALI, _DUZ = b"KAOS1\n", b"KAOS0\n"
_ENTROPI = b"kaos-ofis-kimlik-v1"


class KimlikHatasi(Exception):
    pass


def _dpapi(veri: bytes, koru: bool, makine: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    P = ctypes.POINTER(BLOB)
    crypt32.CryptProtectData.argtypes = [P, wintypes.LPCWSTR, P, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, P]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [P, ctypes.c_void_p, P, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, P]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL

    def blob(b: bytes):
        tampon = ctypes.create_string_buffer(b, len(b))
        return BLOB(len(b), ctypes.cast(tampon, ctypes.POINTER(ctypes.c_char))), tampon

    giris, _g = blob(veri)
    entropi, _e = blob(_ENTROPI)
    cikis = BLOB()
    UI_YOK, MAKINE = 0x1, 0x4
    if koru:
        ok = crypt32.CryptProtectData(ctypes.byref(giris), "KAOS ofis kimliği", ctypes.byref(entropi), None, None,
                                      UI_YOK | (MAKINE if makine else 0), ctypes.byref(cikis))
    else:
        ok = crypt32.CryptUnprotectData(ctypes.byref(giris), None, ctypes.byref(entropi), None, None, UI_YOK,
                                        ctypes.byref(cikis))
    if not ok:
        raise KimlikHatasi(f"DPAPI hatası (Windows kodu {ctypes.get_last_error()})")
    try:
        return ctypes.string_at(cikis.pbData, cikis.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(cikis.pbData, ctypes.c_void_p))


def _atomik_yaz(yol: str, veri: bytes) -> None:
    gecici = yol + ".yeni"
    with open(gecici, "wb") as f:
        f.write(veri)
        f.flush()
        os.fsync(f.fileno())
    os.replace(gecici, yol)


def kimlik_yaz(yol: str, kimlik: dict, makine: bool = True) -> bool:
    """Kimliği yazar. Dönen değer: korumalı mı (False = düz dosya, yalnız geliştirme)."""
    ham = json.dumps(kimlik, ensure_ascii=False).encode("utf-8")
    if os.name == "nt":
        _atomik_yaz(yol, _KORUMALI + _dpapi(ham, True, makine))
        return True
    _atomik_yaz(yol, _DUZ + ham)
    os.chmod(yol, 0o600)
    return False


def kimlik_oku(yol: str) -> dict:
    try:
        with open(yol, "rb") as f:
            veri = f.read()
    except FileNotFoundError:
        raise KimlikHatasi("kimlik dosyası yok: önce eşleştirme yapın (python -m kaos_ofis esle)")
    try:
        if veri.startswith(_KORUMALI):
            if os.name != "nt":
                raise KimlikHatasi("kimlik dosyası Windows'ta korunmuş; bu sistemde açılamaz")
            return json.loads(_dpapi(veri[len(_KORUMALI):], False, True).decode("utf-8"))
        if veri.startswith(_DUZ):
            return json.loads(veri[len(_DUZ):].decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        pass
    raise KimlikHatasi("kimlik dosyası okunamadı (bozuk ya da başka bilgisayarda oluşturulmuş): yeniden eşleştirin")
