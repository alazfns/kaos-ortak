"""Her ofiste bulunan, programdan bağımsız araçlar."""
from __future__ import annotations

import os

from .araclar import OKUMA, AracHatasi, AracTanimi
from .belge import BelgeHatasi, efatura_oku


def _guvenli_yol(kok: str, yol: str) -> str:
    """Model yalnız ofisin çalışma klasörü altındaki dosyaları okuyabilir."""
    if not kok:
        raise AracHatasi("çalışma klasörü ayarlı değil")
    kok_g = os.path.realpath(kok)
    tam = os.path.realpath(os.path.join(kok_g, yol))
    if os.path.commonpath([kok_g, tam]) != kok_g:
        raise AracHatasi("bu dosyaya erişim yok (çalışma klasörü dışında)")
    return tam


def standart_araclar(calisma_klasoru: str) -> list[AracTanimi]:
    def efatura(g: dict):
        try:
            return efatura_oku(_guvenli_yol(calisma_klasoru, str(g.get("dosya") or "")))
        except BelgeHatasi as h:
            raise AracHatasi(str(h))

    return [AracTanimi(
        ad="efatura_oku",
        aciklama=("e-Fatura/e-Arşiv UBL XML dosyasını kodla okur: fatura no, ETTN, tarih, taraflar, bütün satırlar, "
                  "KDV, tevkifat, toplamlar (belgedeki hassasiyetle) ve tutarlılık kontrolleri. XML için tahmin yerine bunu kullan."),
        sema={"type": "object", "properties": {"dosya": {"type": "string", "description": "çalışma klasörüne göre yol"}},
              "required": ["dosya"]},
        yan_etki=OKUMA, yurut=efatura)]
