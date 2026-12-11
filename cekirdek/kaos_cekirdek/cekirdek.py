"""Parçaları birleştiren servis: kapı + işçi + outbox + açılışta kurtarma.

Kapı ana iş parçacığında, işçi ayrı iş parçacığında çalışır (her biri kendi SQLite bağlantısıyla).
Böylece uzun bir görev sürerken gelen "iptal"/"beklet" anında kayda geçer; işçi bir sonraki
adımın başında görür.
"""
from __future__ import annotations

import inspect
import os
import threading
import time
from typing import Callable

from . import depo as D
from . import tetikci
from .araclar import AracKaydi, acik_niyetleri_uzlastir
from .ayar import Ayar
from .dongu import Isci
from .kapi import Kapi
from .model import ModelKatmani

# (kanal, alıcı, metin[, anahtar]) → köprünün mesaj kimliği (varsa). Dördüncü parametreyi kabul eden
# göndericiye outbox anahtarı da verilir; köprü aynı anahtarı ikinci kez göndermemelidir.
# Sıradan istisna = "kesin gönderilmedi" (yeniden denenir). TeslimBelirsiz = "gitmiş olabilir" (yeniden denenmez).
Gonderici = Callable[..., object]


class TeslimBelirsiz(Exception):
    """Köprü mesajı aldı mı bilinmiyor (zaman aşımı, bağlantı cevap gelmeden koptu)."""


class BaskaSurecCalisiyor(RuntimeError):
    """Aynı ofis veritabanında başka bir çekirdek süreci çalışıyor."""


class Cekirdek:
    def __init__(self, db_yolu: str, ayar: Ayar, model: ModelKatmani, araclar: AracKaydi, log=print,
                 receteler: list | None = None, masaustu_hazir: Callable[[], bool] | None = None):
        self.receteler = receteler or []
        # Kullanıcının masaüstü oturumuna şu an ulaşılabiliyor mu? Çekirdeği çalıştıran servis verir (dongu.Isci).
        self.masaustu_hazir = masaustu_hazir
        self.db_yolu = db_yolu
        self.ayar = ayar
        self.model = model
        self.araclar = araclar
        self.log = log
        self.depo = D.Depo(db_yolu)
        self.kapi = Kapi(self.depo, model, ayar)
        self._dur = threading.Event()
        self._isci_thread: threading.Thread | None = None
        self._kilit_dosyasi = None

    def tek_surec_kilidi(self) -> None:
        """Bir ofis veritabanını aynı anda tek çekirdek süreci çalıştırır (işletim sistemi dosya kilidi).
        Süreç ölünce kilit kendiliğinden düşer; elle silinecek bayat dosya kalmaz."""
        f = open(self.db_yolu + ".kilit", "a+b")
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            f.close()
            raise BaskaSurecCalisiyor(f"{self.db_yolu} için başka bir çekirdek süreci çalışıyor; ikincisi başlatılmadı")
        self._kilit_dosyasi = f

    def kilidi_birak(self) -> None:
        """Süreç kilidini bırakır (servis düzgün kapanırken). Süreç ölürse kilit zaten kendiliğinden düşer."""
        f, self._kilit_dosyasi = self._kilit_dosyasi, None
        if f is not None:
            try:
                f.close()
            except OSError:
                pass

    def kurtar(self) -> list[str]:
        """Açılışta: eski kilitleri bırak, yarım yazma niyetlerini programdan okuyarak kapat."""
        # Yalnız süresi dolmuş kilitler bırakılır: aynı veritabanında yaşayan başka bir süreç varsa
        # görevi elinden alınmaz. Çöken sürecin kilidi süresi dolunca kendiliğinden düşer.
        t = D.simdi()
        self.depo.x("UPDATE tasks SET lock_owner=NULL, lock_until=NULL WHERE lock_until IS NOT NULL AND lock_until<?", t)
        notlar = acik_niyetleri_uzlastir(self.depo, self.araclar)
        # Gönderim ortasında ölünmüşse mesaj gitmiş olabilir: körlemesine yeniden gönderilmez.
        for m in self.depo.q("SELECT key FROM outbox WHERE state='gonderiliyor'"):
            self.depo.x("UPDATE outbox SET state='teslim_belirsiz' WHERE key=?", m["key"])
            notlar.append(f"{m['key']}: mesajın teslimi belirsiz, yeniden gönderilmedi")
        for n in notlar:
            self.log(f"[kurtarma] {n}")
        return notlar

    def isci(self, ad: str | None = None) -> Isci:
        return Isci(D.Depo(self.db_yolu), self.model, self.araclar, self.ayar, ad=ad, log=self.log,
                    receteler=self.receteler, masaustu_hazir=self.masaustu_hazir)

    def outbox_gonder(self, gonder: Gonderici) -> int:
        try:
            p = inspect.signature(gonder).parameters.values()
            anahtarli = len(p) >= 4 or any(x.kind == x.VAR_POSITIONAL for x in p)
        except (TypeError, ValueError):
            anahtarli = False
        sayi = 0
        for m in self.depo.q("SELECT * FROM outbox WHERE state='kuyrukta' ORDER BY created_at"):
            if self.ayar.yalniz_izle and str(m["to_addr"]) not in {str(x) for x in self.ayar.yetkililer}:
                # Yalnız izle: yetkili olmayan alıcıya (müşteri vb.) hiçbir şey gitmez; gönderilmeden tutulur.
                self.depo.x("UPDATE outbox SET state='yalniz_izle_tutuldu' WHERE key=?", m["key"])
                self.log(f"[outbox] {m['key']} yalnız izle kipinde tutuldu (alıcı yetkili değil)")
                continue
            # Önce "gönderiliyor" yazılır: arada süreç ölürse mesaj kuyruğa dönmez, belirsiz kalır.
            self.depo.x("UPDATE outbox SET state='gonderiliyor', tries=tries+1 WHERE key=?", m["key"])
            arg = (m["channel"], m["to_addr"], m["text"]) + ((m["key"],) if anahtarli else ())
            try:
                uzak = gonder(*arg)
            except TeslimBelirsiz as h:
                self.depo.x("UPDATE outbox SET state='teslim_belirsiz' WHERE key=?", m["key"])
                self.log(f"[outbox] {m['key']} teslimi belirsiz: {h}")
                continue
            except Exception as h:
                self.depo.x("UPDATE outbox SET state='kuyrukta' WHERE key=?", m["key"])
                self.log(f"[outbox] {m['key']} gönderilemedi: {h}")
                continue
            self.depo.x("UPDATE outbox SET state='gonderildi', sent_at=?, remote_id=? WHERE key=?",
                        D.simdi(), str(uzak) if uzak else None, m["key"])
            sayi += 1
        return sayi

    def teslim_uzlastir(self, sorgula: Callable[[str], object]) -> list[str]:
        """Teslimi belirsiz mesajları köprüye sorarak kapatır. sorgula(anahtar) → mesaj kimliği / True
        (gitmiş), False (gitmemiş, yeniden kuyruğa), None (köprü bilmiyor: belirsiz kalır)."""
        notlar = []
        for m in self.depo.q("SELECT key FROM outbox WHERE state='teslim_belirsiz'"):
            r = sorgula(m["key"])
            if r is None:
                notlar.append(f"{m['key']}: hâlâ belirsiz")
            elif r is False:
                self.depo.x("UPDATE outbox SET state='kuyrukta' WHERE key=?", m["key"])
                notlar.append(f"{m['key']}: gitmemiş, yeniden kuyrukta")
            else:
                self.depo.x("UPDATE outbox SET state='gonderildi', sent_at=?, remote_id=? WHERE key=?",
                            D.simdi(), None if r is True else str(r), m["key"])
                notlar.append(f"{m['key']}: gitmiş")
        return notlar

    def durmalari_isle(self, depo: D.Depo | None = None) -> list[dict]:
        """Durma bildirimlerini işler: denetçi o işi hemen denetler, tetikçi uygunsa beklemeden sürdürür
        (tetikci.bildirim_isle). Dakikalık denetim/tetik turu yedek olarak sürer. `depo`: çağıran iş parçacığının
        bağlantısı (işçi kendi bağlantısını verir)."""
        try:
            yapilan = tetikci.bildirim_isle(depo or self.depo, self.ayar, log=self.log)
        except Exception as h:   # bildirim işlenemezse dakikalık tur yakalar; işçi durmaz
            self.log(f"[tetikçi] durma bildirimi işlenemedi: {h!r}")
            return []
        for y in yapilan:
            self.log(f"[tetikçi] {y['gorev']}: durma bildirimi → {tetikci.EYLEM_ADI[y['eylem']]} "
                     f"({y['sira']}/{y['en_fazla']}): {tetikci.SONUC_ADI[y['sonuc']]}")
        return yapilan

    def isciyi_baslat(self, bekleme_sn: float = 1.0) -> None:
        isci = self.isci()

        def calis():
            while not self._dur.is_set():
                try:
                    tid = isci.bir_kez()
                    # Bildirim, işçinin işi bıraktığı an işlenir (kilit bırakıldıktan sonra): sürdürülen iş bir
                    # sonraki turda hemen yeniden alınır.
                    if self.durmalari_isle(isci.depo):
                        continue
                    if not tid:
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
        r["teslim_belirsiz"] = self.depo.q1("SELECT COUNT(*) c FROM outbox WHERE state='teslim_belirsiz'")["c"]
        r["durduruldu"] = self.depo.ofis_durdu()
        return r


def calistir_sonsuz(c: Cekirdek, gelen_oku: Callable[[], list[dict]], gonder: Gonderici,
                    aralik_sn: float = 1.0) -> None:
    """Basit servis döngüsü: gelenleri kapıya ver, işçi ayrı iş parçacığında, outbox'ı gönder."""
    c.tek_surec_kilidi()
    c.kurtar()
    c.isciyi_baslat()
    try:
        while True:
            for m in gelen_oku():
                c.kapi.gelen(m["msg_id"], m["sender"], m.get("text", ""), m.get("attachments"), m.get("channel", "whatsapp"),
                             yanit_id=m.get("reply_to"))
            c.outbox_gonder(gonder)
            time.sleep(aralik_sn)
    finally:
        c.durdur()
