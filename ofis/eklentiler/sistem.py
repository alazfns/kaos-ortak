"""Her ofiste bulunan salt-okur sistem araçları. Programa (Luca/ETA) dokunmaz, hiçbir şey yazmaz.

İlk saha denemesi bu eklentiyle yapılır: "Bilgisayar adını bildir." İş, yetkiliden servise, modele, araca ve
geri yetkiliye kadar bütün zinciri muhasebe programına dokunmadan dolaşır.
"""
from __future__ import annotations

import os
import platform
import shutil
import socket
import time

from kaos_cekirdek import AracTanimi
from kaos_cekirdek.araclar import AracHatasi


def kur(ortam: dict) -> dict:
    kok = ortam.get("calisma_klasoru") or ""

    def bilgisayar(_g: dict) -> dict:
        try:
            from kaos_cekirdek.yurutucu import oturum_kimligi
            oturum = oturum_kimligi()
        except Exception:
            oturum = None
        try:
            bos = round(shutil.disk_usage(ortam.get("veri_dizini") or ".").free / 2 ** 30, 1)
        except OSError:
            bos = None
        return {"bilgisayar_adi": socket.gethostname(), "isletim_sistemi": f"{platform.system()} {platform.release()}",
                "windows_oturumu": oturum, "saat": time.strftime("%Y-%m-%d %H:%M:%S"), "bos_disk_gb": bos}

    def klasor(g: dict) -> dict:
        if not kok:
            raise AracHatasi("çalışma klasörü ayarlı değil")
        kok_g = os.path.realpath(kok)
        hedef = os.path.realpath(os.path.join(kok_g, str(g.get("klasor") or "")))
        if os.path.commonpath([kok_g, hedef]) != kok_g:
            raise AracHatasi("bu klasöre erişim yok (çalışma klasörü dışında)")
        if not os.path.isdir(hedef):
            raise AracHatasi("böyle bir klasör yok")
        ogeler = []
        for e in sorted(os.scandir(hedef), key=lambda x: x.name)[:200]:
            ogeler.append({"ad": e.name, "tur": "klasor" if e.is_dir() else "dosya",
                           "boyut": None if e.is_dir() else e.stat().st_size})
        return {"klasor": os.path.relpath(hedef, kok_g).replace("\\", "/"), "ogeler": ogeler}

    return {"araclar": [
        AracTanimi(ad="bilgisayar_bilgisi",
                   aciklama="Personelin çalıştığı ofis bilgisayarının adını, işletim sistemini, saatini ve boş disk alanını okur. "
                                "Hiçbir şey değiştirmez.",
                   sema={"type": "object", "properties": {}}, yan_etki="okuma", yurut=bilgisayar, zaman_asimi=15),
        AracTanimi(ad="calisma_klasoru_listele",
                   aciklama="Ofisin çalışma klasöründeki dosya ve klasör adlarını listeler (yetkilinin gönderdiği ekler burada "
                                "durur). İçerik okumaz, hiçbir şey değiştirmez.",
                   sema={"type": "object", "properties": {"klasor": {"type": "string", "description": "çalışma klasörüne göre yol; boş = kök"}}},
                   yan_etki="okuma", yurut=klasor, zaman_asimi=15),
    ]}
