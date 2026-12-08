"""Kurulumun kendini sınaması: ağ, anahtar ve muhasebe programı gerektirmez (python -m kaos_ofis deneme).

Geçici bir klasörde gerçek çekirdeği, gerçek eklenti yükleyiciyi ve deneme defterini çalıştırır; model yerine
önceden yazılmış bir senaryo konuşur. Kanıtladığı şey: bu bilgisayarda Python, SQLite, çekirdek döngüsü, yazma
düzeni (niyet → mükerrer kontrolü → yürüt → geri oku), acil durdurma, kimlik koruması ve olay üretimi çalışıyor.

KANITLAMADIĞI şey: gerçek model, merkez (panel/kapı/model geçidi), WhatsApp köprüsü ve Luca/ETA. Onlar `tani`
komutu ve gerçek bir işle ayrıca sınanır.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile

from kaos_cekirdek import Ayar, Cekirdek, ModelKatmani, SahteModel, komut_uygula
from kaos_cekirdek import depo as D
from kaos_cekirdek.model import Cevap, cagri

from . import eklenti
from .olaylar import OlayUretici
from .servis_depo import ServisDepo
from .sifre import kimlik_oku, kimlik_yaz

FIRMA, DONEM = "ORNEK-A", "2026"
YETKILI = "panel"
EKLENTI_DIZINI = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eklentiler")


class _Senaryo:
    """Modelin yerine geçer: her görevin ilk turunda fişi kaydettirir, ikinci turunda işi kapatır."""

    def __init__(self):
        self.belge = ""
        self.tutar = 0.0
        self.tur: dict[str, int] = {}

    def __call__(self, istek):
        if istek.profil == "siniflandirma":
            return Cevap(cagrilar=[cagri("sinif", tur="is")])
        gorev = str(istek.etiket.get("gorev"))
        self.tur[gorev] = self.tur.get(gorev, 0) + 1
        if self.tur[gorev] == 1:
            return Cevap(cagrilar=[
                cagri("hedef_belirle", firma=FIRMA, donem=DONEM),
                cagri("kalem_ekle", kalem="f1", baslik="Deneme faturası", tur="yazma"),
                cagri("deneme_fis_kaydet", kalem="f1", belge_no=self.belge, tarih=f"{DONEM}-01-15", aciklama="kendini sınama",
                      hesap="770", karsi_hesap="320", tutar=self.tutar)])
        return Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaynak belge"),
                               cagri("bitir", ozet="Deneme kaydı yapıldı ve defterden doğrulandı.")])


def calistir(yaz=print, dizin: str | None = None) -> bool:
    """Bütün denetimleri çalıştırır. Hepsi geçtiyse True. `dizin` verilmezse geçici klasör kullanılır ve silinir."""
    gecici = dizin is None
    dizin = dizin or tempfile.mkdtemp(prefix="kaos-deneme-")
    sonuc: list[tuple[bool, str]] = []

    def denet(ad: str, kosul: bool, ayrinti: str = "") -> bool:
        sonuc.append((bool(kosul), ad))
        yaz(f"{'[ tamam ]' if kosul else '[ SORUN ]'} {ad}" + (f"  ({ayrinti})" if ayrinti and not kosul else ""))
        return bool(kosul)

    try:
        _sina(dizin, denet)
    except Exception as h:   # beklenmeyen hata da bir sonuçtur; yutulmaz
        denet("sınama beklenmeyen bir hatayla durdu", False, f"{type(h).__name__}: {h}")
    finally:
        if gecici:
            shutil.rmtree(dizin, ignore_errors=True)
    kotu = sum(1 for ok, _ in sonuc if not ok)
    yaz(f"\n{len(sonuc)} denetim: {kotu} sorun." + ("" if kotu else " Yerel zincir çalışıyor.")
        + "\nBu sınama gerçek modeli, merkezi, WhatsApp'ı ve muhasebe programını KAPSAMAZ.")
    return kotu == 0


def _sina(dizin: str, denet) -> None:
    calisma = os.path.join(dizin, "calisma")
    os.makedirs(calisma, exist_ok=True)
    ayar = Ayar(office_id="deneme-ofis", yetkililer={YETKILI}, calisma_klasoru=calisma, program="deneme_defteri")
    sessiz = lambda _m: None  # noqa: E731

    # 1. eklentiler sözleşmeye uyuyor ve yükleniyor
    ortam = {"ayar": ayar, "veri_dizini": dizin, "calisma_klasoru": calisma, "log": sessiz}
    ek = eklenti.yukle({"sistem": {}, "deneme_defteri": {}}, [EKLENTI_DIZINI], ortam, sessiz)
    if not denet("eklentiler yüklendi (sistem, deneme_defteri)", ek.yuklenen == ["sistem", "deneme_defteri"] and not ek.hatalar,
                 "; ".join(ek.hatalar)):
        return
    kayit = ek.kayit()
    fis_ara = kayit.araclar["deneme_fis_kaydet"].ara
    kaynak = kayit.kaynaklar["deneme_defteri"]

    senaryo = _Senaryo()
    model = ModelKatmani({"muhakeme": [SahteModel(senaryo, "senaryo")], "siniflandirma": [SahteModel(senaryo, "senaryo")]})
    db = os.path.join(dizin, "is.db")
    c = Cekirdek(db, ayar, model, kayit, log=sessiz)
    c.tek_surec_kilidi()
    c.kurtar()

    def is_ver(kimlik: str, belge: str, tutar: float) -> str:
        senaryo.belge, senaryo.tutar = belge, tutar
        return c.kapi.gelen(kimlik, YETKILI, f"{belge} numaralı faturayı işle", channel="panel")["gorev"]

    def bitene_kadar(tid: str) -> str:
        isci = c.isci()
        for _ in range(10):
            if c.depo.gorev(tid)["status"] in D.KAPALI or isci.bir_kez() is None:
                break
        return c.depo.gorev(tid)["status"]

    def kayit_sayisi() -> int:
        kaynak.hedef_sec({"firma": FIRMA, "donem": DONEM})
        return len(kayit.araclar["deneme_fis_listesi"].yurut({})["fisler"])

    # 2. iş baştan sona: kabul → model turu → yazma → geri okuma → sonuç
    tid = is_ver("deneme-1", "DNM-0001", 1200.50)
    denet("iş kabul edildi ve görev açıldı", bool(tid) and c.depo.gorev(tid)["status"] == D.ACCEPTED)
    durum = bitene_kadar(tid)
    denet("iş kendi kendine tamamlandı", durum == D.COMPLETED, f"durum: {durum}; not: {c.depo.gorev(tid)['last_note']}")
    k = fis_ara({"belge_no": "DNM-0001"})
    denet("kayıt deftere yazıldı ve geri okundu", bool(k) and k["tutar"] == "1200.50" and k["hesap"] == "770", str(k))
    niyet = c.depo.q1("SELECT state FROM side_effects WHERE task_id=?", tid)
    denet("yazma niyeti 'doğrulandı' olarak kapandı", bool(niyet) and niyet["state"] == "dogrulandi", str(niyet and niyet["state"]))
    turler = [m["kind"] for m in c.depo.q("SELECT kind FROM outbox WHERE task_id=? ORDER BY created_at, rowid", tid)]
    denet("yetkiliye kabul ve sonuç mesajı kuyruğa girdi", turler[:1] == ["kabul"] and len(turler) == 2, str(turler))

    # 3. aynı belge ikinci kez gelirse çift kayıt olmaz
    tid2 = is_ver("deneme-2", "DNM-0001", 1200.50)
    durum = bitene_kadar(tid2)
    denet("aynı belge ikinci kez yazılmadı (mükerrer koruması)", durum == D.COMPLETED and kayit_sayisi() == 1,
          f"durum: {durum}, kayıt sayısı: {kayit_sayisi()}")

    # 4. acil durdurma: durdurulan ofis iş almaz, devamda sürdürür
    komut_uygula(c.depo, "deneme-durdur", "ofis_durdur", kaynak="yerel")
    tid3 = is_ver("deneme-3", "DNM-0002", 80.0)
    c.isci().bir_kez()
    denet("durdurulan ofis programa yazmadı", c.depo.gorev(tid3)["status"] == D.ACCEPTED and kayit_sayisi() == 1)
    komut_uygula(c.depo, "deneme-devam", "ofis_devam", kaynak="yerel")
    durum = bitene_kadar(tid3)
    denet("devam komutundan sonra iş tamamlandı", durum == D.COMPLETED and kayit_sayisi() == 2, f"durum: {durum}")

    # 5. yeniden başlatma: açık kayıt niyeti kalmamış, görevler yerinde
    c2 = Cekirdek(db, ayar, model, kayit, log=sessiz)
    notlar = c2.kurtar()
    denet("yeniden başlatmada yarım iş yok, kayıtlar yerinde",
          not notlar and c2.depo.q1("SELECT COUNT(*) c FROM tasks WHERE status=?", D.COMPLETED)["c"] == 3, str(notlar))

    # 6. kimlik dosyası korunarak yazılıp okunuyor
    yol = os.path.join(dizin, "kimlik-deneme.bin")
    korumali = kimlik_yaz(yol, {"deneme": "değer-çğış"})
    with open(yol, "rb") as f:
        ham = f.read()
    acik_degil = "değer-çğış".encode("utf-8") not in ham
    denet("kimlik dosyası yazılıp okunuyor" + (" (Windows korumasıyla)" if korumali else " (bu sistemde koruma yok)"),
          kimlik_oku(yol) == {"deneme": "değer-çğış"} and (acik_degil or not korumali))

    # 7. merkeze gidecek olaylar üretiliyor ve içerik taşımıyor
    sdb = ServisDepo(os.path.join(dizin, "servis.db"))
    uretici = OlayUretici(db, sdb)
    uretici.topla()                      # ilk çağrı: yalnız güncel görev özetleri
    tid4 = is_ver("deneme-4", "DNM-0003", 15.25)
    bitene_kadar(tid4)
    olaylar = [o for o, _ in uretici.topla()]
    turler = {o["tur"] for o in olaylar}
    denet("adım, kullanım ve görev olayları üretildi", {"adim", "kullanim", "gorev"} <= turler, str(sorted(turler)))
    ham = json.dumps(sdb.bekleyen_olaylar(1000), ensure_ascii=False)
    sizinti = [x for x in ("DNM-000", FIRMA, "Örnek A", "15.25", "1200.5", "faturayı işle", "kendini sınama") if x in ham]
    denet("olaylarda belge no, firma, tutar ya da mesaj metni yok", not sizinti, f"bulunan: {sizinti}")
    sdb.kapat()
