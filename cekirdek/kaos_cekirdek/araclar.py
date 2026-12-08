"""Araç katmanı (MIMARI.md bölüm 6).

Model serbest komut çalıştırmaz; yalnız burada tanımlı araçları çağırır. Her aracın yan etkisi
kodda bellidir. Yazma araçları niyet → mükerrer kontrolü → yürüt → geri oku sırasıyla çalışır.

Kaynak (uygulama) kilidi: Luca/ETA gibi tek oturumlu programlar "kaynak"tır. Aynı kaynağı kullanan
araçlar çalışmadan önce çekirdek (1) kaynağı bu görev adına kilitler, (2) programdaki etkin
firma/dönemin görevin hedefiyle aynı olduğunu doğrular, değilse seçtirir. Böylece araya giren başka
bir görev firmayı değiştirmiş olsa bile kayıt yanlış firmaya düşmez.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from typing import Any, Callable

from . import depo as D
from .model import Arac

OKUMA, YAZMA = "okuma", "yazma"


class AracHatasi(Exception):
    """Aracın kendi reddi ya da başarısızlığı; modele sebep olarak geri verilir."""


BELIRSIZ_MESAJ = ("Program 'kaydettim' dedi ama kayıt geri okunamadı. Bu kayıt yeniden YAZILMAYACAK: "
                  "çift kayıt riski var. Kalemi 6 (kaydı var, inceleme açık) yap ve yetkiliye bildir; "
                  "programdan elle kontrol edilmeli.")


class KaynakMesgul(AracHatasi):
    """Kaynak (Luca/ETA oturumu) şu an başka bir görevde."""


class MasaustuYok(AracHatasi):
    """Masaüstü yürütücüsüne ulaşılamıyor (kullanıcı oturumu kapalı ya da yürütücü çalışmıyor)."""


@dataclass
class Kaynak:
    """Tek oturumlu program. hedef = {"firma": ..., "donem": ...} gibi küçük bir sözlük."""
    ad: str
    hedef_oku: Callable[[], dict | None]
    hedef_sec: Callable[[dict], None]


@dataclass
class AracTanimi:
    ad: str
    aciklama: str
    sema: dict
    yan_etki: str  # okuma | yazma
    yurut: Callable[[dict], Any]
    # yalnız yazma araçları:
    anahtar: Callable[[dict], str] | None = None      # girdiden benzersiz mükerrer anahtarı
    ara: Callable[[dict], Any] | None = None           # programda aynı kayıt var mı? (varsa kaydı döndür)
    geri_oku: Callable[[dict, Any], Any] | None = None  # yazılan kaydı programdan okuyup kanıt döndür; yoksa None
    zaman_asimi: float = 120.0
    kaynak: str | None = None   # "luca" | "eta" ...: kilit + hedef doğrulaması uygulanır
    hedefsiz: bool = False      # kaynağı kullanır ama firma seçimi gerektirmez (ör. firma listesi)

    def model_araci(self) -> Arac:
        sema = json.loads(json.dumps(self.sema))
        sema.setdefault("type", "object")
        sema.setdefault("properties", {})
        sema["properties"]["kalem"] = {"type": "string", "description": "Bu çağrının ait olduğu kalem kimliği"}
        req = set(sema.get("required", []))
        req.add("kalem")
        sema["required"] = sorted(req)
        return Arac(self.ad, self.aciklama + (" [YAZMA: programa kayıt yapar]" if self.yan_etki == YAZMA else ""), sema)

    def dogrula(self) -> None:
        if self.yan_etki == YAZMA and not (self.anahtar and self.ara and self.geri_oku):
            raise ValueError(f"{self.ad}: yazma aracı anahtar, ara ve geri_oku tanımlamak zorunda")


class AracKaydi:
    def __init__(self, araclar: list[AracTanimi] | None = None, kaynaklar: list[Kaynak] | None = None):
        self.araclar: dict[str, AracTanimi] = {}
        self.kaynaklar: dict[str, Kaynak] = {k.ad: k for k in (kaynaklar or [])}
        for a in araclar or []:
            self.ekle(a)

    def ekle(self, a: AracTanimi) -> None:
        a.dogrula()
        self.araclar[a.ad] = a

    def get(self, ad: str) -> AracTanimi | None:
        return self.araclar.get(ad)


def _js(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def sureli(fn: Callable[[], Any], saniye: float) -> Any:
    """Aracı zaman aşımıyla çalıştır. Takılan bir Luca/ETA çağrısı işçiyi sonsuza kadar kilitlemez.
    Süre dolarsa çağrı arka planda bırakılır ve AracHatasi verilir; yazma aracında niyet açık kalır,
    bir sonraki denemede önce program okunur (çift kayıt olmaz)."""
    kutu: dict = {}

    def calis():
        try:
            kutu["sonuc"] = fn()
        except BaseException as h:  # çökme taklidi dahil, çağırana aynen aktarılır
            kutu["hata"] = h

    t = threading.Thread(target=calis, daemon=True)
    t.start()
    t.join(saniye)
    if t.is_alive():
        raise AracHatasi(f"araç {int(saniye)} sn içinde cevap vermedi (zaman aşımı)")
    if "hata" in kutu:
        raise kutu["hata"]
    return kutu.get("sonuc")


def yazma_yurut(depo: D.Depo, tid: str, kalem: str, a: AracTanimi, girdi: dict, on_ek: str = "") -> dict:
    """Niyet → mükerrer kontrolü → yürüt → geri oku. Her geçiş diske yazılır.

    Çökme anında açık kalan niyet, `uzlastir` ile programdan okunarak kapatılır; düğmeye
    körlemesine ikinci kez basılmaz. `on_ek` hedef firmayı anahtara katar: aynı belge numarası
    iki ayrı firmada birbirine karışmaz.
    """
    assert a.anahtar and a.ara and a.geri_oku
    anahtar = f"{a.ad}:{on_ek}{a.anahtar(girdi)}"
    satir = depo.q1("SELECT * FROM side_effects WHERE key=?", anahtar)
    if satir and satir["state"] == "dogrulandi":
        _kapat(depo, anahtar, kalem, tid, json.loads(satir["result"] or "null"), "dogrulandi")
        return {"durum": "zaten_kayitli", "kanit": json.loads(satir["result"] or "null")}
    if satir is None:
        depo.x("INSERT INTO side_effects(key,task_id,item_id,tool,input,state,updated_at) VALUES(?,?,?,?,?,?,?)",
               anahtar, tid, kalem, a.ad, _js(girdi), "niyet", D.simdi())
    else:
        # Açık niyet var (önceki deneme yarıda kaldı): önce gerçek programa bak.
        sonuc = uzlastir_bir(depo, a, anahtar, girdi)
        if sonuc is not None:
            return sonuc
    mevcut = a.ara(girdi)
    if mevcut is not None:
        kanit = a.geri_oku(girdi, mevcut)
        if kanit is not None:
            _kapat(depo, anahtar, kalem, tid, kanit, "dogrulandi")
            return {"durum": "zaten_kayitli", "kanit": kanit}
    depo.x("UPDATE side_effects SET state='yurutuluyor', updated_at=? WHERE key=?", D.simdi(), anahtar)
    sonuc = sureli(lambda: a.yurut(girdi), a.zaman_asimi)
    depo.x("UPDATE side_effects SET state='yurutuldu', result=?, updated_at=? WHERE key=?",
           _js(sonuc), D.simdi(), anahtar)
    kanit = a.geri_oku(girdi, sonuc)
    if kanit is None:
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise AracHatasi(BELIRSIZ_MESAJ)
    _kapat(depo, anahtar, kalem, tid, kanit, "dogrulandi")
    return {"durum": "kaydedildi_ve_dogrulandi", "kanit": kanit}


def _kapat(depo: D.Depo, anahtar: str, kalem: str, tid: str, kanit: Any, durum: str) -> None:
    with depo.islem():
        depo.x("UPDATE side_effects SET state=?, result=?, item_id=COALESCE(item_id, ?), updated_at=? WHERE key=?",
               durum, _js(kanit), kalem, D.simdi(), anahtar)
        depo.x("UPDATE task_items SET evidence=?, updated_at=? WHERE task_id=? AND item_id=?",
               _js({"yazma": anahtar, "kanit": kanit}), D.simdi(), tid, kalem)
        # Programdan doğrulanmış yazma, araştırılacak/uygulanacak kalemi kendiliğinden tamamlar;
        # model bunun için ayrı tur harcamaz (gerekirse sınıfı geri alabilir).
        depo.x("UPDATE task_items SET klass=?, basis=COALESCE(basis, 'programdan geri okundu') "
               "WHERE task_id=? AND item_id=? AND kind='yazma' AND klass IN (1,2)", D.TAMAM, tid, kalem)


def uzlastir_bir(depo: D.Depo, a: AracTanimi, anahtar: str, girdi: dict) -> dict | None:
    """Açık niyeti programdan okuyarak kapat. Programda kayıt varsa doğrulanmış sayılır; yoksa
    niyet 'niyet' durumuna döner ve normal akış yazmayı yeniden dener (çift kayıt riski yok,
    çünkü programda kayıt olmadığı az önce görüldü)."""
    satir = depo.q1("SELECT * FROM side_effects WHERE key=?", anahtar)
    mevcut = a.ara(girdi)
    if mevcut is not None:
        kanit = a.geri_oku(girdi, mevcut)
        if kanit is not None:
            _kapat(depo, anahtar, satir["item_id"], satir["task_id"], kanit, "dogrulandi")
            return {"durum": "uzlastirildi_kayit_var", "kanit": kanit}
    if satir["state"] in ("yurutuldu", "belirsiz"):
        # Program bir kez "kaydettim" demişti ama kayıt bulunamıyor: körlemesine ikinci kez yazılmaz.
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise AracHatasi(BELIRSIZ_MESAJ)
    depo.x("UPDATE side_effects SET state='niyet', updated_at=? WHERE key=?", D.simdi(), anahtar)
    return None


def acik_niyetleri_uzlastir(depo: D.Depo, kayit: AracKaydi) -> list[str]:
    """Servis açılışında: yarıda kalmış her yazma niyetini programdan okuyarak kapatır.

    Kaynağa bağlı araçta önce niyetin ait olduğu görevin hedef firması seçilir; yanlış firmada
    arayıp "kayıt yok" demek çift kayda yol açardı. Hedef seçilemezse ya da masaüstü yoksa niyet
    açık bırakılır: yazma aracı bir sonraki çağrıda yine önce programı okur.
    """
    notlar = []
    for s in depo.q("SELECT * FROM side_effects WHERE state IN ('niyet','yurutuluyor','yurutuldu','belirsiz')"):
        a = kayit.get(s["tool"])
        if not a:
            notlar.append(f"{s['key']}: araç artık yok, elle bakılmalı")
            continue
        try:
            if a.kaynak and not a.hedefsiz and a.kaynak in kayit.kaynaklar:
                g = depo.gorev(s["task_id"])
                hedef = json.loads(g["target"]) if g and g["target"] else None
                if not hedef:
                    notlar.append(f"{s['key']}: görevin hedefi yok, açık bırakıldı")
                    continue
                k = kayit.kaynaklar[a.kaynak]
                if k.hedef_oku() != hedef:
                    k.hedef_sec(hedef)
                if k.hedef_oku() != hedef:
                    notlar.append(f"{s['key']}: hedef firma seçilemedi, açık bırakıldı")
                    continue
            r = uzlastir_bir(depo, a, s["key"], json.loads(s["input"]))
        except AracHatasi as h:
            notlar.append(f"{s['key']}: kapatılamadı, elle bakılmalı ({str(h)[:80]})")
            continue
        notlar.append(f"{s['key']}: {'kayıt bulundu, doğrulandı' if r else 'kayıt yok, yeniden denenecek'}")
    return notlar
