"""Denetçi: dijital personelin verdiği emri gerçekten bitirip bitirmediğini bağımsız olarak denetler.

Döngü bir işi "bitti" diye kapatırken kendi kurallarına bakar. Denetçi aynı iş deposunu dışarıdan, döngüden
bağımsız ve SALT OKUYARAK yeniden inceler: her kalemin kanıtı var mı, her yazma programdan geri okunmuş mu,
sonucu belirsiz kalan yazma var mı, cevapsız soru kalmış mı, sonuç mesajı yetkiliye gerçekten gitmiş mi.
Bulduğunu `audits` (her işin son hükmü) ve `audit_log` (hüküm her değiştiğinde bir satır, silinmez) tablolarına
yazar. İşe, kaleme ve programa dokunmaz; hiçbir şeyi düzeltmez, yalnız kayıt tutar.

Hükümler:
  bitti     kapandı; her kalem kanıtlı, sonuç yetkiliye ulaştı
  supheli   "bitti" denmiş ama kanıt ya da teslim eksik: insan bakmalı
  eksik     kısmen bitti; açık kalem var (yetkiliye bildirildiyse bu dürüst bir eksik)
  takildi   iş takıldı
  geciken   iş açık ve beklenen süreyi aştı
  iptal     iş iptal edildi

Bulgu kodları sabittir ve içeriksizdir (firma, belge, tutar taşımaz); merkeze yalnız kod ve sayı gider.
Hangi kalemde olduğu (`detail`) yalnız ofiste kalır.
"""
from __future__ import annotations

import hashlib
import json

from . import depo as D

BITTI, SUPHELI, EKSIK, TAKILDI, GECIKEN, IPTAL = "bitti", "supheli", "eksik", "takildi", "geciken", "iptal"
HUKUM_ADI = {BITTI: "Gerçekten bitti", SUPHELI: "Şüpheli: bitti denmiş, kanıt eksik", EKSIK: "Eksik bitti",
             TAKILDI: "Takıldı", GECIKEN: "Gecikiyor", IPTAL: "İptal edildi"}

KRITIK, BILGI = "kritik", "bilgi"
# kod: (ciddiyet, açıklama). Kritik bulgu, "bitti" denmiş işi şüpheliye çevirir.
BULGULAR = {
    "kalem_yok": (KRITIK, "İş kalemlere bölünmemiş; neyin yapıldığı kayıtlı değil"),
    "kanitsiz_kalem": (KRITIK, "Tamam sayılan kalemin kanıtı yok"),
    "dogrulanmamis_yazma": (KRITIK, "Yazma kalemi programdan geri okunarak doğrulanmamış"),
    "belirsiz_yazma": (KRITIK, "Sonucu belirsiz kalan yazma var (program 'kaydettim' dedi, geri okunamadı)"),
    "yarim_yazma": (KRITIK, "Başlamış ama bitmemiş yazma var"),
    "acik_kalem": (KRITIK, "Tamamlanmamış kalem var"),
    "cevapsiz_soru": (KRITIK, "Yetkiliye sorulan soru cevapsız"),
    "sonuc_gitmedi": (KRITIK, "Sonuç mesajı yetkiliye gitmedi"),
    "teslim_belirsiz": (KRITIK, "Sonuç mesajının yetkiliye ulaşıp ulaşmadığı belirsiz"),
    "yetkilide": (BILGI, "Yetkilinin kendisi üstlendiği kalem var"),
    "inceleme_acik": (BILGI, "Kaydı var ama incelemesi açık kalem var"),
    "yalniz_izle": (BILGI, "Yalnız izle kipi: programa yazılmadı, ne yapılacağı bildirildi"),
    "sonuc_bekliyor": (BILGI, "Sonuç mesajı gönderim sırasında"),
    "sure_asildi": (BILGI, "Açık iş beklenen süreyi aştı"),
}
# Takılan işin son durma kaydının sebebi (depo.DURMA_SEBEPLERI): "durma_<kod>", sayı = o sebeple kaç kez durduğu.
DURMA_ON_EKI = "durma_"
BULGULAR.update({DURMA_ON_EKI + k: (BILGI, "Durma bildirimi: " + v) for k, v in D.DURMA_SEBEPLERI.items()})

SONUC_TURU = {D.COMPLETED: ("sonuc",), D.PARTIAL: ("kismi_sonuc",), D.STUCK: ("takildi",)}
GECIKME_SN = 24 * 3600       # açık iş bu süreyi aşınca "geciken"
TESLIM_BEKLEME_SN = 15 * 60  # sonuç mesajı bu süre kuyrukta kalırsa "gitmedi"
PENCERE_SN = 7 * 86400       # her turda bu süre içinde güncellenen işler yeniden denetlenir
YAZMA_YARIM = ("niyet", "yurutuluyor", "suruyor")


def _ekle(bulgu: dict, kod: str, kalem: str | None = None) -> None:
    liste = bulgu.setdefault(kod, [])
    if kalem is not None and kalem not in liste:
        liste.append(kalem)
    elif kalem is None and not liste:
        liste.append("")


def denetle_gorev(depo: D.Depo, g, simdi: float | None = None) -> dict | None:
    """Tek işin hükmü. Açık ve süresi dolmamış işte None döner (henüz denetlenecek bir iddia yok)."""
    simdi = simdi if simdi is not None else D.simdi()
    tid, durum = g["id"], g["status"]
    kapali = durum in D.KAPALI or durum == D.STUCK
    if not kapali and simdi - (g["created_at"] or simdi) < GECIKME_SN:
        return None

    kalemler = depo.kalemler(tid)
    sinif = {str(i): 0 for i in range(1, 7)}
    for k in kalemler:
        sinif[str(k["klass"])] = sinif.get(str(k["klass"]), 0) + 1
    yazmalar = depo.q("SELECT item_id, state FROM side_effects WHERE task_id=?", tid)
    dogrulanan = {y["item_id"] for y in yazmalar if y["state"] in ("dogrulandi", "yapardim")}
    bulgu: dict[str, list[str]] = {}

    if durum == D.COMPLETED and not kalemler:
        _ekle(bulgu, "kalem_yok")
    for k in kalemler:
        kid = k["item_id"]
        kanit = None
        try:
            kanit = json.loads(k["evidence"]) if k["evidence"] else None
        except ValueError:
            kanit = None
        if k["klass"] == D.TAMAM:
            if not kanit:
                _ekle(bulgu, "kanitsiz_kalem", kid)
            elif k["kind"] == "yazma" and not ("yazma" in kanit and kid in dogrulanan):
                _ekle(bulgu, "dogrulanmamis_yazma", kid)
        elif k["klass"] in (D.ARASTIRILACAK, D.UYGULANACAK, D.DIS_BILGI):
            if durum != D.CANCELLED:
                _ekle(bulgu, "acik_kalem", kid)
        elif k["klass"] == D.YETKILIDE:
            _ekle(bulgu, "yetkilide", kid)
        elif k["klass"] == D.INCELEME_ACIK:
            _ekle(bulgu, "inceleme_acik", kid)
    for y in yazmalar:
        if y["state"] in ("belirsiz", "yurutuldu"):
            _ekle(bulgu, "belirsiz_yazma", y["item_id"] or "")
        elif y["state"] in YAZMA_YARIM and kapali:
            _ekle(bulgu, "yarim_yazma", y["item_id"] or "")
        elif y["state"] == "yapardim":
            _ekle(bulgu, "yalniz_izle", y["item_id"] or "")
    if durum == D.STUCK:
        son = depo.q1("SELECT code FROM stops WHERE task_id=? ORDER BY id DESC LIMIT 1", tid)
        if son and son["code"] in D.DURMA_SEBEPLERI:
            for s in depo.q("SELECT id FROM stops WHERE task_id=? AND code=? ORDER BY id", tid, son["code"]):
                _ekle(bulgu, DURMA_ON_EKI + son["code"], str(s["id"]))
    if durum != D.CANCELLED:
        for s in depo.q("SELECT id FROM questions WHERE task_id=? AND answer IS NULL", tid):
            if durum in (D.COMPLETED, D.PARTIAL, D.STUCK):
                _ekle(bulgu, "cevapsiz_soru", s["id"])

    turler = SONUC_TURU.get(durum)
    if turler:
        isaret = ",".join("?" * len(turler))
        mesajlar = depo.q(f"SELECT state, created_at FROM outbox WHERE task_id=? AND kind IN ({isaret})", tid, *turler)
        if any(m["state"] == "gonderildi" for m in mesajlar):
            pass
        elif any(m["state"] == "yalniz_izle_tutuldu" for m in mesajlar):
            _ekle(bulgu, "yalniz_izle")
        elif any(m["state"] == "teslim_belirsiz" for m in mesajlar):
            _ekle(bulgu, "teslim_belirsiz")
        elif mesajlar and all(simdi - (m["created_at"] or simdi) < TESLIM_BEKLEME_SN for m in mesajlar):
            _ekle(bulgu, "sonuc_bekliyor")
        else:
            _ekle(bulgu, "sonuc_gitmedi")

    kritik = any(BULGULAR[k][0] == KRITIK for k in bulgu)
    if durum == D.COMPLETED:
        hukum = SUPHELI if kritik else BITTI
    elif durum == D.PARTIAL:
        hukum = EKSIK
    elif durum == D.STUCK:
        hukum = TAKILDI
    elif durum == D.CANCELLED:
        hukum = IPTAL
    else:
        hukum = GECIKEN
        _ekle(bulgu, "sure_asildi")
    bulgular = [{"kod": k, "sayi": len([x for x in v if x]) or 1} for k, v in sorted(bulgu.items())]
    return {"gorev": tid, "hukum": hukum, "iddia": durum, "bulgular": bulgular,
            "ayrinti": {k: [x for x in v if x] for k, v in bulgu.items()}, "kalem": sinif}


def _imza(s: dict) -> str:
    return hashlib.sha256(json.dumps([s["hukum"], s["iddia"], s["bulgular"], s["kalem"]], sort_keys=True)
                          .encode("utf-8")).hexdigest()[:16]


def denetle(depo: D.Depo, simdi: float | None = None, pencere_sn: float = PENCERE_SN) -> list[dict]:
    """Bir denetim turu. Hükmü değişen işleri kaydeder ve döndürür (değişmeyen yeniden yazılmaz)."""
    simdi = simdi if simdi is not None else D.simdi()
    degisen = []
    for g in depo.q("SELECT * FROM tasks WHERE updated_at>=? OR status NOT IN (?,?,?) ORDER BY updated_at LIMIT 2000",
                    simdi - pencere_sn, *D.KAPALI):
        s = _hukmu_yaz(depo, g, simdi)
        if s is not None:
            degisen.append(s)
    return degisen


def denetle_bir(depo: D.Depo, tid: str, simdi: float | None = None) -> dict | None:
    """Tek işi şimdi denetler (durma bildirimi gelince; dakikalık turu beklemeden). Hüküm değiştiyse kaydı döner."""
    g = depo.gorev(tid)
    return _hukmu_yaz(depo, g, simdi if simdi is not None else D.simdi()) if g else None


def _hukmu_yaz(depo: D.Depo, g, simdi: float) -> dict | None:
    s = denetle_gorev(depo, g, simdi)
    if s is None:
        return None
    imza = _imza(s)
    onceki = depo.q1("SELECT sig FROM audits WHERE task_id=?", g["id"])
    if onceki and onceki["sig"] == imza:
        return None
    b, a, k = (json.dumps(s[x], ensure_ascii=False, sort_keys=True) for x in ("bulgular", "ayrinti", "kalem"))
    with depo.islem():
        depo.x("INSERT INTO audits(task_id,verdict,claim,findings,detail,items,sig,at) VALUES(?,?,?,?,?,?,?,?) "
               "ON CONFLICT(task_id) DO UPDATE SET verdict=excluded.verdict, claim=excluded.claim, "
               "findings=excluded.findings, detail=excluded.detail, items=excluded.items, sig=excluded.sig, at=excluded.at",
               g["id"], s["hukum"], s["iddia"], b, a, k, imza, simdi)
        depo.x("INSERT INTO audit_log(task_id,verdict,claim,findings,detail,items,at) VALUES(?,?,?,?,?,?,?)",
               g["id"], s["hukum"], s["iddia"], b, a, k, simdi)
    s["zaman"] = simdi
    return s


def ozet(depo: D.Depo) -> dict:
    """Son hükümlerin sayımı ve dikkat isteyen işler (şüpheli, takılan, geciken)."""
    sayim = {h: 0 for h in HUKUM_ADI}
    for r in depo.q("SELECT verdict, COUNT(*) c FROM audits GROUP BY verdict"):
        sayim[r["verdict"]] = r["c"]
    dikkat = [{"gorev": r["task_id"], "hukum": r["verdict"], "iddia": r["claim"], "bulgular": json.loads(r["findings"] or "[]"),
               "ayrinti": json.loads(r["detail"] or "{}"), "zaman": r["at"]}
              for r in depo.q("SELECT * FROM audits WHERE verdict IN (?,?,?) ORDER BY at DESC LIMIT 50",
                              SUPHELI, TAKILDI, GECIKEN)]
    return {"sayim": sayim, "toplam": sum(sayim.values()), "dikkat": dikkat}
