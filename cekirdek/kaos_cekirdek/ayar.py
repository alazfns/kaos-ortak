"""Ofis ayarı: ofisler arasındaki tek fark buradadır (kod her ofiste aynı)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass
class Ayar:
    office_id: str
    yetkililer: set[str] = field(default_factory=set)   # boşsa KİMSE kabul edilmez
    kurallar: object = ""      # düz metin ya da bölümler {"genel": ..., "fatura": ..., "luca": ...}
    program: str = ""          # "luca" | "eta"
    calisma_klasoru: str = ""  # belge araçlarının okuyabileceği tek kök
    kural_surumu: str = ""
    ek_penceresi_sn: float = 60.0      # aynı kişiden bu süre içinde gelen ekler aynı göreve
    en_fazla_model_cagrisi: int = 40   # görev başına tavan
    en_fazla_sure_sn: float = 4 * 3600
    kilit_suresi_sn: float = 180.0
    ilerlemesiz_tur_siniri: int = 3    # art arda bu kadar tur HİÇ yeni bilgi/kayıt/kanıt yoksa
    ilerlemesiz_sure_sn: float = 0.0   # ...ve son gerçek ilerlemeden beri en az bu süre geçtiyse takıldı sayılır
    en_fazla_bekle_sn: float = 1800.0  # modelin "bekle" aracıyla isteyebileceği en uzun tek bekleme
    kaynak_mesgul_bekle_sn: float = 20.0
    son_adim_sayisi: int = 8           # bağlama giren son adım sayısı
    dis_bekleme_sn: tuple = (60, 300, 1800, 7200)
    deneme_receteleri: bool = False    # True: canli=False reçeteler de eşleşir. Gerçek ofiste KAPALI kalır.
    # "İlk hafta yalnız izle": True iken yazma araçları programa YAZMAZ (yalnız "yapardım" kaydı tutulur) ve
    # yetkili olmayan alıcıya mesaj gitmez. Tek geçit: dongu._calistir_ic (yazma) ve cekirdek.outbox_gonder (mesaj).
    yalniz_izle: bool = False
    # Tetikçi kuralları (tetikci.py): verilmeyen alan varsayılanda kalır. Ör. {"takildi": {"en_fazla": 1}, "acik": false}
    tetikci: dict = field(default_factory=dict)
    # Gelen mesajın sınıflandırılmasında "iş" tanımına eklenen kısa metin (ör. deneme ofisinde Not Defteri isteği de iştir).
    # Boşsa sınıflandırma değişmez. Ofis servisi doldurur; gerçek ofiste boştur.
    ek_is_tanimi: str = ""

    @classmethod
    def dosyadan(cls, yol: str) -> "Ayar":
        with open(yol, encoding="utf-8") as f:
            d = json.load(f)
        d["yetkililer"] = set(d.get("yetkililer") or [])
        if "dis_bekleme_sn" in d:
            d["dis_bekleme_sn"] = tuple(d["dis_bekleme_sn"])
        return cls(**d)
