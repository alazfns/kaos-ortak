"""Yetkiliye giden kısa mesajlar. Ne zaman ve kaç mesaj gideceğine çekirdek karar verir;
metin kısa, sıcak, model adı geçmez (kural 3 ve 15)."""
from __future__ import annotations

from . import depo as D


def kabul() -> str:
    return "Merhaba, işinizi aldım, sıraya aldım. Bitince sonucu kısaca bildireceğim."


def cevap_alindi() -> str:
    return "Teşekkür ederim, bu şekilde devam ediyorum."


def sorular(liste: list[str]) -> str:
    if len(liste) == 1:
        return "Merhaba, devam edebilmem için bir bilgiye ihtiyacım var: " + liste[0]
    return "Merhaba, devam edebilmem için şu bilgilere ihtiyacım var:\n" + "\n".join(f"- {s}" for s in liste)


def sonuc(ozet: str, kalemler) -> str:
    n = len(kalemler)
    govde = ozet.strip() or "İşiniz tamamlandı."
    return f"{govde}\n({n} kalem işlendi ve programdan doğrulandı.)"


def kismi(ozet: str, kalemler) -> str:
    tamam = [k for k in kalemler if k["klass"] == D.TAMAM]
    kalan = [k for k in kalemler if k["klass"] != D.TAMAM]
    satirlar = [f"- {k['title'] or k['item_id']}: {D.SINIF_ADI.get(k['klass'], '?')}" for k in kalan]
    govde = ozet.strip() or "İşin yapılabilen kısmını bitirdim."
    return f"{govde}\nDoğrulanan: {len(tamam)} kalem. Açık kalanlar:\n" + "\n".join(satirlar)


def yapardim(ozet: str, kayitlar: list[dict]) -> str:
    """Yalnız izle kipinde kapanış raporu: programa yazılmadı, yapılacaklar listelenir."""
    if not kayitlar:
        return ozet
    satirlar = []
    for k in kayitlar:
        g = ", ".join(f"{a}={v}" for a, v in (k.get("girdi") or {}).items())
        satirlar.append(f"- {k.get('arac')} ({k.get('kalem')}): {g}" + (" [programda zaten var]" if k.get("programda_zaten_var") else ""))
    basi = (ozet.strip() + "\n") if ozet.strip() else ""
    return basi + "Yalnız izleme kipindeyim, programa hiçbir şey yazmadım. Yazsaydım şunları yapardım:\n" + "\n".join(satirlar)


def takildi(sebep: str) -> str:
    return f"Bu işte ilerleyemedim ({sebep}). Kontrol etmeniz gerekiyor; kayıtlar korunuyor."


def masaustu_bekliyor() -> str:
    return ("Bilgisayarın oturumu kapalı ya da kilitli olduğu için programa şu an giremiyorum. "
            "Oturum açılınca kaldığım yerden kendim sürdüreceğim; yeniden yazmanıza gerek yok.")


def iptal() -> str:
    return "İş iptal edildi. Yapılmış kayıtlar ve belgeler korunuyor."


def beklet() -> str:
    return "İşi bekletmeye aldım. Devam demeniz yeterli."


def devam() -> str:
    return "Devam ediyorum."


def netlestirme() -> str:
    return ("Birden fazla işte cevabınızı bekleyen soru var; hangisine cevap verdiğinizi ayıramadım. "
            "İlgili soru mesajını yanıtlayarak (alıntılayarak) yazar mısınız?")


def hatirlat(liste: list[str]) -> str:
    if len(liste) == 1:
        return "Hatırlatma: bu işi sürdürebilmem için cevabınızı bekliyorum: " + liste[0]
    return "Hatırlatma: bu işi sürdürebilmem için şu sorulara cevabınızı bekliyorum:\n" + "\n".join(f"- {s}" for s in liste)


def tetik_vazgecti(hukum: str, deneme: int) -> str:
    if hukum == "supheli":
        return ("Bu iş için \"tamamlandı\" demiştim; ancak kendi denetimimde bazı kalemlerin kaydını programdan "
                "doğrulayamadım. Lütfen programdan kontrol eder misiniz? Kayıtlar korunuyor.")
    if hukum == "geciken":
        return "Bu iş hâlâ cevabınızı bekliyor. Cevap gelene kadar işi açık tutuyorum; yeniden hatırlatmayacağım."
    return (f"Bu işi {deneme} kez yeniden denedim, kendi başıma bitiremedim. Bakmanız gerekiyor; "
            "kayıtlar korunuyor, \"devam\" derseniz kaldığım yerden sürdürürüm.")
