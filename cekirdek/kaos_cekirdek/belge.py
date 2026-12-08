"""Deterministik e-fatura (UBL-TR XML) okuyucu.

Değerlendirme (8 Aralık) önerisi: UBL/XML alanlarını model değil kod çıkarır; model yalnız belirsiz
sınıflandırma ve açıklamaya çağrılır. Tutarlar float değil Decimal olarak, belgede yazdığı
hassasiyetle korunur (ondalık miktar ve yüksek hassasiyetli satır tutarı reddedilmez, yuvarlanmaz).
Yalnız standart kütüphane.
"""
from __future__ import annotations

import os
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

NS = {
    "inv": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
EN_BUYUK_BOYUT = 20 * 1024 * 1024


class BelgeHatasi(Exception):
    pass


def _t(el, yol: str) -> str | None:
    if el is None:
        return None
    x = el.find(yol, NS)
    return x.text.strip() if x is not None and x.text is not None else None


def _d(el, yol: str) -> Decimal | None:
    s = _t(el, yol)
    if s is None or s == "":
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        raise BelgeHatasi(f"sayı okunamadı: {yol} = {s!r}")


def _s(v: Decimal | None) -> str | None:
    return None if v is None else format(v, "f")


def _taraf(parti) -> dict:
    p = parti.find("cac:Party", NS) if parti is not None else None
    if p is None:
        return {}
    kimlikler = {}
    for pid in p.findall("cac:PartyIdentification/cbc:ID", NS):
        kimlikler[pid.get("schemeID") or "ID"] = (pid.text or "").strip()
    ad = _t(p, "cac:PartyName/cbc:Name")
    if not ad:
        ad = " ".join(x for x in (_t(p, "cac:Person/cbc:FirstName"), _t(p, "cac:Person/cbc:FamilyName")) if x) or None
    return {"ad": ad, "kimlik": kimlikler, "vergi_dairesi": _t(p, "cac:PartyTaxScheme/cac:TaxScheme/cbc:Name")}


def _vergiler(el) -> list[dict]:
    out = []
    for tt in el.findall("cac:TaxTotal", NS):
        for st in tt.findall("cac:TaxSubtotal", NS):
            out.append({"tur": _t(st, "cac:TaxCategory/cac:TaxScheme/cbc:Name"),
                        "kod": _t(st, "cac:TaxCategory/cac:TaxScheme/cbc:TaxTypeCode"),
                        "oran": _s(_d(st, "cbc:Percent")),
                        "matrah": _s(_d(st, "cbc:TaxableAmount")),
                        "tutar": _s(_d(st, "cbc:TaxAmount"))})
    return out


def _tevkifat(el) -> list[dict]:
    out = []
    for tt in el.findall("cac:WithholdingTaxTotal", NS):
        for st in tt.findall("cac:TaxSubtotal", NS):
            out.append({"kod": _t(st, "cac:TaxCategory/cac:TaxScheme/cbc:TaxTypeCode"),
                        "oran": _s(_d(st, "cbc:Percent")),
                        "matrah": _s(_d(st, "cbc:TaxableAmount")),
                        "tutar": _s(_d(st, "cbc:TaxAmount"))})
    return out


def efatura_oku_metin(xml: bytes | str) -> dict:
    if isinstance(xml, str):
        xml = xml.encode("utf-8")
    if len(xml) > EN_BUYUK_BOYUT:
        raise BelgeHatasi("dosya çok büyük")
    if b"<!DOCTYPE" in xml[:2048] or b"<!ENTITY" in xml:
        raise BelgeHatasi("DOCTYPE/ENTITY içeren XML işlenmez")
    try:
        kok = ET.fromstring(xml)
    except ET.ParseError as h:
        raise BelgeHatasi(f"XML okunamadı: {h}")
    if not kok.tag.endswith("Invoice"):
        raise BelgeHatasi(f"e-fatura değil: kök öğe {kok.tag}")

    satirlar = []
    for ln in kok.findall("cac:InvoiceLine", NS):
        miktar_el = ln.find("cbc:InvoicedQuantity", NS)
        satirlar.append({
            "sira": _t(ln, "cbc:ID"),
            "urun": _t(ln, "cac:Item/cbc:Name"),
            "miktar": _s(_d(ln, "cbc:InvoicedQuantity")),
            "birim": miktar_el.get("unitCode") if miktar_el is not None else None,
            "birim_fiyat": _s(_d(ln, "cac:Price/cbc:PriceAmount")),
            "iskonto": _s(_d(ln, "cac:AllowanceCharge/cbc:Amount")),
            "tutar": _s(_d(ln, "cbc:LineExtensionAmount")),
            "vergiler": _vergiler(ln),
            "tevkifat": _tevkifat(ln),
        })
    lmt = kok.find("cac:LegalMonetaryTotal", NS)
    toplam = {
        "mal_hizmet": _s(_d(lmt, "cbc:LineExtensionAmount")),
        "vergisiz": _s(_d(lmt, "cbc:TaxExclusiveAmount")),
        "vergili": _s(_d(lmt, "cbc:TaxInclusiveAmount")),
        "iskonto": _s(_d(lmt, "cbc:AllowanceTotalAmount")),
        "yuvarlama": _s(_d(lmt, "cbc:PayableRoundingAmount")),
        "odenecek": _s(_d(lmt, "cbc:PayableAmount")),
    }
    sonuc = {
        "fatura_no": _t(kok, "cbc:ID"),
        "ettn": _t(kok, "cbc:UUID"),
        "tarih": _t(kok, "cbc:IssueDate"),
        "senaryo": _t(kok, "cbc:ProfileID"),
        "tip": _t(kok, "cbc:InvoiceTypeCode"),
        "para_birimi": _t(kok, "cbc:DocumentCurrencyCode"),
        "satici": _taraf(kok.find("cac:AccountingSupplierParty", NS)),
        "alici": _taraf(kok.find("cac:AccountingCustomerParty", NS)),
        "satirlar": satirlar,
        "vergiler": _vergiler(kok),
        "tevkifat": _tevkifat(kok),
        "toplam": toplam,
    }
    sonuc["kontroller"] = _kontrol(sonuc)
    return sonuc


def _kontrol(f: dict) -> list[str]:
    """Belge kendi içinde tutarlı mı? Fark varsa gizlenmez, listelenir (uydurma düzeltme yok)."""
    notlar = []
    satir_toplam = sum((Decimal(s["tutar"]) for s in f["satirlar"] if s["tutar"] is not None), Decimal(0))
    mh = f["toplam"]["mal_hizmet"]
    if mh is not None and satir_toplam != Decimal(mh):
        notlar.append(f"satır toplamı {satir_toplam} ≠ mal/hizmet toplamı {mh}")
    for s in f["satirlar"]:
        if None in (s["miktar"], s["birim_fiyat"], s["tutar"]):
            continue
        brut = Decimal(s["miktar"]) * Decimal(s["birim_fiyat"]) - Decimal(s["iskonto"] or 0)
        if abs(brut - Decimal(s["tutar"])) > Decimal("0.01"):
            notlar.append(f"satır {s['sira']}: miktar×fiyat−iskonto {brut} ≠ satır tutarı {s['tutar']}")
    if not notlar:
        notlar.append("tutarlı")
    return notlar


def efatura_oku(yol: str) -> dict:
    if not os.path.isfile(yol):
        raise BelgeHatasi(f"dosya yok: {yol}")
    if os.path.getsize(yol) > EN_BUYUK_BOYUT:
        raise BelgeHatasi("dosya çok büyük")
    with open(yol, "rb") as f:
        return efatura_oku_metin(f.read())
