"""Canlı değişiklik izleyici: karşı taraf ne değiştirdi?

Kullanım:
  python araclar/izle.py                 # 5 dakikada bir bakar, yeni commit gelince yazar (Ctrl+C ile durur)
  python araclar/izle.py --aralik 600    # 10 dakikada bir
  python araclar/izle.py --bir-kez       # tek bakış + iki günlüğün en üst kaydı
  python araclar/izle.py --bir-kez --cek # tek bakış, çalışma alanı temizse yeni commit'leri de çeker

Yalnız Python standart kütüphanesi ve git kullanır. Hiçbir şeyi silmez, push etmez.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
GUNLUKLER = {"Alaz": "degisiklikler/ALAZ.md", "Ediz": "degisiklikler/EDIZ.md"}
ONEK = re.compile(r"^\[(Alaz|Ediz)\]")

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def git(*args: str, kontrol: bool = True) -> str:
    sonuc = subprocess.run(["git", *args], cwd=KOK, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if kontrol and sonuc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {sonuc.stderr.strip()}")
    return sonuc.stdout.strip()


def ust_dal() -> str | None:
    try:
        return git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    except RuntimeError:
        return None


def taraf(mesaj: str) -> str:
    m = ONEK.match(mesaj)
    return m.group(1) if m else "?"


def commitler(aralik: str) -> list[dict]:
    cikti = git("log", "--reverse", "--format=%h%x1f%an%x1f%ad%x1f%s", "--date=format:%d.%m %H:%M", aralik)
    sonuc = []
    for satir in cikti.splitlines():
        h, yazar, tarih, mesaj = satir.split("\x1f", 3)
        dosyalar = git("show", "--name-status", "--format=", h).splitlines()
        sonuc.append({"h": h, "yazar": yazar, "tarih": tarih, "mesaj": mesaj, "taraf": taraf(mesaj), "dosyalar": dosyalar})
    return sonuc


def gunluk_eklenen(h: str, yol: str, sinir: int = 12) -> list[str]:
    """Commit'in günlük dosyasına eklediği satırlar (yalnız + satırları)."""
    fark = git("show", "--format=", "--unified=0", h, "--", yol, kontrol=False)
    satirlar = [s[1:] for s in fark.splitlines() if s.startswith("+") and not s.startswith("+++")]
    return satirlar[:sinir]


def yaz_commitler(liste: list[dict], baslik: str) -> None:
    print(f"\n=== {baslik}: {len(liste)} commit ===")
    for c in liste:
        print(f"\n[{c['taraf']}] {c['h']} · {c['tarih']} · {c['yazar']}\n  {c['mesaj']}")
        for d in c["dosyalar"][:20]:
            print(f"    {d}")
        if len(c["dosyalar"]) > 20:
            print(f"    … ve {len(c['dosyalar']) - 20} dosya daha")
        for kim, yol in GUNLUKLER.items():
            if any(d.endswith(yol) for d in c["dosyalar"]):
                eklenen = gunluk_eklenen(c["h"], yol)
                if eklenen:
                    print(f"  {kim} günlüğüne eklenen:")
                    for s in eklenen:
                        print(f"    | {s}")
        if c["taraf"] == "?":
            print("  ! Commit mesajı [Alaz] ya da [Ediz] ile başlamıyor.")


def en_ust_kayit(yol: str) -> str:
    dosya = KOK / yol
    if not dosya.is_file():
        return "(dosya yok)"
    metin = dosya.read_text(encoding="utf-8")
    parcalar = re.split(r"(?m)^## ", metin)
    if len(parcalar) < 2:
        return "(henüz kayıt yok)"
    return ("## " + parcalar[1]).strip()


def calisma_alani_temiz() -> bool:
    return git("status", "--porcelain") == ""


def bak(cek: bool, gorulen: set[str] | None) -> set[str]:
    zaman = datetime.now().strftime("%H:%M:%S")
    ust = ust_dal()
    if not ust:
        print(f"[{zaman}] Uzak dal bağlı değil (git push -u origin main yapılmamış olabilir).")
        return gorulen or set()
    fetch = subprocess.run(["git", "fetch", "--quiet"], cwd=KOK, capture_output=True, text=True)
    if fetch.returncode != 0:
        print(f"[{zaman}] git fetch başarısız: {fetch.stderr.strip()[:200]}")
        return gorulen or set()
    gelen = commitler(f"HEAD..{ust}")
    giden = int(git("rev-list", "--count", f"{ust}..HEAD") or 0)
    if gorulen is not None:
        gelen = [c for c in gelen if c["h"] not in gorulen]
    if gelen:
        yaz_commitler(gelen, f"[{zaman}] Uzakta yeni ({ust})")
    elif gorulen is None:
        print(f"[{zaman}] Uzakta yeni commit yok ({ust}).")
    if giden and gorulen is None:
        print(f"Senin gönderilmemiş {giden} commit'in var (git push).")
    if not calisma_alani_temiz() and gorulen is None:
        print("Çalışma alanında kaydedilmemiş değişiklik var.")
    if cek and gelen:
        if not calisma_alani_temiz():
            print("Çekilmedi: önce kendi değişikliklerini commit et ya da sakla, sonra `git pull --rebase`.")
        elif giden:
            print("Çekilmedi: iki tarafta da yeni commit var. `git pull --rebase` ile birleştir.")
        else:
            git("merge", "--ff-only", ust)
            print("Çekildi (fast-forward). Çalışma alanı güncel.")
    return (gorulen or set()) | {c["h"] for c in gelen}


def main() -> int:
    ap = argparse.ArgumentParser(description="Ortak repoda karşı tarafın değişikliklerini izler.")
    ap.add_argument("--aralik", type=int, default=300, help="saniye (varsayılan 300)")
    ap.add_argument("--bir-kez", action="store_true", help="bir kez bak ve çık")
    ap.add_argument("--cek", action="store_true", help="temizse yeni commit'leri fast-forward ile çek")
    a = ap.parse_args()
    try:
        git("rev-parse", "--git-dir")
    except RuntimeError:
        print("Bu klasör bir git reposu değil.")
        return 1
    if a.bir_kez:
        bak(a.cek, None)
        for kim, yol in GUNLUKLER.items():
            print(f"\n--- {kim} günlüğünün en üst kaydı ({yol}) ---\n{en_ust_kayit(yol)}")
        return 0
    print(f"İzleniyor: {KOK} · {a.aralik} sn'de bir · durdurmak için Ctrl+C")
    gorulen = bak(a.cek, None)
    try:
        while True:
            time.sleep(max(30, a.aralik))
            gorulen = bak(a.cek, gorulen)
    except KeyboardInterrupt:
        print("\nİzleme durdu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
