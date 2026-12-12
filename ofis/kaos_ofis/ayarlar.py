"""Ofis servisinin ayarı: `ofis.json` (sır içermez) + `kimlik.bin` (anahtarlar, sifre.py ile korunur).

Kod her ofiste aynıdır; ofisler arasındaki fark bu klasördedir. Bilinmeyen alanlar korunur: yeni sürümün
yazdığı ayarı eski sürüm bozmaz.
"""
from __future__ import annotations

import json
import os
import urllib.parse
from dataclasses import dataclass, field

from kaos_cekirdek import Ayar

from . import makine
from .sifre import KimlikHatasi, kimlik_oku, kimlik_yaz

AYAR_DOSYASI, KIMLIK_DOSYASI = "ofis.json", "kimlik.bin"
PANEL_GONDEREN = "panel"   # panelden yazan yetkilinin çekirdekteki gönderen kimliği
KURULUM_KOKU = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # ofis/ (kurulumla gelen dosyalar)
# Deneme ofisi: panelin yöneticisi ofisi "deneme" diye işaretlerse eşleşme cevabı bunu getirir (`deneme_ofisi`).
# Açtığı şeyler sabittir ve yalnız bunlardır: aşağıdaki tek deneme aracı ve kurulumla gelen ortak kurallar.
DENEME_ARACI = "not_defteri"
ORTAK_KURALLAR = os.path.join(KURULUM_KOKU, "kurallar", "ortak.json")
DENEME_IS_TANIMI = "bu deneme ofisinde Windows Not Defteri'ne metin yazma, okuma ya da kapatma isteği de iştir"


def guvenli_adres(url: str) -> bool:
    """Anahtar taşıyan bağlantı şifreli olmalı: https:// ya da wss://. Şifresiz adres yalnız bu bilgisayarın
    kendisine (yerel test) kabul edilir."""
    try:
        u = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return False
    if u.scheme in ("https", "wss") and u.hostname:
        return True
    return u.scheme in ("http", "ws") and u.hostname in ("127.0.0.1", "localhost", "::1")


def varsayilan_dizin() -> str:
    if os.environ.get("KAOS_OFIS_DIZIN"):
        return os.environ["KAOS_OFIS_DIZIN"]
    if os.name == "nt":
        return os.path.join(os.environ.get("PROGRAMDATA", r"C:\ProgramData"), "KAOS", "ofis")
    return os.path.join(os.path.expanduser("~"), ".kaos", "ofis")


@dataclass
class OfisAyari:
    dizin: str
    ofis: str = ""
    ad: str = ""
    nesil: int = 0
    panel_url: str = ""
    gate_url: str = ""
    model_url: str = ""
    yetkililer: list = field(default_factory=lambda: [PANEL_GONDEREN])
    program: str = ""
    calisma_klasoru: str = ""
    eklentiler: dict = field(default_factory=lambda: {"sistem": {}})
    whatsapp: dict = field(default_factory=lambda: {"acik": False, "dizin": "", "yetkililer": []})
    model: dict = field(default_factory=lambda: {"muhakeme": "kaos-muhakeme", "siniflandirma": "kaos-siniflandirma",
                                                 "yedek": ""})
    canli_ayrinti: bool = False     # canlı görünümde adım notu gösterilsin mi (panelde saklanmaz)
    kalp_sn: int = 300
    deneme_receteleri: bool = False
    yalniz_izle: bool = False       # ilk hafta: program ve dış mesaj yok, yalnız okuma + "yapardım" raporu (çekirdek Ayar.yalniz_izle)
    # Panelin eşleşme cevabından gelir (yönetici işaretler); her eşleşmede panelin o anki değeriyle yeniden yazılır.
    # True: DENEME_ARACI yüklenir, ofise özel kural dosyası yoksa ORTAK_KURALLAR yüklenir. Gerçek ofiste False.
    deneme_ofisi: bool = False
    # Panele ilk bağlanınca masaüstüne `KAOS-Merhaba.txt` (selam.py). None: deneme ofisinde açık, gerçek ofiste kapalı.
    masaustu_selam: bool | None = None
    # Masaüstü araçları (Luca/ETA) nerede çalışır?
    #   ayni_oturum: servis kullanıcının açık oturumunda çalışıyor, araçlar doğrudan çağrılır (varsayılan).
    #   yurutucu:    servis ayrı oturumda (Windows hizmeti); araçlar kullanıcı oturumundaki yürütücüye gider.
    masaustu: dict = field(default_factory=lambda: {"kip": "ayni_oturum"})
    cekirdek: dict = field(default_factory=dict)   # Ayar alanlarını geçersiz kılar (ör. en_fazla_model_cagrisi)
    diger: dict = field(default_factory=dict)      # tanımadığımız alanlar: aynen geri yazılır

    # ---- dosya
    @property
    def ayar_yolu(self) -> str:
        return os.path.join(self.dizin, AYAR_DOSYASI)

    @property
    def kimlik_yolu(self) -> str:
        return os.path.join(self.dizin, KIMLIK_DOSYASI)

    @property
    def db_yolu(self) -> str:
        return os.path.join(self.dizin, "is.db")

    @property
    def servis_db_yolu(self) -> str:
        return os.path.join(self.dizin, "servis.db")

    @property
    def calisma(self) -> str:
        return self.calisma_klasoru or os.path.join(self.dizin, "calisma")

    @classmethod
    def oku(cls, dizin: str | None = None) -> "OfisAyari":
        dizin = os.path.abspath(dizin or varsayilan_dizin())
        a = cls(dizin=dizin)
        try:
            with open(a.ayar_yolu, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            return a
        bilinen = {k for k in cls.__dataclass_fields__ if k not in ("dizin", "diger")}
        for k, v in d.items():
            if k in bilinen:
                varsayilan = getattr(a, k)
                # Sözlük ayarlarda eksik alt alan varsayılanla tamamlanır.
                setattr(a, k, {**varsayilan, **v} if isinstance(varsayilan, dict) and isinstance(v, dict) and k != "eklentiler" else v)
            else:
                a.diger[k] = v
        a.nesil = int(a.nesil or 0)
        return a

    def yaz(self) -> None:
        os.makedirs(self.dizin, exist_ok=True)
        d = {k: getattr(self, k) for k in self.__dataclass_fields__ if k not in ("dizin", "diger")}
        d.update(self.diger)
        gecici = self.ayar_yolu + ".yeni"
        with open(gecici, "w", encoding="utf-8", newline="\n") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(gecici, self.ayar_yolu)

    # ---- kimlik
    def eslesti(self) -> bool:
        return bool(self.ofis and self.nesil and self.panel_url and os.path.exists(self.kimlik_yolu))

    def kimlik(self) -> dict:
        k = kimlik_oku(self.kimlik_yolu)
        if not isinstance(k, dict) or not k.get("panel_anahtar"):
            raise KimlikHatasi("kimlik dosyası eksik: yeniden eşleştirin")
        # Makine kilidi: kimlik hangi bilgisayarda eşleştirildiyse yalnız orada kullanılır (makine.py).
        bu = makine.parmak()
        if makine.gecerli(k.get("makine")):
            if bu and bu != k["makine"]:
                raise KimlikHatasi("bu kurulum başka bir bilgisayarda eşleştirilmiş, bu bilgisayarda çalışmaz: "
                                   "panelden yeni kurulum bağlantısı alıp yeniden eşleştirin")
        elif bu:
            # Makine kilidinden önce kurulmuş ofis: iz ilk okumada kimliğe işlenir, panel de ilk istekte kaydeder.
            k["makine"] = bu
            try:
                kimlik_yaz(self.kimlik_yolu, k)
            except (OSError, KimlikHatasi):
                pass
        return k

    def kimlik_yaz(self, kimlik: dict) -> bool:
        os.makedirs(self.dizin, exist_ok=True)
        return kimlik_yaz(self.kimlik_yolu, kimlik)

    def model_tabani(self) -> str:
        """Model geçidinin OpenAI uyumlu kökü (…/v1). Adres /v1 ile de, onsuz da yazılmış olabilir."""
        u = (self.model_url or "").strip().rstrip("/")
        return u if not u or u.endswith("/v1") else u + "/v1"

    # ---- çekirdek ayarı
    def whatsapp_yetkilileri(self) -> list:
        return [str(x) for x in (self.whatsapp.get("yetkililer") or [])] if self.whatsapp.get("acik") else []

    def kurallar(self) -> tuple[object, str]:
        """(kural metni ya da bölümleri, sürüm). Önce ofise özel dosya; yoksa ve ofis deneme ofisiyse kurulumla gelen
        ortak kurallar (sürümü "ortak:" önekiyle adımlara yazılır). İkisi de yoksa kural yoktur; uydurulmaz."""
        adaylar = [os.path.join(self.dizin, ad) for ad in ("kurallar.json", "kurallar.md", "kurallar.txt")]
        if self.deneme_ofisi:
            adaylar.append(ORTAK_KURALLAR)
        for yol in adaylar:
            if not os.path.exists(yol):
                continue
            with open(yol, encoding="utf-8") as f:
                ham = f.read()
            if yol.endswith(".json"):
                d = json.loads(ham)
                surum = str(d.pop("surum", "") or "")
                if yol == ORTAK_KURALLAR:
                    d.pop("aciklama", None)
                    surum = "ortak:" + surum
                return d, surum
            return ham, ""
        return "", ""

    def eklenti_listesi(self) -> dict:
        """Yüklenecek eklentiler: ofis.json'daki liste; deneme ofisinde buna yalnız sabit deneme aracı eklenir.
        ofis.json'da o araç `{"kapali": true}` ise kapalı kalır (yerel karar önceliklidir)."""
        istenen = dict(self.eklentiler or {})
        if self.deneme_ofisi:
            istenen.setdefault(DENEME_ARACI, {})
        return istenen

    def cekirdek_ayari(self) -> Ayar:
        kurallar, surum = self.kurallar()
        yetkililer = {str(x) for x in self.yetkililer} | set(self.whatsapp_yetkilileri())
        alanlar = dict(office_id=self.ofis or "eslesmemis", yetkililer=yetkililer, kurallar=kurallar, program=self.program,
                       calisma_klasoru=self.calisma, kural_surumu=surum, deneme_receteleri=bool(self.deneme_receteleri),
                       yalniz_izle=bool(self.yalniz_izle),
                       ek_is_tanimi=DENEME_IS_TANIMI if self.deneme_ofisi else "")
        ek = {k: v for k, v in (self.cekirdek or {}).items() if k in Ayar.__dataclass_fields__ and k not in alanlar}
        if "dis_bekleme_sn" in ek:
            ek["dis_bekleme_sn"] = tuple(ek["dis_bekleme_sn"])
        return Ayar(**alanlar, **ek)
