"""İş deposu: görevin tek doğru kaydı (SQLite, yalnız standart kütüphane).

Konuşma iş kaydı değildir. Görev, kalemler, adımlar, yazma niyetleri, sorular, kararlar,
gelen mesajlar, giden mesajlar ve kullanım burada tutulur. Döngü her turda bağlamı buradan kurar.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager

# Görev durumları (MIMARI.md 5.1)
RECEIVED = "received"
ACCEPTED = "accepted"
RUNNING = "running"
WAITING_INFORMATION = "waiting_information"
WAITING_EXTERNAL = "waiting_external"
PAUSED = "paused_by_user"
VERIFICATION_REQUIRED = "verification_required"
STUCK = "stuck"
CANCELLED = "cancelled"
COMPLETED = "completed"
PARTIAL = "partially_completed"

YAPILABILIR = (ACCEPTED, RUNNING)
BEKLEME_MASAUSTU = "masaustu"   # tasks.wait_kind: iş kullanıcının masaüstü oturumunu bekliyor

# Durma sebepleri (stops.code): sabit ve içeriksizdir, merkeze yalnız bu kod gider (denetim bulgusu "durma_<kod>").
DURMA_SEBEPLERI = {
    "model_durdu": "personel işi yarım bıraktı (araçsız ya da boş cevap, ilerleme yok)",
    "arac_hatasi": "araç hatalarıyla ilerleyemedi",
    "model_hatasi": "model hatası",
    "cagri_tavani": "model çağrısı tavanı doldu",
    "sure_tavani": "süre tavanı doldu",
    "islem_bitmedi": "uzun işlem süresinde bitmedi",
    "kota": "model geçici olarak yanıt vermiyor (kota ya da geçici hata)",
    "yedek_model": "yedek model programa yazamaz",
    "masaustu_yok": "masaüstü oturumuna ulaşılamıyor",
    "bilgi_bekleniyor": "yetkiliden bilgi bekleniyor",
    "dis_bekleme": "dış bir olay bekleniyor (personelin bildirimi)",
    "teknik_engel": "teknik engel (personelin bildirimi)",
}
# Yalnız bu sınıfta tetikçi beklemeden sürdürür: beklenen bir şey yok, personel yarım bırakmış.
ANINDA_SURDUR = ("model_durdu",)
KAPALI = (CANCELLED, COMPLETED, PARTIAL)

# Kalem sınıfları (kural 11)
ARASTIRILACAK, UYGULANACAK, DIS_BILGI, YETKILIDE, TAMAM, INCELEME_ACIK = 1, 2, 3, 4, 5, 6
SINIF_ADI = {1: "araştırılacak", 2: "uygulanacak/doğrulanacak", 3: "dış bilgi/karar bekliyor",
             4: "yetkilinin üstlendiği", 5: "tamamlandı", 6: "kaydı var, inceleme açık"}

SEMA = """
CREATE TABLE IF NOT EXISTS tasks(
  id TEXT PRIMARY KEY, office_id TEXT, sender TEXT, channel TEXT, scope TEXT,
  status TEXT, created_at REAL, updated_at REAL, started_at REAL,
  lock_owner TEXT, lock_until REAL,
  no_progress INTEGER DEFAULT 0, model_calls INTEGER DEFAULT 0,
  max_calls INTEGER, max_seconds REAL, wait_until REAL, last_note TEXT, summary TEXT, sig TEXT, kind TEXT,
  recipe TEXT, target TEXT, last_progress_at REAL, poll TEXT, wait_kind TEXT);
CREATE TABLE IF NOT EXISTS app_locks(
  resource TEXT PRIMARY KEY, task_id TEXT, owner TEXT, until REAL, gen INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS task_messages(
  task_id TEXT, msg_id TEXT, at REAL, kind TEXT, text TEXT, attachments TEXT,
  PRIMARY KEY(task_id, msg_id));
CREATE TABLE IF NOT EXISTS task_items(
  task_id TEXT, item_id TEXT, title TEXT, kind TEXT, klass INTEGER, basis TEXT,
  evidence TEXT, updated_at REAL, PRIMARY KEY(task_id, item_id));
CREATE TABLE IF NOT EXISTS steps(
  task_id TEXT, n INTEGER, at REAL, model TEXT, calls TEXT, note TEXT, rules TEXT,
  PRIMARY KEY(task_id, n));
CREATE TABLE IF NOT EXISTS side_effects(
  key TEXT PRIMARY KEY, task_id TEXT, item_id TEXT, tool TEXT, input TEXT,
  state TEXT, result TEXT, updated_at REAL);
CREATE TABLE IF NOT EXISTS questions(
  id TEXT PRIMARY KEY, task_id TEXT, text TEXT, item_ids TEXT, asked_at REAL,
  sent INTEGER DEFAULT 0, answer TEXT, answered_at REAL, taxpayer TEXT, cond TEXT);
CREATE TABLE IF NOT EXISTS decisions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, taxpayer TEXT, condition TEXT, choice TEXT,
  basis TEXT, task_id TEXT, at REAL, scope TEXT DEFAULT 'mukellef', authority TEXT, replaced_at REAL, docs TEXT);
CREATE TABLE IF NOT EXISTS messages_in(
  msg_id TEXT PRIMARY KEY, sender TEXT, channel TEXT, at REAL, task_id TEXT, verdict TEXT);
CREATE TABLE IF NOT EXISTS outbox(
  key TEXT PRIMARY KEY, task_id TEXT, to_addr TEXT, channel TEXT, kind TEXT, text TEXT,
  state TEXT, created_at REAL, sent_at REAL, tries INTEGER DEFAULT 0, remote_id TEXT);
CREATE TABLE IF NOT EXISTS usage(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, step INTEGER, profile TEXT,
  provider TEXT, model TEXT, input INTEGER, cached INTEGER, output INTEGER, at REAL, cache_write INTEGER);
CREATE TABLE IF NOT EXISTS office_state(k TEXT PRIMARY KEY, v TEXT, at REAL);
CREATE TABLE IF NOT EXISTS office_commands(
  id TEXT PRIMARY KEY, name TEXT, task_id TEXT, source TEXT, ok INTEGER, result TEXT, at REAL);
CREATE TABLE IF NOT EXISTS audits(
  task_id TEXT PRIMARY KEY, verdict TEXT, claim TEXT, findings TEXT, detail TEXT, items TEXT, sig TEXT, at REAL);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, verdict TEXT, claim TEXT, findings TEXT, detail TEXT, items TEXT, at REAL);
CREATE TABLE IF NOT EXISTS triggers(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, verdict TEXT, action TEXT, n INTEGER, max_n INTEGER, result TEXT,
  source TEXT, at REAL);
CREATE INDEX IF NOT EXISTS ix_triggers_task ON triggers(task_id, verdict);
CREATE TABLE IF NOT EXISTS stops(
  id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, at REAL, code TEXT, source TEXT, step INTEGER, item TEXT,
  sig TEXT, note TEXT, handled_at REAL);
CREATE INDEX IF NOT EXISTS ix_stops_open ON stops(handled_at);
CREATE INDEX IF NOT EXISTS ix_stops_task ON stops(task_id, id);
CREATE INDEX IF NOT EXISTS ix_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS ix_outbox_state ON outbox(state);
"""


# Şema sürümü. KURAL: şema yalnız EKLEYEREK değişir (yeni tablo, yeni sütun). Sütun silinmez, anlamı
# değiştirilmez. Böylece eski sürüm kod yeni veritabanını açıp çalışabilir: geri dönüş veri kaybetmez.
#   3: office_state (ofis geneli durdurma), office_commands (komut bir kez uygulanır)
#   4: tasks.wait_kind (dış beklemenin türü: masaüstünü bekleyen iş, masaüstü dönmeden uyandırılmaz)
#   5: decisions.docs (kararın kapsadığı belge/satırlar), questions.taxpayer + questions.cond (görevler arası soru hafızası)
#   6: usage.cache_write (önbelleğe yazılan belirteç; eski satırlar NULL = bilinmiyor/0)
#   7: audits + audit_log (denetçi: işin gerçekten bitip bitmediğinin bağımsız denetimi ve kaydı)
#   8: triggers (tetikçi: denetçinin hükmüne göre personelin yeniden tetiklenmesi ve kaydı)
#   9: stops (durma bildirimi: iş bitmeden durunca nerede ve hangi sabit sebeple durduğu; denetçi + tetikçi hemen bakar)
SURUM = 9
# Eski veritabanlarına eklenecek sütunlar (CREATE TABLE IF NOT EXISTS var olan tabloya sütun eklemez).
EK_SUTUNLAR = {
    "tasks": [("sig", "TEXT"), ("kind", "TEXT"), ("recipe", "TEXT"), ("target", "TEXT"),
              ("last_progress_at", "REAL"), ("poll", "TEXT"), ("wait_kind", "TEXT")],
    "steps": [("rules", "TEXT")],
    "app_locks": [("gen", "INTEGER DEFAULT 0")],
    "decisions": [("scope", "TEXT DEFAULT 'mukellef'"), ("authority", "TEXT"), ("replaced_at", "REAL"), ("docs", "TEXT")],
    "questions": [("taxpayer", "TEXT"), ("cond", "TEXT")],
    "outbox": [("remote_id", "TEXT")],
    "usage": [("cache_write", "INTEGER")],
}


def simdi() -> float:
    return time.time()


def yeni_id(on: str = "") -> str:
    return on + uuid.uuid4().hex[:12]


class Depo:
    def __init__(self, yol: str):
        self.yol = yol
        self.db = sqlite3.connect(yol, timeout=30, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self._gecis()

    def _gecis(self) -> None:
        """Şemayı güncel sürüme getirir. Var olan veri yükseltilmeden önce yanına yedeği alınır."""
        v = self.db.execute("PRAGMA user_version").fetchone()[0]
        dolu = self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()
        if dolu and v < SURUM and self.yol != ":memory:":
            yedek = f"{self.yol}.yedek-v{v}"
            if not os.path.exists(yedek):
                hedef = sqlite3.connect(yedek)
                try:
                    self.db.backup(hedef)
                finally:
                    hedef.close()
        self.db.executescript(SEMA)
        for tablo, sutunlar in EK_SUTUNLAR.items():
            var = {r["name"] for r in self.db.execute(f"PRAGMA table_info({tablo})")}
            for ad, tip in sutunlar:
                if ad not in var:
                    self.db.execute(f"ALTER TABLE {tablo} ADD COLUMN {ad} {tip}")
        if v < SURUM:
            self.db.execute(f"PRAGMA user_version={SURUM}")

    def kapat(self) -> None:
        self.db.close()

    def __del__(self):
        try:
            self.db.close()
        except Exception:
            pass

    @contextmanager
    def islem(self):
        """Tek işlem (transaction): ya hepsi yazılır ya hiçbiri. Checkpoint budur."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield self.db
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")

    def q(self, sql: str, *a):
        return self.db.execute(sql, a).fetchall()

    def q1(self, sql: str, *a):
        return self.db.execute(sql, a).fetchone()

    def x(self, sql: str, *a):
        return self.db.execute(sql, a)

    # --- ofis geneli durum --------------------------------------------------
    def ofis_durumu(self, k: str) -> str | None:
        r = self.q1("SELECT v FROM office_state WHERE k=?", k)
        return r["v"] if r else None

    def ofis_durumu_yaz(self, k: str, v: str | None) -> None:
        self.x("INSERT INTO office_state(k,v,at) VALUES(?,?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v, at=excluded.at",
               k, v, simdi())

    def ofis_durdu(self) -> bool:
        """Acil durdurma işareti (kalıcı): işçi yeni adım başlatmaz, yazma yapılmaz."""
        return self.ofis_durumu("durduruldu") == "1"

    # --- görevler ---------------------------------------------------------
    def gorev_ac(self, office_id: str, sender: str, channel: str, scope: str,
                 max_calls: int, max_seconds: float) -> str:
        tid = yeni_id("g-")
        t = simdi()
        self.x("INSERT INTO tasks(id,office_id,sender,channel,scope,status,created_at,updated_at,"
               "max_calls,max_seconds) VALUES(?,?,?,?,?,?,?,?,?,?)",
               tid, office_id, sender, channel, scope, ACCEPTED, t, t, max_calls, max_seconds)
        return tid

    def gorev(self, tid: str):
        return self.q1("SELECT * FROM tasks WHERE id=?", tid)

    def durum_yaz(self, tid: str, durum: str, not_: str | None = None) -> None:
        self.x("UPDATE tasks SET status=?, updated_at=?, last_note=COALESCE(?, last_note) WHERE id=?",
               durum, simdi(), not_, tid)

    def durma_yaz(self, tid: str, kod: str, kaynak: str, adim: int | None, kalem: str | None, imza: str | None,
                  not_: str | None = None, tekil: bool = False) -> bool:
        """Durma kaydı. `tekil`: son kayıt aynı sebep ve aynı durumla yazılmışsa yenisi yazılmaz (bekleme tekrarları)."""
        if kod not in DURMA_SEBEPLERI:
            raise ValueError(f"bilinmeyen durma sebebi: {kod}")
        if tekil:
            son = self.q1("SELECT code, sig FROM stops WHERE task_id=? ORDER BY id DESC LIMIT 1", tid)
            if son and son["code"] == kod and son["sig"] == imza:
                return False
        self.x("INSERT INTO stops(task_id,at,code,source,step,item,sig,note) VALUES(?,?,?,?,?,?,?,?)",
               tid, simdi(), kod, kaynak, adim, kalem, imza, (not_ or "")[:300] or None)
        return True

    def kalemler(self, tid: str):
        return self.q("SELECT * FROM task_items WHERE task_id=? ORDER BY rowid", tid)

    def kalem(self, tid: str, item_id: str):
        return self.q1("SELECT * FROM task_items WHERE task_id=? AND item_id=?", tid, item_id)

    def mesaj_ekle(self, tid: str, msg_id: str, kind: str, text: str, ekler: list | None) -> None:
        self.x("INSERT OR IGNORE INTO task_messages(task_id,msg_id,at,kind,text,attachments) "
               "VALUES(?,?,?,?,?,?)", tid, msg_id, simdi(), kind, text, json.dumps(ekler or []))

    def outbox_ekle(self, key: str, tid: str | None, to_addr: str, channel: str, kind: str,
                    text: str) -> bool:
        """Durum geçişi başına tek mesaj: aynı anahtar ikinci kez eklenmez."""
        cur = self.x("INSERT OR IGNORE INTO outbox(key,task_id,to_addr,channel,kind,text,state,"
                     "created_at) VALUES(?,?,?,?,?,?,?,?)",
                     key, tid, to_addr, channel, kind, text, "kuyrukta", simdi())
        return cur.rowcount == 1

    def kullanim_yaz(self, tid: str, step: int, profil: str, k) -> None:
        self.x("INSERT INTO usage(task_id,step,profile,provider,model,input,cached,output,at,cache_write) "
               "VALUES(?,?,?,?,?,?,?,?,?,?)", tid, step, profil, k.saglayici, k.model,
               k.giris, k.onbellek, k.cikis, simdi(), getattr(k, "yazma", 0) or 0)
