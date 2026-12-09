#!/usr/bin/env python3
"""Kurulum paketinin uçtan uca denemesi: paketi üretir, gerçek panel kodunu yerelde çalıştırır, örnek bir ofis açar,
paketi müşterinin yapacağı gibi zip'ten çıkarıp KUR.cmd ile kurar, sonucu denetler, yeniden kurar ve kaldırır.

    python kurulum/deneme/uctan_uca.py            # yalıtılmış: geçici klasöre kurar, yönetici onayı istemez
    python kurulum/deneme/uctan_uca.py --gercek   # müşterideki gibi: %ProgramData%\\KAOS, yönetici izinleriyle
                                                  # (yükseltilmiş kabukta; temiz Windows / CI içindir)

Canlı sisteme dokunmaz: panel bu bilgisayarda `wrangler dev` ile, her koşuda rastgele üretilen sırlarla çalışır;
ofis örnektir. `--gercek` bu bilgisayara gerçekten kurar ve sonunda kaldırır: yalnız atılabilir bir Windows'ta kullanın.
Gerekenler: Python 3.11+, git, Node.js ve `merkez/` altında `npm ci`.
"""
from __future__ import annotations

import argparse
import re
import ctypes
import hashlib
import hmac
import json
import glob
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

BURASI = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(BURASI))
KAPI = 8797
PANEL = f"http://127.0.0.1:{KAPI}"
ADIMLAR = 8

gecen: list[str] = []
kalan: list[str] = []


def ok(ad: str, kosul: bool, ayrinti: str = "") -> bool:
    (gecen if kosul else kalan).append(ad)
    print(("  GEÇTİ  " if kosul else "  HATA   ") + ad + ("" if kosul or not ayrinti else "\n         " + ayrinti[:1500]), flush=True)
    return bool(kosul)


def baslik(m: str) -> None:
    print("\n# " + m, flush=True)


def ps(komut: str) -> str:
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", komut], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return (r.stdout or "").strip()


def yonetici_mi() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def imzali(sir: str, yontem: str, yol: str, govde: dict | None = None):
    g = json.dumps(govde, ensure_ascii=False) if govde is not None else ""
    z = str(int(time.time()))
    imza = hmac.new(sir.encode(), f"api:{z} {yontem} {yol} {hashlib.sha256(g.encode()).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    istek = urllib.request.Request(PANEL + yol, data=g.encode() if govde is not None else None, method=yontem,
                                   headers={"Content-Type": "application/json", "X-KAOS-Api": f"{z}.{imza}"})
    try:
        with urllib.request.urlopen(istek, timeout=20) as r:
            return r.status, json.loads(r.read().decode() or "null")
    except urllib.error.HTTPError as h:
        return h.code, None


def ayakta() -> bool:
    try:
        with urllib.request.urlopen(PANEL + "/api/zaman", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def calistir(dosya: str, *arg: str, zaman_asimi: int = 600) -> tuple[int, str]:
    """.cmd dosyasını müşterinin çift tıklaması gibi cmd.exe ile çalıştırır."""
    r = subprocess.run(["cmd.exe", "/c", dosya, *arg], capture_output=True, text=True, encoding="utf-8", errors="replace",
                       stdin=subprocess.DEVNULL, timeout=zaman_asimi)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


PENCERE = "Get-Process powershell -ErrorAction SilentlyContinue | Where-Object { $_.MainWindowTitle -like 'DENK K.A.O.S.*Kurulum' }"
PENCERE_OKU = ("Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes; " + PENCERE + " | ForEach-Object { "
               "[Windows.Automation.AutomationElement]::FromHandle($_.MainWindowHandle).FindAll([Windows.Automation.TreeScope]::Descendants, "
               "[Windows.Automation.Condition]::TrueCondition) | ForEach-Object { $_.Current.Name } }")


def pencereli_kur(komut: list[str]) -> tuple[int, str]:
    """Kurulum komutunu müşterideki gibi (Windows + R ile çalıştırılmış gibi), kurulum penceresiyle çalıştırır. Pencerenin kendiliğinden başlayıp bittiğini ekrandaki
    yazılardan okur (UI Automation), sonra pencereyi kapatır. Dönen metin pencerede görünen yazılardır."""
    surec = subprocess.Popen(komut, stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NEW_CONSOLE)
    son, yazilar, goruldu = time.time() + 300, "", False
    while time.time() < son and surec.poll() is None:
        yazilar = ps(PENCERE_OKU)
        goruldu = goruldu or bool(yazilar)
        if "Kurulum tamamlan" in yazilar:      # "tamamlandı" ya da "tamamlanamadı"
            break
        time.sleep(3)
    ps(PENCERE + " | ForEach-Object { [void]$_.CloseMainWindow() }")
    try:
        cikis = surec.wait(timeout=60)
    except subprocess.TimeoutExpired:
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(surec.pid)], capture_output=True)
        cikis = -1
    return cikis, ("" if goruldu else "(kurulum penceresi hiç görülmedi)\n") + yazilar


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--gercek", action="store_true", help="gerçek konuma ve yönetici izinleriyle kur (atılabilir Windows'ta)")
    p.add_argument("--kirli", action="store_true", help="kaydedilmemiş değişiklik olsa da paketi üret")
    p.add_argument("--pencereli", action="store_true", help="ilk kurulumu kurulum penceresiyle yap (masaüstü oturumu ister)")
    p.add_argument("--sakla", help="kurulum raporunu ve günlüğünü bu klasöre kopyala")
    a = p.parse_args()
    if os.name != "nt":
        print("Bu deneme yalnız Windows'ta çalışır.")
        return 2
    if a.gercek and not yonetici_mi():
        print("--gercek yükseltilmiş (yönetici) kabuk ister: Windows onayı otomatik denemede verilemez.")
        return 2
    if ayakta():
        print(f"{PANEL} adresinde zaten bir panel çalışıyor; önce onu kapatın (deneme kendi panelini başlatır).")
        return 2

    gecici = tempfile.mkdtemp(prefix="kaos-kurulum-deneme-")
    kok = os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "KAOS") if a.gercek else os.path.join(gecici, "KAOS")
    gorev = "DENK KAOS Dijital Personel" if a.gercek else "KAOS-kurulum-denemesi"
    ek = [] if a.gercek else ["-Yoneticisiz", "-Kok", kok, "-GorevAdi", gorev]
    if a.gercek and os.path.exists(kok):
        print(f"{kok} zaten var: bu bilgisayarda kurulu bir sistem olabilir. --gercek yalnız temiz Windows'ta çalıştırılır.")
        return 2
    print(f"Kip: {'GERÇEK (yönetici izinleriyle, ' + kok + ')' if a.gercek else 'yalıtılmış (' + kok + ')'}")
    indir = os.path.join(REPO, "merkez", "panel", "public", "indir")
    indir_yedek = os.path.join(gecici, "indir-yedek")
    indir_bizim = False
    indirilenler = os.path.join(gecici, "İndirilenler Özgür Şahin")   # boşluklu, Türkçe karakterli yol
    os.makedirs(indirilenler)
    panel = None
    try:
        baslik("Paket")
        # Paket panelin /indir/ yoluna da konur: kurulum, müşterideki gibi panelden inen başlatıcıyla yapılır.
        if os.path.isdir(indir):
            shutil.move(indir, indir_yedek)
        indir_bizim = True
        r = subprocess.run([sys.executable, os.path.join(REPO, "kurulum", "paketle.py"), "--cikti", os.path.join(gecici, "dist"),
                            "--surum", "deneme", "--panele"] + (["--kirli"] if a.kirli else []),
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        zip_yolu = os.path.join(gecici, "dist", "DENK-KAOS-Kurulum-deneme.zip")
        if not ok("paket üretildi", r.returncode == 0 and os.path.exists(zip_yolu), r.stdout + r.stderr):
            return 1
        with zipfile.ZipFile(zip_yolu) as z:
            z.extractall(indirilenler)
        paket = os.path.join(indirilenler, "DENK-KAOS-Kurulum-deneme")
        ok("zip müşterideki gibi açıldı: KUR.cmd, surum.json, dosyalar/", all(os.path.exists(os.path.join(paket, x)) for x in
                                                                          ("KUR.cmd", "KALDIR.cmd", "DURUM.cmd", "OKU-BENI.txt", "surum.json", "dosyalar")))
        with open(os.path.join(paket, "kurulum.ps1"), "rb") as f:
            ok("PowerShell dosyaları UTF-8 imli (Türkçe harfler bozulmaz)", f.read(3) == b"\xef\xbb\xbf")

        baslik("Yerel panel (gerçek panel kodu, rastgele sırlar)")
        sirlar = {k: secrets.token_hex(24) for k in ("PANEL_SECRET", "GATE_SECRET", "MODEL_SECRET")}
        env_dosyasi = os.path.join(gecici, "panel.env")
        with open(env_dosyasi, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(f"{k}={v}" for k, v in {**sirlar, "PANEL_URL": PANEL, "GATE_URL": "ws://127.0.0.1:8799",
                                                       "MODEL_URL": "http://127.0.0.1:8798", "PBKDF2_TUR": "1000"}.items()) + "\n")
        gunluk = open(os.path.join(gecici, "panel.log"), "w", encoding="utf-8")
        panel = subprocess.Popen(["cmd.exe", "/c", "npx", "--no-install", "wrangler", "dev", "-c", "panel/wrangler.jsonc", "--port", str(KAPI),
                                  "--ip", "127.0.0.1", "--persist-to", os.path.join(gecici, "panel-durum"), "--env-file", env_dosyasi],
                                 cwd=os.path.join(REPO, "merkez"), stdout=gunluk, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        son = time.time() + 120
        while time.time() < son and not ayakta():
            time.sleep(1)
        if not ok("panel ayakta", ayakta(), "merkez/ altında npm ci çalıştırıldı mı? Günlük: " + os.path.join(gecici, "panel.log")):
            return 1
        durum, j = imzali(sirlar["PANEL_SECRET"], "POST", "/api/ofisler", {"ad": "Ornek Muhasebe Ofisi", "program": "luca"})
        kod = ((j or {}).get("esleme") or {}).get("kod") or ""
        ofis = ((j or {}).get("ofis") or {}).get("id") or (j or {}).get("id") or ""
        if not ok("örnek ofis açıldı, kurulum kodu üretildi", durum in (200, 201) and len(kod) == 14, f"HTTP {durum}"):
            return 1

        baslik("Kurulum (panelden inen başlatıcıyla: kod gömülü, paket panelden iner)")
        t0 = time.time()
        with urllib.request.urlopen(PANEL + "/kur/" + kod, timeout=20) as r:
            baslatici, tur = r.read(), r.headers.get("X-KAOS-Kurulum")
        ok("panel bu ofis için başlatıcıyı verdi (paket yayında, kod gömülü)", tur == "paket" and kod.encode() in baslatici, str(tur))
        inen = os.path.join(indirilenler, "DENK-KAOS-Kurulum.cmd")
        with open(inen, "wb") as f:
            f.write(baslatici)
        # Başlatıcı pencereli kurar; sınamada KUR.cmd seçenekleri bu değişkenle eklenir (penceresiz, gerekirse yalıtılmış kök).
        os.environ["KAOS_KURULUM_EK"] = " ".join(([] if a.pencereli else ["-Sessiz"]) + [(chr(34) + x + chr(34)) if (" " in x or os.sep in x) else x for x in ek])
        try:
            if a.pencereli:
                # Panelde "Kurulum komutunu kopyala" ile verilen komutun aynısı: dosya inmez, betik panelden okunup çalıştırılır.
                with urllib.request.urlopen(PANEL + "/kur/" + kod + "/ps", timeout=20) as r:
                    betik_turu = r.headers.get("X-KAOS-Kurulum")
                ok("panel dosyasız kurulum betiğini verdi", betik_turu == "paket-komut", str(betik_turu))
                cikis, cikti = pencereli_kur(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                              "[Net.ServicePointManager]::SecurityProtocol='Tls12'; iex (irm '" + PANEL + "/kur/" + kod + "/ps')"])
            else:
                cikis, cikti = calistir(inen)
        finally:
            os.environ.pop("KAOS_KURULUM_EK", None)
        cikti = cikti.replace(kod, "****")
        print("".join("    " + s + "\n" for s in cikti.splitlines() if s.strip()), end="", flush=True)
        kuruldu = ok(("panelden kopyalanan komutla" if a.pencereli else "panelden inen dosyayla") + f" kurulum bitti ({int(time.time() - t0)} sn), çıkış kodu 0", cikis == 0, cikti)
        ok("başlatıcı indirdiği geçici paketi sildi", not [d for d in os.listdir(os.environ.get("PROGRAMDATA", "C:" + os.sep + "ProgramData")) if d.startswith("KAOS-Kurulum-")])
        if a.sakla and os.path.isdir(os.path.join(kok, "kurulum")):
            os.makedirs(a.sakla, exist_ok=True)
            for d in os.listdir(os.path.join(kok, "kurulum")):
                if d.endswith((".log", ".html")):
                    shutil.copy2(os.path.join(kok, "kurulum", d), os.path.join(a.sakla, d))
            shutil.copy2(zip_yolu, os.path.join(a.sakla, os.path.basename(zip_yolu)))
        if not kuruldu:      # kurulmamış sistemi denetlemenin anlamı yok; sonuç aşağıda yazılır
            return 1
        if a.pencereli:
            ok("kurulum penceresi açıldı, kendiliğinden başladı ve 'Kurulum tamamlandı' dedi", "Kurulum tamamland" in cikti, cikti)
            gunlukler = sorted(glob.glob(os.path.join(kok, "kurulum", "kurulum-*.log")))
            son_gunluk = open(gunlukler[-1], encoding="utf-8-sig", errors="replace").read() if gunlukler else ""
            ok("kurulum bitince paneli bu ofisin sayfasında açtı (günlük kaydı)", f"Panel açıldı: {PANEL}/#/ofis/{ofis}" in son_gunluk,
               son_gunluk[-400:])
        else:
            ok(f"{ADIMLAR} adımın hepsi tamam ya da uyarı", all(f"{n}/{ADIMLAR}" in cikti for n in range(1, ADIMLAR + 1)) and "HATA" not in cikti)
        ok("kurulum kodu çıktıya ve günlüğe yazılmadı", kod not in cikti and not any(
            kod in open(os.path.join(kok, "kurulum", d), encoding="utf-8", errors="replace").read()
            for d in os.listdir(os.path.join(kok, "kurulum")) if d.endswith((".log", ".html"))))

        baslik("Kurulum sonrası")
        py = os.path.join(kok, "python", "python.exe")
        ortam = dict(os.environ, KAOS_OFIS_DIZIN=os.path.join(kok, "ofis"), PYTHONIOENCODING="utf-8")
        surecler = ps("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe'\" | Where-Object { $_.CommandLine -like '*kaos_ofis*calistir*' } | "
                      "ForEach-Object { $_.ExecutablePath }")
        ok("servis paketin kendi Python'uyla çalışıyor (sistemdeki Python değil)",
           os.path.join(kok, "python", "pythonw.exe").lower() in surecler.lower(), surecler)
        r = subprocess.run([py, "-X", "utf8", "-m", "kaos_ofis", "tani", "--json"], capture_output=True, text=True, encoding="utf-8", env=ortam)
        try:
            tani = {x["ad"]: x["hal"] for x in json.loads(r.stdout)}
        except ValueError:
            tani = {}
        ok("tanı: servis çalışıyor, eşleşme var, panele ulaşılıyor, veri klasörü yazılabilir, iş deposu sağlam",
           all(tani.get(x) == "iyi" for x in ("servis", "esleme", "panel", "veri_klasoru", "is_deposu", "eklentiler")), json.dumps(tani))
        ok("tanı: servis kullanıcının masaüstü oturumunda (oturum 0 değil)", tani.get("oturum") in ("iyi", "uyari") and "oturum 0" not in r.stdout,
           r.stdout[:600])
        r = subprocess.run([py, "-X", "utf8", "-m", "kaos_ofis", "denetim"], capture_output=True, text=True, encoding="utf-8", env=ortam)
        ok("kurulan sürümde denetçi ve tetikçi var (tetikçi açık)", r.returncode == 0 and "Tetikçi: açık" in r.stdout, r.stdout + r.stderr)
        son, kalp = time.time() + 60, None
        while time.time() < son and not kalp:
            durum, j = imzali(sirlar["PANEL_SECRET"], "GET", f"/api/ofisler/{ofis}")
            kalp = (j or {}).get("son_kalp")
            if not kalp:
                time.sleep(3)
        ok("panel: cihaz eşleşmiş ve servisten kalp atışı gelmiş", bool(kalp) and bool((j or {}).get("cihaz")), f"HTTP {durum}")
        ok("panel: kimlik bu bilgisayara kilitlendi (makine kilidi)", bool(re.fullmatch(r"[0-9a-f]{8}", str(((j or {}).get("cihaz") or {}).get("makine")))),
           json.dumps((j or {}).get("cihaz")))
        ok("panel: servis tetikçi durumunu bildiriyor", ((j or {}).get("durum") or {}).get("tetikci") == "acik", json.dumps((j or {}).get("durum")))
        g = ps(f"$g = Get-ScheduledTask -TaskName '{gorev}' -ErrorAction SilentlyContinue; if ($g) {{ $g.State.ToString() + '|' + "
               "$g.Principal.RunLevel + '|' + $g.Settings.ExecutionTimeLimit + '|' + $g.Settings.StopIfGoingOnBatteries + '|' + $g.Actions[0].Execute }")
        ok("otomatik başlatma görevi: çalışıyor, sınırlı yetkili, süre sınırı yok, pilde durmaz",
           g.startswith("Running|Limited|PT0S|False|") and g.lower().endswith("pythonw.exe"), g)
        raporlar = [d for d in os.listdir(os.path.join(kok, "kurulum")) if d.startswith("kurulum-raporu-") and d.endswith(".html")]
        ok("kurulum raporu ve kaldırma dosyaları yerinde", bool(raporlar) and all(
            os.path.exists(os.path.join(kok, "kurulum", x)) for x in ("KALDIR.cmd", "kaldir.ps1", "DURUM.cmd", "surum.json")))
        if a.gercek:
            kural = ps("(Get-NetFirewallRule -DisplayName 'DENK KAOS Dijital Personel*' | ForEach-Object { $_.Direction.ToString() + ':' + $_.Action }) -join ','")
            ok("güvenlik duvarı: yalnız dışarı doğru iki izin kuralı (içeri port yok)", kural == "Outbound:Allow,Outbound:Allow", kural)
            izin = ps(f"(icacls '{kok}') -join ' '")
            ok("klasör izni: kurulumu yapan kullanıcı değiştirebiliyor", "(M)" in izin or "(F)" in izin, izin[:400])
            uyku = ps("$m = [regex]::Matches(((powercfg /query SCHEME_CURRENT SUB_SLEEP STANDBYIDLE) -join ' '), '0x[0-9a-fA-F]{8}'); "
                      "if ($m.Count -ge 2) { [Convert]::ToInt64($m[$m.Count - 2].Value, 16) } else { 'yok' }")
            ok("uyku: prizdeyken uyumaz (ya da bu makinede uyku ayarı yok)", uyku in ("0", "yok"), uyku)
            rapor = open(os.path.join(kok, "kurulum", sorted(raporlar)[-1]), encoding="utf-8-sig").read()
            ok("rapor: Windows izinleri 'Verildi' olarak yazılmış", rapor.count("Verildi") >= 3 and "Yapılamadı" not in rapor)

        baslik("Yeniden çalıştırma (güncelleme; kod yok)")
        cikis, cikti = calistir(os.path.join(paket, "KUR.cmd"), "-Sessiz", "-Panel", PANEL, *ek)
        ok("ikinci çalıştırma: çıkış 0, bağlantı korunur", cikis == 0 and "zaten bağlı" in cikti, cikti)
        ok("eski program sürümü geri dönüş için saklandı", os.path.isdir(os.path.join(kok, "kod", "kaos-ortak-main.onceki")))
        # Kod elle yazılmış gibi verilir (küçük harf, 0 yerine o, 1 yerine l): kurulum panel gibi düzeltmeli, biçim hatası dememeli.
        yazilan = kod.lower().replace("0", "o").replace("1", "l")
        cikis, cikti = calistir(os.path.join(paket, "KUR.cmd"), "-Sessiz", "-Panel", PANEL, "-Kod", yazilan, *ek)
        ok("kullanılmış kodla çalıştırma: kurulumu bozmaz, uyarır", cikis == 0 and "kod kabul edilmedi" in cikti, cikti.replace(kod, "****"))

        baslik("Uzaktan kurulum: aktivasyon kodlu bağlantı")
        durum, j = imzali(sirlar["PANEL_SECRET"], "POST", f"/api/ofisler/{ofis}/esleme-kodu", {"aktivasyon": True})
        kod2, akt = (j or {}).get("kod") or "", (j or {}).get("aktivasyon") or ""
        gizle = lambda m: m.replace(kod, "****").replace(kod2 or "~", "****").replace(akt or "~", "******")  # noqa: E731
        if ok("panel aktivasyon kodlu bağlantı üretti (kod bağlantıda yok)", durum == 200 and len(kod2) == 14 and len(akt) == 6 and akt.isdigit()
              and akt not in str((j or {}).get("indir")), f"HTTP {durum}"):
            cikis, cikti = calistir(os.path.join(paket, "KUR.cmd"), "-Sessiz", "-Panel", PANEL, "-Kod", kod2, *ek)
            ok("aktivasyon kodu verilmeden kurulum bağlanmaz", cikis != 0 and "aktivasyon kodu istiyor" in cikti, gizle(cikti))
            yanlis = "111111" if akt == "000000" else "000000"
            cikis, cikti = calistir(os.path.join(paket, "KUR.cmd"), "-Sessiz", "-Panel", PANEL, "-Kod", kod2, "-Aktivasyon", yanlis, *ek)
            ok("yanlış aktivasyon koduyla kurulum bağlanmaz", cikis != 0 and "Aktivasyon kodu yanlış" in cikti, gizle(cikti))
            durum, j = imzali(sirlar["PANEL_SECRET"], "GET", f"/api/ofisler/{ofis}")
            ok("panel: yanlış denemeler kimliği değiştirmedi (nesil 1)", (j or {}).get("nesil") == 1, f"HTTP {durum}")
            cikis, cikti = calistir(os.path.join(paket, "KUR.cmd"), "-Sessiz", "-Panel", PANEL, "-Kod", kod2, "-Aktivasyon", akt, *ek)
            ok("doğru aktivasyon koduyla kurulum bağlanır, çıkış 0", cikis == 0 and "bağlandı" in cikti, gizle(cikti))
            ok("aktivasyon kodu çıktıya ve günlüğe yazılmadı", akt not in cikti and not any(
                re.search(r"(?<![0-9A-Fa-f])" + akt + r"(?![0-9A-Fa-f])", m) for m in (
                    open(os.path.join(kok, "kurulum", d), encoding="utf-8", errors="replace").read()
                    for d in os.listdir(os.path.join(kok, "kurulum")) if d.endswith((".log", ".html")))))
            son, kalp = time.time() + 60, None
            while time.time() < son and not kalp:
                durum, j = imzali(sirlar["PANEL_SECRET"], "GET", f"/api/ofisler/{ofis}")
                kalp = (j or {}).get("son_kalp")
                if not kalp:
                    time.sleep(3)
            ok("panel: yeni kimlikle (nesil 2) kalp atışı geldi, kilit yerinde", bool(kalp) and (j or {}).get("nesil") == 2
               and bool(((j or {}).get("cihaz") or {}).get("makine")), f"HTTP {durum}")

            baslik("Makine kilidi: aynı anahtar başka bilgisayardan")
            # Anahtar bu bilgisayardan çıkarılıp başka yerde kullanılıyormuş gibi: imza doğru, bilgisayarın izi yok / farklı.
            anahtar = hmac.new(sirlar["PANEL_SECRET"].encode(), f"cihaz:{ofis}:2".encode(), hashlib.sha256).hexdigest()

            def cihaz_istegi(iz: str) -> tuple[int, str]:
                govde, zaman = b'{"surum":"0.1.0"}', str(int(time.time()))
                imzalanan = "POST\n/api/cihaz/kalp\n" + zaman + "\n" + hashlib.sha256(govde).hexdigest() + (("\n" + iz) if iz else "")
                basliklar = {"Content-Type": "application/json", "User-Agent": "kaos-ofis", "X-KAOS-Ofis": ofis, "X-KAOS-Nesil": "2",
                             "X-KAOS-Zaman": zaman, "X-KAOS-Imza": hmac.new(anahtar.encode(), imzalanan.encode(), hashlib.sha256).hexdigest()}
                if iz:
                    basliklar["X-KAOS-Makine"] = iz
                try:
                    with urllib.request.urlopen(urllib.request.Request(PANEL + "/api/cihaz/kalp", data=govde, method="POST", headers=basliklar),
                                                timeout=20) as r:
                        return r.status, r.read().decode("utf-8", "replace")
                except urllib.error.HTTPError as h:
                    return h.code, h.read().decode("utf-8", "replace")

            http, metin = cihaz_istegi("")
            ok("doğru anahtar, bilgisayar izi yok: panel reddeder (403 makine)", http == 403 and '"makine"' in metin, f"HTTP {http} {metin[:120]}")
            http, metin = cihaz_istegi("c" * 64)
            ok("doğru anahtar, başka bilgisayarın izi: panel reddeder (403 makine)", http == 403 and '"makine"' in metin, f"HTTP {http} {metin[:120]}")
            durum, j = imzali(sirlar["PANEL_SECRET"], "GET", f"/api/ofisler/{ofis}")
            ok("panel reddedilen kullanımı gösterir (2 istek)", ((j or {}).get("makine_red") or {}).get("sayi") == 2, json.dumps((j or {}).get("makine_red")))
            r = subprocess.run([py, "-X", "utf8", "-m", "kaos_ofis", "tani", "--json"], capture_output=True, text=True, encoding="utf-8", env=ortam)
            try:
                tani2 = {x["ad"]: (x["hal"], x["aciklama"]) for x in json.loads(r.stdout)}
            except ValueError:
                tani2 = {}
            ok("asıl bilgisayarda servis çalışıyor, tanı kimliği 'bu bilgisayara kilitli' gösteriyor",
               tani2.get("servis", ("",))[0] == "iyi" and "bu bilgisayara kilitli" in tani2.get("esleme", ("", ""))[1], json.dumps(tani2, ensure_ascii=False)[:500])

        baslik("Kaldırma (KALDIR.cmd, veri dahil)")
        cikis, cikti = calistir(os.path.join(kok, "kurulum", "KALDIR.cmd"), "-Sessiz", "-VeriyiDeSil",
                                *([] if a.gercek else ["-Yoneticisiz", "-Kok", kok, "-GorevAdi", gorev]))
        ok("kaldırma bitti, çıkış kodu 0", cikis == 0 and "KALDIRMA TAMAM" in cikti, cikti)
        time.sleep(8)
        ok("servis süreci kalmadı", not ps("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
                                          f"Where-Object {{ $_.ExecutablePath -like '{kok}\\*' }} | ForEach-Object {{ $_.ProcessId }}"))
        ok("otomatik başlatma görevi silindi", not ps(f"Get-ScheduledTask -TaskName '{gorev}' -ErrorAction SilentlyContinue | ForEach-Object {{ $_.TaskName }}"))
        ok("kurulum klasörü silindi", not os.path.exists(kok))
        if a.gercek:
            ok("güvenlik duvarı kuralları silindi", not ps("Get-NetFirewallRule -DisplayName 'DENK KAOS Dijital Personel*' -ErrorAction SilentlyContinue | ForEach-Object { $_.Name }"))
    finally:
        if panel is not None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(panel.pid)], capture_output=True)
        if not a.gercek and os.path.exists(kok):   # deneme yarıda kaldıysa geride servis ve görev bırakma
            ps("Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
               f"Where-Object {{ $_.ExecutablePath -like '{kok}\\*' }} | ForEach-Object {{ Stop-Process -Id $_.ProcessId -Force }}; "
               f"Unregister-ScheduledTask -TaskName '{gorev}' -Confirm:$false -ErrorAction SilentlyContinue")
        if indir_bizim:
            shutil.rmtree(indir, ignore_errors=True)
            if os.path.isdir(indir_yedek):
                shutil.move(indir_yedek, indir)
        shutil.rmtree(gecici, ignore_errors=True)
    return 1 if kalan else 0


def sonuc_yaz() -> None:
    print(f"\nSONUÇ: {len(gecen) + len(kalan)} denetim, {len(gecen)} geçti, {len(kalan)} hata")
    for k in kalan:
        print("  HATA: " + k)


if __name__ == "__main__":
    try:
        cikis_kodu = main()
    finally:
        sonuc_yaz()
    sys.exit(1 if kalan else cikis_kodu)
