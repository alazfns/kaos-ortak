"""Kapı: gelen her mesaj buradan geçer (MIMARI.md bölüm 7).

Sıra: yetki → tekilleştirme → komut (dur/beklet/iptal/devam) → ek toplama → sınıflandırma
(iş / sohbet / cevap) → göreve bağlama ya da yeni görev + tek kabul mesajı.
"""
from __future__ import annotations

import json
import re

from . import depo as D
from . import mesajlar as M
from .ayar import Ayar
from .model import Arac, Istek, ModelHatasi, ModelKatmani

KOMUTLAR = {
    "dur": D.PAUSED, "durdur": D.PAUSED, "beklet": D.PAUSED, "bekle": D.PAUSED,
    "iptal": D.CANCELLED, "iptal et": D.CANCELLED, "vazgeç": D.CANCELLED, "vazgec": D.CANCELLED,
    "devam": D.RUNNING, "devam et": D.RUNNING,
}

SINIF_ARACI = Arac(
    "sinif",
    "Mesajın türünü bildir.",
    {"type": "object", "properties": {
        "tur": {"type": "string", "enum": ["is", "cevap", "sohbet"],
                "description": "is: muhasebe/vergi/program işi ya da ona ek; cevap: personelin sorduğu soruya cevap; "
                               "sohbet: iş dışı sohbet, genel soru, kimlik sorusu"}},
     "required": ["tur"]})


def _normal(t: str) -> str:
    t = (t or "").strip().casefold()
    t = re.sub(r"[^\wçğıöşü ]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def komut_coz(metin: str) -> str | None:
    return KOMUTLAR.get(_normal(metin))


class Kapi:
    def __init__(self, depo: D.Depo, model: ModelKatmani, ayar: Ayar):
        self.depo = depo
        self.model = model
        self.ayar = ayar

    def _iz(self, msg_id: str, sender: str, channel: str, verdict: str, tid: str | None = None) -> None:
        self.depo.x("INSERT OR REPLACE INTO messages_in(msg_id,sender,channel,at,task_id,verdict) VALUES(?,?,?,?,?,?)",
                    msg_id, sender, channel, D.simdi(), tid, verdict)

    def _aktif_gorev(self, sender: str):
        return self.depo.q1(
            "SELECT * FROM tasks WHERE sender=? AND status NOT IN (?,?,?) ORDER BY created_at DESC LIMIT 1",
            sender, *D.KAPALI)

    def gelen(self, msg_id: str, sender: str, metin: str = "", ekler: list | None = None,
              channel: str = "whatsapp", yanit_id: str | None = None) -> dict:
        ekler = ekler or []
        # 1. yetki: liste boşsa kimse yok
        if not self.ayar.yetkililer or sender not in self.ayar.yetkililer:
            self.depo.x("INSERT OR IGNORE INTO messages_in(msg_id,sender,channel,at,verdict) VALUES(?,?,?,?,?)",
                        msg_id, sender, channel, D.simdi(), "yetkisiz")
            return {"karar": "yetkisiz"}
        # 2. tekilleştirme
        if self.depo.q1("SELECT 1 FROM messages_in WHERE msg_id=?", msg_id):
            return {"karar": "tekrar"}
        # İz, kararla birlikte yazılır. Arada çökerse mesaj işlenmemiş sayılır ve köprü yeniden verir.
        aktif = self._aktif_gorev(sender)

        # Yanıtlanan mesaj bizim bir soru mesajımızsa hangi göreve ait olduğu kuralla bellidir:
        # sınıflandırıcıya (modele) gidilmez. Komutlar (dur/iptal) yine komut olarak işlenir.
        if yanit_id:
            o = self.depo.q1("SELECT task_id FROM outbox WHERE remote_id=? AND kind='soru'", str(yanit_id))
            g = self.depo.gorev(o["task_id"]) if o else None
            if g and g["sender"] == sender and g["status"] not in D.KAPALI:
                aktif = g
                sorular = self.depo.q("SELECT * FROM questions WHERE task_id=? AND sent=1 AND answer IS NULL", g["id"])
                if sorular and not komut_coz(metin) and ((metin or "").strip() or ekler):
                    return self._cevap(msg_id, sender, channel, g, metin, ekler, sorular)

        # 3. komut
        komut = komut_coz(metin) if not ekler else None
        if komut and aktif:
            return self._komut(msg_id, sender, channel, aktif, komut)

        # 4. ek toplama: yalnız ek (metinsiz) ve yakın zamanda açılmış görev varsa ona eklenir
        if ekler and not (metin or "").strip() and aktif and \
                D.simdi() - aktif["created_at"] <= self.ayar.ek_penceresi_sn:
            self.depo.mesaj_ekle(aktif["id"], msg_id, "ek", "", ekler)
            self._iz(msg_id, sender, channel, "ek", aktif["id"])
            return {"karar": "ek", "gorev": aktif["id"]}

        # 5. sınıflandırma
        acik_sorular = []
        if aktif:
            acik_sorular = self.depo.q("SELECT * FROM questions WHERE task_id=? AND sent=1 AND answer IS NULL",
                                       aktif["id"])
        tur = self._siniflandir(metin, ekler, acik_sorular)
        if tur == "sohbet":
            self._iz(msg_id, sender, channel, "kapsam_disi")
            return {"karar": "kapsam_disi"}  # sessizlik: hiçbir mesaj yok
        if tur == "cevap" and acik_sorular:
            # Cevap, gönderilmiş TEK bir soru mesajına verilir. Aynı yetkilinin birden fazla işinde açık soru
            # varsa ve mesaj hangisini yanıtladığını söylemiyorsa cevap hiçbirine körlemesine uygulanmaz.
            sorulu = self.depo.q(
                "SELECT DISTINCT q.task_id FROM questions q JOIN tasks t ON t.id=q.task_id "
                "WHERE t.sender=? AND q.sent=1 AND q.answer IS NULL AND t.status NOT IN (?,?,?)", sender, *D.KAPALI)
            if len(sorulu) > 1:
                self.depo.outbox_ekle(f"netlestirme:{msg_id}", None, sender, channel, "netlestirme", M.netlestirme())
                self._iz(msg_id, sender, channel, "netlestirme")
                return {"karar": "netlestirme"}
            return self._cevap(msg_id, sender, channel, aktif, metin, ekler, acik_sorular)

        # 6. yeni görev
        with self.depo.islem():  # görev + mesaj + iz + kabul: ya hepsi ya hiçbiri
            tid = self.depo.gorev_ac(self.ayar.office_id, sender, channel, metin,
                                     self.ayar.en_fazla_model_cagrisi, self.ayar.en_fazla_sure_sn)
            self.depo.mesaj_ekle(tid, msg_id, "emir", metin, ekler)
            self._iz(msg_id, sender, channel, "gorev", tid)
            self.depo.outbox_ekle(f"{tid}:accepted", tid, sender, channel, "kabul", M.kabul())
        return {"karar": "gorev", "gorev": tid}

    def _komut(self, msg_id, sender, channel, g, hedef: str) -> dict:
        tid = g["id"]
        if hedef == D.RUNNING:
            if g["status"] not in (D.PAUSED, D.STUCK, D.WAITING_EXTERNAL):
                self._iz(msg_id, sender, channel, "komut_yok_sayildi", tid)
                return {"karar": "komut_yok_sayildi", "gorev": tid}
            with self.depo.islem():
                self._bekleme_suresini_dus(g)
                self.depo.x("UPDATE tasks SET status=?, no_progress=0, wait_until=NULL, updated_at=? WHERE id=?",
                            D.RUNNING, D.simdi(), tid)
            self.depo.outbox_ekle(f"{tid}:devam:{msg_id}", tid, sender, channel, "devam", M.devam())
        else:
            self.depo.durum_yaz(tid, hedef, f"yetkili komutu: {hedef}")
            metin = M.iptal() if hedef == D.CANCELLED else M.beklet()
            self.depo.outbox_ekle(f"{tid}:{hedef}:{msg_id}", tid, sender, channel, hedef, metin)
        self._iz(msg_id, sender, channel, f"komut:{hedef}", tid)
        return {"karar": f"komut:{hedef}", "gorev": tid}

    def _bekleme_suresini_dus(self, g) -> None:
        """Süre tavanı çalışılan süreyi ölçer: yetkiliyi beklerken geçen zaman sayılmaz."""
        if g["started_at"]:
            self.depo.x("UPDATE tasks SET started_at=started_at+? WHERE id=?",
                        max(0.0, D.simdi() - (g["updated_at"] or D.simdi())), g["id"])

    def _cevap(self, msg_id, sender, channel, g, metin, ekler, sorular) -> dict:
        tid = g["id"]
        with self.depo.islem():
            for s in sorular:
                self.depo.x("UPDATE questions SET answer=?, answered_at=? WHERE id=?", metin, D.simdi(), s["id"])
            self.depo.x("INSERT OR IGNORE INTO task_messages(task_id,msg_id,at,kind,text,attachments) VALUES(?,?,?,?,?,?)",
                        tid, msg_id, D.simdi(), "cevap", metin, json.dumps(ekler))
            # Cevap gelen sorulardaki kalemler yeniden araştırılacak sınıfına döner
            for s in sorular:
                for k in json.loads(s["item_ids"] or "[]"):
                    self.depo.x("UPDATE task_items SET klass=?, updated_at=? WHERE task_id=? AND item_id=? AND klass=?",
                                D.ARASTIRILACAK, D.simdi(), tid, k, D.DIS_BILGI)
            if g["status"] in (D.WAITING_INFORMATION, D.PARTIAL, D.STUCK):
                self._bekleme_suresini_dus(g)
                self.depo.x("UPDATE tasks SET status=?, no_progress=0, updated_at=? WHERE id=?",
                            D.RUNNING, D.simdi(), tid)
        self.depo.outbox_ekle(f"{tid}:cevap:{msg_id}", tid, sender, channel, "cevap_alindi", M.cevap_alindi())
        self._iz(msg_id, sender, channel, "cevap", tid)
        return {"karar": "cevap", "gorev": tid}

    def _siniflandir(self, metin: str, ekler: list, acik_sorular) -> str:
        if ekler and not (metin or "").strip():
            return "is"
        soru_metni = "\n".join(f"- {s['text']}" for s in acik_sorular) or "(yok)"
        sinif_araci = SINIF_ARACI
        if self.ayar.ek_is_tanimi:
            sema = json.loads(json.dumps(SINIF_ARACI.sema))
            sema["properties"]["tur"]["description"] += f" (ayrıca {self.ayar.ek_is_tanimi})"
            sinif_araci = Arac(SINIF_ARACI.ad, SINIF_ARACI.aciklama, sema)
        istek = Istek(
            profil="siniflandirma",
            sistem=("Bir muhasebe ofisinin dijital personeline gelen WhatsApp mesajını sınıflandırıyorsun. "
                    "Yalnız 'sinif' aracını çağır."),
            mesaj=f"Personelin cevap beklediği sorular:\n{soru_metni}\n\nGelen mesaj:\n{metin}\n"
                  f"Ek sayısı: {len(ekler)}",
            araclar=[sinif_araci], en_fazla_cikti=200, zaman_asimi=60)
        try:
            c = self.model.cagir(istek)
        except ModelHatasi:
            return "is"  # model yoksa gerçek işi kaçırmamak için iş say
        for cg in c.cagrilar:
            if cg.ad == "sinif" and cg.girdi.get("tur") in ("is", "cevap", "sohbet"):
                return cg.girdi["tur"]
        m = re.search(r"\b(is|iş|cevap|sohbet)\b", (c.metin or "").casefold())
        if m:
            return {"iş": "is"}.get(m.group(1), m.group(1))
        return "is"
