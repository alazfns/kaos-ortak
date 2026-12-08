"""Parçaları birleştiren servis: kapı + işçi + outbox + açılışta kurtarma.

Kapı ana iş parçacığında, işçi ayrı iş parçacığında çalışır (her biri kendi SQLite bağlantısıyla).
Böylece uzun bir görev sürerken gelen "iptal"/"beklet" anında kayda geçer; işçi bir sonraki
adımın başında görür.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from . import depo as D
from .araclar import AracKaydi, acik_niyetleri_uzlastir
from .ayar import Ayar
from .dongu import Isci
from .kapi import Kapi
from .model import ModelKatmani

Gonderici = Callable[[str, str, str], None]  # (kanal, alıcı, metin) -> hata yoksa gönderildi


class Cekirdek:
    def __init__(self, db_yolu: str, ayar: Ayar, model: ModelKatmani, araclar: AracKaydi, log=print,
                 receteler: list | None = None):
        self.receteler = receteler or []
        self.db_yolu = db_yolu
        self.ayar = ayar
        self.model = model
        self.araclar = araclar
        self.log = log
        self.depo = D.Depo(db_yolu)
        self.kapi = Kapi(self.depo, model, ayar)
        self._dur = threading.Event()
        self._isci_thread: threading.Thread | None = None

    def kurtar(self) -> list[str]:
        """Açılışta: eski kilitleri bırak, yarım yazma niyetlerini programdan okuyarak kapat."""
        # Yalnız süresi dolmuş kilitler bırakılır: aynı veritabanında yaşayan başka bir süreç varsa
        # görevi elinden alınmaz. Çöken sürecin kilidi süresi dolunca kendiliğinden düşer.
        t = D.simdi()
        self.depo.x("UPDATE tasks SET lock_owner=NULL, lock_until=NULL WHERE lock_until IS NOT NULL AND lock_until<?", t)
        self.depo.x("DELETE FROM app_locks WHERE until<?", t)
        notlar = acik_niyetleri_uzlastir(self.depo, self.araclar)
        for n in notlar:
            self.log(f"[kurtarma] {n}")
        return notlar

    def isci(self, ad: str | None = None) -> Isci:
        return Isci(D.Depo(self.db_yolu), self.model, self.araclar, self.ayar, ad=ad, log=self.log,
                    receteler=self.receteler)

    def outbox_gonder(self, gonder: Gonderici) -> int:
        sayi = 0
        for m in self.depo.q("SELECT * FROM outbox WHERE state='kuyrukta' ORDER BY created_at"):
            try:
                gonder(m["channel"], m["to_addr"], m["text"])
            except Exception as h:
                self.depo.x("UPDATE outbox SET tries=tries+1 WHERE key=?", m["key"])
                self.log(f"[outbox] {m['key']} gönderilemedi: {h}")
                continue
            self.depo.x("UPDATE outbox SET state='gonderildi', sent_at=? WHERE key=?", D.simdi(), m["key"])
            sayi += 1
        return sayi

    def isciyi_baslat(self, bekleme_sn: float = 1.0) -> None:
        isci = self.isci()

        def calis():
            while not self._dur.is_set():
                try:
                    if not isci.bir_kez():
                        self._dur.wait(bekleme_sn)
                except Exception as h:  # işçi asla sessizce ölmez
                    self.log(f"[işçi] beklenmeyen hata: {h!r}")
                    self._dur.wait(5)

        self._isci_thread = threading.Thread(target=calis, name="kaos-isci", daemon=True)
        self._isci_thread.start()

    def durdur(self) -> None:
        self._dur.set()
        if self._isci_thread:
            self._isci_thread.join(timeout=10)

    def kullanim_raporu(self) -> list[dict]:
        """Ölçüm: ofis + görev + görev türü + sağlayıcı/model bazında token. Fiyat burada yok:
        fiyat bilgisi olmadan token sayısı para diye gösterilmez."""
        return [dict(r) for r in self.depo.q(
            "SELECT t.office_id, u.task_id, COALESCE(t.kind,'?') AS gorev_turu, u.provider, u.model, "
            "COUNT(*) AS cagri, SUM(u.input) AS giris, SUM(u.cached) AS onbellek, SUM(u.output) AS cikis "
            "FROM usage u LEFT JOIN tasks t ON t.id=u.task_id "
            "GROUP BY t.office_id, u.task_id, t.kind, u.provider, u.model ORDER BY u.task_id")]

    def durum(self) -> dict:
        r = {s["status"]: s["c"] for s in self.depo.q("SELECT status, COUNT(*) c FROM tasks GROUP BY status")}
        r["outbox_bekleyen"] = self.depo.q1("SELECT COUNT(*) c FROM outbox WHERE state='kuyrukta'")["c"]
        return r


def calistir_sonsuz(c: Cekirdek, gelen_oku: Callable[[], list[dict]], gonder: Gonderici,
                    aralik_sn: float = 1.0) -> None:
    """Basit servis döngüsü: gelenleri kapıya ver, işçi ayrı iş parçacığında, outbox'ı gönder."""
    c.kurtar()
    c.isciyi_baslat()
    try:
        while True:
            for m in gelen_oku():
                c.kapi.gelen(m["msg_id"], m["sender"], m.get("text", ""), m.get("attachments"), m.get("channel", "whatsapp"))
            c.outbox_gonder(gonder)
            time.sleep(aralik_sn)
    finally:
        c.durdur()
