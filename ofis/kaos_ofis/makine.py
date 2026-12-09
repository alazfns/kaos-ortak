"""Bilgisayarın parmak izi: ofis kimliği hangi bilgisayarda eşleştirildiyse yalnız orada kullanılır.

Parmak izi eşleştirmede panele bildirilir, kimlik dosyasına yazılır ve panele giden her imzalı istekte yeniden
gönderilir. Servis açılırken kimlikteki iz ile bu bilgisayarınki karşılaştırılır; panel de her istekte karşılaştırır.
İz, Windows'un bilgisayar kimliği (MachineGuid) ile anakartın kimliğinden (SMBIOS UUID) türetilir; ikisi de ham
haliyle hiçbir yere gönderilmez, yalnız özetleri gider.

Sınırı: bu bir kilittir, kanıt değil. Kimlik dosyası başka bilgisayarda zaten açılmaz (sifre.py, DPAPI); iz, anahtarı
bu bilgisayardan elle çıkarıp başka yerde değiştirilmemiş yazılımla kullanmayı da keser. Yazılımı değiştirip izi taklit
eden biri bununla durdurulamaz; ona karşı merkezdeki "cihazı iptal et" ve tek kullanımlık eşleştirme vardır.
"""
from __future__ import annotations

import hashlib
import os
import re

_SURUM = "kaos-makine-v1"
_PARMAK_RE = re.compile(r"^[0-9a-f]{64}$")


def _windows_guid() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
                            winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            return str(winreg.QueryValueEx(k, "MachineGuid")[0]).strip().lower()
    except (OSError, ImportError, ValueError):
        return ""


def _smbios_uuid() -> str:
    """Anakartın kimliği (SMBIOS tür 1, UUID alanı). Okunamazsa ya da boşsa (hepsi 00 / FF) boş metin."""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.GetSystemFirmwareTable.argtypes = [wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
        k32.GetSystemFirmwareTable.restype = wintypes.UINT
        rsmb = 0x52534D42
        n = k32.GetSystemFirmwareTable(rsmb, 0, None, 0)
        if not n or n > 1 << 20:
            return ""
        tampon = ctypes.create_string_buffer(n)
        if k32.GetSystemFirmwareTable(rsmb, 0, tampon, n) != n:
            return ""
        veri = tampon.raw[8:]                      # baştaki 8 bayt: RawSMBIOSData başlığı
    except (OSError, AttributeError, ImportError, ValueError):
        return ""
    i = 0
    while i + 4 <= len(veri):
        tur, uzunluk = veri[i], veri[i + 1]
        if uzunluk < 4:
            break
        if tur == 1 and uzunluk >= 0x19 and i + 24 <= len(veri):
            u = veri[i + 8:i + 24]
            return "" if u in (b"\x00" * 16, b"\xff" * 16) else u.hex()
        if tur == 127:
            break
        j = i + uzunluk                            # biçimli bölümün ardından metinler gelir, çift 00 ile biter
        while j + 1 < len(veri) and veri[j:j + 2] != b"\x00\x00":
            j += 1
        i = j + 2
    return ""


def _kaynaklar() -> list[str]:
    """Parmak izinin türetildiği ham parçalar (testte bu işlev değiştirilir). Boş liste: iz çıkarılamıyor."""
    if os.name == "nt":
        guid = _windows_guid()
        if not guid:
            return []
        kart = _smbios_uuid()
        return ["guid:" + guid] + (["kart:" + kart] if kart else [])
    for yol in ("/etc/machine-id", "/var/lib/dbus/machine-id"):       # yalnız geliştirme ve test
        try:
            with open(yol, encoding="ascii") as f:
                kimlik = f.read().strip()
            if kimlik:
                return ["kimlik:" + kimlik]
        except (OSError, UnicodeDecodeError):
            pass
    return []


def parmak() -> str:
    """Bu bilgisayarın izi: 64 onaltılık karakter. Çıkarılamıyorsa boş metin (kilit o zaman uygulanmaz)."""
    parcalar = _kaynaklar()
    if not parcalar:
        return ""
    return hashlib.sha256("\n".join([_SURUM] + parcalar).encode("utf-8")).hexdigest()


def gecerli(iz: object) -> bool:
    return isinstance(iz, str) and bool(_PARMAK_RE.match(iz))


def kisa(iz: str) -> str:
    """Ekranda ve günlükte gösterilen kısa biçim."""
    return iz[-8:] if gecerli(iz) else ""
