# -*- coding: utf-8 -*-
"""Çekirdeğin OpenAIUyumlu sürücüsü model geçidiyle konuşabiliyor mu ve hata sınıfları doğru mu?
Kullanım: python cekirdek_surucu.py <taban_url> <gecerli_belirtec> <iptal_belirtec> <askida_belirtec> <tavan_belirtec> <aylik_belirtec>
Çıkış kodu 0 = hepsi geçti. e2e.mjs tarafından çağrılır."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "cekirdek"))
from kaos_cekirdek.model import (Arac, Istek, ModelHatasi, ModelKatmani, OpenAIUyumlu,  # noqa: E402
                                 GECICI, KALICI, KOTA)

taban, gecerli, iptal, askida, tavan, aylik = sys.argv[1:7]
hata = 0


def denetle(ad, kosul, ayrinti=""):
    global hata
    if not kosul:
        hata += 1
    print(("OK   " if kosul else "HATA ") + "çekirdek sürücüsü: " + ad + (f" ({ayrinti})" if ayrinti and not kosul else ""))


def surucu(belirtec, model="kaos-muhakeme"):
    return OpenAIUyumlu(taban + "/v1", belirtec, model, saglayici="kaos-gecit",
                        ek_basliklar={"X-KAOS-Gorev": "T-1", "X-KAOS-Adim": "1"})


def sinif(belirtec, mesaj="merhaba", model="kaos-muhakeme"):
    try:
        surucu(belirtec, model).cagir(Istek("muhakeme", "sistem", mesaj))
        return "yok"
    except ModelHatasi as h:
        return h.sinif


c = surucu(gecerli).cagir(Istek("muhakeme", "sistem", "merhaba dünya"))
denetle("düz cevap metni gelir", c.metin.startswith("yankı:"), c.metin)
denetle("kullanım sayıları gelir", c.kullanim.giris > 0 and c.kullanim.cikis > 0, str(c.kullanim))
denetle("gerçek model adı cevapta", c.kullanim.model == "sahte/yanki", c.kullanim.model)

c = surucu(gecerli).cagir(Istek("muhakeme", "sistem", "ara", araclar=[Arac("belge_ara", "arar", {"type": "object", "properties": {}})]))
denetle("araç çağrısı çözülür", len(c.cagrilar) == 1 and c.cagrilar[0].ad == "belge_ara" and isinstance(c.cagrilar[0].girdi, dict), str(c.cagrilar))

denetle("yanlış anahtar kalıcı hata", sinif(gecerli[:-4] + "0000") == KALICI)
denetle("iptal edilmiş kimlik kalıcı hata", sinif(iptal) == KALICI)
denetle("askıdaki ofis geçici hata", sinif(askida) == GECICI)
denetle("günlük tavan kota hatası", sinif(tavan) == KOTA)
denetle("aylık tavan kota hatası (model kullanılamıyor yoluyla aynı sınıf)", sinif(aylik) == KOTA)
denetle("sağlayıcı kapalı geçici hata", sinif(gecerli, "[hata-503]") == GECICI)
denetle("sağlayıcı kotası kota hatası", sinif(gecerli, "[hata-429]") == KOTA)
denetle("bilinmeyen takma ad kalıcı hata", sinif(gecerli, model="kaos-olmayan") == KALICI)

# Model katmanı: geçit geçici hata verince yedeğe geçilir ve yedek yazma kararı veremez.
olaylar = []
katman = ModelKatmani({"muhakeme": [surucu(askida), surucu(gecerli, "kaos-siniflandirma")]}, olay=olaylar.append)
c = katman.cagir(Istek("muhakeme", "sistem", "merhaba"))
denetle("geçici hatada yedek sürücüye geçilir", c.metin.startswith("yankı:") and len(olaylar) == 1, str(olaylar))
denetle("farklı takma adlı yedek yazamaz", c.yazma_izni is False)

sys.exit(1 if hata else 0)
