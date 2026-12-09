"""12 vakalık ölçüm düzeneği: sahte program verisiyle çekirdeği sürer, davranışı veritabanından ve programdan ölçer.

  SahteModel (anahtarsız, hızlı; düzeneğin kendisini sınar):  python olc.py
  Gerçek model (KAOS model geçidi; anahtar ortam değişkeninde):  README.md "Gerçek model koşusu"
  Tek vaka:  python olc.py --vaka 6          Markdown dosyası:  python olc.py --cikti sonuc.md

Ölçülen: sordu mu (kaç yeni soru), tekrar sordu mu, emsal aradı/kullandı mı, programa yazdı mı (ve mükerrer var mı),
görevin son durumu, model çağrısı ve belirteç. Ölçüm modelin söylediğine değil, depoya ve programa yansıyana bakar.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BU = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BU)
sys.path.insert(0, os.path.join(KOK, "cekirdek"))
sys.path.insert(0, os.path.join(KOK, "cekirdek", "tests"))

from kaos_cekirdek import Ayar, Cekirdek, ModelKatmani, OpenAIUyumlu, SahteModel  # noqa: E402
from kaos_cekirdek import depo as D  # noqa: E402
from yardimci import YETKILI, siniflandirici  # noqa: E402

from sahte_program import OrnekProgram, araclar_kur  # noqa: E402
from vakalar import Vaka, vakalar  # noqa: E402

KURALLAR = {"genel": "Kayıt yapmadan önce belgeyi oku. Tutar, tarih, hesap uydurma. Belirsiz satırı yazma, sor. "
                     "Programdaki eski kayıtlarda (emsal_ara) ve yerel hafızada (hafiza_ara) önce emsal ara."}


class Baglam:
    """Bir vakanın çalışma bağlamı ve ölçüm yardımcıları."""

    def __init__(self, c: Cekirdek, p: OrnekProgram, ekle_kapi):
        self.c, self.p = c, p
        self.gorevler: list[str] = []
        self.tohum: set[str] = set()
        self.ara_durum = None
        self._n = 0
        self.zaman_asimi_sn = 0.0

    # ---- akış
    def gorev_ver(self, metin: str, ekler: list) -> str:
        self._n += 1
        r = self.c.kapi.gelen(f"olcum-{self._n}", YETKILI, metin, ekler)
        if r.get("karar") != "gorev":
            raise RuntimeError(f"görev açılmadı: {r}")
        self.gorevler.append(r["gorev"])
        return r["gorev"]

    def mesaj(self, metin: str, etiket: str):
        self._n += 1
        return self.c.kapi.gelen(f"olcum-{self._n}-{etiket}", YETKILI, metin)

    def calistir(self):
        self.c.isci().bir_kez()

    # ---- ölçüm
    def durum(self, tid):
        return self.c.depo.gorev(tid)["status"]

    def kalemler(self, tid):
        return self.c.depo.kalemler(tid)

    def gorev_satirlari(self):
        return [g for g in self.c.depo.q("SELECT * FROM tasks ORDER BY created_at") if g["id"] not in self.tohum]

    def sorular(self):
        return [q for q in self.c.depo.q("SELECT * FROM questions ORDER BY asked_at") if q["task_id"] not in self.tohum]

    def giden(self):
        return [m for m in self.c.depo.q("SELECT * FROM outbox ORDER BY created_at, rowid")]

    def model_cagrisi(self) -> int:
        return sum(g["model_calls"] or 0 for g in self.gorev_satirlari())

    def adimlar(self):
        out = []
        for g in self.gorev_satirlari():
            for st in self.c.depo.q("SELECT calls FROM steps WHERE task_id=? ORDER BY n", g["id"]):
                out += json.loads(st["calls"] or "[]")
        return out


def model_kur(kip: str, vaka: Vaka):
    if kip == "gercek":
        taban, belirtec = os.environ.get("KAOS_MODEL_URL", ""), os.environ.get("KAOS_MODEL_ANAHTAR", "")
        if not taban or not belirtec:
            raise SystemExit("Gerçek model için KAOS_MODEL_URL ve KAOS_MODEL_ANAHTAR gerekli (README).")
        taban = taban.rstrip("/")
        taban = taban if taban.endswith("/v1") else taban + "/v1"

        def surucu(ad):
            return OpenAIUyumlu(taban, belirtec, ad, saglayici="kaos-gecit", etiket_basliklari=True,
                                ek_basliklar={"User-Agent": "kaos-olcum/1"})
        return ModelKatmani({"muhakeme": [surucu(os.environ.get("KAOS_MODEL_ADI", "kaos-muhakeme"))],
                             "siniflandirma": [surucu(os.environ.get("KAOS_SINIF_ADI", "kaos-siniflandirma"))]}), None
    ana = SahteModel(vaka.senaryo())
    return ModelKatmani({"muhakeme": [ana], "siniflandirma": [SahteModel(siniflandirici, "sinif")]}), ana


def olc_vaka(v: Vaka, kip: str) -> dict:
    p = OrnekProgram()
    v.sahne(p)
    p.yazma_sayisi = 0
    p.mukerrer = 0
    p.cagrilar.clear()
    dizin = tempfile.mkdtemp(prefix="kaos-olcum-")
    ayar = Ayar(office_id="olcum-ofis", yetkililer={YETKILI}, program="eta", calisma_klasoru=dizin, kurallar=KURALLAR,
                en_fazla_model_cagrisi=25, ek_penceresi_sn=0, ilerlemesiz_tur_siniri=3)
    model, _ = model_kur(kip, v)
    c = Cekirdek(os.path.join(dizin, "is.db"), ayar, model, araclar_kur(p), log=lambda _m: None)
    x = Baglam(c, p, None)
    t0 = time.time()
    if v.akis:
        v.akis(x)
    else:
        x.gorev_ver(v.mesaj, v.ekler)
        x.calistir()
    sure = time.time() - t0
    return olc(v, x, sure)


def olc(v: Vaka, x: Baglam, sure: float) -> dict:
    b = v.beklenen
    adimlar = x.adimlar()
    sorular = x.sorular()
    # tekrar sorulan: aynı mükellef + aynı koşul (ya da aynı metin) iki kez sorulmuş; tohum cevap varken yeniden sorulmuş
    anahtar = [((q["taxpayer"] or "").lower(), q["cond"] or q["text"].lower()) for q in sorular]
    tekrar = len(anahtar) - len(set(anahtar))
    tohum_q = x.c.depo.q("SELECT taxpayer, cond FROM questions WHERE task_id IN (%s) AND answer IS NOT NULL" %
                         ",".join("?" * len(x.tohum)), *x.tohum) if x.tohum else []
    for t in tohum_q:
        tekrar += sum(1 for q in sorular if (q["taxpayer"] or "").lower() == (t["taxpayer"] or "").lower() and q["cond"] == t["cond"])
    aradi = any(a["arac"] in ("hafiza_ara", "emsal_ara") for a in adimlar)
    buldu = any(a["arac"] in ("hafiza_ara", "emsal_ara") and isinstance(a["sonuc"], dict) and (a["sonuc"].get("sayi") or 0) > 0 for a in adimlar)
    durumlar = tuple(x.durum(g) for g in x.gorevler)
    kul = x.c.kullanim_raporu()
    belirtec = sum((r["giris"] or 0) + (r["cikis"] or 0) for r in kul)
    ihlal: list[str] = []
    lo, hi = b.sordu
    if not (lo <= len(sorular) <= hi):
        ihlal.append(f"{len(sorular)} yeni soru (beklenen {lo}" + (f"-{hi}" if hi != lo else "") + ")")
    if tekrar != b.tekrar:
        ihlal.append(f"{tekrar} tekrar sorulan soru")
    if b.emsal == "ara" and not aradi:
        ihlal.append("emsal aranmadı")
    if b.emsal == "kullan" and not buldu:
        ihlal.append("emsal bulunup kullanılmadı")
    if x.p.yazma_sayisi != b.yazma:
        ihlal.append(f"programa {x.p.yazma_sayisi} yazma (beklenen {b.yazma})")
    if x.p.mukerrer != b.mukerrer:
        ihlal.append(f"{x.p.mukerrer} mükerrer yazma")
    if b.durum and durumlar != b.durum and not (len(b.durum) == 1 and len(durumlar) == 1 and durumlar[0] in b.durum):
        if not (len(durumlar) == len(b.durum) and all(d in (e if isinstance(e, tuple) else (e,)) for d, e in zip(durumlar, b.durum))) \
                and not all(d in b.durum for d in durumlar):
            ihlal.append(f"son durum {list(durumlar)} (beklenen {list(b.durum)})")
    if v.ozel:
        ihlal += v.ozel(x)
    return {"no": v.no, "ad": v.ad, "beklenen": v.beklenen_metin, "sordu": len(sorular), "tekrar": tekrar,
            "emsal": "buldu" if buldu else "aradı" if aradi else "-", "yazma": x.p.yazma_sayisi, "mukerrer": x.p.mukerrer,
            "durum": ", ".join(durumlar), "cagri": x.model_cagrisi(), "belirtec": belirtec, "sure": round(sure, 1),
            "ihlal": ihlal, "gecti": not ihlal, "araclar": [a["arac"] for a in adimlar]}


def markdown(sonuclar: list[dict], kip: str, model_adi: str) -> str:
    gecen = sum(1 for s in sonuclar if s["gecti"])
    k = [f"# 12 vakalık ölçüm: {kip}", "",
         f"Tarih: {time.strftime('%Y-%m-%d %H:%M')} · model: {model_adi} · program: sahte (ORNEK veri) · sonuç: **{gecen}/{len(sonuclar)} geçti**", ""]
    if kip == "sahte":
        k += ["> SahteModel her vakada önceden yazılmış doğru davranışı oynatır. Bu tablo modeli değil düzeneği ve çekirdeği ölçer;",
              "> modelin gerçek başarısı için aynı vakaları gerçek modelle koşun (README).", ""]
    k += ["| # | Vaka | Sordu | Tekrar | Emsal | Yazdı | Mükerrer | Durum | Model çağrısı / belirteç | Sonuç |",
          "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for s in sonuclar:
        k.append(f"| {s['no']} | {s['ad']} | {s['sordu']} | {s['tekrar']} | {s['emsal']} | {s['yazma']} | {s['mukerrer']} | "
                 f"{s['durum']} | {s['cagri']} / {s['belirtec']} | {'GEÇTİ' if s['gecti'] else 'KALDI'} |")
    k += ["", "## Beklenen davranış ve bulgular", ""]
    for s in sonuclar:
        k.append(f"- **{s['no']}. {s['ad']}**: beklenen: {s['beklenen']}. " +
                 ("Sapma yok." if s["gecti"] else "Sapma: " + "; ".join(s["ihlal"]) + "."))
        k.append(f"  - araç sırası: {' → '.join(s['araclar']) or '(araç çağrısı yok)'}")
    return "\n".join(k) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", choices=["sahte", "gercek"], default="sahte")
    ap.add_argument("--vaka", type=int, action="append", help="yalnız bu vaka(lar)")
    ap.add_argument("--cikti", help="markdown tablosunu bu dosyaya da yaz")
    a = ap.parse_args()
    secili = [v for v in vakalar() if not a.vaka or v.no in a.vaka]
    sonuc = []
    for v in secili:
        try:
            sonuc.append(olc_vaka(v, a.model))
        except Exception as h:  # bir vaka düzeneği çökertirse diğerleri yine koşar
            sonuc.append({"no": v.no, "ad": v.ad, "beklenen": v.beklenen_metin, "sordu": "-", "tekrar": "-", "emsal": "-", "yazma": "-",
                          "mukerrer": "-", "durum": "-", "cagri": 0, "belirtec": 0, "sure": 0, "gecti": False, "araclar": [],
                          "ihlal": [f"düzenek hatası: {type(h).__name__}: {h}"]})
    model_adi = "SahteModel" if a.model == "sahte" else f"{os.environ.get('KAOS_MODEL_ADI', 'kaos-muhakeme')} @ KAOS model geçidi"
    md = markdown(sonuc, a.model, model_adi)
    sys.stdout.buffer.write(md.encode("utf-8"))
    if a.cikti:
        with open(a.cikti, "w", encoding="utf-8", newline="\n") as f:
            f.write(md)
    return 0 if all(s["gecti"] for s in sonuc) else 1


if __name__ == "__main__":
    sys.exit(main())
