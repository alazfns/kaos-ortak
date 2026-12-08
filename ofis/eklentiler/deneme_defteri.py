"""Deneme defteri: bütün zinciri muhasebe programı olmadan sınamak için küçük, yerel bir defter.

GERÇEK MUHASEBE PROGRAMI DEĞİLDİR. Luca'ya, ETA'ya ya da herhangi bir canlı sisteme dokunmaz; kayıtlar ofisin
veri klasöründeki `deneme_defteri.db` dosyasına yazılır. İçindeki firmalar açıkça "örnek" etiketlidir.

Neden var: gerçek araç adaptörleri (ETA, Luca) ancak o programın kurulu olduğu bilgisayarda denenebilir.
Bu eklenti çekirdeğin yazma düzenini (niyet → mükerrer kontrolü → yürüt → geri oku), firma/dönem kilidini,
masaüstü yürütücüyü ve gerçek bir modelin araç çağırmasını her bilgisayarda uçtan uca kanıtlamayı sağlar.
Gerçek adaptör yazan kişi için de çalışan bir örnektir.

Eklenti ayarı: {"masaustu": true} verilirse araçlar masaüstü yürütücüde çalışır (yürütücü yolunu denemek için).
"""
from __future__ import annotations

import contextlib
import datetime
import os
import sqlite3
from decimal import Decimal, InvalidOperation

from kaos_cekirdek import AracTanimi, Kaynak
from kaos_cekirdek.araclar import AracHatasi, Engellendi

KAYNAK = "deneme_defteri"
FIRMALAR = [("ORNEK-A", "Örnek A Ticaret (örnek kayıt)"), ("ORNEK-B", "Örnek B İnşaat (örnek kayıt)")]
# Tekdüzen Hesap Planı'ndan küçük bir alt küme (kamuya açık standart).
HESAPLAR = {"100": "Kasa", "102": "Bankalar", "120": "Alıcılar", "153": "Ticari Mallar", "191": "İndirilecek KDV",
            "320": "Satıcılar", "391": "Hesaplanan KDV", "600": "Yurtiçi Satışlar", "770": "Genel Yönetim Giderleri"}
SEMA = """
CREATE TABLE IF NOT EXISTS firma(kod TEXT PRIMARY KEY, ad TEXT);
CREATE TABLE IF NOT EXISTS secim(id INTEGER PRIMARY KEY CHECK(id=1), firma TEXT, donem TEXT);
CREATE TABLE IF NOT EXISTS fis(id INTEGER PRIMARY KEY AUTOINCREMENT, firma TEXT, donem TEXT, fis_no TEXT, belge_no TEXT,
  tarih TEXT, aciklama TEXT, hesap TEXT, karsi_hesap TEXT, tutar_kurus INTEGER, UNIQUE(firma, donem, belge_no));
"""


def _duz(s: str) -> str:
    return " ".join(str(s or "").casefold().replace("i̇", "i").split())


class Defter:
    def __init__(self, yol: str):
        self.yol = yol
        with self._db() as db:
            db.executescript(SEMA)
            db.executemany("INSERT OR IGNORE INTO firma(kod, ad) VALUES(?, ?)", FIRMALAR)

    @contextlib.contextmanager
    def _db(self):
        """Her işlem kendi bağlantısını açar ve kapatır (sqlite3 bağlantısının kendi `with`i kapatmaz)."""
        db = sqlite3.connect(self.yol, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            yield db
        finally:
            db.close()

    # ---- firma / dönem (tek oturumlu program gibi: aynı anda bir firma seçilidir)
    def firma_coz(self, ad: str) -> str | None:
        aranan = _duz(ad)
        with self._db() as db:
            for r in db.execute("SELECT kod, ad FROM firma"):
                if aranan in (_duz(r["kod"]), _duz(r["ad"])) or (len(aranan) >= 4 and aranan in _duz(r["ad"])):
                    return r["kod"]
        return None

    def secili(self) -> dict | None:
        with self._db() as db:
            r = db.execute("SELECT firma, donem FROM secim WHERE id=1").fetchone()
        return {"firma": r["firma"], "donem": r["donem"]} if r and r["firma"] else None

    def sec(self, hedef: dict) -> None:
        kod = self.firma_coz(str(hedef.get("firma") or ""))
        if not kod:
            raise Engellendi(f"deneme defterinde böyle bir firma yok: {hedef.get('firma')}")
        donem = str(hedef.get("donem") or datetime.date.today().year)
        with self._db() as db:
            db.execute("INSERT INTO secim(id, firma, donem) VALUES(1, ?, ?) ON CONFLICT(id) DO UPDATE SET firma=excluded.firma, "
                       "donem=excluded.donem", (kod, donem))

    def uyuyor(self, okunan: dict | None, hedef: dict) -> bool:
        if not okunan:
            return False
        kod = self.firma_coz(str(hedef.get("firma") or ""))
        return bool(kod) and okunan.get("firma") == kod and (not hedef.get("donem") or str(hedef["donem"]) == okunan.get("donem"))

    def _etkin(self) -> dict:
        s = self.secili()
        if not s:
            raise Engellendi("deneme defterinde firma seçili değil")
        return s

    # ---- fişler
    @staticmethod
    def _satir(r) -> dict:
        return {"fis_no": r["fis_no"], "belge_no": r["belge_no"], "tarih": r["tarih"], "aciklama": r["aciklama"],
                "hesap": r["hesap"], "karsi_hesap": r["karsi_hesap"], "tutar": f"{Decimal(r['tutar_kurus']) / 100:.2f}",
                "firma": r["firma"], "donem": r["donem"]}

    def bul(self, belge_no: str) -> dict | None:
        s = self._etkin()
        with self._db() as db:
            r = db.execute("SELECT * FROM fis WHERE firma=? AND donem=? AND belge_no=?", (s["firma"], s["donem"], belge_no)).fetchone()
        return self._satir(r) if r else None

    def liste(self) -> list[dict]:
        s = self._etkin()
        with self._db() as db:
            return [self._satir(r) for r in db.execute("SELECT * FROM fis WHERE firma=? AND donem=? ORDER BY id DESC LIMIT 50",
                                                       (s["firma"], s["donem"]))]

    @staticmethod
    def kurus(tutar) -> int:
        try:
            d = Decimal(str(tutar))
        except (InvalidOperation, ValueError):
            raise Engellendi(f"tutar sayı değil: {tutar!r}")
        if d <= 0 or d != d.quantize(Decimal("0.01")):
            raise Engellendi("tutar sıfırdan büyük olmalı ve en fazla iki ondalık hane taşımalı")
        return int(d * 100)

    def kaydet(self, g: dict) -> dict:
        s = self._etkin()
        for alan in ("hesap", "karsi_hesap"):
            if str(g.get(alan)) not in HESAPLAR:
                raise Engellendi(f"{alan} hesap planında yok: {g.get(alan)} (geçerli hesaplar: {', '.join(sorted(HESAPLAR))})")
        try:
            datetime.date.fromisoformat(str(g.get("tarih")))
        except ValueError:
            raise Engellendi("tarih YYYY-AA-GG biçiminde olmalı")
        kurus = self.kurus(g.get("tutar"))
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                n = db.execute("SELECT COUNT(*) FROM fis WHERE firma=? AND donem=?", (s["firma"], s["donem"])).fetchone()[0]
                fis_no = f"D{n + 1:05d}"
                db.execute("INSERT INTO fis(firma, donem, fis_no, belge_no, tarih, aciklama, hesap, karsi_hesap, tutar_kurus) "
                           "VALUES(?,?,?,?,?,?,?,?,?)", (s["firma"], s["donem"], fis_no, str(g["belge_no"]), str(g["tarih"]),
                                                       str(g.get("aciklama") or "")[:200], str(g["hesap"]), str(g["karsi_hesap"]), kurus))
                db.execute("COMMIT")
            except sqlite3.IntegrityError:
                db.execute("ROLLBACK")
                raise Engellendi("bu belge numarası bu firmada başka bilgilerle zaten kayıtlı; ikinci kez yazılmadı")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        return {"fis_no": fis_no}

    def geri_oku(self, g: dict, _sonuc) -> dict | None:
        """Kaydı defterden yeniden okur; tutar ve hesap girdiyle aynıysa kanıt olarak döndürür."""
        r = self.bul(str(g.get("belge_no")))
        if not r:
            return None
        try:
            ayni = int(Decimal(r["tutar"]) * 100) == self.kurus(g.get("tutar")) and r["hesap"] == str(g.get("hesap"))
        except AracHatasi:
            return None
        return r if ayni else None

    def sayilar(self) -> dict:
        with self._db() as db:
            return {"firma_sayisi": db.execute("SELECT COUNT(*) FROM firma").fetchone()[0],
                    "fis_sayisi": db.execute("SELECT COUNT(*) FROM fis").fetchone()[0]}


def kur(ortam: dict) -> dict:
    d = Defter(os.path.join(ortam["veri_dizini"], "deneme_defteri.db"))
    masaustu = bool((ortam.get("eklenti_ayari") or {}).get("masaustu"))
    ek = " (Deneme defteri: gerçek muhasebe programı değildir.)"

    def arac(ad, aciklama, ozellikler, zorunlu, yurut, **diger) -> AracTanimi:
        return AracTanimi(ad=ad, aciklama=aciklama + ek, sema={"type": "object", "properties": ozellikler, "required": zorunlu},
                          yan_etki=diger.pop("yan_etki", "okuma"), yurut=yurut, kaynak=KAYNAK, masaustu=masaustu,
                          zaman_asimi=30, **diger)

    fis_alanlari = {
        "belge_no": {"type": "string", "description": "fatura/belge numarası"},
        "tarih": {"type": "string", "description": "belge tarihi, YYYY-AA-GG"},
        "aciklama": {"type": "string"},
        "hesap": {"type": "string", "description": "borç hesabı kodu, ör. 770"},
        "karsi_hesap": {"type": "string", "description": "alacak hesabı kodu, ör. 320"},
        "tutar": {"type": "number", "description": "TL tutarı, ör. 1200.50"},
    }
    return {
        "kaynaklar": [Kaynak(ad=KAYNAK, hedef_oku=d.secili, hedef_sec=d.sec, esit=d.uyuyor, masaustu=masaustu)],
        "araclar": [
            arac("deneme_firma_listesi", "Deneme defterindeki firmaları listeler.", {}, [],
                 lambda _g: {"firmalar": [{"kod": k, "ad": a} for k, a in FIRMALAR]}, hedefsiz=True),
            arac("deneme_hesap_plani", "Deneme defterinde kullanılabilen hesap kodlarını ve adlarını verir.", {}, [],
                 lambda _g: {"hesaplar": HESAPLAR}, hedefsiz=True),
            arac("deneme_fis_ara", "Seçili firmada belge numarasına göre fiş arar.",
                 {"belge_no": fis_alanlari["belge_no"]}, ["belge_no"],
                 lambda g: d.bul(str(g["belge_no"])) or {"bulundu": False}),
            arac("deneme_fis_listesi", "Seçili firmanın son fişlerini listeler.", {}, [], lambda _g: {"fisler": d.liste()}),
            arac("deneme_fis_kaydet", "Belgeyi seçili firmaya fiş olarak kaydeder ve kaydı defterden geri okuyarak doğrular.",
                 fis_alanlari, ["belge_no", "tarih", "hesap", "karsi_hesap", "tutar"], d.kaydet, yan_etki="yazma",
                 anahtar=lambda g: str(g["belge_no"]), ara=lambda g: d.bul(str(g["belge_no"])), geri_oku=d.geri_oku),
        ],
        "saglik": lambda: {"program": "deneme_defteri", "durum": "hazir"},
        "tani": d.sayilar,
    }
