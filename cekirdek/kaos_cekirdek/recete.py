"""Reçeteler: bilinen işlem sırasını kod yürütür, model yalnız yorum gereken yerde çağrılır.

Ediz tarafının eleştirisi (9 Aralık): "Her adımda modele 'ne yapayım?' sorulmasın." Bir iş türünün
adımları belliyse (e-fatura → oku → hesap → kaydet → geri oku) döngü bunları kodla yürütür.
Model yalnız dar bir soruya cevap verir (ör. "bu satır hangi hesaba?"), o da kalıcı karar hafızasında
cevap yoksa. Reçete bir adımı yapamazsa işi genel model döngüsüne devreder.

Her adım sonrası reçete durumu iş deposuna yazılır (checkpoint); çökmede aynı adımdan sürer.
Yazma adımları araç katmanından geçtiği için niyet → mükerrer kontrolü → yürüt → geri oku aynen geçerli.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from . import depo as D
from .model import Arac, Istek

if TYPE_CHECKING:  # pragma: no cover
    from .dongu import Isci


class ReceteBitti(Exception):
    """Adım içinden: reçete burada biter (kalemler değerlendirilir)."""


class ModelDevralsin(Exception):
    """Adım içinden: bu iş reçeteye uymuyor, genel model döngüsü devralır."""


class Bekle(Exception):
    """Adım içinden: yetkiliden bilgi ya da dış bir şey bekleniyor; aynı adım sonra tekrar çalışır."""


@dataclass
class ReceteAdimi:
    ad: str
    calis: Callable[["ReceteBaglami"], None]


@dataclass
class Recete:
    ad: str
    uyar: Callable[[str, list], bool]   # (görev metni, ekler) → bu reçete uygun mu?
    adimlar: list[ReceteAdimi]
    surum: str = "1"   # adım sırası ya da kuralı değişince artar; her adımın kaydına yazılır
    canli: bool = False  # False: deneme reçetesi; yalnız Ayar.deneme_receteleri açıkken çalışır


class ReceteBaglami:
    """Adımların kullandığı arayüz. Adım bu nesne dışında depoya ya da modele dokunmaz."""

    def __init__(self, isci: "Isci", tid: str, durum: dict):
        self.isci = isci
        self.depo = isci.depo
        self.tid = tid
        self.durum = durum          # adımlar arası kalıcı durum (JSON'a yazılır)
        self.cagrilar: list[dict] = []
        self.model_cagrisi = 0

    # ---- görev bilgisi
    def mesajlar(self) -> list:
        return self.depo.q("SELECT * FROM task_messages WHERE task_id=? ORDER BY at", self.tid)

    def ekler(self) -> list[str]:
        out: list[str] = []
        for m in self.mesajlar():
            out.extend(json.loads(m["attachments"] or "[]"))
        return out

    def kalem(self, kalem: str):
        return self.depo.kalem(self.tid, kalem)

    # ---- işlem
    def arac(self, ad: str, **girdi) -> dict:
        sonuc = self.isci._calistir(self.tid, ad, girdi)
        self.cagrilar.append({"arac": ad, "girdi": girdi, "sonuc": sonuc})
        if self.isci._ertele:  # kaynak meşgul / masaüstü yok: adım burada durur, sonra aynı adımdan sürer
            raise Bekle(self.isci._ertele[0])
        return sonuc

    def cekirdek(self, ad: str, **girdi) -> dict:
        sonuc = self.isci._cekirdek_araci(self.tid, ad, girdi)
        self.cagrilar.append({"arac": ad, "girdi": girdi, "sonuc": sonuc})
        return sonuc

    def karar_bul(self, mukellef: str, kosul: str):
        return self.depo.q1("SELECT * FROM decisions WHERE taxpayer=? AND condition=? AND replaced_at IS NULL ORDER BY at DESC LIMIT 1",
                            mukellef, kosul)

    def cevap(self, soru_metni: str) -> str | None:
        r = self.depo.q1("SELECT answer FROM questions WHERE task_id=? AND text=?", self.tid, soru_metni)
        return r["answer"] if r else None

    def yorum(self, soru: str, sema: dict, baglam: str = "") -> dict:
        """Modele tek, dar bir soru. Cevap yalnız `sema`ya uyan bir JSON (tek araç çağrısı)."""
        istek = Istek(
            profil="muhakeme",
            sistem=("Sen K.A.O.S. Dijital Personel'in muhakeme parçasısın. Sana tek bir muhasebe sorusu soruluyor. "
                    "Yalnız 'cevap' aracını çağır. Emin değilsen emin_degilim=true ver; uydurma."),
            mesaj=f"{baglam}\n\nSoru: {soru}",
            araclar=[Arac("cevap", "Sorunun cevabı", sema)], en_fazla_cikti=512)
        c = self.isci.model.cagir(istek)  # ModelHatasi yukarı çıkar: döngü dış beklemeye alır
        self.model_cagrisi += 1
        self.depo.x("UPDATE tasks SET model_calls=model_calls+1 WHERE id=?", self.tid)
        n = (self.depo.q1("SELECT COALESCE(MAX(n),0) AS m FROM steps WHERE task_id=?", self.tid)["m"]) + 1
        self.depo.kullanim_yaz(self.tid, n, "muhakeme", c.kullanim)
        for cg in c.cagrilar:
            if cg.ad == "cevap":
                self.cagrilar.append({"arac": "model.yorum", "girdi": {"soru": soru}, "sonuc": cg.girdi})
                return cg.girdi
        self.cagrilar.append({"arac": "model.yorum", "girdi": {"soru": soru}, "sonuc": {"metin": c.metin[:300]}})
        return {"emin_degilim": True, "not": "model yapılandırılmış cevap vermedi"}


def eslestir(receteler: list[Recete], gorev_metni: str, ekler: list) -> Recete | None:
    for r in receteler:
        try:
            if r.uyar(gorev_metni, ekler):
                return r
        except Exception:
            continue
    return None


# =========================================================================== örnek reçete
# 3 haneli ana hesap ya da alt hesap kodu (770, 770.01); tutarlar (1.200, 1200) eşleşmez.
HESAP_RE = re.compile(r"(?<![\d.,])\d{3}(?:\.\d{1,4})*(?![\d.,])")
HESAP_SEMASI = {"type": "object", "properties": {
    "hesap": {"type": "string"}, "gerekce": {"type": "string"}, "emin_degilim": {"type": "boolean"}},
    "required": ["emin_degilim"]}


def satir_kosulu(satici: str, urun: str) -> str:
    """Kararın ve emsalin kapsamı: aynı satıcının AYNI mal/hizmet satırı. Satıcının bütün faturaları değil."""
    return f"{satici} | {re.sub(r'\s+', ' ', (urun or '').strip().casefold())}"


def efatura_recetesi(yazma_araci: str = "fis_kaydet") -> Recete:
    """XML e-faturayı SATIR BAZINDA kayda alma. Model yalnız hesap kararında ve yalnız gerekirse çağrılır.

    DENEME REÇETESİDİR (canli=False): çekirdek bunu yalnız `Ayar.deneme_receteleri` açıkken eşleştirir.
    Gerçek muhasebe kaydına bağlanması için Ediz tarafının saha onayı ve gerçek fiş aracı gerekir.

    1. oku: her XML'i kodla oku; her fatura bir kalem. Alıcı (mükellef) hedef firma olur.
       Yalnız düz durum işlenir: satış faturası, TRY, tevkifatsız, kendi içinde tutarlı. Gerisi modele devredilir.
    2. isle: fatura fatura, satır satır hesap bulunur; bütün satırların hesabı belli olunca fatura kaydedilir
       (niyet → mükerrer → yürüt → geri oku). Her satır için sıra:
         kalıcı karar (aynı mükellef + aynı satıcı + aynı mal/hizmet) → yetkilinin cevabı →
         emsal (araç varsa; aynı satıcının aynı satırı, tek anlamlıysa) → model önerisi + yetkili onayı.
       Model önerisi onaysız kayda dönüşmez. Bir faturanın satırı bekliyorsa diğer faturalar durmaz;
       sorular tek mesajda toplanır. Kalıcı karar yalnız yetkilinin cevabından doğar.
    Yazma aracının girdisi: belge_no, ettn, tarih, satirlar[{sira, urun, hesap, tutar, miktar, birim,
    birim_fiyat, vergiler, dayanak}], vergiler, odenecek. Parasal değerler belgedeki hassasiyetle ondalık METİN
    olarak geçer (float yok, yuvarlama yok); KDV ve cari hesap satırlarını araç kendi kuralıyla kurar.
    Emsal aracı (varsa) şunu döndürür: {kapsam_tam: bool, emsaller: [{hesap, kaynak_fis, satir, tarih, gerekce}]}.
    """

    def uyar(metin: str, ekler: list) -> bool:
        return bool(ekler) and all(str(e).lower().endswith(".xml") for e in ekler)

    def oku(b: ReceteBaglami) -> None:
        faturalar = b.durum.setdefault("faturalar", {})
        for i, dosya in enumerate(b.ekler(), 1):
            kalem = f"efatura-{i}"
            if kalem in faturalar:
                continue
            b.cekirdek("kalem_ekle", kalem=kalem, baslik=str(dosya), tur="yazma")
            r = b.arac("efatura_oku", kalem=kalem, dosya=str(dosya))
            if "hata" in r:
                raise ModelDevralsin(f"{dosya} okunamadı: {r['hata']}")
            f = r["sonuc"]
            if f["kontroller"] != ["tutarlı"]:
                raise ModelDevralsin(f"{dosya} kendi içinde tutarsız: {f['kontroller']}")
            if (f.get("tip") or "SATIS") != "SATIS" or (f.get("para_birimi") or "TRY") != "TRY" or f.get("tevkifat") \
                    or any(s.get("tevkifat") for s in f["satirlar"]):
                raise ModelDevralsin(f"{dosya}: iade/dövizli/tevkifatlı fatura bu reçetenin kapsamında değil")
            if not f["satirlar"] or any(not s.get("urun") or s.get("tutar") is None for s in f["satirlar"]):
                raise ModelDevralsin(f"{dosya}: satır bilgisi eksik")
            satici = f["satici"]
            faturalar[kalem] = {
                "no": f["fatura_no"], "ettn": f.get("ettn"), "satici": satici.get("ad"),
                "satici_kimlik": next(iter(satici.get("kimlik", {}).values()), "") or satici.get("ad"),
                "alici": next(iter(f["alici"].get("kimlik", {}).values()), "") or f["alici"].get("ad"),
                "tarih": f.get("tarih"), "odenecek": f["toplam"]["odenecek"], "vergiler": f.get("vergiler") or [],
                "satirlar": [{"sira": s["sira"], "urun": s["urun"], "miktar": s.get("miktar"), "birim": s.get("birim"),
                              "birim_fiyat": s.get("birim_fiyat"), "tutar": s["tutar"],
                              "vergiler": s.get("vergiler") or []} for s in f["satirlar"]]}
        alicilar = {f["alici"] for f in faturalar.values()}
        if len(alicilar) != 1 or not next(iter(alicilar)):
            raise ModelDevralsin(f"faturalar tek bir mükellefe ait değil: {sorted(map(str, alicilar))}")
        b.durum["mukellef"] = next(iter(alicilar))
        b.cekirdek("hedef_belirle", firma=b.durum["mukellef"])

    def hesap_coz(b: ReceteBaglami, kalem: str, f: dict, s: dict) -> bool:
        """Satırın hesabını bulursa s['hesap'] ve s['dayanak'] dolar, True döner. Bulamazsa soruyu kaydeder, False."""
        mukellef = b.durum["mukellef"]
        kosul = satir_kosulu(f["satici_kimlik"], s["urun"])
        k = b.karar_bul(mukellef, kosul)
        if k:
            s["hesap"], s["dayanak"] = k["choice"], f"kalıcı karar ({k['basis']})"
            return True
        if s.get("soru"):
            cevap = b.cevap(s["soru"])
            if not cevap:
                return False  # soru soruldu, cevap bekleniyor
            kodlar = set(HESAP_RE.findall(cevap))
            hesap = kodlar.pop() if len(kodlar) == 1 else None
            if hesap is None:
                y = b.yorum(f"Yetkiliye şu soruldu: «{s['soru']}». Cevabı: «{cevap}». "
                            f"Bu satır için hangi hesap kodunu kastediyor?", HESAP_SEMASI,
                            baglam="Cevap bu satır için açık bir hesap kodu ya da önerinin onayı değilse emin_degilim=true ver.")
                if y.get("emin_degilim") or not HESAP_RE.fullmatch(str(y.get("hesap") or "")):
                    raise ModelDevralsin(f"{kalem} satır {s['sira']}: yetkilinin cevabından hesap kodu çıkarılamadı: «{cevap}»")
                hesap = str(y["hesap"])
            s["hesap"], s["dayanak"] = hesap, "yetkili cevabı"
            b.cekirdek("karar_kaydet", mukellef=mukellef, kosul=kosul, tercih=hesap, dayanak="yetkili cevabı",
                       kapsam="mukellef")
            return True
        if b.isci.araclar.get("emsal_ara"):
            # Emsal: aynı mükellefte aynı nitelikte satırın önceki KAYDI. Satıcı yalnız adayı daraltır.
            # Kullanılması için: arama kapsamı tam (sayfalama bitmiş), her emsalin kaynak fişi ve satırı belli,
            # hepsi aynı hesapta. Eksik liste "emsal yok" sayılır ama "tek hesap var" sayılmaz.
            r = b.arac("emsal_ara", kalem=kalem, mukellef=mukellef, satici=f["satici_kimlik"], urun=s["urun"],
                       yon="alis", tarih=f.get("tarih") or "", vergiler=s.get("vergiler") or [])
            sonuc = (r.get("sonuc") or {}) if "hata" not in r else {}
            emsaller = [e for e in (sonuc.get("emsaller") or []) if e.get("hesap") and e.get("kaynak_fis")]
            hesaplar = {str(e["hesap"]) for e in emsaller}
            if sonuc.get("kapsam_tam") is True and emsaller and len(emsaller) == len(sonuc.get("emsaller") or []) \
                    and len(hesaplar) == 1:
                e = emsaller[0]
                s["hesap"] = hesaplar.pop()
                s["dayanak"] = (f"emsal: fiş {e['kaynak_fis']}" + (f" satır {e['satir']}" if e.get("satir") else "")
                                + (f", {e['gerekce']}" if e.get("gerekce") else "") + f" (+{len(emsaller) - 1} kayıt)")
                s["emsal"] = emsaller[:5]
                return True
        y = b.yorum(f"{f['satici']} satıcısının faturasındaki «{s['urun']}» satırı ({s['tutar']} TL, KDV hariç) "
                    f"hangi hesaba yazılır?", HESAP_SEMASI,
                    baglam="Kalıcı karar ve tek anlamlı emsal yok. Tahmin etme; emin değilsen emin_degilim=true.")
        soru = f"{f['satici']} faturası ({f['no']}), satır {s['sira']} «{s['urun']}» ({s['tutar']} TL) hangi hesaba kaydedilsin?"
        if not y.get("emin_degilim") and HESAP_RE.fullmatch(str(y.get("hesap") or "")):
            soru += f" Önerim {y['hesap']}" + (f" ({y['gerekce']})" if y.get("gerekce") else "") + ". Uygunsa onaylamanız yeterli."
        s["soru"] = soru
        b.cekirdek("soru_sor", soru=soru, kalemler=[kalem])
        return False

    def isle(b: ReceteBaglami) -> None:
        bekleyen = 0
        for kalem, f in b.durum["faturalar"].items():
            k = b.kalem(kalem)
            if k and k["klass"] == D.TAMAM:
                continue
            eksik = [s for s in f["satirlar"] if not s.get("hesap") and not hesap_coz(b, kalem, f, s)]
            if eksik:
                bekleyen += 1
                continue
            r = b.arac(yazma_araci, kalem=kalem, belge_no=f["no"], ettn=f["ettn"] or "",
                       tarih=f.get("tarih") or "",
                       satirlar=[{"sira": s["sira"], "urun": s["urun"], "hesap": s["hesap"], "tutar": s["tutar"],
                                  "miktar": s.get("miktar"), "birim": s.get("birim"),
                                  "birim_fiyat": s.get("birim_fiyat"), "vergiler": s.get("vergiler") or [],
                                  "dayanak": s["dayanak"]} for s in f["satirlar"]],
                       vergiler=f["vergiler"], odenecek=f["odenecek"])
            if "hata" in r:
                raise ModelDevralsin(f"{kalem} kaydedilemedi: {r['hata']}")
            s = b.cekirdek("kalem_sinifla", kalem=kalem, sinif=D.TAMAM,
                           dayanak="; ".join(f"satır {x['sira']}: {x['hesap']} ({x['dayanak']})" for x in f["satirlar"]))
            if "hata" in s:
                raise ModelDevralsin(s["hata"])
        if bekleyen:
            raise Bekle("hesap kararı yetkiliden bekleniyor")
        n = len(b.durum["faturalar"])
        b.depo.x("UPDATE tasks SET summary=? WHERE id=?",
                 f"{n} e-fatura satır satır kaydedildi ve programdan doğrulandı.", b.tid)
        raise ReceteBitti()

    return Recete("efatura", uyar, [ReceteAdimi("oku", oku), ReceteAdimi("isle", isle)], surum="2", canli=False)
