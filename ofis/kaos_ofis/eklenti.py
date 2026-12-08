"""Araç eklentileri: Luca, ETA ve diğer programlara dokunan kod çekirdeğe buradan bağlanır.

Bir eklenti, `kur(ortam)` işlevi olan bir Python modülüdür:

    def kur(ortam: dict) -> dict:
        return {"araclar": [AracTanimi, ...], "kaynaklar": [Kaynak, ...], "receteler": [Recete, ...],
                "saglik": lambda: {"program": "eta", "durum": "hazir"},      # isteğe bağlı
                "tani": lambda: {"sql_baglanti": True, "firma_sayisi": 12}}  # isteğe bağlı, yalnız sayı/evet-hayır

`ortam`: {"ayar": çekirdek Ayar'ı, "veri_dizini": ofisin veri klasörü, "calisma_klasoru": ..., "eklenti_ayari":
ofis.json'daki bu eklentiye ait bölüm, "log": işlev}.

Eklenti çekirdeğin araç sözleşmesine uymak zorundadır (mimari/ARAC-SOZLESMESI.md). Uymayan eklenti yüklenmez:
yarım tanımlı bir yazma aracıyla çalışmaktansa o araç olmadan çalışmak güvenlidir. Hata gizlenmez; tanıda görünür.
"""
from __future__ import annotations

import importlib.util
import os
import re
from dataclasses import dataclass, field

from kaos_cekirdek import AracKaydi, AracTanimi, Kaynak
from kaos_cekirdek.araclar import OKUMA, YAZMA
from kaos_cekirdek.dongu import CEKIRDEK_ADLARI

AD_RE = re.compile(r"^[a-z][a-z0-9_]{2,47}$")
EKLENTI_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


def uygunluk(araclar: list, kaynaklar: list, var_olan: set[str] | None = None) -> tuple[list[str], list[str]]:
    """Araç tanımlarını sözleşmeye göre denetler: (hatalar, uyarılar). Hata varsa eklenti yüklenmez.
    Yalnız tanım denetlenir; aracın gerçek programdaki davranışı ayrı kabul testleriyle sınanır."""
    hata, uyari = [], []
    kaynak_adlari = set()
    for k in kaynaklar:
        if not isinstance(k, Kaynak):
            hata.append(f"kaynak listesinde Kaynak olmayan öğe: {type(k).__name__}")
            continue
        if not AD_RE.match(k.ad or ""):
            hata.append(f"kaynak adı geçersiz: {k.ad!r}")
        if not callable(k.hedef_oku) or not callable(k.hedef_sec):
            hata.append(f"{k.ad}: hedef_oku ve hedef_sec çağrılabilir olmalı")
        kaynak_adlari.add(k.ad)
    gorulen = set(var_olan or ())
    for a in araclar:
        if not isinstance(a, AracTanimi):
            hata.append(f"araç listesinde AracTanimi olmayan öğe: {type(a).__name__}")
            continue
        ad = a.ad or ""
        if not AD_RE.match(ad):
            hata.append(f"araç adı geçersiz: {ad!r} (küçük harf, rakam, alt çizgi; 3-48 karakter)")
        if ad in CEKIRDEK_ADLARI:
            hata.append(f"{ad}: çekirdek aracıyla aynı ad")
        if ad in gorulen:
            hata.append(f"{ad}: aynı adlı araç zaten var")
        gorulen.add(ad)
        if not (10 <= len(a.aciklama or "") <= 800):
            hata.append(f"{ad}: açıklama 10-800 karakter olmalı (model aracı bu metinle seçer)")
        s = a.sema
        if not isinstance(s, dict) or s.get("type", "object") != "object" or not isinstance(s.get("properties", {}), dict):
            hata.append(f"{ad}: şema nesne türünde olmalı ve properties sözlük olmalı")
        else:
            ozellik = s.get("properties", {})
            if "kalem" in ozellik:
                hata.append(f"{ad}: 'kalem' alanı çekirdeğe ayrılmıştır")
            for r in s.get("required", []):
                if r not in ozellik:
                    hata.append(f"{ad}: zorunlu alan şemada yok: {r}")
        if a.yan_etki not in (OKUMA, YAZMA):
            hata.append(f"{ad}: yan_etki 'okuma' ya da 'yazma' olmalı")
        if not callable(a.yurut):
            hata.append(f"{ad}: yurut çağrılabilir olmalı")
        if a.yan_etki == YAZMA:
            if not (callable(a.anahtar) and callable(a.ara) and callable(a.geri_oku)):
                hata.append(f"{ad}: yazma aracı anahtar, ara ve geri_oku tanımlamak zorunda (niyet → ara → yürüt → geri oku)")
            if not a.kaynak:
                uyari.append(f"{ad}: yazma aracının kaynağı yok; aynı programa iki görev aynı anda yazabilir")
        if not (0 < float(a.zaman_asimi or 0) <= 3600):
            hata.append(f"{ad}: zaman_asimi 0-3600 sn arasında olmalı")
        if a.kaynak and a.kaynak not in kaynak_adlari:
            hata.append(f"{ad}: kaynak tanımlı değil: {a.kaynak}")
        if a.kaynak and a.kaynak in kaynak_adlari:
            k = next(x for x in kaynaklar if isinstance(x, Kaynak) and x.ad == a.kaynak)
            if bool(k.masaustu) != bool(a.masaustu):
                uyari.append(f"{ad}: aracın ve kaynağının masaüstü işareti farklı ({a.masaustu} / {k.masaustu})")
    return hata, uyari


@dataclass
class Eklentiler:
    araclar: list = field(default_factory=list)
    kaynaklar: list = field(default_factory=list)
    receteler: list = field(default_factory=list)
    saglik: list = field(default_factory=list)      # [(eklenti adı, işlev)]
    tani: list = field(default_factory=list)        # [(eklenti adı, işlev)]
    yuklenen: list = field(default_factory=list)
    hatalar: list = field(default_factory=list)     # ["eklenti: sebep"]
    uyarilar: list = field(default_factory=list)

    def kayit(self, ek_araclar: list | None = None) -> AracKaydi:
        return AracKaydi(list(ek_araclar or []) + self.araclar, self.kaynaklar)


def yukle(istenen: dict, dizinler: list[str], ortam: dict, log=print, var_olan: set[str] | None = None) -> Eklentiler:
    """`istenen`: {eklenti adı: o eklentinin ayarı}. Dizinler sırayla aranır; ilk bulunan yüklenir."""
    e = Eklentiler()
    adlar = set(var_olan or ())
    for ad, ayar in (istenen or {}).items():
        if not EKLENTI_RE.match(ad):
            e.hatalar.append(f"{ad}: eklenti adı geçersiz")
            continue
        if isinstance(ayar, dict) and ayar.get("kapali"):
            continue
        yol = next((p for p in (os.path.join(d, ad + ".py") for d in dizinler) if os.path.isfile(p)), None)
        if not yol:
            e.hatalar.append(f"{ad}: eklenti dosyası bulunamadı")
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"kaos_eklenti_{ad}", yol)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            sonuc = mod.kur({**ortam, "eklenti_ayari": ayar if isinstance(ayar, dict) else {}})
            if not isinstance(sonuc, dict):
                raise TypeError("kur() sözlük döndürmeli")
        except Exception as h:   # bozuk eklenti servisi düşürmez; o eklenti olmadan çalışılır
            e.hatalar.append(f"{ad}: yüklenemedi ({type(h).__name__}: {str(h)[:160]})")
            continue
        araclar, kaynaklar = list(sonuc.get("araclar") or []), list(sonuc.get("kaynaklar") or [])
        hata, uyari = uygunluk(araclar, kaynaklar + e.kaynaklar, adlar)
        e.uyarilar += [f"{ad}: {u}" for u in uyari]
        if hata:
            e.hatalar += [f"{ad}: {h}" for h in hata]
            continue
        adlar |= {a.ad for a in araclar}
        e.araclar += araclar
        e.kaynaklar += kaynaklar
        e.receteler += list(sonuc.get("receteler") or [])
        for alan, hedef in (("saglik", e.saglik), ("tani", e.tani)):
            if callable(sonuc.get(alan)):
                hedef.append((ad, sonuc[alan]))
        e.yuklenen.append(ad)
    for h in e.hatalar:
        log(f"[eklenti] HATA {h}")
    for u in e.uyarilar:
        log(f"[eklenti] uyarı {u}")
    return e
