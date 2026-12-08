"""Araç katmanı (MIMARI.md bölüm 6).

Model serbest komut çalıştırmaz; yalnız burada tanımlı araçları çağırır. Her aracın yan etkisi
kodda bellidir. Yazma araçları niyet → mükerrer kontrolü → yürüt → geri oku sırasıyla çalışır.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable

from . import depo as D
from .model import Arac

OKUMA, YAZMA = "okuma", "yazma"


class AracHatasi(Exception):
    """Aracın kendi reddi ya da başarısızlığı; modele sebep olarak geri verilir."""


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
    def __init__(self, araclar: list[AracTanimi] | None = None):
        self.araclar: dict[str, AracTanimi] = {}
        for a in araclar or []:
            self.ekle(a)

    def ekle(self, a: AracTanimi) -> None:
        a.dogrula()
        self.araclar[a.ad] = a

    def get(self, ad: str) -> AracTanimi | None:
        return self.araclar.get(ad)


def _js(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def yazma_yurut(depo: D.Depo, tid: str, kalem: str, a: AracTanimi, girdi: dict) -> dict:
    """Niyet → mükerrer kontrolü → yürüt → geri oku. Her geçiş diske yazılır.

    Çökme anında açık kalan niyet, `uzlastir` ile programdan okunarak kapatılır; düğmeye
    körlemesine ikinci kez basılmaz.
    """
    assert a.anahtar and a.ara and a.geri_oku
    anahtar = f"{a.ad}:{a.anahtar(girdi)}"
    satir = depo.q1("SELECT * FROM side_effects WHERE key=?", anahtar)
    if satir and satir["state"] == "dogrulandi":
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
    sonuc = a.yurut(girdi)
    depo.x("UPDATE side_effects SET state='yurutuldu', result=?, updated_at=? WHERE key=?",
           _js(sonuc), D.simdi(), anahtar)
    kanit = a.geri_oku(girdi, sonuc)
    if kanit is None:
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise AracHatasi("Kayıt yapıldı denildi ama programdan geri okunamadı. Tekrar yazma; önce programdan kontrol et.")
    _kapat(depo, anahtar, kalem, tid, kanit, "dogrulandi")
    return {"durum": "kaydedildi_ve_dogrulandi", "kanit": kanit}


def _kapat(depo: D.Depo, anahtar: str, kalem: str, tid: str, kanit: Any, durum: str) -> None:
    with depo.islem():
        depo.x("UPDATE side_effects SET state=?, result=?, item_id=COALESCE(item_id, ?), updated_at=? WHERE key=?",
               durum, _js(kanit), kalem, D.simdi(), anahtar)
        depo.x("UPDATE task_items SET evidence=?, updated_at=? WHERE task_id=? AND item_id=?",
               _js({"yazma": anahtar, "kanit": kanit}), D.simdi(), tid, kalem)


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
    depo.x("UPDATE side_effects SET state='niyet', updated_at=? WHERE key=?", D.simdi(), anahtar)
    return None


def acik_niyetleri_uzlastir(depo: D.Depo, kayit: AracKaydi) -> list[str]:
    """Servis açılışında: yarıda kalmış her yazma niyetini programdan okuyarak kapatır."""
    notlar = []
    for s in depo.q("SELECT * FROM side_effects WHERE state IN ('niyet','yurutuluyor','yurutuldu','belirsiz')"):
        a = kayit.get(s["tool"])
        if not a:
            notlar.append(f"{s['key']}: araç artık yok, elle bakılmalı")
            continue
        r = uzlastir_bir(depo, a, s["key"], json.loads(s["input"]))
        notlar.append(f"{s['key']}: {'kayıt bulundu, doğrulandı' if r else 'kayıt yok, yeniden denenecek'}")
    return notlar
