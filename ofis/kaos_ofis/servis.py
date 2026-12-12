"""KAOS ofis servisi: çekirdeği çalıştırır; merkeze (kapı, panel, model geçidi) ve WhatsApp köprüsüne bağlar.

Her bağlantı ofisten dışarı açılır; bu bilgisayarda dışarıya port açılmaz. Merkezin hiçbir parçası yokken de
yerel iş sürer: görev deposu burada, karar burada, durdurma burada uygulanır (MERKEZ-PROTOKOLU.md bölüm 8).

İş parçacıkları (her biri iş deposuna kendi bağlantısıyla dokunur):
  ana          giden kutusunu boşaltır, olay üretir, durum değişikliğini izler
  kaos-isci    çekirdeğin döngü işçisi (görevleri sürdürür)
  kapi-*       kapı bağlantısı; panelden gelen mesaj ve komut ayrı iş parçacıklarında işlenir
  ofis-panel   sohbet ve olay kuyruğunu panele yollar, kalp atışı atar, kalp cevabındaki komutları uygular
  ofis-kopru   WhatsApp köprüsünün gelen klasörünü okur (bağlayıcı açıksa)
"""
from __future__ import annotations

import os
import secrets
import signal
import threading
import time
import uuid
import weakref

from kaos_cekirdek import Cekirdek, Kapi, ModelKatmani, OpenAIUyumlu, komut_uygula
from kaos_cekirdek import denetci, tetikci
from kaos_cekirdek import depo as D
from kaos_cekirdek.kurallar import sec as kural_sec
from kaos_cekirdek.model import KALICI, Istek, ModelHatasi, Surucu
from kaos_cekirdek.standart import standart_araclar

from . import SURUM, eklenti, selam, tani
from .ayarlar import DENEME_ARACI, PANEL_GONDEREN, OfisAyari, guvenli_adres
from .ekran import EkranAkisi
from .kapi_istemci import KapiIstemci
from .kopru import Kopru
from .olaylar import OlayUretici
from .panel_istemci import IPTAL, ISTEK, KIMLIK, SUNUCU, PanelHatasi, PanelIstemci
from .servis_depo import ServisDepo
from .sifre import KimlikHatasi, kimlik_oku, kimlik_yaz

_AD_ALANI = uuid.UUID("6b1f0c5e-5d0a-4f6e-9b57-4b414f532d31")   # giden kutusu anahtarı → kararlı mesaj kimliği
KURULUM_DIZINI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
YURUTUCU_DOSYASI = "yurutucu.bin"     # masaüstü yürütücünün bağlanacağı port ve anahtar (sifre.py ile korunur)
EKRAN_IZNI = "ekran_izni"          # ofis_state anahtarı: "1" = panelden ekran izleme açık (varsayılan kapalı)
KAPAT_DOSYASI = "servis.kapat"        # bu dosya belirince servis düzgünce kapanır (python -m kaos_ofis kapat)
SUREN = (D.ACCEPTED, D.RUNNING)
# Deneme ofisinde panel sohbeti (iş dışı mesaja modelin cevabı). Araç verilmez; tek turdur.
SOHBET_SISTEMI = ("Sen bir ofisin dijital personelisin; yöneticin seninle panelden yazışıyor. Kısa, sade Türkçe cevap ver "
                  "(en çok birkaç cümle). Bu sohbette hiçbir araç çalıştıramazsın ve hiçbir işi yapmış gibi anlatma. "
                  "Yönetici bir iş istiyorsa (ör. Not Defteri'ne yazmak) işi açık bir emir olarak yazmasını söyle; "
                  "iş olarak gelen emirleri araçlarınla ayrıca yaparsın. Bilmediğini uydurma.")
SOHBET_EN_FAZLA_CIKTI = 1024
SOHBET_ZAMAN_ASIMI = 120.0
SOHBET_EN_COK_KARAKTER = 3000
GUNLUK_SAKLAMA_GUN = 30
DENETIM_ARALIGI_SN = 60.0   # denetçi turu: işlerin gerçekten bitip bitmediği bu aralıkla yeniden denetlenir


class ServisHatasi(Exception):
    pass


class _KanalKapali(Exception):
    """Bu kanalın bağlayıcısı yok ya da kapalı: mesaj kuyrukta kalır, uydurma teslim yazılmaz."""


class _Izlenen(Surucu):
    """Sürücüyü sarar; son model çağrısının sonucunu (hazır / hata) servis durumuna yazar."""

    def __init__(self, ic: Surucu, durum: dict, hata_oldu=None):
        self.ic, self.durum, self.hata_oldu = ic, durum, hata_oldu
        self.saglayici, self.model = ic.saglayici, ic.model
        self.yedekte_yazabilir = getattr(ic, "yedekte_yazabilir", False)

    def cagir(self, istek):
        try:
            c = self.ic.cagir(istek)
        except ModelHatasi as h:
            self.durum.update(son="hata", sinif=h.sinif, zaman=time.time())
            if self.hata_oldu:
                self.hata_oldu(h)
            raise
        self.durum.update(son="hazir", sinif="", zaman=time.time())
        return c


class Gunluk:
    """Konsola ve günlük dosyasına yazar. Aynı satır bir dakika içinde yinelenirse bastırılır
    (kapalı bir kanala yeniden denenen gönderim günlüğü doldurmasın). Günlük ofis bilgisayarında kalır."""

    def __init__(self, dizin: str | None, yaz=print, on_ek: str = "servis"):
        self.dizin = os.path.join(dizin, "gunluk") if dizin else None
        self.yaz = yaz
        self.on_ek = on_ek
        self._son: dict[str, float] = {}
        self._kilit = threading.Lock()
        self._eskileri_sil()

    def _eskileri_sil(self) -> None:
        if not self.dizin or not os.path.isdir(self.dizin):
            return
        sinir = time.time() - GUNLUK_SAKLAMA_GUN * 86400
        for e in os.scandir(self.dizin):
            try:
                if e.name.startswith(self.on_ek + "-") and e.name.endswith(".log") and e.stat().st_mtime < sinir:
                    os.remove(e.path)
            except OSError:
                pass

    def __call__(self, mesaj: str) -> None:
        t = time.time()
        with self._kilit:
            if t - self._son.get(mesaj, 0.0) < 60.0:
                return
            if len(self._son) > 500:
                self._son.clear()
            self._son[mesaj] = t
            satir = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {mesaj}"
            try:
                self.yaz(satir)
            except Exception:
                pass
            if self.dizin:
                try:
                    os.makedirs(self.dizin, exist_ok=True)
                    with open(os.path.join(self.dizin, f"{self.on_ek}-{time.strftime('%Y-%m-%d')}.log"), "a", encoding="utf-8") as f:
                        f.write(satir + "\n")
                except OSError:
                    pass


def kapi_adresi(url: str) -> str:
    """Panel kapı adresini https:// olarak da verebilir; bağlantı wss:// ile kurulur."""
    u = (url or "").strip().rstrip("/")
    return "wss://" + u[8:] if u.startswith("https://") else "ws://" + u[7:] if u.startswith("http://") else u


def eklentileri_yukle(ayar: OfisAyari, c_ayar, log) -> tuple[list, "eklenti.Eklentiler"]:
    """(her ofiste olan standart araçlar, ofis.json'da istenen eklentiler). Servis, tanı ve yürütücü aynı yoldan yükler."""
    os.makedirs(ayar.calisma, exist_ok=True)
    standart = standart_araclar(ayar.calisma)
    ortam = {"ayar": c_ayar, "veri_dizini": ayar.dizin, "calisma_klasoru": ayar.calisma, "log": log}
    dizinler = [os.path.join(ayar.dizin, "eklentiler"), os.path.join(KURULUM_DIZINI, "eklentiler")]
    return standart, eklenti.yukle(ayar.eklenti_listesi(), dizinler, ortam, log, {a.ad for a in standart})


def calisiyor_mu(ayar: OfisAyari) -> bool:
    """Bu veri klasöründe çalışan bir servis var mı? (Çekirdeğin süreç kilidi tutuluyor mu.)"""
    yol = ayar.db_yolu + ".kilit"
    if not os.path.exists(yol):
        return False
    try:
        f = open(yol, "a+b")
    except OSError:
        return True
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            try:
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                return True
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return True
            fcntl.flock(f.fileno(), fcntl.LOCK_UN)
        return False
    finally:
        f.close()


def yurutucu_bilgisi(dizin: str) -> tuple[bytes, int] | None:
    """Yürütücünün bağlanacağı (anahtar, port). Servis henüz yazmadıysa None."""
    try:
        b = kimlik_oku(os.path.join(dizin, YURUTUCU_DOSYASI))
        return bytes.fromhex(b["anahtar"]), int(b["port"])
    except (KimlikHatasi, KeyError, ValueError, TypeError):
        return None


class Servis:
    def __init__(self, dizin: str | None = None, log=None, model: ModelKatmani | None = None,
                 kapi_sinifi=KapiIstemci, panel=None):
        self.ayar = OfisAyari.oku(dizin)
        if not self.ayar.eslesti():
            raise ServisHatasi("Bu bilgisayar henüz bir ofisle eşleştirilmemiş. Önce: python -m kaos_ofis esle --panel <adres>")
        try:
            self.kimlik = self.ayar.kimlik()
        except KimlikHatasi as h:
            raise ServisHatasi(str(h))
        self.log = log or Gunluk(self.ayar.dizin)
        if not guvenli_adres(self.ayar.panel_url):
            raise ServisHatasi(f"panel adresi şifreli değil ({self.ayar.panel_url}); anahtar bu adrese gönderilmez")
        self.c_ayar = self.ayar.cekirdek_ayari()
        self.sdb = ServisDepo(self.ayar.servis_db_yolu)
        self._yerel = threading.local()
        self._depolar: "weakref.WeakSet[D.Depo]" = weakref.WeakSet()   # iş parçacıklarına açılan bağlantılar
        self._depo_kilidi = threading.Lock()
        self._is_parcaciklari: list[threading.Thread] = []
        self._dur = threading.Event()
        self._durt = threading.Event()          # ana döngüyü hemen uyandır
        self._panel_uyan = threading.Event()
        self._kalp_iste = threading.Event()
        self._kalp_iste.set()                   # açılışta ilk kalp atışı
        self._olay_acil = threading.Event()     # bekletmeden panele yollanacak olay var
        self._durum_bak = threading.Event()
        self.model_durumu = {"son": "bilinmiyor", "sinif": "", "zaman": 0.0}
        self.panel_durumu = {"son": "bilinmiyor", "hata": "", "zaman": 0.0}
        self.iptal_edildi = False
        self.selam_klasoru: str | None = None   # testler için; None ise kullanıcının gerçek masaüstü
        self._selam_denendi = False
        self.askida = False
        self._son_durum_imzasi = None
        self._son_durum_bakisi = 0.0
        self._outbox_bekle, self._outbox_sonra = 0.0, 0.0
        self._son_uzlasma = 0.0
        self._son_denetim = 0.0
        self._son_kalp = 0.0
        self._olay_son = 0.0
        self._olay_araligi = float((self.ayar.diger or {}).get("olay_araligi_sn", 30.0))
        self._saglik = {"program": self.ayar.program or "", "durum": "bilinmiyor"}
        self._saglik_zaman = 0.0
        self._saglik_kilidi = threading.Lock()
        self._kapat_dosyasi = os.path.join(self.ayar.dizin, KAPAT_DOSYASI)
        # Ekran izleme: yalnız görüntü, izin kalıcı işaretle açılır; yakalama kendi iş parçacığında (ekran.py)
        self.ekran = EkranAkisi(self._kare_gonder, self.ekran_izni, self.log)

        # araçlar: her ofiste olan standartlar + eklentiler
        standart, self.eklentiler = eklentileri_yukle(self.ayar, self.c_ayar, self.log)
        kayit = self.eklentiler.kayit(standart)

        # masaüstü araçları: aynı oturumda doğrudan, ayrı oturumda yürütücü üzerinden
        self.ysunucu = None
        self._yurutucu_anahtari, self._yurutucu_portu = b"", 0
        self.masaustu_araci_var = any(a.masaustu for a in kayit.araclar.values()) or any(k.masaustu for k in kayit.kaynaklar.values())
        if self.masaustu_araci_var and (self.ayar.masaustu or {}).get("kip") == "yurutucu":
            from kaos_cekirdek.yurutucu import YurutucuSunucu, uzak_sarmala
            self._yurutucu_anahtari, self._yurutucu_portu = yurutucu_bilgisi(self.ayar.dizin) or (secrets.token_bytes(32), 0)
            # Dinlemeye calistir() içinde, süreç kilidi alındıktan sonra başlanır: ikinci kopya çalışanın portunu ezmesin.
            self.ysunucu = YurutucuSunucu(self._yurutucu_anahtari, ("127.0.0.1", self._yurutucu_portu), log=self.log)
            kayit = uzak_sarmala(kayit, self.ysunucu)

        self.model = model or self._model_kur()
        # Masaüstü aracı olan ofiste çekirdeğe oturum durumu bildirilir: oturum kapalı/kilitliyken masaüstü aracı
        # çalıştırılmaz, iş oturum açılana kadar bekler (model çağrısı harcamaz) ve açılınca kendiliğinden sürer.
        self.cekirdek = Cekirdek(self.ayar.db_yolu, self.c_ayar, self.model, kayit, log=self.log,
                                 receteler=self.eklentiler.receteler,
                                 masaustu_hazir=(lambda: self.masaustu()[0]) if self.masaustu_araci_var else None)
        self.uretici = OlayUretici(self.ayar.db_yolu, self.sdb, bool(self.ayar.canli_ayrinti))
        self.panel = panel or PanelIstemci(self.ayar.panel_url, self.ayar.ofis, self.ayar.nesil, self.kimlik["panel_anahtar"],
                                           makine=self.kimlik.get("makine") or "")
        self.kapi = None
        if self.ayar.gate_url and self.kimlik.get("gate_anahtar"):
            try:
                self.kapi = kapi_sinifi(kapi_adresi(self.ayar.gate_url), self.ayar.ofis, self.kimlik["gate_anahtar"],
                                        self.ayar.nesil, mesaj_geldi=self._mesaj_geldi, komut_geldi=self._kapidan_komut,
                                        baglanti_degisti=self._kapi_degisti, log=self.log,
                                        ekran_geldi=self._ekran_geldi)
            except ValueError as h:
                raise ServisHatasi(f"kapı adresi kullanılamıyor ({self.ayar.gate_url}): {h}")
        else:
            self.log("[servis] kapı adresi ya da anahtarı yok: anlık mesaj ve canlı görünüm kapalı (kalp atışı çalışır)")
        wa = self.ayar.whatsapp or {}
        self.kopru = Kopru(wa.get("dizin") or "", self.sdb, self.ayar.whatsapp_yetkilileri(), self.ayar.calisma, self.log) \
            if wa.get("acik") and wa.get("dizin") else None

    # ------------------------------------------------------------------ kurulum yardımcıları
    def _model_kur(self) -> ModelKatmani:
        if not self.ayar.model_url or not self.kimlik.get("model_belirtec"):
            raise ServisHatasi("model geçidi adresi ya da belirteci yok: yeniden eşleştirin")
        if not guvenli_adres(self.ayar.model_url):
            raise ServisHatasi(f"model geçidi adresi şifreli değil ({self.ayar.model_url}); anahtar bu adrese gönderilmez")
        taban, takma = self.ayar.model_tabani(), self.ayar.model or {}

        def surucu(ad: str) -> Surucu:
            return _Izlenen(OpenAIUyumlu(taban, self.kimlik["model_belirtec"], ad, saglayici="kaos-gecit",
                                         etiket_basliklari=True), self.model_durumu, self._model_hatasi)

        # Yedek farklı bir takma addır (farklı model): çekirdek kuralı gereği programa yazma kararı veremez.
        muhakeme = [surucu(takma.get("muhakeme") or "kaos-muhakeme")] + ([surucu(takma["yedek"])] if takma.get("yedek") else [])
        return ModelKatmani({"muhakeme": muhakeme, "siniflandirma": [surucu(takma.get("siniflandirma") or "kaos-siniflandirma")]},
                            olay=lambda m: self.log(f"[model] {m}"))

    def _model_hatasi(self, h: ModelHatasi) -> None:
        # Kalıcı ret (ör. iptal edilmiş kimlik) geldiyse panelle hemen konuş: iptal ise ofis kendini durdurur.
        if h.sinif == KALICI:
            self._kalp_iste.set()
            self._panel_uyan.set()

    def _depo(self) -> D.Depo:
        """Çağıran iş parçacığına özel iş deposu bağlantısı."""
        d = getattr(self._yerel, "depo", None)
        if d is None:
            d = self._yerel.depo = D.Depo(self.ayar.db_yolu)
            with self._depo_kilidi:
                self._depolar.add(d)   # zayıf başvuru: iş parçacığı bitince bağlantı kendiliğinden kapanır
        return d

    def _kapi(self) -> Kapi:
        k = getattr(self._yerel, "kapi", None)
        if k is None:
            k = self._yerel.kapi = Kapi(self._depo(), self.model, self.c_ayar)
        return k

    # ------------------------------------------------------------------ durum
    def masaustu(self) -> tuple[bool, str]:
        if self.ysunucu is not None:
            oturumlar = self.ysunucu.oturumlar()
            if not oturumlar:
                return False, "masaüstü yürütücüsü bağlı değil (kullanıcı oturumu kapalı ya da yürütücü çalışmıyor)"
            if all(o["kilitli"] for o in oturumlar):
                return False, "kullanıcı oturumu kilitli"
            return True, "masaüstü yürütücüsü bağlı"
        try:
            from kaos_cekirdek.yurutucu import masaustu_kilitli_mi, oturum_kimligi
            if os.name == "nt" and oturum_kimligi() == 0:
                return False, "servis oturumunda çalışıyor, yürütücü tanımlı değil"
            return (not masaustu_kilitli_mi()), "servis kullanıcı oturumunda çalışıyor"
        except Exception:
            return False, "masaüstü durumu okunamadı"

    def _muhasebe(self) -> dict:
        """Muhasebe programının durumu, ilk eklentinin sağlık işlevinden. En çok dakikada bir sorulur."""
        with self._saglik_kilidi:
            if time.time() - self._saglik_zaman < 60.0:
                return self._saglik
            self._saglik_zaman = time.time()
            for _ad, fn in self.eklentiler.saglik[:1]:
                try:
                    d = fn() or {}
                    self._saglik = {"program": str(d.get("program") or self.ayar.program or "")[:20],
                                    "durum": d.get("durum") if d.get("durum") in ("hazir", "oturum_yok", "bilinmiyor") else "bilinmiyor"}
                except Exception:
                    self._saglik = {"program": self.ayar.program or "", "durum": "bilinmiyor"}
            return self._saglik

    def durum(self) -> dict:
        depo = self._depo()
        son = depo.q1("SELECT MAX(updated_at) m FROM tasks")["m"]
        return {"kapi": "bagli" if self.kapi is not None and self.kapi.bagli.is_set() else "kopuk",
                "whatsapp": self.kopru.durum() if self.kopru else "yok",
                "muhasebe": self._muhasebe(),
                "model": self.model_durumu["son"],
                "masaustu": "var" if self.masaustu()[0] else "yok",
                "personel": "durduruldu" if depo.ofis_durdu() else "calisiyor",
                "tetikci": "acik" if tetikci.acik_mi(depo, self.c_ayar) else "kapali",
                "ekran_izni": depo.ofis_durumu(EKRAN_IZNI) == "1",
                "son_hareket": int(son or 0)}

    def sayilar(self) -> dict:
        """Kalp atışıyla giden sayaçlar: düz ad → sayı."""
        depo = self._depo()
        s = {f"gorev.{r['status']}": r["c"] for r in depo.q("SELECT status, COUNT(*) c FROM tasks GROUP BY status")}
        s["outbox_bekleyen"] = depo.q1("SELECT COUNT(*) c FROM outbox WHERE state='kuyrukta'")["c"]
        s["teslim_belirsiz"] = depo.q1("SELECT COUNT(*) c FROM outbox WHERE state='teslim_belirsiz'")["c"]
        s["acik_yazma_niyeti"] = depo.q1("SELECT COUNT(*) c FROM side_effects WHERE state NOT IN ('dogrulandi')")["c"]
        s["olay_kuyrugu"] = self.sdb.olay_sayisi()
        s["mesaj_kuyrugu"] = self.sdb.mesaj_sayisi()
        return s

    def tani_calistir(self) -> list[dict]:
        ok, aciklama = self.masaustu()
        canli = {"kapi": self.kapi is not None and self.kapi.bagli.is_set(), "saat_farki": self.panel.saat_farki,
                 "kopru": self.kopru.durum() if self.kopru else "yok"}
        if self.masaustu_araci_var:
            canli.update(masaustu=ok, masaustu_aciklama=aciklama)
        return tani.calistir(self.ayar, self.kimlik, self.eklentiler, canli)

    # ------------------------------------------------------------------ panelden gelen mesaj (kapı iş parçacığı)
    def _mesaj_geldi(self, kimlik: str, metin: str):
        r = self._kapi().gelen("panel:" + kimlik, PANEL_GONDEREN, metin, channel="panel")
        karar, gorev = str(r.get("karar") or ""), r.get("gorev")
        if karar == "tekrar":
            # Aynı mesaj yeniden teslim edildi (cevabımız yolda kaybolmuş olabilir): ilk karar neyse o yinelenir.
            s = self._depo().q1("SELECT verdict, task_id FROM messages_in WHERE msg_id=?", "panel:" + kimlik)
            karar, gorev = (str(s["verdict"] or ""), s["task_id"]) if s else ("", None)
        self.sdb.mesaj_ekle(kimlik, "gelen", "yetkili", gorev, metin)
        self._uyandir()
        if karar == "yetkisiz":
            return self._cevapla(kimlik, "Bu ofiste panelden iş verme yetkisi kapalı.", False)
        if karar == "kapsam_disi":
            if self.ayar.deneme_ofisi:
                # Deneme ofisinde yönetici panelden personelle konuşarak onu yönetir: düz soru modelin cevabını alır.
                return self._sohbet(kimlik, metin)
            # WhatsApp'ta iş dışı mesaja sessiz kalınır; panelde yetkili mesajının akıbetini görmelidir.
            return self._cevapla(kimlik, "Bu mesaj iş olarak değerlendirilmedi; işlem yapılmadı.", True)
        if karar == "komut_yok_sayildi":
            return self._cevapla(kimlik, "Sürdürülecek bekleyen bir iş yok; komut uygulanmadı.", True)
        return {"durum": "running" if karar == "cevap" else "accepted"}

    def _sohbet(self, kimlik: str, metin: str) -> dict:
        """Deneme ofisinde panelden gelen iş dışı mesaja (soru, durum sorusu) modelin kısa cevabı. Araç verilmez: sohbet
        hiçbir programa dokunmaz; iş isteniyorsa model bunu iş olarak yeniden yazılmasını önerir. Tek turdur (geçmiş yok).
        Cevap panel sohbetinde saklanır (yetkilinin kendi sohbeti); merkeze ayrıca içerik gitmez."""
        depo = self._depo()
        sayilar = {r["status"]: r["c"] for r in depo.q("SELECT status, COUNT(*) c FROM tasks GROUP BY status")}
        araclar = sorted(self.cekirdek.araclar.araclar)
        durum = (f"Personel: {'DURDURULDU' if depo.ofis_durdu() else 'çalışıyor'}. "
                 f"Kullanılabilir araçlar: {', '.join(araclar) or 'yok'}. "
                 f"Görevler: {', '.join(f'{k} {v}' for k, v in sorted(sayilar.items())) or 'yok'}.")
        kural, _, _ = kural_sec(self.c_ayar.kurallar, metin, self.c_ayar.program)
        istek = Istek(profil="muhakeme", sistem=SOHBET_SISTEMI + "\n\nOfis kuralları:\n" + (kural or "(yok)"),
                      mesaj=f"Ofisin şu anki durumu: {durum}\n\nYöneticinin mesajı:\n{metin}",
                      en_fazla_cikti=SOHBET_EN_FAZLA_CIKTI, zaman_asimi=SOHBET_ZAMAN_ASIMI)
        try:
            c = self.model.cagir(istek)
        except ModelHatasi as h:
            self.log(f"[sohbet] model cevap vermedi: {h.sinif}")
            return self._cevapla(kimlik, "Şu an cevap veremiyorum: model geçidine ulaşılamadı. Biraz sonra yeniden yazın.", False)
        cevap = (c.metin or "").strip()[:SOHBET_EN_COK_KARAKTER]
        return self._cevapla(kimlik, cevap or "Bu mesaja verecek bir cevabım yok; bir iş istiyorsanız işi açıkça yazın.", True)

    def _cevapla(self, kimlik: str, metin: str, oldu: bool) -> dict:
        self.sdb.mesaj_ekle("cevap:" + kimlik, "giden", "sonuc" if oldu else "hata", None, metin)
        return {"cevap": metin, "sonuc": "answered" if oldu else "failed"}

    # ------------------------------------------------------------------ komutlar
    def _kapidan_komut(self, kimlik: str, ad: str, gorev: str | None):
        return self.komut(kimlik, ad, gorev, "kapi")

    def komut(self, kimlik: str, ad: str, gorev: str | None, kaynak: str) -> tuple[bool, str]:
        """Komutu bir kez uygular (kapıdan, kalp atışından ya da yerelden gelsin). Sonucu, ana döngü komut
        kaydından olay olarak üretir; böylece komut satırından verilen komut da panelde görünür."""
        ek = {"tani": self._tani_komutu, "ekran_izin_ac": lambda _g: self._ekran_izin(True),
              "ekran_izin_kapat": lambda _g: self._ekran_izin(False)}
        ok, sonuc = komut_uygula(self._depo(), kimlik, ad, gorev, kaynak, ek=ek)
        self.log(f"[komut] {ad}{' ' + gorev if gorev else ''} ({kaynak}): {'uygulandı' if ok else 'reddedildi'}: {sonuc}")
        self._durum_bak.set()
        self._uyandir()
        return ok, sonuc

    # ------------------------------------------------------------------ ekran izleme
    def ekran_izni(self) -> bool:
        return self._depo().ofis_durumu(EKRAN_IZNI) == "1"

    def _ekran_izin(self, acik: bool) -> tuple[bool, str]:
        """`ekran_izin_ac` / `ekran_izin_kapat`: kalıcı işaret; servis yeniden başlasa da sürer. Kapatma akışı hemen durdurur."""
        depo = self._depo()
        onceki = depo.ofis_durumu(EKRAN_IZNI) == "1"
        depo.ofis_durumu_yaz(EKRAN_IZNI, "1" if acik else "0")
        if not acik:
            self.ekran.kapat()
        self._kalp_iste.set()          # panel yeni izni hemen görsün
        if acik == onceki:
            return True, "ekran izleme izni zaten " + ("açık" if acik else "kapalı")
        return True, "ekran izleme izni açıldı" if acik else "ekran izleme izni kapatıldı"

    def _ekran_geldi(self, ac: bool) -> None:
        """Kapıdan `{"t":"ekran","ac":bool}` (kapı okuyucu iş parçacığı: bloklamaz)."""
        if ac:
            self.ekran.ac()
        else:
            self.ekran.kapat()

    def _kare_gonder(self, kare: dict) -> bool:
        return self.kapi is not None and self.kapi.kare_gonder(kare)

    def _tani_komutu(self, _gorev) -> tuple[bool, str]:
        satirlar = self.tani_calistir()
        o = self.uretici.ekle(f"t:{int(time.time() * 1000)}", "tani", {"ozet": tani.ozet(satirlar)})
        self._canli(o)
        self._olay_acil.set()
        kotu = sum(1 for x in satirlar if x["hal"] == tani.KOTU)
        return True, f"tanı tamam: {len(satirlar)} denetim, {kotu} sorun"

    # ------------------------------------------------------------------ giden mesajlar (ana iş parçacığı)
    def _gonder(self, kanal: str, alici: str, metin: str, anahtar: str):
        if kanal == "panel":
            kimlik = str(uuid.uuid5(_AD_ALANI, anahtar))
            satir = self.cekirdek.depo.q1("SELECT task_id, kind FROM outbox WHERE key=?", anahtar)
            tur, gorev = (satir["kind"], satir["task_id"]) if satir else ("mesaj", None)
            # Önce kalıcı kuyruk (panel kapalıyken de kaybolmaz), sonra canlı yol (sekme açıksa anında görünür).
            self.sdb.mesaj_ekle(kimlik, "giden", tur, gorev, metin)
            if self.kapi is not None:
                self.kapi.soyle(kimlik, tur, gorev, metin)
            self._panel_uyan.set()
            return kimlik
        if kanal == "whatsapp":
            if self.kopru is None:
                raise _KanalKapali("WhatsApp bağlayıcısı kapalı; mesaj kuyrukta bekliyor")
            return self.kopru.gonder(alici, metin, anahtar)
        raise _KanalKapali(f"bu kanal için bağlayıcı yok: {kanal}")

    def _teslim_sorgula(self, anahtar: str):
        m = self.cekirdek.depo.q1("SELECT channel FROM outbox WHERE key=?", anahtar)
        if m and m["channel"] == "panel":
            return False   # panel yolu kimlikle tekilleşir: yeniden göndermek çift mesaj üretmez
        if m and m["channel"] == "whatsapp" and self.kopru is not None:
            return self.kopru.sorgula(anahtar)
        return None

    # ------------------------------------------------------------------ canlı görünüm
    def _canli(self, olay: dict, ek: dict | None = None) -> None:
        if self.kapi is not None:
            self.kapi.olay(olay["tur"], {"id": olay["id"], "zaman": int(olay["zaman"]), "gorev": olay.get("gorev"),
                                         "veri": {**olay["veri"], **(ek or {})}})

    def _kapi_degisti(self, bagli: bool) -> None:
        if not bagli:
            self.ekran.kapat()          # kapı kopunca izleme durur
        self._kalp_iste.set()
        self._durum_bak.set()
        self._uyandir()

    def _uyandir(self) -> None:
        self._durt.set()
        self._panel_uyan.set()

    # ------------------------------------------------------------------ ana döngü
    def tur(self) -> None:
        """Ana döngünün bir turu (testler doğrudan çağırır)."""
        t = time.time()
        if t >= self._outbox_sonra:
            bekleyen = self.cekirdek.depo.q1("SELECT COUNT(*) c FROM outbox WHERE state='kuyrukta'")["c"]
            if bekleyen:
                giden = self.cekirdek.outbox_gonder(self._gonder)
                # Gönderilemeyen kaldıysa (kapalı kanal) aralık açılır: her saniye yeniden denenmez.
                self._outbox_bekle = 0.0 if giden == bekleyen else min(30.0, max(1.0, self._outbox_bekle * 2))
                self._outbox_sonra = t + self._outbox_bekle
        if t - self._son_uzlasma >= 60.0:
            self._son_uzlasma = t
            for n in self.cekirdek.teslim_uzlastir(self._teslim_sorgula):
                self.log(f"[outbox] {n}")
        if t - self._son_denetim >= DENETIM_ARALIGI_SN:
            self._son_denetim = t
            try:
                for s in denetci.denetle(self.cekirdek.depo):
                    if s["hukum"] in (denetci.SUPHELI, denetci.TAKILDI, denetci.GECIKEN):
                        self.log(f"[denetim] {s['gorev']}: {denetci.HUKUM_ADI[s['hukum']]} "
                                 f"({', '.join(b['kod'] for b in s['bulgular'])})")
            except Exception as h:   # denetim işi durdurmaz
                self.log(f"[denetim] tur yapılamadı: {h!r}")
            # Tetikçi: denetimin hükmüne göre personeli yeniden harekete geçirir (kurallar ve sınırlar tetikci.py'de).
            try:
                for y in tetikci.calistir(self.cekirdek.depo, self.c_ayar):
                    self.log(f"[tetikçi] {y['gorev']}: {denetci.HUKUM_ADI[y['hukum']]} → {tetikci.EYLEM_ADI[y['eylem']]} "
                             f"({y['sira']}/{y['en_fazla']}): {tetikci.SONUC_ADI[y['sonuc']]}")
            except Exception as h:
                self.log(f"[tetikçi] tur yapılamadı: {h!r}")
        acil = False
        for o, ek in self.uretici.topla():
            self._canli(o, ek)
            # Komut sonucu ve bir işin durması/bitmesi bekletilmez; süren işin adımları toplu gider.
            if o["tur"] in ("komut", "tani") or (o["tur"] == "gorev" and o["veri"].get("durum") not in SUREN):
                acil = True
        if self.sdb.olay_tavani_uygula():
            self.log("[olay] panel uzun süredir yok: en eski ayrıntı olayları atıldı (görev durumları korunuyor)")
        if acil:
            self._olay_acil.set()
            self._panel_uyan.set()
        if self._durum_bak.is_set() or t - self._son_durum_bakisi >= 5.0:
            self._durum_bak.clear()
            self._son_durum_bakisi = t
            self._durum_degisti_mi()

    def _durum_degisti_mi(self) -> None:
        d = self.durum()
        imza = (d["kapi"], d["whatsapp"], d["masaustu"], d["personel"], d["model"], d["muhasebe"]["durum"], d["tetikci"],
                d["ekran_izni"])
        if imza != self._son_durum_imzasi:
            ilk = self._son_durum_imzasi is None
            self._son_durum_imzasi = imza
            if not ilk:
                self._kalp_iste.set()
                self._panel_uyan.set()
                if self.kapi is not None:
                    self.kapi.olay("durum", {"veri": d})

    def kopru_turu(self) -> int:
        """WhatsApp köprüsünden gelenleri kapıya verir. Dönen değer: işlenen mesaj sayısı."""
        if self.kopru is None:
            return 0
        n = 0
        for m in self.kopru.gelenleri_oku():
            self._kapi().gelen(m["msg_id"], m["sender"], m["text"], m["attachments"], channel="whatsapp")
            self.kopru.islendi(m)   # kapı kaydı yazdıktan sonra; arada ölünürse mesaj yeniden gelir, kapı tekilleştirir
            n += 1
        if n:
            self._uyandir()
        return n

    def _kopru_dongusu(self) -> None:
        while not self._dur.is_set():
            try:
                self.kopru_turu()
            except Exception as h:
                self.log(f"[köprü] gelen okunamadı: {h!r}")
                self._dur.wait(5)
            self._dur.wait(1.0)

    def _yurutucu_ucunu_ac(self) -> None:
        try:
            self.ysunucu.baslat()
        except OSError:   # kayıtlı port dolu: yenisi seçilir, yürütücü dosyadan okuyup oraya bağlanır
            self.ysunucu.baslat(("127.0.0.1", 0))
        kimlik_yaz(os.path.join(self.ayar.dizin, YURUTUCU_DOSYASI),
                   {"anahtar": self._yurutucu_anahtari.hex(), "port": self.ysunucu.adres[1]})
        self.log(f"[servis] masaüstü yürütücü ucu açık: 127.0.0.1:{self.ysunucu.adres[1]}")
        acik = self._depo().q1("SELECT COUNT(*) c FROM side_effects WHERE state NOT IN ('dogrulandi')")["c"]
        if acik:
            self.log("[servis] yarım kalmış kayıt niyeti var: masaüstü yürütücüsünün bağlanması bekleniyor (en çok 20 sn)")
            self.ysunucu.baglanti_bekle(sure=20.0)

    def calistir(self) -> None:
        self.cekirdek.tek_surec_kilidi()
        try:
            os.remove(self._kapat_dosyasi)   # önceki çalışmadan kalmış kapatma isteği geçersizdir
        except OSError:
            pass
        if self.ysunucu is not None:
            self._yurutucu_ucunu_ac()
        self.cekirdek.kurtar()
        self.log(f"[servis] kaos-ofis {SURUM} başlıyor: ofis {self.ayar.ofis[:8]}…, {len(self.cekirdek.araclar.araclar)} araç, "
                 f"eklentiler: {', '.join(self.eklentiler.yuklenen) or 'yok'}")
        try:
            # İş başlamadan bir tur: olay imleçleri yerine oturur (ilk kurulumda eski geçmiş taşınmaz, ama bundan
            # sonraki her adım olay olur), kapalıyken birikmiş giden mesajlar yola çıkar.
            self.tur()
        except Exception as h:
            self.log(f"[servis] açılış turu tamamlanamadı: {h!r}")
        if self.ayar.deneme_ofisi:
            self.log(f"[servis] DENEME OFİSİ (panelden işaretli): deneme aracı '{DENEME_ARACI}' "
                     f"{'yüklü' if DENEME_ARACI in self.eklentiler.yuklenen else 'YÜKLENEMEDİ'}, kural sürümü "
                     f"{self.c_ayar.kural_surumu or 'yok'}")
        if self._depo().ofis_durdu():
            self.log("[servis] DİKKAT: ofis durdurulmuş durumda; 'ofis_devam' komutu gelene kadar iş yapılmaz")
        if threading.current_thread() is threading.main_thread():
            for imza in (signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", None)):
                if imza is not None:
                    try:
                        signal.signal(imza, lambda *_a: self.durdur())
                    except (ValueError, OSError):
                        pass
        self.cekirdek.isciyi_baslat()
        if self.kapi is not None:
            self.kapi.baslat()
        self._is_parcaciklari = [threading.Thread(target=self._panel_dongusu, name="ofis-panel", daemon=True)]
        if self.kopru is not None:
            self._is_parcaciklari.append(threading.Thread(target=self._kopru_dongusu, name="ofis-kopru", daemon=True))
        for t in self._is_parcaciklari:
            t.start()
        try:
            while not self._dur.is_set():
                if os.path.exists(self._kapat_dosyasi):
                    self.log("[servis] kapatma isteği alındı")
                    break
                try:
                    self.tur()
                except Exception as h:   # ana döngü asla sessizce ölmez
                    self.log(f"[servis] ana döngü hatası: {h!r}")
                    self._dur.wait(5)
                self._durt.wait(1.0)
                self._durt.clear()
        finally:
            self.kapat()

    def durdur(self) -> None:
        self._dur.set()
        self._uyandir()

    def kapat(self) -> None:
        self._dur.set()
        self._uyandir()
        self.log("[servis] kapanıyor: süren araç çağrısının bitmesi bekleniyor")
        self.ekran.durdur()
        if self.kapi is not None:
            self.kapi.durdur()
        self.cekirdek.durdur()
        t = self.cekirdek._isci_thread
        if t is not None and t.is_alive():   # yarım yazma bırakmamak için süren çağrıya zaman tanınır
            t.join(float((self.ayar.diger or {}).get("kapanis_bekleme_sn", 60)))
        if self.ysunucu is not None and self.ysunucu.adres:
            self.ysunucu.durdur()
        for p in self._is_parcaciklari:   # panel/köprü turu yarıda kesilmez; ağ isteği sürüyorsa en çok birkaç saniye
            if p.is_alive() and p is not threading.current_thread():
                p.join(5.0)
        try:
            os.remove(self._kapat_dosyasi)
        except OSError:
            pass
        self.log("[servis] kapandı")
        self.cekirdek.kilidi_birak()   # en son: "kapat" komutu servisin bittiğini kilidin düşmesinden anlar

    def birak(self) -> None:
        """Veritabanı bağlantılarını kapatır. Servis nesnesi bundan sonra kullanılmaz (kapat()'tan sonra ya da
        hiç çalıştırılmamış bir nesne için çağrılır)."""
        with self._depo_kilidi:
            depolar = list(self._depolar)
            self._depolar.clear()
        for d in depolar + [self.uretici.depo, self.cekirdek.depo]:
            try:
                d.kapat()
            except Exception:
                pass
        try:
            self.sdb.kapat()
        except Exception:
            pass

    # ------------------------------------------------------------------ panel iş parçacığı
    def _olaylari_gonder(self) -> None:
        for _ in range(20):
            parti = self.sdb.bekleyen_olaylar(100)
            if not parti:
                break
            kimlikler = {o["id"] for o in parti}
            alinan, reddedilen = self.panel.olaylar([{**o, "zaman": int(o["zaman"])} for o in parti])
            biten = set(alinan) & kimlikler
            for r in reddedilen:
                # Reddedilen olay yeniden gönderilse de kabul edilmez: kuyruğu tıkamasın diye atılır, görünür kılınır.
                self.log(f"[panel] olay reddedildi, atıldı ({r.get('id')}): {r.get('neden')}")
                if str(r.get("id")) in kimlikler:
                    biten.add(str(r.get("id")))
            if len(alinan) + len(reddedilen) >= len(parti):
                biten = kimlikler   # hepsi cevaplandı (kimliği okunamadığı için eşleşmeyen ret dahil)
            self.sdb.olaylar_gitti(list(biten))
            if not biten:
                raise PanelHatasi(SUNUCU, "panel olayları kabul etmedi")
        self._olay_son = time.time()

    def panel_turu(self) -> None:
        """Bekleyen sohbet satırlarını ve olayları panele yollar; zamanı geldiyse kalp atışı atar."""
        for m in self.sdb.bekleyen_mesajlar(20):
            try:
                self.panel.mesaj(m["anahtar"], m["yon"], m["tur"], m["gorev"], m["metin"], m["zaman"])
            except PanelHatasi as h:
                if h.tur != ISTEK:
                    raise
                self.log(f"[panel] sohbet satırı reddedildi, atıldı ({m['anahtar']}): {h.aciklama}")
            self.sdb.mesaj_gitti(m["anahtar"])
        t = time.time()
        kalp_zamani = self._kalp_iste.is_set() or t - self._son_kalp >= float(self.ayar.kalp_sn)
        n = self.sdb.olay_sayisi()
        # Canlı görünüm kapıdan akar; panele kalıcı kayıt toplu gider (her adım için ayrı istek atılmaz).
        if n and (kalp_zamani or self._olay_acil.is_set() or n >= 50 or t - self._olay_son >= self._olay_araligi):
            self._olay_acil.clear()
            self._olaylari_gonder()
        if kalp_zamani:
            self._kalp_iste.clear()
            cevap = self.panel.kalp(SURUM, self.durum(), self.sayilar())
            self._son_kalp = time.time()
            for k in cevap.get("komutlar") or []:
                if isinstance(k, dict) and k.get("id") and k.get("ad"):
                    self.komut(str(k["id"]), str(k["ad"]), k.get("gorev") if isinstance(k.get("gorev"), str) else None, "kalp")
            askida = cevap.get("ofis_durumu") == "askida"
            if askida != self.askida:
                self.askida = askida
                self.log("[panel] ofis merkezden askıya alındı: model çağrıları reddedilir, kayıtlar korunur" if askida
                         else "[panel] ofisin askısı kaldırıldı")

    def panel_adimi(self) -> bool:
        """Panel turunu çalıştırır ve sonucunu servis durumuna işler. Tur sorunsuz bittiyse True."""
        try:
            self.panel_turu()
        except PanelHatasi as h:
            self.panel_durumu.update(son="hata", hata=h.tur, zaman=time.time())
            self._kalp_iste.set()
            if h.tur == IPTAL:
                self._iptal()
            self.log(f"[panel] {h.aciklama}")
            return False
        except Exception as h:
            self.panel_durumu.update(son="hata", hata="ic", zaman=time.time())
            self.log(f"[panel] beklenmeyen hata: {h!r}")
            return False
        if self.panel_durumu["son"] == "hata":
            self.log("[panel] bağlantı yeniden kuruldu")
        self.panel_durumu.update(son="hazir", hata="", zaman=time.time())
        self._selam_birak()
        return True

    def selam_acik(self) -> bool:
        a = self.ayar.masaustu_selam
        return bool(self.ayar.deneme_ofisi if a is None else a)

    def _selam_birak(self) -> None:
        """Servis açıldıktan sonraki ilk başarılı panel turunda bir kez: masaüstüne selam dosyası (selam.py)."""
        if self._selam_denendi:
            return
        self._selam_denendi = True
        if not self.selam_acik():
            return
        try:
            yol = selam.birak(self.ayar.ad or "", self.selam_klasoru)
            self.log(f"[selam] masaüstüne bırakıldı: {os.path.basename(yol)}")
        except selam.SelamHatasi as h:
            self.log(f"[selam] bırakılmadı: {h}")
        except Exception as h:   # selam asla servisi bozmaz
            self.log(f"[selam] beklenmeyen hata: {h!r}")

    def _panel_dongusu(self) -> None:
        hata = 0
        while not self._dur.is_set():
            hata = 0 if self.panel_adimi() else hata + 1
            # Sorun yokken 2 sn; sorun varken 10 sn'den 5 dakikaya açılan aralık. Kimlik reddinde hep 5 dakika.
            if not hata:
                self._panel_uyan.wait(2.0)
            elif self.panel_durumu["hata"] in (IPTAL, KIMLIK):
                self._dur.wait(300.0)
            else:
                self._dur.wait(min(300.0, 5.0 * 2 ** min(hata, 6)))   # arızalı panele dürtülse de arka arkaya yüklenilmez
            self._panel_uyan.clear()

    def _iptal(self) -> None:
        """Merkez bu cihazın kimliğini iptal etmiş (ya da ofis başka bir bilgisayarla eşleştirilmiş): gerçek iptal
        yok sayılmaz, ofis kalıcı olarak durdurulur. Kayıtlar yerinde kalır."""
        if self.iptal_edildi:
            return
        self.iptal_edildi = True
        depo = self._depo()
        if not depo.ofis_durdu():
            depo.ofis_durumu_yaz("durduruldu_sebep", "iptal")
        depo.ofis_durumu_yaz("iptal", "1")
        depo.ofis_durumu_yaz("durduruldu", "1")
        self._durum_bak.set()
        self.log("[servis] CİHAZ KİMLİĞİ MERKEZDEN İPTAL EDİLDİ: ofis durduruldu. Kayıtlar korunuyor; yeniden eşleştirme gerekli.")
