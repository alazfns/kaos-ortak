#!/usr/bin/env python3
"""DENK K.A.O.S. Dijital Personel kurulum paketini üretir.

    python kurulum/paketle.py [--cikti kurulum/dist] [--surum 2026.12.09] [--kirli]

Çıktı: `kurulum/dist/DENK-KAOS-Kurulum-<sürüm>/` klasörü ve aynı adlı zip. Paket kişiye ve ofise özel değildir:
içinde kurulum kodu, anahtar ya da ofis verisi yoktur; aynı zip her müşteride kullanılır.

Pakete girenler:
  * `paket/` altındaki kurulum dosyaları (KUR.cmd, kurulum.ps1, …) ve marka görselleri,
  * `dosyalar/kaos-kod.zip`: bu reponun HEAD commit'indeki `ofis/` ve `cekirdek/` (testler hariç), `git archive` ile,
  * `dosyalar/python-…-embed-amd64.zip`: python.org'un gömülebilir Python'u (özeti aşağıda sabit),
  * `surum.json`: sürüm, commit ve her dosyanın SHA-256 özeti. Kurulum başlamadan bu özetleri denetler.

Yalnız Python standart kütüphanesi ve `git` gerekir.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile

URUN = "DENK K.A.O.S. Dijital Personel"
PYTHON_SURUM = "3.12.10"
PYTHON_DOSYA = f"python-{PYTHON_SURUM}-embed-amd64.zip"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_SURUM}/{PYTHON_DOSYA}"
# python.org'dan indirilen dosyanın özeti. Sürüm değişince yeni dosyayı indirip özeti ve imzayı elle doğrulayın
# (içindeki python.exe "Python Software Foundation" imzalıdır; kurulum bu imzayı ayrıca denetler).
PYTHON_SHA256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"

KOD_YOLLARI = ["ofis", "cekirdek", ":(exclude)ofis/tests", ":(exclude)cekirdek/tests"]
# Programın arşivde mutlaka bulunması gereken dosyaları. Deneme ofisi (panelden işaretli) Not Defteri eklentisini ve
# kurulumla gelen ortak kuralları bu yollardan yükler (ofis/kaos_ofis/ayarlar.py: DENEME_ARACI, ORTAK_KURALLAR).
GEREKLI = ("ofis/kaos_ofis/__main__.py", "cekirdek/kaos_cekirdek/__init__.py",
           "ofis/eklentiler/not_defteri.py", "ofis/kurallar/ortak.json")
# Pakete asla girmemesi gerekenler: yanlışlıkla girerse üretim durur.
YASAK = ("kimlik.bin", "yurutucu.bin", ".env", ".dev.vars", ".db", ".db-wal", ".db-shm", ".pem", ".key")

BURASI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(BURASI)
PAKET = os.path.join(BURASI, "paket")


def ozet(yol: str) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for parca in iter(lambda: f.read(1 << 20), b""):
            h.update(parca)
    return h.hexdigest()


def git(*arg: str) -> str:
    return subprocess.run(["git", *arg], cwd=REPO, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def python_getir(onbellek: str) -> str:
    os.makedirs(onbellek, exist_ok=True)
    yol = os.path.join(onbellek, PYTHON_DOSYA)
    if not os.path.exists(yol):
        print(f"  indiriliyor: {PYTHON_URL}")
        gecici = yol + ".indiriliyor"
        with urllib.request.urlopen(PYTHON_URL, timeout=120) as r, open(gecici, "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(gecici, yol)
    if ozet(yol) != PYTHON_SHA256:
        raise SystemExit(f"HATA: {PYTHON_DOSYA} beklenen dosya değil (özet tutmuyor). Dosyayı silip yeniden deneyin.")
    return yol


def metin_kopyala(kaynak: str, hedef: str, bom: bool) -> None:
    """Windows PowerShell 5.1 ve Not Defteri için: CRLF satır sonu; .ps1 ve .txt dosyalarında UTF-8 imi (BOM)."""
    with open(kaynak, encoding="utf-8-sig") as f:
        metin = f.read()
    metin = metin.replace("\r\n", "\n").replace("\n", "\r\n")
    with open(hedef, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as f:
        f.write(metin)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Kurulum paketini üretir.")
    p.add_argument("--cikti", default=os.path.join(BURASI, "dist"))
    p.add_argument("--surum", help="paket sürümü (varsayılan: bugünün tarihi)")
    p.add_argument("--panele", action="store_true",
                   help="zip'i panelin indirme klasörüne de koy (merkez/panel/public/indir; repoya girmez, panel yayınıyla gider)")
    p.add_argument("--kirli", action="store_true", help="ofis/ ve cekirdek/ altında kaydedilmemiş değişiklik olsa da üret (bu değişiklikler pakete GİRMEZ)")
    a = p.parse_args()

    commit = git("rev-parse", "--short", "HEAD")
    kirli = git("status", "--porcelain", "--", "ofis", "cekirdek")
    if kirli and not a.kirli:
        print("HATA: ofis/ ya da cekirdek/ altında kaydedilmemiş değişiklik var. Paket yalnız commit edilmiş kodu içerir.\n"
              "      Önce commit edin ya da bilerek üretmek için --kirli verin.\n" + kirli)
        return 1
    surum = a.surum or datetime.date.today().strftime("%Y.%m.%d")
    ad = f"DENK-KAOS-Kurulum-{surum}"
    kok = os.path.join(a.cikti, ad)
    print(f"{URUN} kurulum paketi: sürüm {surum}, kaynak {commit}")

    if os.path.isdir(kok):
        shutil.rmtree(kok)
    os.makedirs(os.path.join(kok, "dosyalar"))
    os.makedirs(os.path.join(kok, "marka"))

    # 1. kurulum dosyaları
    for dosya in sorted(os.listdir(PAKET)):
        kaynak = os.path.join(PAKET, dosya)
        if os.path.isdir(kaynak):
            continue
        uzanti = os.path.splitext(dosya)[1].lower()
        if uzanti in (".ps1", ".txt"):
            metin_kopyala(kaynak, os.path.join(kok, dosya), bom=True)
        elif uzanti == ".cmd":
            metin_kopyala(kaynak, os.path.join(kok, dosya), bom=False)      # cmd.exe BOM'u komut sanar
        else:
            shutil.copy2(kaynak, os.path.join(kok, dosya))
    for dosya in sorted(os.listdir(os.path.join(PAKET, "marka"))):
        shutil.copy2(os.path.join(PAKET, "marka", dosya), os.path.join(kok, "marka", dosya))

    # 2. program: yalnız commit edilmiş dosyalar
    kod_zip = os.path.join(kok, "dosyalar", "kaos-kod.zip")
    subprocess.run(["git", "archive", "--format=zip", "--prefix=kaos-ortak-main/", "-o", kod_zip, "HEAD", "--", *KOD_YOLLARI],
                   cwd=REPO, check=True)
    with zipfile.ZipFile(kod_zip) as z:
        adlar = z.namelist()
    kotu = [n for n in adlar if n.lower().endswith(YASAK) or "/gunluk/" in n]
    if kotu:
        raise SystemExit("HATA: pakete girmemesi gereken dosya var: " + ", ".join(kotu))
    eksik = [y for y in GEREKLI if "kaos-ortak-main/" + y not in adlar]
    if eksik:
        raise SystemExit("HATA: program arşivi eksik: " + ", ".join(eksik))
    print(f"  program: {len([n for n in adlar if not n.endswith('/')])} dosya")

    # 3. çalışma ortamı
    py = python_getir(os.path.join(a.cikti, "onbellek"))
    shutil.copy2(py, os.path.join(kok, "dosyalar", PYTHON_DOSYA))
    print(f"  çalışma ortamı: Python {PYTHON_SURUM} (gömülebilir, özeti doğrulandı)")

    # 4. sürüm ve özetler
    dosyalar = []
    for klasor, _, adlar in os.walk(kok):
        for n in sorted(adlar):
            yol = os.path.join(klasor, n)
            dosyalar.append({"yol": os.path.relpath(yol, kok).replace("/", "\\"), "sha256": ozet(yol).upper()})
    dosyalar.sort(key=lambda d: d["yol"])
    bilgi = {
        "urun": URUN,
        "surum": surum,
        "commit": commit,
        "uretildi": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "python": {"yol": "dosyalar\\" + PYTHON_DOSYA, "surum": PYTHON_SURUM, "sha256": PYTHON_SHA256.upper()},
        "kod": {"yol": "dosyalar\\kaos-kod.zip", "sha256": ozet(kod_zip).upper()},
        "dosyalar": dosyalar,
    }
    with open(os.path.join(kok, "surum.json"), "w", encoding="utf-8", newline="\r\n") as f:
        json.dump(bilgi, f, ensure_ascii=False, indent=2)
        f.write("\n")

    # 5. tek dosya
    zip_yolu = os.path.join(a.cikti, ad + ".zip")
    if os.path.exists(zip_yolu):
        os.remove(zip_yolu)
    with zipfile.ZipFile(zip_yolu, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for klasor, _, adlar in os.walk(kok):
            for n in sorted(adlar):
                yol = os.path.join(klasor, n)
                z.write(yol, os.path.join(ad, os.path.relpath(yol, kok)))
    print(f"  klasör: {kok}")
    print(f"  zip   : {zip_yolu}  ({os.path.getsize(zip_yolu) / 1048576:.1f} MB)")
    print(f"  sha256: {ozet(zip_yolu).upper()}")
    if a.panele:
        # Panel aynı dosyayı /indir/ altında sunar; paket.json sürümü ve özeti gösterir. Eski paketler silinir.
        indir = os.path.join(REPO, "merkez", "panel", "public", "indir")
        if os.path.isdir(indir):
            shutil.rmtree(indir)
        os.makedirs(indir)
        shutil.copy2(zip_yolu, os.path.join(indir, ad + ".zip"))
        with open(os.path.join(indir, "paket.json"), "w", encoding="utf-8", newline="\n") as f:
            json.dump({"dosya": ad + ".zip", "surum": surum, "commit": commit, "boyut": os.path.getsize(zip_yolu),
                       "sha256": ozet(zip_yolu).upper(), "uretildi": bilgi["uretildi"]}, f, ensure_ascii=False, indent=2)
        print(f"  panel : {indir}  (paneli yeniden yayınlayınca /indir/{ad}.zip adresinden iner)")
    if kirli:
        print("  UYARI: ofis/ ya da cekirdek/ altındaki kaydedilmemiş değişiklikler bu pakette YOK.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
