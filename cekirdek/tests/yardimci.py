"""Test yardımcıları: sahte muhasebe programı, sahte araçlar, kurulum."""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from kaos_cekirdek import Ayar, AracKaydi, AracTanimi, Cekirdek, ModelKatmani, SahteModel  # noqa: E402
from kaos_cekirdek.araclar import AracHatasi  # noqa: E402
from kaos_cekirdek.model import Cevap, cagri  # noqa: E402

YETKILI = "+900000000001"  # örnek, gerçek numara değil


class Cokme(BaseException):
    """Servisin yazma ortasında öldürülmesini taklit eder (Exception değil, döngü yakalayamaz)."""


class SahteProgram:
    """Luca/ETA yerine geçen bellek içi program. Gerçek programa hiçbir şekilde bağlanmaz."""

    def __init__(self):
        self.fisler: dict[str, dict] = {}
        self.yazma_sayisi = 0
        self.coksun_mu = None  # "once" | "sonra" | None

    def kaydet(self, g: dict) -> dict:
        if self.coksun_mu == "once":
            self.coksun_mu = None
            raise Cokme("yazmadan önce çöktü")
        self.yazma_sayisi += 1
        no = f"F{len(self.fisler) + 1:04d}"
        self.fisler[g["belge_no"]] = {"fis_no": no, "belge_no": g["belge_no"], "tutar": g["tutar"], "hesap": g["hesap"]}
        if self.coksun_mu == "sonra":
            self.coksun_mu = None
            raise Cokme("yazdıktan sonra, cevap dönmeden çöktü")
        return {"fis_no": no}


def araclar_kur(p: SahteProgram) -> AracKaydi:
    fis_kaydet = AracTanimi(
        ad="fis_kaydet", aciklama="Belgeyi programa fiş olarak kaydeder.",
        sema={"type": "object", "properties": {"belge_no": {"type": "string"}, "tutar": {"type": "number"},
                                               "hesap": {"type": "string"}},
              "required": ["belge_no", "tutar", "hesap"]},
        yan_etki="yazma",
        yurut=p.kaydet,
        anahtar=lambda g: g["belge_no"],
        ara=lambda g: p.fisler.get(g["belge_no"]),
        geri_oku=lambda g, _s: (dict(p.fisler[g["belge_no"]])
                                if g["belge_no"] in p.fisler and p.fisler[g["belge_no"]]["tutar"] == g["tutar"] else None),
    )

    def hesap_plani(g):
        if g.get("hata"):
            raise AracHatasi("program kapalı")
        return {"hesaplar": ["770", "153", "320"]}

    oku = AracTanimi(ad="hesap_plani_oku", aciklama="Hesap planını okur.",
                     sema={"type": "object", "properties": {"hata": {"type": "boolean"}}},
                     yan_etki="okuma", yurut=hesap_plani)
    return AracKaydi([fis_kaydet, oku])


def siniflandirici(istek):
    mesaj = istek.mesaj.split("Gelen mesaj:\n", 1)[-1].casefold()
    if "nasılsın" in mesaj or "maç" in mesaj:
        return Cevap(cagrilar=[cagri("sinif", tur="sohbet")])
    if "cevap beklediği sorular:\n(yok)" not in istek.mesaj.casefold():
        return Cevap(cagrilar=[cagri("sinif", tur="cevap")])
    return Cevap(cagrilar=[cagri("sinif", tur="is")])


def kur(muhakeme, yedek=None, db=None, program=None, **ayar_ek):
    program = program or SahteProgram()
    db = db or os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
    ayar = Ayar(office_id="ornek-ofis", yetkililer={YETKILI}, **ayar_ek)
    zincir = [muhakeme] + ([yedek] if yedek else [])
    model = ModelKatmani({"muhakeme": zincir, "siniflandirma": [SahteModel(siniflandirici, "sinif")]})
    c = Cekirdek(db, ayar, model, araclar_kur(program), log=lambda _m: None)
    return c, program


def outbox(c):
    return [(m["kind"], m["text"]) for m in c.depo.q("SELECT * FROM outbox ORDER BY created_at, rowid")]
