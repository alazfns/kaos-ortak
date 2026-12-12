"""Masaüstü selamı: servis açıldıktan sonra panele ilk kez bağlandığında kullanıcının masaüstüne `KAOS-Merhaba.txt` bırakır.

Amaç: botun o bilgisayarda gerçekten çalışıp panele bağlandığını ekrana bakan herkesin görmesi (deneme ofisi).
Servis her açıldığında bir kez çalışır; panel bağlantısı kopup yeniden kurulunca tekrar yazmaz.

Güvenli tasarım:
- Yalnız tek bir dosyaya dokunur: masaüstündeki `KAOS-Merhaba.txt`. Başka dosya okunmaz, silinmez, açılmaz.
- O adla bir dosya varsa ve ilk satırı bizim işaretimiz değilse (kullanıcının kendi dosyası) üstüne yazılmaz.
- Servis Windows hizmeti olarak oturum 0'da çalışıyorsa kullanıcının masaüstü yoktur: hiçbir şey yazılmaz.

Ayar (`ofis.json`): `"masaustu_selam": true | false`. Yazılmamışsa deneme ofisinde açık, gerçek ofiste kapalıdır.
"""
from __future__ import annotations

import os
import time

DOSYA_ADI = "KAOS-Merhaba.txt"
ISARET = "Merhaba! 👋"


class SelamHatasi(Exception):
    pass


def masaustu_klasoru() -> str:
    """Kullanıcının gerçek masaüstü klasörü (OneDrive'a taşınmışsa oradaki)."""
    if os.name == "nt":
        try:
            import ctypes
            import uuid
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]

            u = uuid.UUID("{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}")   # FOLDERID_Desktop
            g = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
            yol = ctypes.c_wchar_p()
            shell32, ole32 = ctypes.windll.shell32, ctypes.windll.ole32
            if shell32.SHGetKnownFolderPath(ctypes.byref(g), 0, None, ctypes.byref(yol)) == 0:
                try:
                    if yol.value:
                        return yol.value
                finally:
                    ole32.CoTaskMemFree(yol)
        except Exception:
            pass
    return os.path.join(os.path.expanduser("~"), "Desktop")


def oturum_sifir_mi() -> bool:
    if os.name != "nt":
        return False
    try:
        from kaos_cekirdek.yurutucu import oturum_kimligi
        return oturum_kimligi() == 0
    except Exception:
        return False


def metin(ofis_adi: str, zaman: float | None = None) -> str:
    saat = time.strftime("%d.%m.%Y %H:%M", time.localtime(zaman or time.time()))
    ad = f" ({ofis_adi})" if ofis_adi else ""
    return (f"{ISARET}\n\n"
            f"KAOS botu bu bilgisayarda çalışmaya başladı ve panele bağlandı{ad}.\n"
            f"Saat: {saat}\n\n"
            "Bu dosyayı KAOS ofis servisi bıraktı. Silebilirsin; servis bir sonraki açılışta yeniden yazar.\n")


def birak(ofis_adi: str = "", klasor: str | None = None) -> str:
    """Selam dosyasını yazar, yolunu döndürür. Yazamazsa SelamHatasi."""
    if klasor is None:
        klasor = os.environ.get("KAOS_SELAM_KLASORU") or None   # testler ve deneme için yönlendirme
    if klasor is None:
        if oturum_sifir_mi():
            raise SelamHatasi("servis oturum 0'da çalışıyor: kullanıcı masaüstü yok")
        klasor = masaustu_klasoru()
    if not os.path.isdir(klasor):
        raise SelamHatasi(f"masaüstü klasörü bulunamadı: {klasor}")
    yol = os.path.join(klasor, DOSYA_ADI)
    if os.path.exists(yol):
        try:
            with open(yol, encoding="utf-8-sig") as f:
                ilk = f.readline().strip()
        except (OSError, UnicodeDecodeError):
            ilk = ""
        if ilk != ISARET:
            raise SelamHatasi(f"masaüstünde aynı adlı başka bir dosya var, dokunulmadı: {DOSYA_ADI}")
    gecici = yol + ".yeni"
    try:
        with open(gecici, "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(metin(ofis_adi))
        os.replace(gecici, yol)
    except OSError as h:
        try:
            os.remove(gecici)
        except OSError:
            pass
        raise SelamHatasi(f"selam dosyası yazılamadı: {h}")
    return yol
