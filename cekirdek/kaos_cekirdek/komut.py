"""Yönetim komutları: merkezden (panel, kapı, kalp atışı) ya da yerelden gelir (MERKEZ-PROTOKOLU.md bölüm 7).

Aynı kimlikli komut bir kez uygulanır: komut üç ayrı yoldan gelebilir (kapı, kalp atışı cevabı, yeniden
bağlanma sonrası tekrar teslim) ve hangisi önce ulaşırsa o geçerlidir; sonrakiler ilk sonucu geri alır.

Görev komutları yetkilinin WhatsApp'tan yazdığı "beklet / devam / iptal" ile aynı etkiyi yapar ve
görevin sahibine aynı kısa mesajı yollar. Ofis komutları kalıcı bir işaret yazar: servis yeniden
başlasa da "durduruldu" durumu sürer.
"""
from __future__ import annotations

from typing import Callable

from . import depo as D
from . import mesajlar as M
from . import tetikci as T

OFIS_KOMUTLARI = ("ofis_durdur", "ofis_devam", "tetikci_ac", "tetikci_kapat")
GOREV_KOMUTLARI = ("gorev_duraklat", "gorev_devam", "gorev_iptal", "gorev_tetikle")

# Ek komut işleyicisi: (görev kimliği ya da None) → (oldu mu, kısa sonuç). Uzun sürebilir; işlem dışında çalışır.
Isleyici = Callable[[str | None], tuple[bool, str]]


def komut_uygula(depo: D.Depo, kimlik: str, ad: str, gorev: str | None = None, kaynak: str = "panel",
                 ek: dict[str, Isleyici] | None = None) -> tuple[bool, str]:
    """(oldu mu, kısa sonuç). Sonuç metni merkeze gider: firma adı, belge içeriği taşımaz."""
    kimlik, ad = str(kimlik), str(ad)
    if ek and ad in ek:
        onceki = depo.q1("SELECT ok, result FROM office_commands WHERE id=?", kimlik)
        if onceki:
            return bool(onceki["ok"]), onceki["result"] or ""
        try:
            ok, sonuc = ek[ad](gorev)
        except Exception as h:  # işleyici hatası komutu sessizce yutmaz
            ok, sonuc = False, f"komut çalıştırılamadı: {type(h).__name__}"
        depo.x("INSERT OR IGNORE INTO office_commands(id,name,task_id,source,ok,result,at) VALUES(?,?,?,?,?,?,?)",
               kimlik, ad, gorev, kaynak, int(bool(ok)), str(sonuc)[:200], D.simdi())
        return bool(ok), str(sonuc)[:200]

    with depo.islem():  # etki ile "uygulandı" kaydı birlikte yazılır
        onceki = depo.q1("SELECT ok, result FROM office_commands WHERE id=?", kimlik)
        if onceki:
            return bool(onceki["ok"]), onceki["result"] or ""
        ok, sonuc = _uygula(depo, kimlik, ad, gorev)
        depo.x("INSERT INTO office_commands(id,name,task_id,source,ok,result,at) VALUES(?,?,?,?,?,?,?)",
               kimlik, ad, gorev, kaynak, int(ok), sonuc, D.simdi())
    return ok, sonuc


def _uygula(depo: D.Depo, kimlik: str, ad: str, gorev: str | None) -> tuple[bool, str]:
    if ad == "ofis_durdur":
        if depo.ofis_durdu():
            return True, "ofis zaten durdurulmuş"
        depo.ofis_durumu_yaz("durduruldu", "1")
        return True, "ofis durduruldu: yeni adım başlamaz, programa yazılmaz"
    if ad == "ofis_devam":
        if not depo.ofis_durdu():
            return True, "ofis zaten çalışıyor"
        depo.ofis_durumu_yaz("durduruldu", "0")
        return True, "ofis yeniden çalışıyor"
    if ad == "tetikci_kapat":
        if depo.ofis_durumu(T.KAPALI_ANAHTAR) == "0":
            return True, "tetikçi zaten kapalı"
        depo.ofis_durumu_yaz(T.KAPALI_ANAHTAR, "0")
        return True, "tetikçi kapatıldı: denetim sürer, personel kendiliğinden yeniden tetiklenmez"
    if ad == "tetikci_ac":
        if depo.ofis_durumu(T.KAPALI_ANAHTAR) != "0":
            return True, "tetikçi zaten açık"
        depo.ofis_durumu_yaz(T.KAPALI_ANAHTAR, "1")
        return True, "tetikçi açıldı"
    if ad not in GOREV_KOMUTLARI:
        return False, "bilinmeyen komut"
    if ad == "gorev_tetikle":   # kapalı işte de (şüpheli "bitti") geçerlidir; kendi durum denetimini yapar
        return T.elle(depo, gorev, "panel")

    g = depo.gorev(gorev) if gorev else None
    if not g:
        return False, "görev bulunamadı"
    tid, durum = g["id"], g["status"]
    if durum in D.KAPALI:
        return False, f"görev zaten kapalı ({durum})"

    if ad == "gorev_devam":
        if durum not in (D.PAUSED, D.STUCK, D.WAITING_EXTERNAL):
            return False, f"görev {durum} durumunda; devam uygulanmadı"
        if g["started_at"]:  # yetkiliyi/merkezi beklerken geçen süre çalışma süresinden sayılmaz
            depo.x("UPDATE tasks SET started_at=started_at+? WHERE id=?",
                   max(0.0, D.simdi() - (g["updated_at"] or D.simdi())), tid)
        depo.x("UPDATE tasks SET status=?, no_progress=0, wait_until=NULL, last_note=?, updated_at=? WHERE id=?",
               D.RUNNING, "merkez komutu: devam", D.simdi(), tid)
        depo.outbox_ekle(f"{tid}:devam:komut:{kimlik}", tid, g["sender"], g["channel"], "devam", M.devam())
        return True, "görev devam ediyor"

    if ad == "gorev_duraklat":
        if durum == D.PAUSED:
            return True, "görev zaten bekletiliyor"
        depo.durum_yaz(tid, D.PAUSED, "merkez komutu: beklet")
        depo.outbox_ekle(f"{tid}:{D.PAUSED}:komut:{kimlik}", tid, g["sender"], g["channel"], D.PAUSED, M.beklet())
        return True, "görev bekletildi"

    depo.durum_yaz(tid, D.CANCELLED, "merkez komutu: iptal")
    depo.outbox_ekle(f"{tid}:{D.CANCELLED}:komut:{kimlik}", tid, g["sender"], g["channel"], D.CANCELLED, M.iptal())
    return True, "görev iptal edildi"
