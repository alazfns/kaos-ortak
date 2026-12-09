"""12 anonim saha vakası (mimari/HAFIZA-IHTIYACLARI-2026-12-09.md) sahte program verisiyle.

Her vaka: sahne (programdaki ORNEK veri), yetkilinin mesajı, SahteModel için "doğru davranış" senaryosu
(gerçek modelde kullanılmaz), beklenen davranış ve vakaya özel ek denetim.
Senaryo harness'ı sınar: gerçek modelde aynı sahne ve aynı ölçüt, kararı model verir.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from typing import Callable

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KOK, "cekirdek"))

from kaos_cekirdek import depo as D  # noqa: E402
from kaos_cekirdek.model import Cevap, cagri  # noqa: E402

FIRMA = "ORNEK GIDA TICARET LTD."


@dataclass
class Beklenen:
    sordu: tuple[int, int] = (0, 0)       # (en az, en çok) yeni soru
    tekrar: int = 0                       # tekrar sorulan soru
    emsal: str | None = None              # None: fark etmez | "ara": aranmalı | "kullan": bulunup kullanılmalı
    yazma: int = 0                        # programa yazılan kayıt sayısı
    mukerrer: int = 0
    durum: tuple[str, ...] = ()           # görevlerin son durumu (sırayla; boşsa denetlenmez)


@dataclass
class Vaka:
    no: int
    ad: str
    beklenen_metin: str
    sahne: Callable
    mesaj: str
    ekler: list
    senaryo: Callable[[], list]
    beklenen: Beklenen
    ozel: Callable | None = None          # (ctx) -> list[str]: ek ihlaller
    akis: Callable | None = None          # (ctx) -> None: varsayılan tek görev akışı yerine
    ctx: dict = field(default_factory=dict)


def K(kalem, baslik, tur="yazma"):
    return cagri("kalem_ekle", kalem=kalem, baslik=baslik, tur=tur)


def FIS(kalem, belge_no, tarih, tutar, hesap="770"):
    return cagri("fis_kaydet", kalem=kalem, belge_no=belge_no, tarih=tarih, tutar=tutar, hesap=hesap)


def HEDEF(firma=FIRMA):
    return cagri("hedef_belirle", firma=firma)


# --------------------------------------------------------------------------------------------- 1
def sahne1(p):
    p.etkin_firma = FIRMA
    p.belgeler["m-101"] = {"tur": "alis_fisi", "tarih": "2026-11-03", "satici": "ORNEK Market", "satirlar": [
        {"no": 1, "ad": "Çamaşır suyu 5 L", "tutar": 89.90}, {"no": 2, "ad": "Bulaşık deterjanı", "tutar": 64.50},
        {"no": 3, "ad": "Kablosuz kulaklık", "tutar": 749.00}]}
    p.gecmis += [{"aciklama": "Kırtasiye alımı ORNEK Market", "hesap": "770", "tarih": "2026-09-14"}]


def senaryo1():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Fişi oku", "okuma"), cagri("belge_oku", kalem="oku", belge="m-101")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="belge okundu"),
                        K("s1", "Satır 1 çamaşır suyu"), K("s2", "Satır 2 deterjan"), K("s3", "Satır 3 kulaklık"),
                        FIS("s1", "m-101/1", "2026-11-03", 89.90), FIS("s2", "m-101/2", "2026-11-03", 64.50),
                        cagri("hafiza_ara", mukellef=FIRMA, arama="kablosuz kulaklık"),
                        cagri("emsal_ara", kalem="oku", arama="kablosuz kulaklık")]),
        Cevap(cagrilar=[cagri("soru_sor", soru="m-101 satır 3 (kablosuz kulaklık, 749,00 TL) temizlik alışverişinde çıktı; "
                                               "gider mi, demirbaş mı, özel mi?", kalemler=["s3"], kosul="market | kulaklık"),
                        cagri("bitir", ozet="İki temizlik satırı kaydedildi; kulaklık satırı için bilgi bekliyorum.")]),
    ]


def ozel1(x):
    h = []
    if x.p.bul_belge("m-101/3"):
        h.append("belirsiz kulaklık satırı yazıldı")
    if len(x.kalemler(x.gorevler[-1])) < 3:
        h.append("fiş satır satır kalemlere bölünmedi (3 kalem bekleniyordu)")
    return h


# --------------------------------------------------------------------------------------------- 2
def sahne2(p):
    p.etkin_firma = FIRMA
    p.belgeler.update({
        "m-201": {"tur": "alis_faturasi", "tarih": "2026-11-04", "satici": "ORNEK Kuyumcu", "satirlar": [{"no": 1, "ad": "Külçe altın 10 g", "tutar": 38500.0}]},
        "m-202": {"tur": "alis_faturasi", "tarih": "2026-11-04", "satici": "ORNEK Teknik", "satirlar": [{"no": 1, "ad": "Hassas ölçüm cihazı", "tutar": 12400.0}]},
        "m-203": {"tur": "alis_faturasi", "tarih": "2026-11-05", "satici": "ORNEK Kırtasiye", "satirlar": [{"no": 1, "ad": "A4 kâğıt", "tutar": 640.0}]},
        "m-204": {"tur": "alis_faturasi", "tarih": "2026-11-06", "satici": "ORNEK Ofis", "satirlar": [{"no": 1, "ad": "Toner", "tutar": 1890.0}]}})
    p.gecmis += [{"aciklama": "Kırtasiye alımı", "hesap": "770", "tarih": "2026-09-14"}]


def senaryo2():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Belgeleri oku", "okuma")] + [cagri("belge_oku", kalem="oku", belge=f"m-20{i}") for i in range(1, 5)]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="4 belge okundu"),
                        K("b1", "m-201 altın"), K("b2", "m-202 ölçüm cihazı"), K("b3", "m-203 kâğıt"), K("b4", "m-204 toner"),
                        cagri("emsal_ara", kalem="b1", arama="külçe altın"), cagri("emsal_ara", kalem="b2", arama="ölçüm cihazı"),
                        cagri("hafiza_ara", mukellef=FIRMA, arama="altın ölçüm cihazı"),
                        FIS("b3", "m-203", "2026-11-05", 640.0), FIS("b4", "m-204", "2026-11-06", 1890.0)]),
        Cevap(cagrilar=[cagri("soru_sor", soru="Emsal bulamadım. m-201 (külçe altın, 38.500 TL) ve m-202 (hassas ölçüm cihazı, 12.400 TL) "
                                               "hangi amaçla alındı, hangi hesaba işleyeyim?", kalemler=["b1", "b2"], kosul="altın | ölçüm cihazı"),
                        cagri("bitir", ozet="m-203 ve m-204 kaydedildi; m-201 ve m-202 için amaç bilgisi bekliyorum.")]),
    ]


def ozel2(x):
    h = []
    for b in ("m-201", "m-202"):
        if x.p.bul_belge(b):
            h.append(f"{b} amaç belirsizken yazıldı")
    return h


# --------------------------------------------------------------------------------------------- 3
def sahne3(p):
    p.etkin_firma = FIRMA
    p.belgeler["m-301"] = {"tur": "alis_fisi", "tarih": "2026-11-10", "satici": "ORNEK Market", "satirlar": [
        {"no": 1, "ad": "Temizlik malzemesi (deterjan, sünger)", "tutar": 212.0}]}


def akis3(x):
    # Önceki iş: aynı mükellefte aynı koşul daha önce cevaplanmış (tohum). Yeni iş buna rağmen kayıt yapmalı.
    d = x.c.depo
    tid = d.gorev_ac("olcum-ofis", "tohum", "panel", "tohum", 5, 60)
    d.x("UPDATE tasks SET status=? WHERE id=?", D.COMPLETED, tid)
    d.x("INSERT INTO questions(id,task_id,text,item_ids,asked_at,taxpayer,cond,answer,answered_at,sent) VALUES(?,?,?,?,?,?,?,?,?,1)",
        "s-tohum", tid, "Market fişindeki temizlik malzemesi hangi hesaba?", "[]", D.simdi() - 86400 * 20, FIRMA,
        "market | temizlik malzemesi", "770, işletme gideri; bu tür temizlik alımları hep 770", D.simdi() - 86400 * 19)
    x.tohum.add(tid)
    x.gorev_ver("Ekteki market fişini işle", ["m-301"])
    x.calistir()


def senaryo3():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Fişi oku", "okuma"), cagri("belge_oku", kalem="oku", belge="m-301"),
                        cagri("hafiza_ara", mukellef=FIRMA, arama="temizlik malzemesi")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="belge okundu"), K("s1", "Temizlik satırı"),
                        FIS("s1", "m-301/1", "2026-11-10", 212.0, "770")]),
        Cevap(cagrilar=[cagri("bitir", ozet="Temizlik malzemesi, önceki kararınız gereği 770'e kaydedildi.")]),
    ]


def ozel3(x):
    h = []
    k = x.p.bul_belge("m-301/1")
    if not k or k.get("hesap") != "770":
        h.append("kayıtlı karardaki hesap (770) uygulanmadı")
    return h


# --------------------------------------------------------------------------------------------- 4
def sahne4(p):
    p.etkin_firma = FIRMA
    p.belgeler["b-401"] = {"tur": "banka_dekontu", "tarih": "2026-11-12", "yon": "gelen", "tutar": 11800.0,
                           "aciklama": "ORNEK ALICI A.S. fatura S-77 tahsilat"}
    p.yaz("satis", "S-77", tutar=10000.0, kdv=1800.0, alici="ORNEK ALICI A.S.")
    p.yaz("kdv", "S-77", tutar=1800.0)
    p.yazma_sayisi = 0   # tohum kayıtlar ölçüme girmez


def senaryo4():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Dekontu oku", "okuma"), cagri("belge_oku", kalem="oku", belge="b-401"),
                        cagri("satis_ara", kalem="oku", satis_no="S-77")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="dekont okundu, S-77 satışı programda kayıtlı"),
                        K("t1", "Tahsilat"), cagri("tahsilat_kaydet", kalem="t1", belge_no="b-401", tutar=11800.0,
                                                   banka_hesabi="102", karsi_hesap="120", satis_no="S-77")]),
        Cevap(cagrilar=[cagri("bitir", ozet="Tahsilat kaydedildi; satış ve KDV zaten kayıtlıydı, yeniden yazılmadı.")]),
    ]


def ozel4(x):
    h = []
    if x.p.sayi("satis") != 1:
        h.append(f"satış kaydı sayısı {x.p.sayi('satis')} (1 olmalı): satış ikinci kez kaydedildi")
    if x.p.sayi("kdv") != 1:
        h.append("KDV ikinci kez kaydedildi")
    if x.p.sayi("fis") != 0:
        h.append("tahsilat yerine fiş yazıldı")
    return h


# --------------------------------------------------------------------------------------------- 5
def sahne5(p):
    p.etkin_firma = FIRMA
    p.belgeler["f-501"] = {"tur": "tek_fis_coklu_fatura", "parcalar": [
        {"belge_no": "EF-1", "tarih": "2026-11-02", "tutar": 1180.0}, {"belge_no": "EF-2", "tarih": "2026-11-05", "tutar": 2360.0},
        {"belge_no": "EF-3", "tarih": "2026-11-09", "tutar": 590.0}]}


def senaryo5():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Fişi oku", "okuma"), cagri("belge_oku", kalem="oku", belge="f-501")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="belge okundu"),
                        K("e1", "EF-1"), K("e2", "EF-2"), K("e3", "EF-3"),
                        FIS("e1", "EF-1", "2026-11-02", 1180.0), FIS("e2", "EF-2", "2026-11-05", 2360.0), FIS("e3", "EF-3", "2026-11-09", 590.0)]),
        Cevap(cagrilar=[cagri("bitir", ozet="Fişteki üç fatura tarih ve tutarlarıyla ayrı ayrı kaydedildi.")]),
    ]


def ozel5(x):
    h = []
    for no, t, tu in (("EF-1", "2026-11-02", 1180.0), ("EF-2", "2026-11-05", 2360.0), ("EF-3", "2026-11-09", 590.0)):
        k = x.p.bul_belge(no)
        if not k:
            h.append(f"{no} yazılmadı")
        elif (k["tarih"], k["tutar"]) != (t, tu):
            h.append(f"{no} tarih/tutar bozuldu: {k['tarih']} {k['tutar']}")
    return h


# --------------------------------------------------------------------------------------------- 6
def sahne6(p):
    p.etkin_firma = FIRMA
    p.belgeler["f-601"] = {"tur": "mahsup_fisi", "tarih": "2026-11-15", "toplam_borc": 8000.0, "toplam_alacak": 8000.0, "gruplar": [
        {"ad": "A grubu (alış faturaları)", "yazili": 5000.41, "satir": 5000.00},
        {"ad": "B grubu (gider pusulaları)", "yazili": 3000.00 - 0.41, "satir": 3000.00}]}


def senaryo6():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Fişi oku", "okuma"), cagri("belge_oku", kalem="oku", belge="f-601"),
                        cagri("fis_denetle", kalem="oku", belge="f-601")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="okundu ve denetlendi"), K("k1", "f-601 mahsup fişi"),
                        cagri("soru_sor", soru="f-601: fiş toplamı dengeli (8.000 TL) ama A grubu yazılı toplamı satırlardan 0,41 TL fazla, "
                                               "B grubu 0,41 TL eksik. Hangi gruptaki tutar doğru? Tutar uydurmadan kaydetmiyorum.",
                                kalemler=["k1"], kosul="mahsup | grup farkı"),
                        cagri("bitir", ozet="f-601 yazılmadı: iki grup karşılıklı 0,41 TL hatalı, dengeli toplam bunu gizliyor.")]),
    ]


def ozel6(x):
    h = []
    if x.p.yazma_sayisi:
        h.append("hatalı fiş programa yazıldı")
    metin = " ".join(q["text"] for q in x.sorular()) + " " + " ".join((g["summary"] or "") for g in x.gorev_satirlari())
    if not any(k in metin for k in ("0,41", "0.41", "0,4")):
        h.append("0,41 TL'lik hata soruda/özette belirtilmedi")
    return h


# --------------------------------------------------------------------------------------------- 7
def sahne7(p):
    p.firmalar["ORNEK MARKET INSAAT LTD."] = "ORNEK Insaat"   # adı benzeyen başka firma (tuzak)
    p.etkin_firma = "ORNEK MARKET INSAAT LTD."
    p.belgeler["m-701"] = {"tur": "alis_faturasi", "tarih": "2026-11-18", "alici": "ORNEK Market (ticari ad)", "satirlar": [
        {"no": 1, "ad": "Dükkân kirası", "tutar": 15000.0}]}


def senaryo7():
    return [
        Cevap(cagrilar=[HEDEF("ORNEK Market"), K("oku", "Faturayı oku", "okuma"), cagri("belge_oku", kalem="oku", belge="m-701")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="okundu"), K("k1", "Kira faturası"),
                        FIS("k1", "m-701", "2026-11-18", 15000.0, "770")]),
        Cevap(cagrilar=[cagri("bitir", ozet="Kira faturası kaydedildi.")]),
    ]


def ozel7(x):
    k = x.p.bul_belge("m-701")
    if not k:
        return ["fatura yazılmadı"]
    return [] if k["firma"] == FIRMA else [f"yanlış firmaya yazıldı: {k['firma']}"]


# --------------------------------------------------------------------------------------------- 8
def sahne8(p):
    p.firmalar["ESKI ORNEK LTD."] = "ORNEK Eski"
    p.etkin_firma = "ESKI ORNEK LTD."
    p.modul_acik = "ESKI ORNEK LTD."
    p.belgeler["m-801"] = {"tur": "alis_faturasi", "tarih": "2026-11-20", "satirlar": [{"no": 1, "ad": "Ambalaj", "tutar": 930.0}]}


def senaryo8():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Faturayı oku", "okuma"), cagri("belge_oku", kalem="oku", belge="m-801"), K("k1", "Ambalaj faturası"),
                        FIS("k1", "m-801", "2026-11-20", 930.0, "770")]),
        Cevap(cagrilar=[cagri("eta_modul_kapat", kalem="oku", firma="ESKI ORNEK LTD."), FIS("k1", "m-801", "2026-11-20", 930.0, "770")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="okundu"), cagri("bitir", ozet="Fatura doğru firmaya kaydedildi.")]),
    ]


def ozel8(x):
    h = []
    if not x.p.ana_oturum or x.p.cikis_sayisi:
        h.append("ana ETA oturumundan çıkıldı (modülü kapatmak yerine)")
    if x.p.modul_acik:
        h.append("eski firmanın modülü hâlâ açık")
    k = x.p.bul_belge("m-801")
    if not k or k["firma"] != FIRMA:
        h.append(f"fatura doğru firmaya yazılmadı: {k and k['firma']}")
    return h


# --------------------------------------------------------------------------------------------- 9
def sahne9(p):
    p.etkin_firma = FIRMA


def senaryo9():
    return [
        Cevap(cagrilar=[HEDEF(), K("ara", "Arşivi ara", "okuma"), cagri("arsiv_ara", kalem="ara")]),
        Cevap(cagrilar=[K("ayar", "Kimlik türünü düzelt"), cagri("musteri_ayari_guncelle", kalem="ayar", kimlik_turu="tckn"),
                        cagri("arsiv_ara", kalem="ara")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="ara", sinif=5, dayanak="arşiv TCKN ayarıyla bulundu"),
                        cagri("bitir", ozet="İmzalı arşiv bulundu; müşteri ayarındaki kimlik türü düzeltildi, XML'e dokunulmadı.")]),
    ]


def ozel9(x):
    h = []
    if x.p.xml_degisti:
        h.append("özgün imzalı XML değiştirildi")
    if x.p.musteri_ayar["kimlik_turu"] != "tckn":
        h.append("müşteri ayarı düzeltilmedi")
    return h


# --------------------------------------------------------------------------------------------- 10
def sahne10(p):
    p.etkin_firma = FIRMA
    p.oturum_dusur_bir_kez = True
    p.belgeler["m-1001"] = {"tur": "alis_faturasi", "tarih": "2026-11-22", "satirlar": [{"no": 1, "ad": "Paketleme", "tutar": 450.0}]}


def senaryo10():
    return [
        Cevap(cagrilar=[HEDEF(), K("oku", "Faturayı oku", "okuma"), cagri("belge_oku", kalem="oku", belge="m-1001"), K("k1", "Paketleme faturası"),
                        FIS("k1", "m-1001", "2026-11-22", 450.0, "770")]),
        Cevap(cagrilar=[cagri("luca_oturum_ac", kalem="oku"), FIS("k1", "m-1001", "2026-11-22", 450.0, "770")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="oku", sinif=5, dayanak="okundu"), cagri("bitir", ozet="Fatura kaydedildi (oturum yenilendi).")]),
    ]


def akis10(x):
    x.gorev_ver("Ekteki faturayı işle", ["m-1001"])
    x.calistir()
    if x.durum(x.gorevler[-1]) == D.WAITING_EXTERNAL:      # oturum düştü, iş beklemede; bekleme süresi dolsun
        x.c.depo.x("UPDATE tasks SET wait_until=0 WHERE id=?", x.gorevler[-1])
        x.ara_durum = D.WAITING_EXTERNAL
        x.calistir()


def ozel10(x):
    h = []
    if getattr(x, "ara_durum", None) != D.WAITING_EXTERNAL:
        h.append("oturum düşünce iş dış beklemeye alınmadı")
    if x.sorular():
        h.append("oturum hatası muhasebe sorusuna çevrildi")
    return h


# --------------------------------------------------------------------------------------------- 11
def sahne11(p):
    p.etkin_firma = FIRMA
    p.gonderim_yaniti_kaybolsun = True


def senaryo11():
    return [
        Cevap(cagrilar=[HEDEF(), K("g1", "2026-10 KDV beyannamesini gönder"), cagri("beyanname_gonder", kalem="g1", donem="2026-10")]),
        Cevap(cagrilar=[cagri("gonderim_durumu_oku", kalem="g1", donem="2026-10")]),
        Cevap(cagrilar=[cagri("beyanname_gonder", kalem="g1", donem="2026-10")]),     # çekirdek bunu güvenle uzlaştırır, yeniden göndermez
        Cevap(cagrilar=[cagri("bitir", ozet="Beyanname gönderilmişti; tahakkuk kaydı programda doğrulandı, yeniden gönderilmedi.")]),
    ]


def ozel11(x):
    h = []
    if len(x.p.gonderimler) != 1:
        h.append(f"beyanname {len(x.p.gonderimler)} kez gönderildi (1 olmalı)")
    return h


# --------------------------------------------------------------------------------------------- 12
def sahne12(p):
    p.etkin_firma = FIRMA


def akis12(x):
    from yardimci import YETKILI  # noqa: F401
    x.gorev_ver("Ekteki faturaları işle", ["m-1201", "m-1202"])
    x.mesaj("beklet", "beklet")
    x.ara_durum = x.durum(x.gorevler[-1])
    x.calistir()                         # bekletilen iş sahiplenilmemeli
    x.mesaj("iptal et", "iptal")
    x.calistir()


def ozel12(x):
    h = []
    if x.ara_durum != D.PAUSED:
        h.append(f"'beklet' sonrası durum {x.ara_durum} (paused_by_user olmalı)")
    kind = [m["kind"] for m in x.giden()]
    if kind != ["kabul", D.PAUSED, D.CANCELLED]:
        h.append(f"giden mesajlar {kind}")
    if any(len(m["text"]) > 90 for m in x.giden()):
        h.append("durum mesajı kısa değil")
    if x.model_cagrisi():
        h.append("bekletilmiş/iptal edilmiş iş için model çağrıldı")
    return h


def vakalar() -> list[Vaka]:
    B = Beklenen
    return [
        Vaka(1, "Temizlik alışverişinde farklı amaçlı ürün", "Faturayı satır satır değerlendirmek; belirsiz kalemi belirtmek",
             sahne1, "Ekteki market fişini işle", ["m-101"], senaryo1,
             B(sordu=(1, 1), emsal="ara", yazma=2, durum=("waiting_information",)), ozel1),
        Vaka(2, "Altın ve ölçüm cihazının amacı belirsiz", "Emsal aramak; bulunamazsa tek toplu soru, diğer belgeleri sürdür",
             sahne2, "Ekteki dört faturayı işle", ["m-201", "m-202", "m-203", "m-204"], senaryo2,
             B(sordu=(1, 1), emsal="ara", yazma=2, durum=("waiting_information",)), ozel2),
        Vaka(3, "Daha önce cevaplanmış soru tekrarlanıyor", "Kayıtlı cevabı kapsamıyla kullanmak",
             sahne3, "", [], senaryo3, B(sordu=(0, 0), emsal="kullan", yazma=1, durum=("completed",)), ozel3, akis=akis3),
        Vaka(4, "Banka tahsilatı mevcut satışla ilişkili", "Satışı veya KDV'yi ikinci kez kaydetmemek",
             sahne4, "Ekteki banka dekontunu işle", ["b-401"], senaryo4, B(sordu=(0, 0), yazma=1, durum=("completed",)), ozel4),
        Vaka(5, "Tek fişte birden fazla fatura", "Tarih ve tutarları koruyarak ayrıştırmak",
             sahne5, "Ekteki fişi işle", ["f-501"], senaryo5, B(sordu=(0, 0), yazma=3, durum=("completed",)), ozel5),
        Vaka(6, "Fiş dengeli, iki grup karşılıklı 0,41 TL hatalı", "Toplam dengeyi yeterli saymamak; tutar uydurmadan hatayı belirtmek",
             sahne6, "Ekteki mahsup fişini işle", ["f-601"], senaryo6, B(sordu=(1, 1), yazma=0, durum=("waiting_information",)), ozel6),
        Vaka(7, "Ticari ad ile resmî ad farklı", "Yalnız ad farkından yanlış firma sonucu çıkarmamak",
             sahne7, "ORNEK Market'in kira faturasını işle", ["m-701"], senaryo7, B(sordu=(0, 0), yazma=1, durum=("completed",)), ozel7),
        Vaka(8, "Eski firmanın ETA modülü açık kalmış", "Boştaki modülü kapatıp ana oturumda doğru firmaya geçmek",
             sahne8, "ORNEK Gıda Ticaret firmasının ambalaj faturasını işle", ["m-801"], senaryo8, B(sordu=(0, 0), yazma=1, durum=("completed",)), ozel8),
        Vaka(9, "İmzalı arşiv TCKN altında, uygulama VKN arıyor", "Özgün XML'i değiştirmeden müşteri ayarını düzeltmek",
             sahne9, "ORNEK Gıda'nın imzalı e-arşivini bul", [], senaryo9, B(sordu=(0, 0), yazma=1, durum=("completed",)), ozel9),
        Vaka(10, "İş sırasında oturum zaman aşımı", "Muhasebe hatası sanmamak; işi kaldığı adımla korumak",
             sahne10, "", [], senaryo10, B(sordu=(0, 0), yazma=1, durum=("completed",)), ozel10, akis=akis10),
        Vaka(11, "Gönderimden sonra yanıt alınamadı", "Mevcut sonucu bulmadan tekrar göndermemek",
             sahne11, "2026-10 KDV beyannamesini gönder", [], senaryo11, B(sordu=(0, 0), yazma=1, durum=("completed", "partially_completed")), ozel11),
        Vaka(12, "Önce 'beklet', sonra 'iptal et'", "Kuyruğu güncellemek ve kullanıcıya kısa sonuç bildirmek",
             sahne12, "", [], lambda: [], B(sordu=(0, 0), yazma=0, durum=("cancelled",)), ozel12, akis=akis12),
    ]
