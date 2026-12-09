"""Tetikçi: denetçinin hükmüne göre personeli işi bitirmeye tetikleyen iç otomasyon.

Zincir:  kurallar  →  denetçi + tetikçi  →  işi yapan personel (döngü).

Denetçi (denetci.py) yalnız bakar ve hüküm yazar. Tetikçi o hükmü okur ve kuralların izin verdiği kadarıyla
personeli yeniden harekete geçirir. Ayrı bir servis ya da bulut işçisi değildir: ofis servisinin kendi turunda,
denetimden hemen sonra çalışır; model çağırmaz, programa dokunmaz. Yaptığı yalnız şudur:

  surdur    takılan işi kaldığı yerden yeniden başlatır (iş "çalışıyor"a döner, sayaçlar sıfırlanır)
  dogrulat  "bitti" denmiş ama kanıtı eksik kalemleri yeniden açar; personel programdan GERİ OKUYARAK doğrular
            (yazma koruması aynen geçerlidir: araclar.yazma_yurut düğmeye körlemesine ikinci kez basmaz)
  hatirlat  yetkilinin cevabını bekleyen işte soruyu yetkiliye yeniden hatırlatır
  yok       hiçbir şey yapmaz (yalnız denetim kaydı)

Sınırlar (bir işi sonsuza dek döndürmemek ve model harcamasını kontrolsüz bırakmamak için):
  * her hüküm için en fazla `en_fazla` deneme ve denemeler arasında en az `bekle_sn`;
  * iş model çağrısı ya da süre tavanına dayandıysa tetiklenmez (`tavan`);
  * deneme hakkı bitince `vazgecti` yazılır ve yetkiliye BİR kez haber verilir: bundan sonrası insanın işidir;
  * ofis durdurulmuşsa ya da tetikçi kapatılmışsa hiçbir şey yapılmaz; iptal edilen ve yetkilinin beklettiği işe dokunulmaz;
  * bir turda en fazla `tur_basina` iş tetiklenir.

Her tetikleme `triggers` tablosuna bir satır yazar (silinmez). Merkeze yalnız hüküm, eylem, sıra ve sonuç kodu gider.

Kurallar ofis ayarından gelir (`ofis.json` → `"cekirdek": {"tetikci": {...}}`); verilmeyen alan varsayılanda kalır.
"""
from __future__ import annotations

import json

from . import denetci
from . import depo as D
from . import mesajlar as M

SURDUR, DOGRULAT, HATIRLAT, YOK = "surdur", "dogrulat", "hatirlat", "yok"
EYLEMLER = (SURDUR, DOGRULAT, HATIRLAT, YOK)
EYLEM_ADI = {SURDUR: "Kaldığı yerden sürdürüldü", DOGRULAT: "Kanıtı eksik kalemler yeniden doğrulatıldı",
             HATIRLAT: "Yetkiliye hatırlatıldı", YOK: "İşlem yok"}

YAPILDI, TAVAN, VAZGECTI, UYGUN_DEGIL = "yapildi", "tavan", "vazgecti", "uygun_degil"
SONUC_ADI = {YAPILDI: "tetiklendi", TAVAN: "tetiklenmedi: iş model ya da süre tavanına dayandı",
             VAZGECTI: "deneme hakkı bitti: insan bakmalı", UYGUN_DEGIL: "tetiklenmedi: personelin düzeltebileceği bir eksik yok"}
SON = (TAVAN, VAZGECTI, UYGUN_DEGIL)   # bu sonuçlardan biri yazıldıysa o iş-hüküm çifti için otomasyon biter

VARSAYILAN = {
    "acik": True,
    "tur_basina": 5,
    denetci.TAKILDI: {"eylem": SURDUR, "en_fazla": 2, "bekle_sn": 600},
    denetci.SUPHELI: {"eylem": DOGRULAT, "en_fazla": 1, "bekle_sn": 300},
    denetci.GECIKEN: {"eylem": HATIRLAT, "en_fazla": 2, "bekle_sn": 86400},
    denetci.EKSIK: {"eylem": YOK, "en_fazla": 0, "bekle_sn": 0},
}
# Hükme uygulanabilecek eylemler: kural başka bir şey isterse yok sayılır (ör. "bitti" denmiş işi körlemesine sürdürmek).
UYGUN = {denetci.TAKILDI: (SURDUR, YOK), denetci.SUPHELI: (DOGRULAT, YOK), denetci.GECIKEN: (HATIRLAT, YOK),
         denetci.EKSIK: (YOK,)}
# Personelin kendi başına kapatabileceği bulgular: kalemi programdan geri okuyup kanıtlamak.
DOGRULANABILIR = ("kanitsiz_kalem", "dogrulanmamis_yazma", "belirsiz_yazma", "yarim_yazma", "acik_kalem")
KAPALI_ANAHTAR = "tetikci"   # office_state: "0" ise panelden/yerelden kapatılmıştır


def kurallar(ayar) -> dict:
    """Varsayılan kurallar + ofis ayarındaki değişiklikler. Bozuk değer varsayılanı bozmaz."""
    k = {a: (dict(v) if isinstance(v, dict) else v) for a, v in VARSAYILAN.items()}
    ham = getattr(ayar, "tetikci", None) or {}
    if not isinstance(ham, dict):
        return k
    if isinstance(ham.get("acik"), bool):
        k["acik"] = ham["acik"]
    if isinstance(ham.get("tur_basina"), int) and 1 <= ham["tur_basina"] <= 50:
        k["tur_basina"] = ham["tur_basina"]
    for hukum, uygun in UYGUN.items():
        h = ham.get(hukum)
        if not isinstance(h, dict):
            continue
        if h.get("eylem") in uygun:
            k[hukum]["eylem"] = h["eylem"]
        if isinstance(h.get("en_fazla"), int) and 0 <= h["en_fazla"] <= 10:
            k[hukum]["en_fazla"] = h["en_fazla"]
        if isinstance(h.get("bekle_sn"), (int, float)) and h["bekle_sn"] >= 0:
            k[hukum]["bekle_sn"] = float(h["bekle_sn"])
    return k


def acik_mi(depo: D.Depo, ayar=None) -> bool:
    return (ayar is None or kurallar(ayar)["acik"]) and depo.ofis_durumu(KAPALI_ANAHTAR) != "0"


def _kaydet(depo: D.Depo, tid: str, hukum: str, eylem: str, sira: int, en_fazla: int, sonuc: str, kaynak: str, t: float) -> dict:
    depo.x("INSERT INTO triggers(task_id,verdict,action,n,max_n,result,source,at) VALUES(?,?,?,?,?,?,?,?)",
           tid, hukum, eylem, sira, en_fazla, sonuc, kaynak, t)
    return {"gorev": tid, "hukum": hukum, "eylem": eylem, "sira": sira, "en_fazla": en_fazla, "sonuc": sonuc,
            "kaynak": kaynak, "zaman": t}


def _tavanda(g, t: float) -> bool:
    if (g["model_calls"] or 0) >= (g["max_calls"] or 10 ** 9):
        return True
    # Beklerken geçen süre çalışma süresinden sayılmaz (aşağıda started_at o kadar ileri alınır).
    calisilan = (g["updated_at"] or t) - g["started_at"] if g["started_at"] else 0.0
    return calisilan > (g["max_seconds"] or 10 ** 9)


def _yeniden_baslat(depo: D.Depo, g, not_: str, t: float) -> None:
    if g["started_at"]:
        depo.x("UPDATE tasks SET started_at=started_at+? WHERE id=?", max(0.0, t - (g["updated_at"] or t)), g["id"])
    depo.x("UPDATE tasks SET status=?, no_progress=0, wait_until=NULL, wait_kind=NULL, last_note=?, updated_at=? WHERE id=?",
           D.RUNNING, not_, t, g["id"])


def _surdur(depo: D.Depo, g, sira: int, en_fazla: int, t: float) -> str:
    if g["status"] != D.STUCK:
        return ""
    if _tavanda(g, t):
        return TAVAN
    _yeniden_baslat(depo, g, f"Denetçi tetikledi ({sira}/{en_fazla or '-'}): iş takılı kalmıştı. Açık kalemleri bitir. Aynı çağrıyı "
                             "aynı girdiyle yineleme; başka yol yoksa soru_sor ile yetkiliye sor.", t)
    return YAPILDI


def _dogrulat(depo: D.Depo, g, ayrinti: dict, sira: int, en_fazla: int, t: float) -> str:
    if g["status"] != D.COMPLETED:
        return ""
    kalemler = sorted({k for kod in DOGRULANABILIR for k in (ayrinti.get(kod) or []) if k})
    kalemler = [k for k in kalemler if depo.kalem(g["id"], k)]
    if not kalemler:
        return UYGUN_DEGIL
    if _tavanda(g, t):
        return TAVAN
    isaret = ",".join("?" * len(kalemler))
    depo.x(f"UPDATE task_items SET klass=?, updated_at=? WHERE task_id=? AND item_id IN ({isaret})",
           D.UYGULANACAK, t, g["id"], *kalemler)
    _yeniden_baslat(depo, g, f"Denetçi tetikledi ({sira}/{en_fazla or '-'}): iş kapatılmıştı ama şu kalemlerin kanıtı eksik: "
                             + ", ".join(kalemler) + ". Her birini programdan geri okuyarak doğrula. Kayıt programda "
                             "zaten varsa yeniden yazma; bulamazsan soru_sor ile yetkiliye sor.", t)
    return YAPILDI


def _hatirlat(depo: D.Depo, g, sira: int, t: float) -> str:
    if g["status"] != D.WAITING_INFORMATION:
        return ""
    sorular = [s["text"] for s in depo.q("SELECT text FROM questions WHERE task_id=? AND answer IS NULL AND sent=1 "
                                         "ORDER BY asked_at", g["id"])]
    if not sorular:
        return UYGUN_DEGIL
    depo.outbox_ekle(f"{g['id']}:hatirlat:{sira}", g["id"], g["sender"], g["channel"], "bilgi", M.hatirlat(sorular))
    return YAPILDI


def _uygula(depo: D.Depo, g, hukum: str, eylem: str, ayrinti: dict, sira: int, en_fazla: int, t: float) -> str:
    if eylem == SURDUR:
        return _surdur(depo, g, sira, en_fazla, t)
    if eylem == DOGRULAT:
        return _dogrulat(depo, g, ayrinti, sira, en_fazla, t)
    if eylem == HATIRLAT:
        return _hatirlat(depo, g, sira, t)
    return ""


def calistir(depo: D.Depo, ayar, simdi: float | None = None) -> list[dict]:
    """Bir tetikleme turu: denetçinin son hükümlerine bakar, kuralların izin verdiği işleri tetikler.
    Yapılanları (ve vazgeçilenleri) döndürür. Denetimden SONRA çağrılır."""
    t = simdi if simdi is not None else D.simdi()
    k = kurallar(ayar)
    if not k["acik"] or depo.ofis_durumu(KAPALI_ANAHTAR) == "0" or depo.ofis_durdu():
        return []
    yapilan: list[dict] = []
    for a in depo.q("SELECT * FROM audits WHERE verdict IN (?,?,?) ORDER BY at LIMIT 500",
                    denetci.TAKILDI, denetci.SUPHELI, denetci.GECIKEN):
        if len(yapilan) >= k["tur_basina"]:
            break
        hukum, tid = a["verdict"], a["task_id"]
        kural = k[hukum]
        if kural["eylem"] == YOK:
            continue
        g = depo.gorev(tid)
        if not g:
            continue
        onceki = depo.q("SELECT result, at FROM triggers WHERE task_id=? AND verdict=? AND source='otomatik' ORDER BY id", tid, hukum)
        if any(o["result"] in SON for o in onceki):
            continue
        sayi = sum(1 for o in onceki if o["result"] == YAPILDI)
        # Bekleme, işin bu duruma girdiği andan ve son tetiklemeden sayılır.
        if t - max([g["updated_at"] or 0.0] + [o["at"] for o in onceki]) < kural["bekle_sn"]:
            continue
        try:
            ayrinti = json.loads(a["detail"] or "{}")
        except ValueError:
            ayrinti = {}
        with depo.islem():
            if sayi >= kural["en_fazla"]:
                # Hak bitti ve iş hâlâ aynı hükümde: yetkiliye bir kez haber ver, otomasyonu bu iş için kapat.
                durum_uyuyor = ((hukum == denetci.TAKILDI and g["status"] == D.STUCK) or
                                (hukum == denetci.SUPHELI and g["status"] == D.COMPLETED) or
                                (hukum == denetci.GECIKEN and g["status"] == D.WAITING_INFORMATION))
                if not durum_uyuyor:
                    continue
                depo.outbox_ekle(f"{tid}:tetik:vazgecti:{hukum}", tid, g["sender"], g["channel"], "bilgi",
                                 M.tetik_vazgecti(hukum, sayi))
                yapilan.append(_kaydet(depo, tid, hukum, kural["eylem"], sayi, kural["en_fazla"], VAZGECTI, "otomatik", t))
                continue
            sonuc = _uygula(depo, g, hukum, kural["eylem"], ayrinti, sayi + 1, kural["en_fazla"], t)
            if not sonuc:   # iş artık o durumda değil (hüküm kaydı bayat): dokunma, kayıt da yazma
                continue
            yapilan.append(_kaydet(depo, tid, hukum, kural["eylem"], sayi + (1 if sonuc == YAPILDI else 0),
                                   kural["en_fazla"], sonuc, "otomatik", t))
    return yapilan


def elle(depo: D.Depo, tid: str | None, kaynak: str = "panel", simdi: float | None = None) -> tuple[bool, str]:
    """Panelden/yerelden "şimdi tetikle". Deneme sınırına ve beklemeye bakmaz; tavanlar ve durum denetimi aynen geçerli.
    Çağıran bir işlem (depo.islem) içinde olmalıdır: komut_uygula öyle çağırır (etki ile kayıt birlikte yazılır)."""
    t = simdi if simdi is not None else D.simdi()
    g = depo.gorev(tid) if tid else None
    if not g:
        return False, "görev bulunamadı"
    if depo.ofis_durdu():
        return False, "ofis durdurulmuş; tetiklenmedi"
    a = depo.q1("SELECT * FROM audits WHERE task_id=?", g["id"])
    try:
        ayrinti = json.loads(a["detail"] or "{}") if a else {}
    except ValueError:
        ayrinti = {}
    secim = {D.STUCK: (denetci.TAKILDI, SURDUR), D.COMPLETED: (denetci.SUPHELI, DOGRULAT),
             D.WAITING_INFORMATION: (denetci.GECIKEN, HATIRLAT)}.get(g["status"])
    if not secim:
        return False, f"görev {g['status']} durumunda; tetiklenecek bir şey yok"
    hukum, eylem = secim
    sira = depo.q1("SELECT COUNT(*) c FROM triggers WHERE task_id=? AND verdict=? AND result=?", g["id"], hukum, YAPILDI)["c"] + 1
    sonuc = _uygula(depo, g, hukum, eylem, ayrinti, sira, 0, t)
    if not sonuc:
        return False, "tetiklenmedi"
    _kaydet(depo, g["id"], hukum, eylem, sira if sonuc == YAPILDI else sira - 1, 0, sonuc, kaynak, t)
    return sonuc == YAPILDI, (EYLEM_ADI[eylem] if sonuc == YAPILDI else SONUC_ADI[sonuc])


def ozet(depo: D.Depo, adet: int = 30) -> dict:
    """Son tetiklemeler ve sayım (yerel komut ve tanı için)."""
    sayim = {s: 0 for s in SONUC_ADI}
    for r in depo.q("SELECT result, COUNT(*) c FROM triggers GROUP BY result"):
        sayim[r["result"]] = r["c"]
    son = [{"gorev": r["task_id"], "hukum": r["verdict"], "eylem": r["action"], "sira": r["n"], "en_fazla": r["max_n"],
            "sonuc": r["result"], "kaynak": r["source"], "zaman": r["at"]}
           for r in depo.q("SELECT * FROM triggers ORDER BY id DESC LIMIT ?", adet)]
    return {"acik": depo.ofis_durumu(KAPALI_ANAHTAR) != "0", "sayim": sayim, "son": son}
