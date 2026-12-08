"""Hizmet ↔ masaüstü yürütücü köprüsü (mimari/ARAC-SOZLESMESI.md bölüm 10).

Çekirdek Windows'ta hizmet olarak çalışabilir; Luca/ETA gibi masaüstü programlarına dokunan araçlar ise
kullanıcının açık Windows oturumunda çalışmak zorundadır. Hizmet dinler (`YurutucuSunucu`), kullanıcı
oturumundaki küçük süreç (`Yurutucu`) bağlanır ve araçları onun adına çalıştırır.

Kurallar (özet):
- Taşıma: `multiprocessing.connection` üzerinde 127.0.0.1, `authkey` ile karşılıklı kimlik doğrulama.
  Mesajlar yalnız `send_bytes/recv_bytes` + UTF-8 JSON (pickle yok).
- En çok bir kez: yürütücü her komutu diskteki günlüğe yazar (alindi → basladi → bitti). Aynı komut_id
  yeniden gelirse araç yeniden çalışmaz; kayıtlı cevap döner. Cevap yazılmadan ölünmüşse komut `yarim`
  olur, cevabı outcome_unknown'dır ve asla yeniden çalıştırılmaz.
- Hizmet cevabını alamadığı komutu kendiliğinden yeniden göndermez; önce `durum` sorar. Yalnız yürütücü
  komutu hiç görmemişse (`yok`) aynı komut_id ile yeniden gönderir.
- Kilit nesli (çit): yürütücü kaynak başına gördüğü en yüksek nesli kalıcı tutar; daha düşük nesilli
  yazmayı çalıştırmadan reddeder.
- Yürütücü yoksa ya da oturum kilitliyse `MasaustuYok`; sahte başarı yok.
"""
from __future__ import annotations

import contextvars
import ctypes
import dataclasses
import getpass
import json
import os
import socket
import sqlite3
import threading
import time
import uuid
from collections import deque
from contextlib import contextmanager
from multiprocessing import AuthenticationError
from multiprocessing.connection import Client, Listener, answer_challenge, deliver_challenge
from typing import Any, Callable, Iterator

from .araclar import (BELIRSIZ, ENGELLENDI, SURUYOR, TAMAMLANDI, TEKRAR_DENENEBILIR, YAZMA, AracHatasi,
                      AracKaydi, Engellendi, MasaustuYok, SonucBelirsiz, Suruyor, TekrarDenenebilir, ZamanAsimi,
                      sema_hatasi)

SURUM = "1"
ISLEMLER = ("yurut", "ara", "geri_oku", "izle", "hedef_oku", "hedef_sec")
EN_BUYUK_MESAJ = 16 * 1024 * 1024
MASAUSTU_YOK = "masaustu_yok"
YARIM_MESAJ = ("Yürütücü bu komutu çalıştırırken durdu; cevap yazılamadı. Sonuç bilinmiyor; komut yeniden "
               "çalıştırılmayacak. Programdan elle kontrol edilmeli.")

Kapsam = tuple[str, int]  # (cihaz, Windows oturum kimliği)


# =========================================================================== çağrı bağlamı
# Çekirdek aracı yalnız girdiyle çağırır (`a.yurut(girdi)`). Görev/adım/kilit nesli sarmalayıcıya bu
# bağlamdan gelir. threading.local yerine ContextVar: iş parçacığına bağlıdır ama `copy_context()` ile
# yeni iş parçacığına (araclar.sureli) açıkça taşınabilir.
baglam: contextvars.ContextVar[dict | None] = contextvars.ContextVar("kaos_yurutucu_baglam", default=None)


@contextmanager
def cagri_baglami(gorev: str | None = None, adim: Any = None, kaynak: str | None = None,
                  kilit_nesli: int | Callable[[], int | None] | None = None) -> Iterator[None]:
    """Bu blokta yapılan uzak çağrılar görev/adım/kilit nesliyle gider. `kilit_nesli` bir işlev de
    olabilir: çağrı anında okunur (kilit blok içinde alınıyorsa doğru nesli verir)."""
    belirtec = baglam.set({"gorev": gorev, "adim": adim, "kaynak": kaynak, "kilit_nesli": kilit_nesli})
    try:
        yield
    finally:
        baglam.reset(belirtec)


def baglami_tasi(fn: Callable[..., Any]) -> Callable[..., Any]:
    """Şu anki bağlamı yakalar; dönen işlev hangi iş parçacığında çağrılırsa çağrılsın bu bağlamla çalışır."""
    ctx = contextvars.copy_context()
    return lambda *a, **k: ctx.run(fn, *a, **k)


# =========================================================================== Windows yardımcıları
def oturum_kimligi() -> int:
    """Bu sürecin Windows oturum kimliği (ProcessIdToSessionId). Windows değilse 0."""
    if os.name != "nt":
        return 0
    try:
        sid = ctypes.c_ulong(0)
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if k32.ProcessIdToSessionId(ctypes.c_ulong(os.getpid()), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:
        pass
    return 0


def masaustu_kilitli_mi() -> bool:
    """Giriş masaüstü açılamıyorsa (kilit ekranı, oturum 0, UAC ekranı) kilitli sayılır. Windows değilse açık."""
    if os.name != "nt":
        return False
    u32 = ctypes.WinDLL("user32", use_last_error=True)
    u32.OpenInputDesktop.restype = ctypes.c_void_p
    u32.OpenInputDesktop.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
    u32.CloseDesktop.argtypes = [ctypes.c_void_p]
    h = u32.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    u32.CloseDesktop(h)
    return False


# =========================================================================== taşıma
def _yaz(conn, mesaj: dict) -> None:
    conn.send_bytes(json.dumps(mesaj, ensure_ascii=False, default=str).encode("utf-8"))


def _oku(conn) -> dict:
    m = json.loads(conn.recv_bytes(EN_BUYUK_MESAJ).decode("utf-8"))
    if not isinstance(m, dict):
        raise ValueError("mesaj JSON nesnesi değil")
    return m


class _Kanal:
    """Bir bağlantı ucu. Gönderim kilitlidir; bağlantıyı yalnız okuyucu iş parçacığı kapatır
    (başka iş parçacığı yalnız `kapat_iste` der, okuyucu en geç ~0.1 sn içinde kapatır)."""

    def __init__(self, conn):
        self.conn = conn
        self._gonder_kilidi = threading.Lock()
        self.kapanacak = threading.Event()
        self.kapali = threading.Event()
        self.son_alim = time.monotonic()

    @property
    def canli(self) -> bool:
        return not (self.kapanacak.is_set() or self.kapali.is_set())

    def gonder(self, mesaj: dict) -> None:
        with self._gonder_kilidi:
            if not self.canli:
                raise OSError("bağlantı kapalı")
            try:
                _yaz(self.conn, mesaj)
            except (OSError, EOFError, ValueError) as h:
                self.kapanacak.set()
                raise OSError(f"gönderilemedi: {h}") from h

    def kapat_iste(self) -> None:
        self.kapanacak.set()

    def okuma_dongusu(self, isle: Callable[[dict], None], sessizlik_sn: float | None = None,
                      log: Callable[[str], None] = print) -> None:
        try:
            while not self.kapanacak.is_set():
                if sessizlik_sn and time.monotonic() - self.son_alim > sessizlik_sn:
                    log("[köprü] karşı taraf sessiz; bağlantı kapatılıyor")
                    break
                if not self.conn.poll(0.1):
                    continue
                m = _oku(self.conn)
                self.son_alim = time.monotonic()
                isle(m)
        except (OSError, EOFError, ValueError):
            pass  # karşı taraf kapandı/öldü ya da bozuk mesaj: bağlantı kapanır
        except Exception as h:  # işleyicideki hata da bağlantıyı kapatır, ama görünür olsun
            log(f"[köprü] mesaj işlenirken hata: {h!r}")
        finally:
            with self._gonder_kilidi:
                self.kapanacak.set()
                try:
                    self.conn.close()
                except Exception:
                    pass
                self.kapali.set()


# =========================================================================== hâl ↔ istisna
def _json_guvenli(v: Any) -> Any:
    return json.loads(json.dumps(v, ensure_ascii=False, default=str))


def _hale_cevir(fn: Callable[[], Any], yazma: bool) -> dict:
    """Aracı çalıştırır; sonucu ya da istisnayı beş hâlden birine çevirir (yürütücü tarafı)."""
    try:
        sonuc = fn()
    except Suruyor as s:
        return {"hal": SURUYOR, "mesaj": str(s), "islem": s.islem, "ilerleme": s.ilerleme, "gozlem": s.gozlem,
                "sonra_sn": s.sonra_sn}
    except TekrarDenenebilir as h:  # KaynakMesgul dahil
        return {"hal": TEKRAR_DENENEBILIR, "mesaj": str(h), "sonra_sn": h.sonra_sn}
    except MasaustuYok as h:
        return {"hal": ENGELLENDI, "mesaj": str(h), "yetenek": MASAUSTU_YOK}
    except (SonucBelirsiz, ZamanAsimi) as h:
        return {"hal": BELIRSIZ, "mesaj": str(h)}
    except AracHatasi as h:  # Engellendi ve genel ret
        return {"hal": ENGELLENDI, "mesaj": str(h)}
    except BaseException as h:
        # Yazma ortasında beklenmeyen hata: düğmeye basılmış olabilir. "Bilmiyorum" demek tahminden iyidir.
        if yazma:
            return {"hal": BELIRSIZ, "mesaj": f"yazma sırasında araç hatası, sonuç bilinmiyor: {h!r}"}
        return {"hal": ENGELLENDI, "mesaj": f"araç hatası: {h!r}"}
    try:
        return {"hal": TAMAMLANDI, "sonuc": _json_guvenli(sonuc)}
    except Exception as h:
        if yazma:
            return {"hal": BELIRSIZ, "mesaj": f"yazma sonucu taşınamadı, sonuç bilinmiyor: {h!r}"}
        return {"hal": ENGELLENDI, "mesaj": f"sonuç taşınamadı: {h!r}"}


def cevaptan(c: dict) -> Any:
    """Cevabı çekirdeğin beklediği değere ya da istisnaya geri çevirir (hizmet tarafı)."""
    hal = c.get("hal")
    mesaj = str(c.get("mesaj") or "")
    if hal == TAMAMLANDI:
        return c.get("sonuc")
    if hal == SURUYOR:
        raise Suruyor(str(c.get("islem") or ""), str(c.get("ilerleme") or ""), str(c.get("gozlem") or ""),
                      float(c.get("sonra_sn") or 30.0))
    if hal == TEKRAR_DENENEBILIR:
        raise TekrarDenenebilir(mesaj, float(c.get("sonra_sn") or 30.0))
    if hal == ENGELLENDI:
        if c.get("yetenek") == MASAUSTU_YOK:
            raise MasaustuYok(mesaj or "masaüstü yok")
        raise Engellendi(mesaj or "engellendi")
    # outcome_unknown ve tanınmayan her hâl: bilmiyoruz
    raise SonucBelirsiz(mesaj or "sonuç bilinmiyor")


# =========================================================================== yürütücü günlüğü
class _Gunluk:
    """Komut günlüğü (SQLite). Her durum değişikliği araç çağrılmadan önce diske yazılır."""

    def __init__(self, yol: str, saklama_gun: float):
        self.saklama_sn = saklama_gun * 86400.0
        self._kilit = threading.Lock()
        self.db = sqlite3.connect(yol, check_same_thread=False, isolation_level=None, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS komutlar(komut_id TEXT PRIMARY KEY, durum TEXT NOT NULL, "
                        "arac TEXT, islem TEXT, kaynak TEXT, kilit_nesli INTEGER, yazma INTEGER, gorev TEXT, "
                        "adim TEXT, cevap TEXT, alindi_at REAL, guncel_at REAL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS nesiller(kaynak TEXT PRIMARY KEY, nesil INTEGER NOT NULL)")
        self._acilis_toparla()
        self.temizle()

    def _acilis_toparla(self) -> None:
        with self._kilit:
            t = time.time()
            for r in self.db.execute("SELECT komut_id FROM komutlar WHERE durum='basladi'").fetchall():
                c = {"tip": "cevap", "komut_id": r["komut_id"], "hal": BELIRSIZ, "mesaj": YARIM_MESAJ}
                self.db.execute("UPDATE komutlar SET durum='yarim', cevap=?, guncel_at=? WHERE komut_id=?",
                                (json.dumps(c, ensure_ascii=False), t, r["komut_id"]))
            # Başlamamış (araç hiç çağrılmamış) komutlar unutulur: sorulursa "yok", yeniden gönderilebilir.
            self.db.execute("DELETE FROM komutlar WHERE durum='alindi'")

    def temizle(self) -> int:
        with self._kilit:
            cur = self.db.execute("DELETE FROM komutlar WHERE durum IN ('bitti','yarim') AND guncel_at<?",
                                  (time.time() - self.saklama_sn,))
            return cur.rowcount

    def getir(self, kid: str) -> dict | None:
        with self._kilit:
            r = self.db.execute("SELECT durum, cevap FROM komutlar WHERE komut_id=?", (kid,)).fetchone()
        if r is None:
            return None
        return {"durum": r["durum"], "cevap": json.loads(r["cevap"]) if r["cevap"] else None}

    def ekle(self, kid: str, durum: str, m: dict, yazma: bool, kaynak: str | None, cevap: dict | None = None) -> None:
        t = time.time()
        with self._kilit:
            self.db.execute("INSERT INTO komutlar(komut_id,durum,arac,islem,kaynak,kilit_nesli,yazma,gorev,adim,cevap,"
                            "alindi_at,guncel_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                            (kid, durum, str(m.get("arac")), str(m.get("islem")), kaynak,
                             m.get("kilit_nesli") if isinstance(m.get("kilit_nesli"), int) else None, int(yazma),
                             None if m.get("gorev") is None else str(m.get("gorev")),
                             None if m.get("adim") is None else str(m.get("adim")),
                             json.dumps(cevap, ensure_ascii=False) if cevap else None, t, t))

    def durum_yaz(self, kid: str, durum: str) -> None:
        with self._kilit:
            self.db.execute("UPDATE komutlar SET durum=?, guncel_at=? WHERE komut_id=?", (durum, time.time(), kid))

    def bitir(self, kid: str, cevap: dict) -> None:
        with self._kilit:
            self.db.execute("UPDATE komutlar SET durum='bitti', cevap=?, guncel_at=? WHERE komut_id=?",
                            (json.dumps(cevap, ensure_ascii=False), time.time(), kid))

    def nesil(self, kaynak: str) -> int | None:
        with self._kilit:
            r = self.db.execute("SELECT nesil FROM nesiller WHERE kaynak=?", (kaynak,)).fetchone()
        return None if r is None else int(r["nesil"])

    def nesil_yaz(self, kaynak: str, nesil: int) -> None:
        with self._kilit:
            self.db.execute("INSERT INTO nesiller(kaynak,nesil) VALUES(?,?) ON CONFLICT(kaynak) "
                            "DO UPDATE SET nesil=MAX(nesil, excluded.nesil)", (kaynak, nesil))

    def kapat(self) -> None:
        with self._kilit:
            try:
                self.db.close()
            except Exception:
                pass


# =========================================================================== yürütücü (kullanıcı oturumu)
class Yurutucu:
    """Kullanıcının Windows oturumunda çalışır; hizmete bağlanır ve masaüstü araçlarını çalıştırır.

    İş parçacıkları: bağlantı döngüsü (bağlan → tanıt → oku; kopunca yeniden bağlan), komut başına bir
    işçi. Aynı kaynağa (Luca/ETA) komutlar sırayla girer; farklı kaynaklar paralel çalışır. Çalışmaya
    başlamış araç asla öldürülmez (yarım yazma bırakmamak için)."""

    def __init__(self, kayit: AracKaydi, adres: tuple[str, int], authkey: bytes, gunluk_yolu: str, *,
                 cihaz: str | None = None, oturum: int | None = None, kullanici: str | None = None,
                 surum: str = SURUM, saklama_gun: float = 14.0,
                 kilit_algila: Callable[[], bool] | None = None, yeniden_dene_sn: float = 1.0,
                 sessizlik_sn: float = 15.0, log: Callable[[str], None] = print):
        self.kayit = kayit
        self.adres = tuple(adres)
        self.authkey = authkey
        self.gunluk = _Gunluk(gunluk_yolu, saklama_gun)
        self.cihaz = cihaz or socket.gethostname()
        self.oturum = oturum_kimligi() if oturum is None else int(oturum)
        if kullanici is None:
            try:
                kullanici = getpass.getuser()
            except Exception:
                kullanici = ""
        self.kullanici = kullanici
        self.surum = surum
        self._kilit_algila = kilit_algila or masaustu_kilitli_mi
        self.yeniden_dene_sn = yeniden_dene_sn
        self.sessizlik_sn = sessizlik_sn
        self.log = log
        self._kosul = threading.Condition(threading.RLock())
        self._isler: dict[str, dict] = {}            # bellekteki komutlar (alindi/basladi)
        self._kuyruk: dict[str, deque[str]] = {}     # kaynak → sıradaki komutlar
        self._mesgul: set[str] = set()               # şu an çalışan kaynaklar
        self._kanal: _Kanal | None = None
        self.bagli = threading.Event()
        self._dur = threading.Event()
        self._baglanabilir = threading.Event()
        self._baglanabilir.set()
        self._thread: threading.Thread | None = None
        self._son_temizlik = time.monotonic()

    # ------------------------------------------------------------------ yaşam döngüsü
    def baslat(self) -> "Yurutucu":
        self._thread = threading.Thread(target=self.calistir, name="yurutucu-baglanti", daemon=True)
        self._thread.start()
        return self

    def durdur(self) -> None:
        self._dur.set()
        self._baglanabilir.set()
        k = self._kanal
        if k:
            k.kapat_iste()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(5)
        self.gunluk.kapat()

    def baglantiyi_kopar(self, yeniden_baglan: bool = True) -> None:
        """Bağlantıyı kapatır (ör. kullanıcı oturumu kapatıyor). yeniden_baglan=False ise `yeniden_baglan()`
        çağrılana kadar bağlanmaz."""
        if not yeniden_baglan:
            self._baglanabilir.clear()
        k = self._kanal
        if k:
            k.kapat_iste()

    def yeniden_baglan(self) -> None:
        self._baglanabilir.set()

    def bosta(self) -> bool:
        """Sırada ya da çalışan komut yok mu? Yürütücüyü yeniden kurmadan önce bakılır: çalışan araç
        varken durdurmak cevabın günlüğe yazılmasını engeller (komut 'yarim' kalır)."""
        with self._kosul:
            return not self._isler

    def kilitli_mi(self) -> bool:
        try:
            return bool(self._kilit_algila())
        except Exception:
            return True  # algılanamıyorsa açık sayılmaz: sahte başarı yok

    def merhaba(self) -> dict:
        return {"tip": "merhaba", "cihaz": self.cihaz, "oturum": self.oturum, "kullanici": self.kullanici,
                "surum": self.surum, "araclar": sorted(self.kayit.araclar), "kaynaklar": sorted(self.kayit.kaynaklar),
                "masaustu_kilitli": self.kilitli_mi()}

    def calistir(self) -> None:
        """Bağlantı döngüsü (bloklar). Hizmet yoksa ya da bağlantı koparsa yeniden dener."""
        while not self._dur.is_set():
            if not self._baglanabilir.wait(0.1):
                continue
            if self._dur.is_set():
                break
            try:
                conn = Client(self.adres, authkey=self.authkey)
            except AuthenticationError as h:
                self.log(f"[yürütücü] hizmet kimlik doğrulamayı reddetti: {h}")
                self._dur.wait(self.yeniden_dene_sn * 5)
                continue
            except (OSError, EOFError):
                self._dur.wait(self.yeniden_dene_sn)
                continue
            kanal = _Kanal(conn)
            try:
                kanal.gonder(self.merhaba())
            except OSError:
                try:
                    conn.close()
                except Exception:
                    pass
                continue
            with self._kosul:
                self._kanal = kanal
                self.bagli.set()
            kanal.okuma_dongusu(self._isle, self.sessizlik_sn, self.log)
            with self._kosul:
                if self._kanal is kanal:
                    self._kanal = None
                    self.bagli.clear()
            self._dur.wait(0.02)

    def _gonder(self, mesaj: dict) -> bool:
        k = self._kanal
        if k is None:
            return False
        try:
            k.gonder(mesaj)
            return True
        except OSError:
            return False  # cevap günlükte; hizmet yeniden bağlanınca `durum` ile sorar

    # ------------------------------------------------------------------ gelen mesajlar
    def _isle(self, m: dict) -> None:
        tip = m.get("tip")
        if tip == "ping":
            self._gonder({"tip": "pong", "masaustu_kilitli": self.kilitli_mi()})
            if time.monotonic() - self._son_temizlik > 3600:
                self._son_temizlik = time.monotonic()
                self.gunluk.temizle()
        elif tip == "komut":
            self._komut_al(m)
        elif tip == "durum":
            kid = str(m.get("komut_id") or "")
            self._gonder({"tip": "durum_cevap", "istek_id": m.get("istek_id"), "komut_id": kid, **self.durum(kid)})
        elif tip == "iptal":
            kid = str(m.get("komut_id") or "")
            self._gonder({"tip": "iptal_ack", "istek_id": m.get("istek_id"), "komut_id": kid, **self.iptal(kid)})

    def durum(self, kid: str) -> dict:
        """bitti | yarim (cevapla) | calisiyor (sırada ya da çalışıyor) | yok."""
        with self._kosul:
            if kid in self._isler:
                return {"durum": "calisiyor"}
            k = self.gunluk.getir(kid)
        if k is None:
            return {"durum": "yok"}
        return {"durum": k["durum"], "cevap": k["cevap"]}

    def iptal(self, kid: str) -> dict:
        """Henüz başlamamış komutu iptal eder; başlamış olana dokunmaz."""
        with self._kosul:
            is_ = self._isler.get(kid)
            if is_ is None:
                k = self.gunluk.getir(kid)
                if k is None:
                    return {"durum": "yok"}
                return {"durum": "bitti", "cevap": k["cevap"]}
            if is_["durum"] == "basladi":
                return {"durum": "calisiyor"}
            is_["iptal"] = True
            if is_["kaynak"]:
                try:
                    self._kuyruk[is_["kaynak"]].remove(kid)
                except (KeyError, ValueError):
                    pass
            cevap = {"tip": "cevap", "komut_id": kid, "hal": ENGELLENDI, "iptal": True,
                     "mesaj": "komut başlamadan iptal edildi; araç çalıştırılmadı"}
            self.gunluk.bitir(kid, cevap)
            del self._isler[kid]
            self._kosul.notify_all()
        self._gonder(cevap)
        return {"durum": "baslamadi_iptal"}

    def _islev(self, m: dict) -> tuple[Callable[[], Any] | None, bool, str | None, str | None]:
        """(işlev, yazma mı, kaynak, hata). Yan etki ve kaynak yürütücünün kendi tanımından gelir."""
        arac, islem = str(m.get("arac") or ""), m.get("islem")
        girdi, ek = m.get("girdi"), m.get("ek")
        if islem in ("hedef_oku", "hedef_sec"):
            k = self.kayit.kaynaklar.get(arac)
            if k is None:
                return None, islem == "hedef_sec", None, f"yürütücüde böyle bir kaynak yok: {arac}"
            if islem == "hedef_oku":
                return k.hedef_oku, False, k.ad, None
            return (lambda: k.hedef_sec(girdi)), True, k.ad, None
        a = self.kayit.get(arac)
        if a is None:
            return None, False, None, f"yürütücüde böyle bir araç yok: {arac}"
        yazma = islem == "yurut" and a.yan_etki == YAZMA
        if islem == "yurut":
            h = sema_hatasi(a.sema, girdi)
            if h:
                return None, yazma, a.kaynak, f"Girdi şemaya uymuyor ({h}); araç çalıştırılmadı."
            return (lambda: a.yurut(girdi)), yazma, a.kaynak, None
        fn = {"ara": a.ara, "geri_oku": a.geri_oku, "izle": a.izle}.get(str(islem))
        if fn is None:
            return None, False, a.kaynak, f"{arac} aracında '{islem}' işlemi yok"
        if islem == "ara":
            return (lambda: fn(girdi)), False, a.kaynak, None
        return (lambda: fn(girdi, ek)), False, a.kaynak, None

    def _nesil_reddi(self, kid: str, m: dict, yazma: bool, kaynak: str | None) -> dict | None:
        """Kilit nesli denetimi; en yüksek nesli kalıcı olarak günceller. Eskimiş yazmayı reddeder."""
        nesil = m.get("kilit_nesli")
        if not kaynak or nesil is None:
            return None
        if isinstance(nesil, bool) or not isinstance(nesil, int):
            return {"hal": ENGELLENDI, "mesaj": f"geçersiz kilit nesli: {nesil!r}; çalıştırılmadı"}
        en_yuksek = self.gunluk.nesil(kaynak)
        if yazma and en_yuksek is not None and nesil < en_yuksek:
            return {"hal": ENGELLENDI,
                    "mesaj": f"eskimiş nesil: {kaynak} için nesil {nesil} < {en_yuksek}; kilit başka görevde, çalıştırılmadı"}
        if en_yuksek is None or nesil > en_yuksek:
            self.gunluk.nesil_yaz(kaynak, nesil)
        return None

    def _komut_al(self, m: dict) -> None:
        kid = str(m.get("komut_id") or "")
        if not kid or m.get("islem") not in ISLEMLER:
            return
        gonderilecek = None
        with self._kosul:
            if kid in self._isler:
                return  # zaten sırada ya da çalışıyor: cevabı iş bitince gider
            kayitli = self.gunluk.getir(kid)
            if kayitli is not None:
                # En çok bir kez: aynı komut yeniden çalışmaz, kayıtlı cevap döner.
                gonderilecek = kayitli["cevap"] or {"tip": "cevap", "komut_id": kid, "hal": BELIRSIZ,
                                                    "mesaj": YARIM_MESAJ}
            else:
                fn, yazma, kaynak, hata = self._islev(m)
                red = {"hal": ENGELLENDI, "mesaj": hata} if hata else self._nesil_reddi(kid, m, yazma, kaynak)
                if red is None and self.kilitli_mi():
                    red = {"hal": ENGELLENDI, "mesaj": "oturum kilitli", "yetenek": MASAUSTU_YOK}
                if red is not None:
                    gonderilecek = {"tip": "cevap", "komut_id": kid, **red}
                    self.gunluk.ekle(kid, "bitti", m, yazma, kaynak, gonderilecek)
                else:
                    self.gunluk.ekle(kid, "alindi", m, yazma, kaynak)
                    is_ = {"durum": "alindi", "iptal": False, "kaynak": kaynak, "yazma": yazma, "fn": fn, "m": m}
                    self._isler[kid] = is_
                    if kaynak:
                        self._kuyruk.setdefault(kaynak, deque()).append(kid)
                    threading.Thread(target=self._calis, args=(kid, is_), name=f"yurutucu-{kid[:8]}",
                                     daemon=True).start()
        if gonderilecek is not None:
            self._gonder({**gonderilecek, "tip": "cevap", "komut_id": kid})

    def _calis(self, kid: str, is_: dict) -> None:
        kaynak = is_["kaynak"]
        red = None
        with self._kosul:
            if kaynak:
                kuyruk = self._kuyruk[kaynak]
                while not is_["iptal"] and not (kuyruk and kuyruk[0] == kid and kaynak not in self._mesgul):
                    self._kosul.wait()
            if is_["iptal"]:
                return  # iptal işleyicisi günlüğe yazdı ve cevabı gönderdi
            if kaynak:
                self._kuyruk[kaynak].popleft()
                self._mesgul.add(kaynak)
            # Sırada beklerken daha yeni nesil görülmüş olabilir: başlamadan hemen önce yeniden denetle.
            red = self._nesil_reddi(kid, is_["m"], is_["yazma"], kaynak)
            if red is None and self.kilitli_mi():
                red = {"hal": ENGELLENDI, "mesaj": "oturum kilitli", "yetenek": MASAUSTU_YOK}
            if red is None:
                self.gunluk.durum_yaz(kid, "basladi")   # araç çağrılmadan ÖNCE diske
                is_["durum"] = "basladi"
        cevap = {"tip": "cevap", "komut_id": kid, **(red or _hale_cevir(is_["fn"], is_["yazma"]))}
        with self._kosul:
            try:
                self.gunluk.bitir(kid, cevap)
            except Exception as h:  # günlük kapandıysa (durdur) komut 'basladi' kalır → açılışta yarim
                self.log(f"[yürütücü] cevap günlüğe yazılamadı: {h!r}")
            self._isler.pop(kid, None)
            if kaynak:
                self._mesgul.discard(kaynak)
            self._kosul.notify_all()
        self._gonder(cevap)


# =========================================================================== hizmet tarafı
@dataclasses.dataclass(eq=False)
class _Oturum:
    anahtar: Kapsam
    bilgi: dict
    kanal: _Kanal
    kilitli: bool = False
    son_ping: float = 0.0

    @property
    def canli(self) -> bool:
        return self.kanal.canli


class YurutucuSunucu:
    """Hizmette çalışır, yürütücülerin bağlanmasını bekler ve komutları onlara iletir. İş parçacığı güvenlidir.

    İş parçacıkları: kabul döngüsü, bağlantı başına el sıkışma + okuyucu, kalp atışı (ping ve sessiz
    bağlantıyı düşürme). `cagir` çağıran iş parçacığında bloklar."""

    def __init__(self, authkey: bytes, adres: tuple[str, int] = ("127.0.0.1", 0), *, kalp_sn: float = 1.0,
                 kalp_zaman_asimi: float = 4.0, yeniden_baglanma_sn: float = 10.0, pay_sn: float = 2.0,
                 iptal_bekle_sn: float = 2.0, log: Callable[[str], None] = print):
        if not authkey:
            raise ValueError("authkey boş olamaz")
        self._authkey = authkey
        self._istenen_adres = tuple(adres)
        self.kalp_sn = kalp_sn
        self.kalp_zaman_asimi = kalp_zaman_asimi
        self.yeniden_baglanma_sn = yeniden_baglanma_sn
        self.pay_sn = pay_sn
        self.iptal_bekle_sn = iptal_bekle_sn
        self.log = log
        self._kosul = threading.Condition(threading.RLock())
        self._oturumlar: dict[Kapsam, _Oturum] = {}
        self._cevaplar: dict[str, dict | None] = {}   # beklenen komutlar
        self._istekler: dict[str, dict | None] = {}   # durum / iptal istekleri
        self.sayaclar = {"gonderilen": 0, "yeniden_gonderilen": 0, "durum_sorgusu": 0, "reddedilen_baglanti": 0}
        self._dur = threading.Event()
        self._dinleyici: Listener | None = None
        self.adres: tuple[str, int] | None = None
        self._threadler: list[threading.Thread] = []

    # ------------------------------------------------------------------ yaşam döngüsü
    def baslat(self, adres: tuple[str, int] | None = None) -> "YurutucuSunucu":
        """Dinlemeye başlar. İstenen port doluysa OSError verir ve hiçbir şey başlamaz; çağıran başka bir
        adresle (ör. port 0) yeniden çağırabilir."""
        if adres is not None:
            self._istenen_adres = tuple(adres)
        # authkey Listener'a verilmez: el sıkışma kabul döngüsünü kilitlemesin diye ayrı iş parçacığında yapılır.
        self._dinleyici = Listener(self._istenen_adres, family="AF_INET")
        self.adres = tuple(self._dinleyici.address)
        for hedef, ad in ((self._kabul_dongusu, "kopru-kabul"), (self._kalp_dongusu, "kopru-kalp")):
            t = threading.Thread(target=hedef, name=ad, daemon=True)
            t.start()
            self._threadler.append(t)
        return self

    def durdur(self) -> None:
        self._dur.set()
        if self.adres:
            try:  # bloklu accept'i uyandır
                socket.create_connection(self.adres, timeout=1).close()
            except OSError:
                pass
        with self._kosul:
            for o in self._oturumlar.values():
                o.kanal.kapat_iste()
            self._kosul.notify_all()
        for t in self._threadler:
            t.join(3)

    def _kabul_dongusu(self) -> None:
        assert self._dinleyici is not None
        try:
            while not self._dur.is_set():
                try:
                    conn = self._dinleyici.accept()
                except OSError:
                    if self._dur.is_set():
                        break
                    continue
                if self._dur.is_set():
                    conn.close()
                    break
                threading.Thread(target=self._el_sikis, args=(conn,), name="kopru-el-sikis", daemon=True).start()
        finally:
            try:
                self._dinleyici.close()
            except Exception:
                pass

    def _el_sikis(self, conn) -> None:
        try:
            deliver_challenge(conn, self._authkey)
            answer_challenge(conn, self._authkey)
            if not conn.poll(5):
                raise ValueError("yürütücü kendini tanıtmadı")
            m = _oku(conn)
            if m.get("tip") != "merhaba":
                raise ValueError("ilk mesaj 'merhaba' değil")
            anahtar: Kapsam = (str(m["cihaz"]), int(m["oturum"]))
        except AuthenticationError as h:
            with self._kosul:
                self.sayaclar["reddedilen_baglanti"] += 1
                self._kosul.notify_all()
            self.log(f"[köprü] kimlik doğrulanamadı, bağlantı reddedildi: {h}")
            conn.close()
            return
        except Exception as h:
            self.log(f"[köprü] el sıkışma başarısız: {h!r}")
            try:
                conn.close()
            except Exception:
                pass
            return
        o = _Oturum(anahtar, m, _Kanal(conn), kilitli=bool(m.get("masaustu_kilitli")), son_ping=time.monotonic())
        with self._kosul:
            eski = self._oturumlar.get(anahtar)
            if eski is not None:
                eski.kanal.kapat_iste()   # aynı (cihaz, oturum) için tek yürütücü
            self._oturumlar[anahtar] = o
            self._kosul.notify_all()
        self.log(f"[köprü] yürütücü bağlandı: {anahtar}")
        try:
            o.kanal.okuma_dongusu(lambda msg: self._isle(o, msg), None, self.log)
        finally:
            with self._kosul:
                if self._oturumlar.get(anahtar) is o:
                    del self._oturumlar[anahtar]
                self._kosul.notify_all()
            self.log(f"[köprü] yürütücü bağlantısı kapandı: {anahtar}")

    def _isle(self, o: _Oturum, m: dict) -> None:
        tip = m.get("tip")
        with self._kosul:
            if tip == "cevap":
                kid = m.get("komut_id")
                if kid in self._cevaplar:
                    self._cevaplar[kid] = m
            elif tip in ("durum_cevap", "iptal_ack"):
                iid = m.get("istek_id")
                if iid in self._istekler:
                    self._istekler[iid] = m
            if "masaustu_kilitli" in m:
                o.kilitli = bool(m["masaustu_kilitli"])
            self._kosul.notify_all()

    def _kalp_dongusu(self) -> None:
        while not self._dur.wait(max(0.05, self.kalp_sn / 2)):
            simdi = time.monotonic()
            with self._kosul:
                oturumlar = list(self._oturumlar.values())
            for o in oturumlar:
                if simdi - o.kanal.son_alim > self.kalp_zaman_asimi:
                    self.log(f"[köprü] {o.anahtar}: {self.kalp_zaman_asimi} sn kalp atışı yok, bağlantı düşürüldü")
                    o.kanal.kapat_iste()
                    continue
                if simdi - o.son_ping >= self.kalp_sn:
                    o.son_ping = simdi
                    try:
                        o.kanal.gonder({"tip": "ping"})
                    except OSError:
                        pass

    # ------------------------------------------------------------------ sorgular
    def oturumlar(self) -> list[dict]:
        with self._kosul:
            return [{"cihaz": o.anahtar[0], "oturum": o.anahtar[1], "kilitli": o.kilitli,
                     "kullanici": o.bilgi.get("kullanici"), "surum": o.bilgi.get("surum"),
                     "araclar": list(o.bilgi.get("araclar") or []), "kaynaklar": list(o.bilgi.get("kaynaklar") or [])}
                    for o in self._oturumlar.values() if o.canli]

    def bagli_mi(self, kapsam: Kapsam | None = None) -> bool:
        with self._kosul:
            if kapsam is None:
                return any(o.canli for o in self._oturumlar.values())
            o = self._oturumlar.get(tuple(kapsam))
            return bool(o and o.canli)

    def bekle(self, kosul: Callable[[], bool], sure: float) -> bool:
        """Koşul doğru olana kadar (en çok `sure` sn) bekler; bağlantı/cevap olaylarında uyanır."""
        son = time.monotonic() + sure
        with self._kosul:
            while not kosul():
                kalan = son - time.monotonic()
                if kalan <= 0:
                    return False
                self._kosul.wait(min(kalan, 0.1))
            return True

    def baglanti_bekle(self, kapsam: Kapsam | None = None, sure: float = 10.0) -> bool:
        return self.bekle(lambda: self.bagli_mi(kapsam), sure)

    def _oturum_sec(self, kapsam: Kapsam | None, arac: str | None, kilit_denetle: bool = True) -> _Oturum:
        with self._kosul:
            if kapsam is not None:
                o = self._oturumlar.get(tuple(kapsam))
                if o is None or not o.canli:
                    raise MasaustuYok(f"{kapsam[0]} / oturum {kapsam[1]}: masaüstü yürütücüsü bağlı değil")
            else:
                adaylar = [o for o in self._oturumlar.values() if o.canli and (
                    arac is None or arac in (o.bilgi.get("araclar") or []) or arac in (o.bilgi.get("kaynaklar") or []))]
                if not adaylar:
                    raise MasaustuYok("masaüstü yürütücüsü bağlı değil")
                if len(adaylar) > 1:
                    raise Engellendi("birden çok masaüstü oturumu bağlı; hangisinin kullanılacağı (kapsam_sec) belirtilmeli")
                o = adaylar[0]
            if kilit_denetle and o.kilitli:
                raise MasaustuYok("oturum kilitli")
            return o

    def _sor(self, o: _Oturum, mesaj: dict, sure: float) -> dict | None:
        iid = uuid.uuid4().hex
        with self._kosul:
            self._istekler[iid] = None
        try:
            try:
                o.kanal.gonder({**mesaj, "istek_id": iid})
            except OSError:
                return None
            with self._kosul:
                self._kosul.wait_for(lambda: self._istekler.get(iid) is not None or not o.canli, timeout=sure)
                return self._istekler.get(iid)
        finally:
            with self._kosul:
                self._istekler.pop(iid, None)

    def durum_sor(self, kapsam: Kapsam | None, komut_id: str, sure: float = 5.0) -> dict:
        """Komutun yürütücüdeki durumu: bitti | yarim (cevapla) | calisiyor | yok."""
        o = self._oturum_sec(kapsam, None, kilit_denetle=False)
        with self._kosul:
            self.sayaclar["durum_sorgusu"] += 1
        d = self._sor(o, {"tip": "durum", "komut_id": komut_id}, sure)
        if d is None:
            raise TekrarDenenebilir("yürütücü durum sorusuna cevap vermedi", 5.0)
        return d

    def iptal(self, kapsam: Kapsam | None, komut_id: str, sure: float | None = None) -> dict:
        """İptal ister ve ACK bekler: baslamadi_iptal | calisiyor | bitti | yok. ACK gelmezse istisna:
        iş durmuş sayılmaz."""
        o = self._oturum_sec(kapsam, None, kilit_denetle=False)
        ack = self._sor(o, {"tip": "iptal", "komut_id": komut_id}, self.iptal_bekle_sn if sure is None else sure)
        if ack is None:
            raise TekrarDenenebilir("iptal için ACK gelmedi; iş durmuş sayılmaz", 5.0)
        return ack

    # ------------------------------------------------------------------ komut
    def cagir(self, arac: str, islem: str, girdi: Any = None, *, ek: Any = None, kaynak: str | None = None,
              yazma: bool = False, zaman_asimi: float = 120.0, kapsam: Kapsam | None = None,
              gorev: str | None = None, adim: Any = None, kilit_nesli: int | None = None,
              komut_id: str | None = None) -> Any:
        """Komutu yürütücüde çalıştırır; değeri döndürür ya da hâli çekirdek istisnasıyla bildirir.

        Yazma (`yazma=True`): cevap alınamazsa ve yürütücü komutu hiç görmediği kanıtlanamazsa SonucBelirsiz.
        Okuma: aynı durumda TekrarDenenebilir."""
        if islem not in ISLEMLER:
            raise ValueError(f"bilinmeyen işlem: {islem}")
        o = self._oturum_sec(kapsam, arac)
        kid = komut_id or uuid.uuid4().hex
        komut = {"tip": "komut", "komut_id": kid, "gorev": gorev, "adim": adim, "arac": arac, "islem": islem,
                 "girdi": girdi, "ek": ek, "kaynak": kaynak, "kilit_nesli": kilit_nesli, "zaman_asimi": zaman_asimi}
        son = time.monotonic() + zaman_asimi + self.pay_sn
        with self._kosul:
            if kid in self._cevaplar:
                raise Engellendi(f"{kid} komutu zaten bekleniyor")
            self._cevaplar[kid] = None
        try:
            return self._komut_dongusu(o, komut, yazma, son)
        finally:
            with self._kosul:
                self._cevaplar.pop(kid, None)

    def _belirsiz(self, yazma: bool, mesaj: str) -> AracHatasi:
        if yazma:
            return SonucBelirsiz(mesaj + " Yazılmış olabilir; yeniden gönderilmeyecek.")
        return TekrarDenenebilir(mesaj + " (okuma; yeniden denenebilir)", 30.0)

    def _komut_dongusu(self, o: _Oturum, komut: dict, yazma: bool, son: float) -> Any:
        kid = komut["komut_id"]
        anahtar = o.anahtar
        adim = "gonder"
        while True:
            if adim == "gonder":
                try:
                    o.kanal.gonder(komut)
                    with self._kosul:
                        self.sayaclar["gonderilen"] += 1
                    adim = "bekle"
                except OSError:
                    adim = "koptu"   # gitmiş olabilir de olmayabilir de: önce sorulur
                continue

            if adim == "bekle":
                with self._kosul:
                    self._kosul.wait_for(lambda: self._cevaplar.get(kid) is not None or not o.canli
                                         or time.monotonic() >= son, timeout=max(0.0, son - time.monotonic()))
                    c = self._cevaplar.get(kid)
                if c is not None:
                    return cevaptan(c)
                if time.monotonic() >= son:
                    return self._sure_doldu(o, kid, yazma, komut["zaman_asimi"])
                adim = "koptu"
                continue

            # adim == "koptu": aynı oturumun yürütücüsü geri gelene kadar bekle, sonra SOR (yeniden gönderme yok)
            sinir = min(son, time.monotonic() + self.yeniden_baglanma_sn)

            def hazir() -> bool:
                y = self._oturumlar.get(anahtar)
                return self._cevaplar.get(kid) is not None or (y is not None and y is not o and y.canli)

            with self._kosul:
                self._kosul.wait_for(hazir, timeout=max(0.0, sinir - time.monotonic()))
                c = self._cevaplar.get(kid)
                yeni = self._oturumlar.get(anahtar)
            if c is not None:
                return cevaptan(c)
            if yeni is None or yeni is o or not yeni.canli:
                raise self._belirsiz(yazma, "Masaüstü yürütücüsüyle bağlantı koptu ve süresinde geri gelmedi.")
            o = yeni
            with self._kosul:
                self.sayaclar["durum_sorgusu"] += 1
            d = self._sor(o, {"tip": "durum", "komut_id": kid},
                          max(1.0, min(son - time.monotonic(), self.kalp_zaman_asimi)))
            if d is None:
                if time.monotonic() >= son:
                    raise self._belirsiz(yazma, "Yürütücü komutun durumunu bildirmedi.")
                continue   # yine koptu: tekrar bekle
            durum = d.get("durum")
            if durum == "bitti" and isinstance(d.get("cevap"), dict):
                return cevaptan(d["cevap"])
            if durum == "yarim":
                raise self._belirsiz(yazma, "Yürütücü bu komutu çalıştırırken durmuş; sonuç bilinmiyor.")
            if durum == "calisiyor":
                adim = "bekle"
            elif durum == "yok":
                with self._kosul:
                    self.sayaclar["yeniden_gonderilen"] += 1
                adim = "gonder"   # yürütücü komutu hiç görmedi: aynı kimlikle güvenle yeniden gönderilir
            else:
                raise self._belirsiz(yazma, f"Yürütücü tanınmayan durum bildirdi: {durum!r}.")

    def _sure_doldu(self, o: _Oturum, kid: str, yazma: bool, zaman_asimi: float) -> Any:
        if not yazma:
            raise TekrarDenenebilir(f"yürütücü {zaman_asimi:g} sn içinde cevap vermedi (okuma; yeniden denenebilir)",
                                    30.0)
        ack = self._sor(o, {"tip": "iptal", "komut_id": kid}, self.iptal_bekle_sn) if o.canli else None
        if ack and ack.get("durum") == "baslamadi_iptal":
            raise TekrarDenenebilir(f"yazma {zaman_asimi:g} sn içinde başlamadı ve iptal edildi (ACK alındı); "
                                    "hiçbir şey yazılmadı", 30.0)
        if ack and ack.get("durum") in ("bitti", "yarim") and isinstance(ack.get("cevap"), dict):
            return cevaptan(ack["cevap"])
        raise SonucBelirsiz(f"Yazma {zaman_asimi:g} sn içinde dönmedi; arka planda sürüyor olabilir. "
                            "Yeniden gönderilmeyecek.")


# =========================================================================== eklenti yüzeyi
def _uzak_islev(sunucu: YurutucuSunucu, arac: str, islem: str, kaynak: str | None, yazma: bool,
                zaman_asimi: float, kapsam_sec: Callable[[str, dict], Kapsam | None] | None) -> Callable[..., Any]:
    def cagri(girdi: Any = None, ek: Any = None) -> Any:
        b = baglam.get() or {}
        nesil = b.get("kilit_nesli")
        if callable(nesil):
            nesil = nesil()
        if kaynak is None or b.get("kaynak") != kaynak:
            nesil = None   # başka kaynağın nesli bu komuta uygulanmaz
        kapsam = kapsam_sec(arac, b) if kapsam_sec else None
        return sunucu.cagir(arac, islem, girdi, ek=ek, kaynak=kaynak, yazma=yazma, zaman_asimi=zaman_asimi,
                            kapsam=kapsam, gorev=b.get("gorev"), adim=b.get("adim"), kilit_nesli=nesil)
    return cagri


def uzak_sarmala(kayit: AracKaydi, sunucu: YurutucuSunucu,
                 kapsam_sec: Callable[[str, dict], Kapsam | None] | None = None,
                 kaynak_zaman_asimi: float = 60.0) -> AracKaydi:
    """`masaustu=True` araç ve kaynakların işlevlerini yürütücüye giden uzak çağrılarla değiştirilmiş yeni
    bir kayıt döndürür. Ad, şema, yan etki, anahtar, zaman aşımı aynı kalır; `anahtar` ve `esit` yereldir.
    `kapsam_sec(arac_adi, baglam) -> (cihaz, oturum) | None`; None ise bağlı tek oturum kullanılır."""
    araclar = []
    for a in kayit.araclar.values():
        if not a.masaustu:
            araclar.append(a)
            continue
        def u(islem: str, yazma: bool = False, a=a):
            return _uzak_islev(sunucu, a.ad, islem, a.kaynak, yazma, a.zaman_asimi, kapsam_sec)
        yurut = u("yurut", a.yan_etki == YAZMA)
        ara, geri_oku, izle = u("ara"), u("geri_oku"), u("izle")
        araclar.append(dataclasses.replace(
            a, yurut=lambda g, f=yurut: f(g),
            ara=(lambda g, f=ara: f(g)) if a.ara else None,
            geri_oku=(lambda g, s, f=geri_oku: f(g, s)) if a.geri_oku else None,
            izle=(lambda g, i, f=izle: f(g, i)) if a.izle else None))
    kaynaklar = []
    for k in kayit.kaynaklar.values():
        if not k.masaustu:
            kaynaklar.append(k)
            continue
        oku = _uzak_islev(sunucu, k.ad, "hedef_oku", k.ad, False, kaynak_zaman_asimi, kapsam_sec)
        sec = _uzak_islev(sunucu, k.ad, "hedef_sec", k.ad, True, kaynak_zaman_asimi, kapsam_sec)
        kaynaklar.append(dataclasses.replace(k, hedef_oku=lambda f=oku: f(None), hedef_sec=lambda h, f=sec: f(h)))
    return AracKaydi(araclar, kaynaklar)
