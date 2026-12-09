"""Olay üretici: çekirdeğin iş deposunu izler, merkeze gidecek olayları üretir (MERKEZ-PROTOKOLU.md bölüm 6).

Çekirdek olay yayınlamaz; işin tek doğru kaydı iş deposudur ve olaylar oradan türetilir. Böylece servis
çökse de, panel günlerce kapalı kalsa da görünüm kayıttan yeniden kurulur.

Merkeze yalnız üst veri gider: durum, sayı, araç adı, sonuç hâli. Belge içeriği, firma/mükellef adı, araç
girdisi ve çıktısı, çekirdeğin serbest metinli notu GİTMEZ. Not yerine sabit bir sebep sınıfı gider.
"""
from __future__ import annotations

import hashlib
import json

from kaos_cekirdek import depo as D

from .servis_depo import ServisDepo

GECMIS_SN = 7 * 86400   # ilk çalıştırmada bundan eski görevler merkeze taşınmaz


def not_sinifi(durum: str, not_: str | None) -> str:
    """Çekirdeğin serbest metinli notunu sabit, içeriksiz bir sebep sınıfına indirir."""
    n = (not_ or "").casefold()
    if durum == D.STUCK:
        if "çağrısı tavanı" in n:
            return "model çağrısı tavanı doldu"
        if "süre tavanı" in n:
            return "süre tavanı doldu"
        if "model hatası" in n:
            return "model hatası"
        if "bitmedi" in n:
            return "uzun işlem süresinde bitmedi"
        if "turdur" in n:
            return "ilerleme yok"
        return "takıldı"
    if durum == D.WAITING_EXTERNAL:
        if "model" in n:
            return "model yanıt vermiyor"
        if "masaüstü" in n:
            return "masaüstü oturumuna ulaşılamıyor"
        if "başka bir görevde" in n:
            return "program başka bir işte"
        if "sürüyor" in n:
            return "uzun işlem sürüyor"
        return "bekleniyor"
    if durum == D.WAITING_INFORMATION:
        return "yetkiliden bilgi bekleniyor"
    if durum == D.PAUSED:
        return "bekletiliyor"
    return ""


def _hal(sonuc) -> str:
    if isinstance(sonuc, dict):
        return str(sonuc.get("hal") or ("blocked" if "hata" in sonuc else "completed"))
    return "completed"


def _kaynak(model: str) -> str | None:
    if model == "yoklama":
        return "yoklama"
    if model.startswith("recete:"):
        return "recete"
    return "model" if model else None   # boş model = dış bekleme satırı (olay değil, görev durumunda görünür)


class OlayUretici:
    def __init__(self, db_yolu: str, sdb: ServisDepo, canli_ayrinti: bool = False):
        self.depo = D.Depo(db_yolu)   # kendi bağlantısı: çağıran iş parçacığında kullanılır
        self.sdb = sdb
        self.canli_ayrinti = canli_ayrinti

    def _gorev_ozeti(self, g) -> dict:
        tid = g["id"]
        kalem = {str(i): 0 for i in range(1, 7)}
        for r in self.depo.q("SELECT klass, COUNT(*) c FROM task_items WHERE task_id=? GROUP BY klass", tid):
            kalem[str(r["klass"])] = r["c"]
        arac = 0
        for s in self.depo.q("SELECT calls FROM steps WHERE task_id=?", tid):
            arac += len(json.loads(s["calls"] or "[]"))
        return {"durum": g["status"], "kanal": g["channel"], "olusturma": int(g["created_at"] or 0),
                "guncelleme": int(g["updated_at"] or 0), "model_cagri": g["model_calls"] or 0, "arac_cagri": arac,
                "kalem": kalem, "tur": g["kind"] or "", "not": not_sinifi(g["status"], g["last_note"])}

    def topla(self) -> list[tuple[dict, dict]]:
        """Son çağrıdan beri oluşan olaylar: [(kalıcı olay, canlı görünüm için ek alanlar)]. Olaylar ve imleçler
        servis deposuna tek işlemde yazılır."""
        ilk = self.sdb.imlec("basladi") is None
        adim_i, kul_i, gorev_i = self.sdb.imlec("adim", 0), self.sdb.imlec("kullanim", 0), self.sdb.imlec("gorev", 0.0)
        komut_i = self.sdb.imlec("komut", 0)
        simdi = D.simdi()
        olaylar: list[tuple[dict, dict]] = []
        degisen: set[str] = set()

        if ilk:
            # İlk çalıştırma: eski adım ve kullanım geçmişi taşınmaz; son görevlerin güncel durumu gider.
            adim_i = self.depo.q1("SELECT COALESCE(MAX(rowid),0) m FROM steps")["m"]
            kul_i = self.depo.q1("SELECT COALESCE(MAX(id),0) m FROM usage")["m"]
            komut_i = self.depo.q1("SELECT COALESCE(MAX(rowid),0) m FROM office_commands")["m"]
            gorev_i = simdi - GECMIS_SN

        yeni_adim = adim_i
        for s in self.depo.q("SELECT rowid AS sira, * FROM steps WHERE rowid>? ORDER BY rowid LIMIT 500", adim_i):
            yeni_adim = s["sira"]
            degisen.add(s["task_id"])
            kaynak = _kaynak(s["model"] or "")
            if not kaynak:
                continue
            araclar = [{"ad": str(c.get("arac")), "hal": _hal(c.get("sonuc"))} for c in json.loads(s["calls"] or "[]")]
            o = {"id": f"a:{s['task_id']}:{s['n']}", "zaman": s["at"], "tur": "adim", "gorev": s["task_id"],
                 "veri": {"n": s["n"], "zaman": int(s["at"]), "kaynak": kaynak, "araclar": araclar}}
            canli = {"not": (s["note"] or "")[:300]} if self.canli_ayrinti and s["note"] else {}
            olaylar.append((o, canli))

        yeni_kul = kul_i
        for u in self.depo.q("SELECT * FROM usage WHERE id>? ORDER BY id LIMIT 500", kul_i):
            yeni_kul = u["id"]
            olaylar.append(({"id": f"k:{u['task_id']}:{u['step']}:{u['id']}", "zaman": u["at"], "tur": "kullanim",
                             "gorev": u["task_id"],
                             "veri": {"adim": u["step"], "profil": u["profile"], "saglayici": u["provider"], "model": u["model"],
                                      "giris": u["input"], "onbellek": u["cached"], "cikis": u["output"],
                                      "yazma": u["cache_write"]}}, {}))

        # Uygulanan komutlar (kapıdan, kalp atışından ya da ofisteki komut satırından): sonucu merkeze bildirilir.
        yeni_komut = komut_i
        for k in self.depo.q("SELECT rowid AS sira, * FROM office_commands WHERE rowid>? ORDER BY rowid LIMIT 200", komut_i):
            yeni_komut = k["sira"]
            olaylar.append(({"id": f"c:{k['id']}", "zaman": k["at"], "tur": "komut", "gorev": k["task_id"],
                             "veri": {"id": k["id"], "ad": k["name"], "ok": bool(k["ok"]), "sonuc": k["result"] or "",
                                      "kaynak": k["source"] or ""}}, {}))

        # Denetim kayıtları: denetçinin her hüküm değişikliği bir olay. Yalnız hüküm, iddia, bulgu kodu ve sayılar gider;
        # hangi kalemde olduğu (detail) ofiste kalır.
        denetim_i = self.sdb.imlec("denetim", 0)
        yeni_denetim = denetim_i
        for d in self.depo.q("SELECT * FROM audit_log WHERE id>? ORDER BY id LIMIT 500", denetim_i):
            yeni_denetim = d["id"]
            olaylar.append(({"id": f"d:{d['id']}:{d['task_id']}"[:100], "zaman": d["at"], "tur": "denetim", "gorev": d["task_id"],
                             "veri": {"sonuc": d["verdict"], "iddia": d["claim"], "zaman": int(d["at"]),
                                      "bulgular": json.loads(d["findings"] or "[]"),
                                      "kalem": json.loads(d["items"] or "{}")}}, {}))

        # Tetikleme kayıtları: tetikçinin her kararı bir olay. Yalnız hüküm, eylem, sıra ve sonuç kodu gider.
        tetik_i = self.sdb.imlec("tetik", 0)
        yeni_tetik = tetik_i
        for d in self.depo.q("SELECT * FROM triggers WHERE id>? ORDER BY id LIMIT 500", tetik_i):
            yeni_tetik = d["id"]
            olaylar.append(({"id": f"k:{d['id']}:{d['task_id']}"[:100], "zaman": d["at"], "tur": "tetik", "gorev": d["task_id"],
                             "veri": {"hukum": d["verdict"], "eylem": d["action"], "sira": d["n"] or 0, "en_fazla": d["max_n"] or 0,
                                      "sonuc": d["result"], "kaynak": d["source"], "zaman": int(d["at"])}}, {}))

        # Görev özetleri: güncellenen ya da yeni adımı olan görevler. İmza değişmediyse olay üretilmez.
        izler: dict[str, str] = {}
        yeni_gorev = gorev_i
        satirlar = {g["id"]: g for g in self.depo.q("SELECT * FROM tasks WHERE updated_at>=? ORDER BY updated_at LIMIT 500",
                                                    gorev_i - 2.0)}
        for tid in degisen - set(satirlar):
            g = self.depo.gorev(tid)
            if g:
                satirlar[tid] = g
        for tid, g in satirlar.items():
            yeni_gorev = max(yeni_gorev, g["updated_at"] or 0.0)
            ozet = self._gorev_ozeti(g)
            imza = hashlib.sha256(json.dumps(ozet, sort_keys=True).encode("utf-8")).hexdigest()[:16]
            if self.sdb.gorev_izi(tid) == imza:
                continue
            izler[tid] = imza
            olaylar.append(({"id": f"g:{tid}:{imza}", "zaman": g["updated_at"] or simdi, "tur": "gorev", "gorev": tid,
                             "veri": ozet}, {}))

        if (olaylar or ilk or yeni_adim != adim_i or yeni_kul != kul_i or yeni_gorev != gorev_i or yeni_komut != komut_i
                or yeni_denetim != denetim_i or yeni_tetik != tetik_i):
            self.sdb.olaylari_yaz([o for o, _ in olaylar],
                                  {"basladi": 1, "adim": yeni_adim, "kullanim": yeni_kul, "gorev": yeni_gorev,
                                   "komut": yeni_komut, "denetim": yeni_denetim, "tetik": yeni_tetik}, izler)
        # Görev özeti adımdan sonra gelsin diye sıralama korunur: adımlar, kullanım, komutlar, denetim, tetikleme, sonra özetler.
        return olaylar

    def ekle(self, kimlik: str, tur: str, veri: dict, gorev: str | None = None) -> dict:
        """Servisin kendi ürettiği olay (komut sonucu, tanı)."""
        o = {"id": kimlik, "zaman": D.simdi(), "tur": tur, "gorev": gorev, "veri": veri}
        self.sdb.olaylari_yaz([o], {}, {})
        return o
