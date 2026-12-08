"""Bir kez çalıştır: commit öneki denetimini açar ve kimliğini sorar.

  python araclar/kur.py --taraf Alaz
  python araclar/kur.py --taraf Ediz

Yalnız bu reponun yerel git ayarını değiştirir (core.hooksPath, kaos.taraf).
"""
import argparse
import subprocess
import sys
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

ap = argparse.ArgumentParser()
ap.add_argument("--taraf", choices=["Alaz", "Ediz"], required=True)
a = ap.parse_args()
subprocess.run(["git", "config", "core.hooksPath", ".githooks"], cwd=KOK, check=True)
subprocess.run(["git", "config", "kaos.taraf", a.taraf], cwd=KOK, check=True)
print(f"Tamam: commit öneki denetimi açık, bu klon '{a.taraf}' tarafı. Commit mesajların [{a.taraf}] ile başlamalı.")
sys.exit(0)
