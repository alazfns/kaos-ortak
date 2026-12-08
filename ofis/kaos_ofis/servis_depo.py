"""Servisin kendi küçük deposu (`servis.db`): merkeze gidecek olay ve sohbet kuyruğu, imleçler, köprü defteri.

Çekirdeğin iş deposundan (`is.db`) ayrıdır: çekirdek şeması yalnız işin kendisini taşır. Buradaki her şey
yeniden üretilebilir ya da kaybı zararsız veridir; iş kaydı değildir.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time

SEMA = """
CREATE TABLE IF NOT EXISTS olay(sira INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE, zaman REAL, tur TEXT, gorev TEXT, veri TEXT);
CREATE TABLE IF NOT EXISTS mesaj(sira INTEGER PRIMARY KEY AUTOINCREMENT, anahtar TEXT UNIQUE, yon TEXT, tur TEXT, gorev TEXT,
  metin TEXT, zaman REAL);
CREATE TABLE IF NOT EXISTS imlec(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS gorev_iz(task_id TEXT PRIMARY KEY, imza TEXT);
CREATE TABLE IF NOT EXISTS wa_gelen(kimlik TEXT PRIMARY KEY, zaman REAL);
CREATE TABLE IF NOT EXISTS wa_kisi(gonderen TEXT PRIMARY KEY, phone TEXT, chat_id TEXT);
"""
EN_FAZLA_OLAY = 20000   # panel uzun süre yoksa: en eski adım/kullanım olayları atılır, görev durumu atılmaz


class ServisDepo:
    """İş parçacığı güvenli: her işlem tek kilit altında ve kısa sürer."""

    def __init__(self, yol: str):
        self._kilit = threading.RLock()
        self.db = sqlite3.connect(yol, timeout=30, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript(SEMA)

    def kapat(self) -> None:
        with self._kilit:
            self.db.close()

    # ---- imleç
    def imlec(self, k: str, varsayilan=None):
        with self._kilit:
            r = self.db.execute("SELECT v FROM imlec WHERE k=?", (k,)).fetchone()
        return json.loads(r["v"]) if r else varsayilan

    def imlec_yaz(self, k: str, v) -> None:
        with self._kilit:
            self.db.execute("INSERT INTO imlec(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))

    # ---- olaylar
    def olaylari_yaz(self, olaylar: list[dict], imlecler: dict, gorev_izleri: dict) -> None:
        """Olaylar ile onları üreten imleçler tek işlemde yazılır: çökmede olay ne kaybolur ne çoğalır."""
        with self._kilit:
            self.db.execute("BEGIN IMMEDIATE")
            try:
                for o in olaylar:
                    self.db.execute("INSERT OR IGNORE INTO olay(id,zaman,tur,gorev,veri) VALUES(?,?,?,?,?)",
                                    (o["id"], o["zaman"], o["tur"], o.get("gorev"), json.dumps(o["veri"], ensure_ascii=False)))
                for k, v in imlecler.items():
                    self.db.execute("INSERT INTO imlec(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
                for tid, imza in gorev_izleri.items():
                    self.db.execute("INSERT INTO gorev_iz(task_id,imza) VALUES(?,?) ON CONFLICT(task_id) DO UPDATE SET imza=excluded.imza",
                                    (tid, imza))
                self.db.execute("COMMIT")
            except BaseException:
                self.db.execute("ROLLBACK")
                raise

    def gorev_izi(self, tid: str) -> str | None:
        with self._kilit:
            r = self.db.execute("SELECT imza FROM gorev_iz WHERE task_id=?", (tid,)).fetchone()
        return r["imza"] if r else None

    def bekleyen_olaylar(self, en_fazla: int = 100) -> list[dict]:
        with self._kilit:
            satirlar = self.db.execute("SELECT * FROM olay ORDER BY sira LIMIT ?", (en_fazla,)).fetchall()
        return [{"id": r["id"], "zaman": r["zaman"], "tur": r["tur"], "gorev": r["gorev"], "veri": json.loads(r["veri"])}
                for r in satirlar]

    def olaylar_gitti(self, kimlikler: list[str]) -> None:
        with self._kilit:
            self.db.executemany("DELETE FROM olay WHERE id=?", [(k,) for k in kimlikler])

    def olay_sayisi(self) -> int:
        with self._kilit:
            return self.db.execute("SELECT COUNT(*) FROM olay").fetchone()[0]

    def olay_tavani_uygula(self) -> int:
        """Kuyruk taşarsa en eski ayrıntı olaylarını atar. Atılan sayı döner (0 değilse görünür kılınmalı)."""
        with self._kilit:
            fazla = self.db.execute("SELECT COUNT(*) FROM olay").fetchone()[0] - EN_FAZLA_OLAY
            if fazla <= 0:
                return 0
            cur = self.db.execute("DELETE FROM olay WHERE sira IN (SELECT sira FROM olay WHERE tur IN ('adim','kullanim') "
                                  "ORDER BY sira LIMIT ?)", (fazla,))
            return cur.rowcount

    # ---- sohbet satırları (yalnız panel kanalı)
    def mesaj_ekle(self, anahtar: str, yon: str, tur: str, gorev: str | None, metin: str, zaman: float | None = None) -> None:
        with self._kilit:
            self.db.execute("INSERT OR IGNORE INTO mesaj(anahtar,yon,tur,gorev,metin,zaman) VALUES(?,?,?,?,?,?)",
                            (anahtar, yon, tur, gorev, metin, zaman or time.time()))

    def bekleyen_mesajlar(self, en_fazla: int = 20) -> list[dict]:
        with self._kilit:
            return [dict(r) for r in self.db.execute("SELECT * FROM mesaj ORDER BY sira LIMIT ?", (en_fazla,)).fetchall()]

    def mesaj_gitti(self, anahtar: str) -> None:
        with self._kilit:
            self.db.execute("DELETE FROM mesaj WHERE anahtar=?", (anahtar,))

    def mesaj_sayisi(self) -> int:
        with self._kilit:
            return self.db.execute("SELECT COUNT(*) FROM mesaj").fetchone()[0]

    # ---- WhatsApp köprüsü defteri
    def wa_goruldu_mu(self, kimlik: str) -> bool:
        with self._kilit:
            return self.db.execute("SELECT 1 FROM wa_gelen WHERE kimlik=?", (kimlik,)).fetchone() is not None

    def wa_goruldu(self, kimlik: str) -> None:
        with self._kilit:
            self.db.execute("INSERT OR IGNORE INTO wa_gelen(kimlik,zaman) VALUES(?,?)", (kimlik, time.time()))

    def wa_kisi(self, gonderen: str) -> dict | None:
        with self._kilit:
            r = self.db.execute("SELECT phone, chat_id FROM wa_kisi WHERE gonderen=?", (gonderen,)).fetchone()
        return dict(r) if r else None

    def wa_kisi_yaz(self, gonderen: str, phone: str, chat_id: str) -> None:
        with self._kilit:
            self.db.execute("INSERT INTO wa_kisi(gonderen,phone,chat_id) VALUES(?,?,?) ON CONFLICT(gonderen) DO UPDATE SET "
                            "phone=excluded.phone, chat_id=excluded.chat_id", (gonderen, phone, chat_id))
