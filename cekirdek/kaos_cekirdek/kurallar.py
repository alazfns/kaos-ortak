"""Kural seçimi: uzun kural metni her çağrıda baştan gönderilmez (değerlendirme önerisi).

Kurallar merkezde sürümlü tutulur ve bölümlere ayrılır: {"genel": ..., "fatura": ..., "banka": ...}.
Her turda "genel" + görevin türüne uyan bölümler gider; seçilen metnin hash'i adıma yazılır,
böylece hangi işin hangi kural sürümüyle yapıldığı sonradan kanıtlanır.
"""
from __future__ import annotations

import hashlib

ANAHTAR_KELIMELER = {
    "fatura": ("fatura", "e-fatura", "efatura", "e-arşiv", "irsaliye", ".xml"),
    "fis": ("fiş", "fis", "market", "z raporu", "yazar kasa"),
    "banka": ("banka", "ekstre", "dekont", "havale", "eft", "virman", "pos"),
    "berat": ("berat", "e-defter", "edefter", "defter"),
    "bordro": ("bordro", "maaş", "sgk", "personel"),
    "beyanname": ("beyanname", "kdv beyan", "muhtasar", "geçici vergi"),
    "cari": ("cari", "cari kart", "müşteri kartı", "tedarikçi"),
}


def tur_bul(metin: str) -> list[str]:
    m = (metin or "").casefold()
    return [tur for tur, kelimeler in ANAHTAR_KELIMELER.items() if any(k in m for k in kelimeler)]


def sec(kurallar, gorev_metni: str, program: str = "") -> tuple[str, str, list[str]]:
    """(seçilen metin, sha256 ilk 16 hane, görev türleri)"""
    turler = tur_bul(gorev_metni)
    if isinstance(kurallar, str) or kurallar is None:
        metin = kurallar or ""
    else:
        parcalar = []
        for ad in ["genel", *turler, (program or "").casefold()]:
            if ad and ad in kurallar and kurallar[ad] not in parcalar:
                parcalar.append(kurallar[ad])
        metin = "\n\n".join(parcalar)
    return metin, hashlib.sha256(metin.encode("utf-8")).hexdigest()[:16], turler
