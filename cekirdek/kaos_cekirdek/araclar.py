"""Araç katmanı (MIMARI.md bölüm 6).

Model serbest komut çalıştırmaz; yalnız burada tanımlı araçları çağırır. Her aracın yan etkisi
kodda bellidir. Yazma araçları niyet → mükerrer kontrolü → yürüt → geri oku sırasıyla çalışır.

Kaynak (uygulama) kilidi: Luca/ETA gibi tek oturumlu programlar "kaynak"tır. Aynı kaynağı kullanan
araçlar çalışmadan önce çekirdek (1) kaynağı bu görev adına kilitler, (2) programdaki etkin
firma/dönemin görevin hedefiyle aynı olduğunu doğrular, değilse seçtirir. Böylece araya giren başka
bir görev firmayı değiştirmiş olsa bile kayıt yanlış firmaya düşmez.
"""
from __future__ import annotations

import re
import contextvars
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


# Araç sonucunun beş hâli (mimari/ARAC-SOZLESMESI.md). Araç değer döndürürse "completed";
# diğer dört hâli aşağıdaki istisnalarla bildirir.
TAMAMLANDI, SURUYOR, TEKRAR_DENENEBILIR, ENGELLENDI, BELIRSIZ = (
    "completed", "in_progress", "retryable_error", "blocked", "outcome_unknown")


class Suruyor(AracHatasi):
    """in_progress: işlem başladı, bitmedi (numaralama, gönderim, kabul bekleme). Hata değildir.

    islem: aracın bu işlemi sonradan tanıyacağı kimlik. ilerleme: ölçülebilen durum ("12/40").
    gozlem: son görülen şey (ekran/durum metni). sonra_sn: bir sonraki yoklama ne zaman."""

    def __init__(self, islem: str, ilerleme: str = "", gozlem: str = "", sonra_sn: float = 30.0):
        super().__init__(f"işlem sürüyor: {ilerleme or gozlem or islem}")
        self.islem, self.ilerleme, self.gozlem, self.sonra_sn = str(islem), str(ilerleme), str(gozlem), float(sonra_sn)


class TekrarDenenebilir(AracHatasi):
    """retryable_error: araç HİÇBİR ŞEY yazmadı ve aynı çağrı biraz sonra yeniden denenebilir."""

    def __init__(self, mesaj: str, sonra_sn: float = 30.0):
        super().__init__(mesaj)
        self.sonra_sn = float(sonra_sn)


class Engellendi(AracHatasi):
    """blocked: araç işlemi yapmadı ve aynı girdiyle yapamaz (ret, eksik yetki, kimlik/dönem uyuşmazlığı)."""


class SonucBelirsiz(AracHatasi):
    """outcome_unknown: yazma yapılmış olabilir, doğrulanamadı. Kendiliğinden yeniden yazılmaz."""


class ZamanAsimi(AracHatasi):
    """Araç süresinde cevap vermedi; arka planda hâlâ çalışıyor olabilir."""


class KaynakMesgul(TekrarDenenebilir):
    """Kaynak (Luca/ETA oturumu) şu an başka bir görevde."""


class MasaustuYok(AracHatasi):
    """Masaüstü yürütücüsüne ulaşılamıyor (kullanıcı oturumu kapalı ya da yürütücü çalışmıyor)."""


class SahiplikKaybi(Exception):
    """Bu işçinin görev ya da kaynak kilidi artık başkasında. AracHatasi DEĞİL: işçi görevi hemen bırakır,
    hiçbir şey yazmaz, durumu değiştirmez."""


def sema_uydur(sema: dict, deger):
    """Modelin metin olarak yolladığı sayı ve mantık değerlerini şemadaki türe çevirir ("5" -> 5).
    Yalnız kayıpsız ve tek anlamlı çevrimler yapılır; çevrilemeyen değer olduğu gibi kalır ve
    `sema_hatasi` onu reddeder. Bazı modeller (Workers AI'daki Llama) araç girdisinde tam sayıyı
    metin olarak verir; çevrilmezse aynı çağrıyı yineleyip işi "takıldı"ya düşürür."""
    t = sema.get("type")
    if isinstance(deger, str):
        m = deger.strip()
        if t == "integer" and re.fullmatch(r"-?\d{1,15}", m):
            return int(m)
        if t == "number" and re.fullmatch(r"-?\d{1,15}(\.\d{1,10})?", m):
            return float(m) if "." in m else int(m)
        if t == "boolean" and m in ("true", "false"):
            return m == "true"
        return deger
    if isinstance(deger, dict) and isinstance(sema.get("properties"), dict):
        return {k: (sema_uydur(sema["properties"][k], v) if k in sema["properties"] and v is not None else v)
                for k, v in deger.items()}
    if isinstance(deger, list) and isinstance(sema.get("items"), dict):
        return [sema_uydur(sema["items"], v) for v in deger]
    return deger


def sema_hatasi(sema: dict, deger, yol: str = "") -> str | None:
    """Araç girdisini şemaya göre denetler (JSON Schema'nın kullandığımız alt kümesi: type, required,
    properties, enum, minimum, maximum, items). Uymuyorsa ilk hatayı döndürür; araç çalıştırılmaz."""
    t = sema.get("type")
    ad = yol or "girdi"
    tipler = {"object": dict, "array": list, "string": str, "boolean": bool}
    if t in tipler and not isinstance(deger, tipler[t]):
        return f"{ad}: {t} olmalı"
    if t == "integer" and (isinstance(deger, bool) or not isinstance(deger, int)):
        return f"{ad}: tam sayı olmalı"
    if t == "number" and (isinstance(deger, bool) or not isinstance(deger, (int, float))):
        return f"{ad}: sayı olmalı"
    if "enum" in sema and deger not in sema["enum"]:
        return f"{ad}: şunlardan biri olmalı: {sema['enum']}"
    if isinstance(deger, (int, float)) and not isinstance(deger, bool):
        if "minimum" in sema and deger < sema["minimum"]:
            return f"{ad}: en az {sema['minimum']} olmalı"
        if "maximum" in sema and deger > sema["maximum"]:
            return f"{ad}: en fazla {sema['maximum']} olmalı"
    if isinstance(deger, dict):
        for r in sema.get("required", []):
            if r not in deger or deger[r] is None:
                return f"{(yol + '.') if yol else ''}{r}: zorunlu"
        for k, alt in (sema.get("properties") or {}).items():
            if k in deger and deger[k] is not None:
                h = sema_hatasi(alt, deger[k], f"{(yol + '.') if yol else ''}{k}")
                if h:
                    return h
    if isinstance(deger, list) and isinstance(sema.get("items"), dict):
        for i, v in enumerate(deger):
            h = sema_hatasi(sema["items"], v, f"{ad}[{i}]")
            if h:
                return h
    return None


@dataclass
class Kaynak:
    """Tek oturumlu program. hedef = {"firma": ..., "donem": ...} gibi küçük bir sözlük."""
    ad: str
    hedef_oku: Callable[[], dict | None]   # programdan CANLI okunur (önbellek/liste önseçimi değil)
    hedef_sec: Callable[[dict], None]
    # Görevin hedefi ile programdan okunan aynı firma/dönem mi? Verilmezse: hedefteki her alan okunanda
    # aynı değerle bulunmalı (okunan fazladan modül/ekran alanı taşıyabilir). Kısa ad ↔ resmî unvan gibi
    # doğrulanmış eşlemeler burada çözülür.
    esit: Callable[[dict | None, dict], bool] | None = None
    masaustu: bool = False   # hedef_oku / hedef_sec kullanıcının açık oturumunda mı çalışmalı

    def uyuyor(self, hedef: dict) -> bool:
        okunan = self.hedef_oku()
        if self.esit:
            return bool(self.esit(okunan, hedef))
        return bool(okunan) and all(okunan.get(k) == v for k, v in hedef.items())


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
    # uzun süren işlemler (araç Suruyor fırlatır):
    izle: Callable[[dict, str], Any] | None = None  # (girdi, islem) → bittiyse sonuç; bitmediyse yine Suruyor
    surec_tavani_sn: float = 3600.0  # işlem bu kadar sürede bitmezse görev görünür şekilde durur
    # Yarıda kalan yazma (program cevap vermeden süreç öldü) programda bulunamazsa yeniden yazılsın mı?
    # Eşzamanlı masaüstü kaydında evet. Geri alınamayan gönderimde (berat, bildirim) hayır: belirsiz kalır.
    yeniden_denenebilir: bool = True
    # Kullanıcının açık Windows oturumuna (masaüstü, kullanıcı profili) dokunan araç. Servis ayrı oturumda
    # çalışıyorsa bu araç masaüstü yürütücüye gönderilir (yurutucu.py); yürütücü yoksa MasaustuYok.
    masaustu: bool = False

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

    # Çağrı bağlamı (görev, kilit nesli: yurutucu.cagri_baglami) yeni iş parçacığına açıkça taşınır;
    # taşınmazsa masaüstü yürütücüye giden yazma komutu nesilsiz gider ve çit denetimi işlemez.
    t = threading.Thread(target=contextvars.copy_context().run, args=(calis,), daemon=True)
    t.start()
    t.join(saniye)
    if t.is_alive():
        raise ZamanAsimi(f"araç {int(saniye)} sn içinde cevap vermedi (zaman aşımı)")
    if "hata" in kutu:
        raise kutu["hata"]
    return kutu.get("sonuc")


def yazma_yurut(depo: D.Depo, tid: str, kalem: str, a: AracTanimi, girdi: dict, on_ek: str = "",
                yazmadan_once: Callable[[], None] | None = None) -> dict:
    """Niyet → mükerrer kontrolü → yürüt → geri oku. Her geçiş diske yazılır.

    Çökme anında açık kalan niyet, `uzlastir` ile programdan okunarak kapatılır; düğmeye
    körlemesine ikinci kez basılmaz. `on_ek` hedef firmayı anahtara katar: aynı belge numarası
    iki ayrı firmada birbirine karışmaz. `yazmadan_once` düğmeye basılmadan hemen önce çağrılır:
    kilit artık bu işçide değilse SahiplikKaybi fırlatır ve hiçbir şey yazılmaz.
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
    if yazmadan_once:
        yazmadan_once()
    depo.x("UPDATE side_effects SET state='yurutuluyor', updated_at=? WHERE key=?", D.simdi(), anahtar)
    try:
        sonuc = sureli(lambda: a.yurut(girdi), a.zaman_asimi)
    except Suruyor as s:
        depo.x("UPDATE side_effects SET state='suruyor', result=?, updated_at=? WHERE key=?",
               _js({"islem": s.islem}), D.simdi(), anahtar)
        raise
    except (ZamanAsimi, SonucBelirsiz):
        # Süresinde dönmeyen çağrı arka planda hâlâ yazıyor olabilir: bu kayıt yeniden yazılmaz.
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise SonucBelirsiz(BELIRSIZ_MESAJ)
    except AracHatasi:
        # Araç açıkça "yapmadım" dedi (ret ya da yeniden denenebilir hata): niyet açık, yazma yok.
        depo.x("UPDATE side_effects SET state='niyet', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise
    depo.x("UPDATE side_effects SET state='yurutuldu', result=?, updated_at=? WHERE key=?",
           _js(sonuc), D.simdi(), anahtar)
    kanit = a.geri_oku(girdi, sonuc)
    if kanit is None:
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise SonucBelirsiz(BELIRSIZ_MESAJ)
    _kapat(depo, anahtar, kalem, tid, kanit, "dogrulandi")
    return {"durum": "kaydedildi_ve_dogrulandi", "kanit": kanit}


def yazma_taklit(depo: D.Depo, tid: str, kalem: str, a: AracTanimi, girdi: dict, on_ek: str = "") -> dict:
    """"Yalnız izle" kipinde yazma aracının yerine geçer: programa YAZMAZ (a.yurut hiç çağrılmaz).
    Programı yalnız okur (a.ara) ve ne yapılacağını "yapardım" kaydı olarak diske yazar.
    Kalem 4. sınıfa (yetkilinin üstlendiği) alınır: kayıt yapılmadığı için "tamamlandı" sayılmaz, iş de takılmaz."""
    assert a.anahtar and a.ara
    anahtar = f"yapardim:{tid}:{a.ad}:{on_ek}{a.anahtar(girdi)}"
    mevcut = sureli(lambda: a.ara(girdi), a.zaman_asimi)
    ozet = {"arac": a.ad, "kalem": kalem, "girdi": girdi, "programda_zaten_var": mevcut is not None}
    with depo.islem():
        depo.x("INSERT OR IGNORE INTO side_effects(key,task_id,item_id,tool,input,state,result,updated_at) VALUES(?,?,?,?,?,?,?,?)",
               anahtar, tid, kalem, a.ad, _js(girdi), "yapardim", _js(ozet), D.simdi())
        depo.x("UPDATE task_items SET evidence=?, klass=?, basis=?, updated_at=? WHERE task_id=? AND item_id=?",
               _js({"yapardim": anahtar}), D.YETKILIDE,
               "yalnız izle: programa yazılmadı, 'yapardım' kaydı alındı", D.simdi(), tid, kalem)
    return {"durum": "yalniz_izle_yazilmadi", "yapardim": girdi, "programda_zaten_var": mevcut is not None,
            "not": "Yalnız izleme kipi: programa YAZILMADI; yapılacak iş kayda alındı, yetkiliye rapor gider. Bu kalem için başka bir şey yapma."}


def yapardim_kayitlari(depo: D.Depo, tid: str) -> list[dict]:
    return [json.loads(r["result"]) for r in
            depo.q("SELECT result FROM side_effects WHERE task_id=? AND state='yapardim' ORDER BY rowid", tid)]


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
    if satir["state"] == "suruyor":
        # Uzun işlem başlatılmıştı: yeniden başlatılmaz, yalnız yoklanır.
        islem = (json.loads(satir["result"] or "{}") or {}).get("islem")
        if a.izle and islem:
            sonuc = a.izle(girdi, islem)  # bitmediyse Suruyor fırlatır, durum 'suruyor' kalır
            kanit = a.geri_oku(girdi, sonuc)
            if kanit is not None:
                _kapat(depo, anahtar, satir["item_id"], satir["task_id"], kanit, "dogrulandi")
                return {"durum": "kaydedildi_ve_dogrulandi", "kanit": kanit}
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise SonucBelirsiz(BELIRSIZ_MESAJ)
    if satir["state"] in ("yurutuldu", "belirsiz") or (satir["state"] == "yurutuluyor" and not a.yeniden_denenebilir):
        # Program bir kez "kaydettim" demişti (ya da geri alınamayan bir gönderim yarıda kaldı) ama kayıt
        # bulunamıyor: körlemesine ikinci kez yazılmaz.
        depo.x("UPDATE side_effects SET state='belirsiz', updated_at=? WHERE key=?", D.simdi(), anahtar)
        raise SonucBelirsiz(BELIRSIZ_MESAJ)
    depo.x("UPDATE side_effects SET state='niyet', updated_at=? WHERE key=?", D.simdi(), anahtar)
    return None


def acik_niyetleri_uzlastir(depo: D.Depo, kayit: AracKaydi) -> list[str]:
    """Servis açılışında: yarıda kalmış her yazma niyetini programdan okuyarak kapatır.

    Kaynağa bağlı araçta önce niyetin ait olduğu görevin hedef firması seçilir; yanlış firmada
    arayıp "kayıt yok" demek çift kayda yol açardı. Hedef seçilemezse ya da masaüstü yoksa niyet
    açık bırakılır: yazma aracı bir sonraki çağrıda yine önce programı okur.
    """
    notlar = []
    for s in depo.q("SELECT * FROM side_effects WHERE state IN ('niyet','yurutuluyor','yurutuldu','belirsiz','suruyor')"):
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
                if not k.uyuyor(hedef):
                    k.hedef_sec(hedef)
                if not k.uyuyor(hedef):
                    notlar.append(f"{s['key']}: hedef firma seçilemedi, açık bırakıldı")
                    continue
            r = uzlastir_bir(depo, a, s["key"], json.loads(s["input"]))
        except Suruyor as h:
            notlar.append(f"{s['key']}: işlem sürüyor ({h.ilerleme or h.gozlem or h.islem}), yoklanacak")
            continue
        except AracHatasi as h:
            notlar.append(f"{s['key']}: kapatılamadı, elle bakılmalı ({str(h)[:80]})")
            continue
        notlar.append(f"{s['key']}: {'kayıt bulundu, doğrulandı' if r else 'kayıt yok, yeniden denenecek'}")
    return notlar
