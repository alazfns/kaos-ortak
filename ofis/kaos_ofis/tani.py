"""Salt-okur tanı: kurulumun neresi hazır, neresi değil. Hiçbir şeyi değiştirmez, programa yazmaz.

Her denetim ayrı bir satırdır ve birbirinin kanıtı sayılmaz: "panel açılıyor" olması "WhatsApp bağlı" ya da
"muhasebe programı hazır" demek değildir. Merkeze yalnız `ozet` gider: sayı ve evet/hayır; firma adı,
veritabanı adı, dosya yolu taşımaz.
"""
from __future__ import annotations

import os
import platform
import shutil
import socket
import sqlite3
import sys
import time
import urllib.error
import urllib.request

from . import SURUM, makine

IYI, UYARI, KOTU, BILGI = "iyi", "uyari", "kotu", "bilgi"


def _satir(ad: str, hal: str, aciklama: str, deger=None) -> dict:
    return {"ad": ad, "hal": hal, "aciklama": aciklama, "deger": deger}


def _http(url: str, basliklar: dict | None = None, zaman_asimi: float = 8.0) -> int | None:
    try:
        # İstemci adı şart: Cloudflare, Python'un varsayılan adını 403 (hata 1010) ile reddeder.
        istek = urllib.request.Request(url, headers={"User-Agent": "kaos-ofis/1", **(basliklar or {})})
        with urllib.request.urlopen(istek, timeout=zaman_asimi) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return None


def calistir(ayar, kimlik: dict | None, eklentiler=None, canli: dict | None = None) -> list[dict]:
    """`canli`: çalışan servisin bildiği anlık durum ({"kapi": bool, "masaustu": bool, "kopru": str, ...})."""
    s: list[dict] = []
    canli = canli or {}
    try:
        from kaos_cekirdek.yurutucu import masaustu_kilitli_mi, oturum_kimligi
        oturum, kilitli = oturum_kimligi(), masaustu_kilitli_mi()
    except Exception:
        oturum, kilitli = None, None

    s.append(_satir("surum", BILGI, f"kaos-ofis {SURUM}, Python {platform.python_version()}, {platform.system()} {platform.release()}",
                    SURUM))
    s.append(_satir("bilgisayar", BILGI, socket.gethostname()))
    if os.name == "nt":
        if oturum == 0:
            s.append(_satir("oturum", UYARI, "servis oturumunda (oturum 0) çalışıyor: masaüstü araçları için kullanıcı "
                                             "oturumunda yürütücü gerekir", 0))
        else:
            s.append(_satir("oturum", UYARI if kilitli else IYI,
                            f"kullanıcı oturumu {oturum}" + (", ekran kilitli" if kilitli else ", masaüstü açık"), oturum))

    # veri klasörü ve iş deposu
    try:
        os.makedirs(ayar.dizin, exist_ok=True)
        deneme = os.path.join(ayar.dizin, ".yazma-denemesi")
        with open(deneme, "w") as f:
            f.write("x")
        os.remove(deneme)
        bos = shutil.disk_usage(ayar.dizin).free / 2 ** 30
        s.append(_satir("veri_klasoru", IYI if bos > 1 else UYARI, f"yazılabilir, {bos:.1f} GB boş", round(bos, 1)))
    except OSError as h:
        s.append(_satir("veri_klasoru", KOTU, f"yazılamıyor: {h}"))
    if os.path.exists(ayar.db_yolu):
        try:
            db = sqlite3.connect(f"file:{ayar.db_yolu}?mode=ro", uri=True, timeout=5)
            saglam = db.execute("PRAGMA quick_check").fetchone()[0] == "ok"
            surum = db.execute("PRAGMA user_version").fetchone()[0]
            db.close()
            s.append(_satir("is_deposu", IYI if saglam else KOTU, f"şema sürümü {surum}, bütünlük {'tamam' if saglam else 'BOZUK'}", saglam))
        except sqlite3.Error as h:
            s.append(_satir("is_deposu", KOTU, f"açılamadı: {h}"))
    else:
        s.append(_satir("is_deposu", BILGI, "henüz yok (ilk çalıştırmada oluşur)"))

    # eşleştirme ve merkez
    if not ayar.eslesti() or not kimlik:
        s.append(_satir("esleme", KOTU, "bu bilgisayar bir ofisle eşleştirilmemiş (python -m kaos_ofis esle)"))
    else:
        iz = makine.kisa(kimlik.get("makine") or "")
        s.append(_satir("esleme", IYI, f"ofis kimliği var, nesil {ayar.nesil}" +
                        (f", bu bilgisayara kilitli (iz …{iz})" if iz else ", makine kilidi yok"), ayar.nesil))
        t0 = time.time()
        http = _http(ayar.panel_url.rstrip("/") + "/api/zaman")
        s.append(_satir("panel", IYI if http == 200 else KOTU,
                        f"ulaşılıyor ({int((time.time() - t0) * 1000)} ms)" if http == 200 else f"ulaşılamıyor (HTTP {http})", http == 200))
        if ayar.model_url and kimlik.get("model_belirtec"):
            http = _http(ayar.model_tabani() + "/models", {"Authorization": f"Bearer {kimlik['model_belirtec']}"})
            acik = {200: (IYI, "model geçidi kimliği kabul etti"), 401: (KOTU, "model geçidi anahtarı kabul etmedi"),
                    403: (KOTU, "cihaz kimliği iptal edilmiş")}.get(http, (KOTU, f"model geçidine ulaşılamıyor (HTTP {http})"))
            s.append(_satir("model_gecidi", acik[0], acik[1] + " (modelin cevap verdiğini kanıtlamaz)", http == 200))
        else:
            s.append(_satir("model_gecidi", KOTU, "model geçidi adresi ya da belirteci yok"))
        if "kapi" in canli:
            s.append(_satir("kapi", IYI if canli["kapi"] else UYARI, "bağlı" if canli["kapi"] else "bağlı değil (anlık mesaj yok; "
                            "kalp atışı ve WhatsApp yolu çalışır)", bool(canli["kapi"])))
        if "saat_farki" in canli:
            fark = float(canli["saat_farki"])
            s.append(_satir("saat", IYI if abs(fark) < 30 else UYARI, f"sunucuyla fark {fark:+.1f} sn (imzada düzeltiliyor)", round(fark, 1)))

    # eklentiler ve araçlar
    if eklentiler is not None:
        s.append(_satir("eklentiler", KOTU if eklentiler.hatalar else IYI,
                        f"{len(eklentiler.yuklenen)} eklenti, {len(eklentiler.araclar)} araç"
                        + (f"; yüklenemeyen: {len(eklentiler.hatalar)}" if eklentiler.hatalar else ""), len(eklentiler.araclar)))
        for h in eklentiler.hatalar:
            s.append(_satir("eklenti_hatasi", KOTU, h))
        for ad, fn in eklentiler.saglik:
            try:
                d = fn() or {}
                s.append(_satir(f"program:{ad}", IYI if d.get("durum") == "hazir" else UYARI, f"{d.get('program') or ad}: {d.get('durum')}",
                                d.get("durum")))
            except Exception as h:
                s.append(_satir(f"program:{ad}", KOTU, f"sağlık denetimi çalışmadı: {type(h).__name__}"))
        for ad, fn in eklentiler.tani:
            try:
                s.append(_satir(f"eklenti:{ad}", BILGI, ", ".join(f"{k}={v}" for k, v in (fn() or {}).items()) or "bilgi yok"))
            except Exception as h:
                s.append(_satir(f"eklenti:{ad}", UYARI, f"tanı çalışmadı: {type(h).__name__}"))
    if "masaustu" in canli:
        s.append(_satir("masaustu", IYI if canli["masaustu"] else UYARI, canli.get("masaustu_aciklama") or
                        ("masaüstü araçları kullanılabilir" if canli["masaustu"] else "masaüstü yürütücüsü bağlı değil"), bool(canli["masaustu"])))
    if "kopru" in canli:
        k = canli["kopru"]
        s.append(_satir("whatsapp", {"hazir": IYI, "yok": BILGI}.get(k, UYARI),
                        {"hazir": "köprü hazır bildiriyor", "qr": "köprü QR/eşleştirme bekliyor", "kapali": "köprü çalışmıyor ya da bağlı değil",
                         "yok": "WhatsApp bağlayıcısı kapalı"}.get(k, k), k))
    if not ayar.yetkililer:
        s.append(_satir("yetkililer", KOTU, "yetkili listesi boş: hiçbir mesaj kabul edilmez"))
    if getattr(ayar, "deneme_ofisi", False):
        s.append(_satir("deneme_ofisi", BILGI, "panelden deneme ofisi olarak işaretli: Not Defteri deneme aracı ve "
                        "(ofise özel dosya yoksa) ortak kurallar açık", True))
    return s


def ozet(satirlar: list[dict]) -> dict:
    """Merkeze giden biçim: denetim adı → evet/hayır/sayı. Açıklama metni gitmez."""
    o: dict = {"kotu": sum(1 for x in satirlar if x["hal"] == KOTU), "uyari": sum(1 for x in satirlar if x["hal"] == UYARI),
               "toplam": len(satirlar)}
    for x in satirlar:
        if x["ad"] in ("bilgisayar", "eklenti_hatasi") or x["ad"].startswith("eklenti:"):
            continue
        d = x["deger"]
        o[x["ad"].replace(":", "_")] = d if isinstance(d, (bool, int, float)) or d is None else str(d)[:24]
    return o


def yazdir(satirlar: list[dict], yaz=print) -> None:
    isaret = {IYI: "[ tamam ]", UYARI: "[ uyarı ]", KOTU: "[ SORUN ]", BILGI: "[ bilgi ]"}
    for x in satirlar:
        yaz(f"{isaret[x['hal']]} {x['ad']:<16} {x['aciklama']}")
    kotu = sum(1 for x in satirlar if x["hal"] == KOTU)
    yaz(f"\n{len(satirlar)} denetim: {kotu} sorun, {sum(1 for x in satirlar if x['hal'] == UYARI)} uyarı."
        + ("" if kotu else " Engel yok."))


if __name__ == "__main__":  # pragma: no cover
    sys.exit("python -m kaos_ofis tani")
