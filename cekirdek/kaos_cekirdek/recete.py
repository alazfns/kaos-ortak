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
        return self.depo.q1("SELECT * FROM decisions WHERE taxpayer=? AND condition=? ORDER BY at DESC LIMIT 1",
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


def efatura_recetesi(yazma_araci: str = "fis_kaydet") -> Recete:
    """XML e-faturayı kayda alma. Model yalnız hesap kararında ve yalnız gerekirse çağrılır.

    1. oku: her XML'i kodla oku; her fatura bir kalem. Alıcı (mükellef) hedef firma olur.
    2. isle: fatura fatura: hesabı bul → kaydet (niyet → mükerrer → yürüt → geri oku).
       Hesap sırası: kalıcı karar → yetkilinin cevabı → emsal (araç varsa) → model önerisi + yetkili onayı.
       Bir faturanın hesabı bekliyorsa diğerleri durmaz; sorular tek mesajda toplanır.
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
            faturalar[kalem] = {"no": f["fatura_no"], "satici": f["satici"].get("ad"),
                                "satici_kimlik": next(iter(f["satici"].get("kimlik", {}).values()), ""),
                                "alici": next(iter(f["alici"].get("kimlik", {}).values()), "") or f["alici"].get("ad"),
                                "odenecek": f["toplam"]["odenecek"]}
        alicilar = {f["alici"] for f in faturalar.values()}
        if len(alicilar) != 1 or not next(iter(alicilar)):
            raise ModelDevralsin(f"faturalar tek bir mükellefe ait değil: {sorted(map(str, alicilar))}")
        b.durum["mukellef"] = next(iter(alicilar))
        b.cekirdek("hedef_belirle", firma=b.durum["mukellef"])

    def hesap_coz(b: ReceteBaglami, kalem: str, f: dict) -> bool:
        """Hesabı bulursa f['hesap'] ve f['dayanak'] dolar, True döner. Bulamazsa soruyu kaydeder, False."""
        mukellef = b.durum["mukellef"]
        kosul = f"{f['satici_kimlik'] or f['satici']} alış faturası gider hesabı"
        k = b.karar_bul(mukellef, kosul)
        if k:
            f["hesap"], f["dayanak"] = k["choice"], f"kalıcı karar ({k['basis']})"
            return True
        if f.get("soru"):
            cevap = b.cevap(f["soru"])
            if not cevap:
                return False  # soru soruldu, cevap bekleniyor
            kodlar = set(HESAP_RE.findall(cevap))
            hesap = kodlar.pop() if len(kodlar) == 1 else None
            if hesap is None:
                y = b.yorum(f"Yetkiliye şu soruldu: «{f['soru']}». Cevabı: «{cevap}». "
                            f"Bu fatura için hangi hesap kodunu kastediyor?", HESAP_SEMASI,
                            baglam="Cevap açık bir hesap kodu ya da önerinin onayı değilse emin_degilim=true ver.")
                if y.get("emin_degilim") or not HESAP_RE.fullmatch(str(y.get("hesap") or "")):
                    raise ModelDevralsin(f"{kalem}: yetkilinin cevabından hesap kodu çıkarılamadı: «{cevap}»")
                hesap = str(y["hesap"])
            f["hesap"], f["dayanak"] = hesap, "yetkili cevabı"
            b.cekirdek("karar_kaydet", mukellef=mukellef, kosul=kosul, tercih=hesap, dayanak="yetkili cevabı")
            return True
        if b.isci.araclar.get("emsal_ara"):
            r = b.arac("emsal_ara", kalem=kalem, satici=f["satici_kimlik"] or f["satici"])
            hesaplar = (r.get("sonuc") or {}).get("hesaplar") or {} if "hata" not in r else {}
            if len(hesaplar) == 1:
                hesap, adet = next(iter(hesaplar.items()))
                f["hesap"], f["dayanak"] = str(hesap), f"emsal: aynı satıcının {adet} önceki fişi"
                return True
        y = b.yorum(f"{f['satici']} satıcısından gelen {f['odenecek']} TL'lik alış faturası hangi gider hesabına yazılır?",
                    HESAP_SEMASI, baglam="Kalıcı karar ve tek anlamlı emsal yok. Tahmin etme; emin değilsen emin_degilim=true.")
        soru = f"{f['satici']} faturası ({f['no']}, {f['odenecek']} TL) hangi hesaba kaydedilsin?"
        if not y.get("emin_degilim") and HESAP_RE.fullmatch(str(y.get("hesap") or "")):
            soru += f" Önerim {y['hesap']}" + (f" ({y['gerekce']})" if y.get("gerekce") else "") + ". Uygunsa onaylamanız yeterli."
        f["soru"] = soru
        b.cekirdek("soru_sor", soru=soru, kalemler=[kalem])
        return False

    def isle(b: ReceteBaglami) -> None:
        bekleyen = 0
        for kalem, f in b.durum["faturalar"].items():
            k = b.kalem(kalem)
            if k and k["klass"] == D.TAMAM:
                continue
            if not f.get("hesap") and not hesap_coz(b, kalem, f):
                bekleyen += 1
                continue
            r = b.arac(yazma_araci, kalem=kalem, belge_no=f["no"], tutar=float(f["odenecek"]), hesap=f["hesap"])
            if "hata" in r:
                raise ModelDevralsin(f"{kalem} kaydedilemedi: {r['hata']}")
            s = b.cekirdek("kalem_sinifla", kalem=kalem, sinif=D.TAMAM, dayanak=f["dayanak"])
            if "hata" in s:
                raise ModelDevralsin(s["hata"])
        if bekleyen:
            raise Bekle("hesap kararı yetkiliden bekleniyor")
        n = len(b.durum["faturalar"])
        b.depo.x("UPDATE tasks SET summary=? WHERE id=?",
                 f"{n} e-fatura kaydedildi ve programdan doğrulandı.", b.tid)
        raise ReceteBitti()

    return Recete("efatura", uyar, [ReceteAdimi("oku", oku), ReceteAdimi("isle", isle)])
