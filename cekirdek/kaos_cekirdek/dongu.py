"""Kesintisiz döngü işçisi (MIMARI.md bölüm 5).

Döngü bizimdir. Bilinen işlem sırası varsa (reçete) adımları kod yürütür, model yalnız yorum
gereken dar soruda çağrılır. Reçete yoksa ya da iş reçeteye uymuyorsa genel model döngüsü çalışır:
model "bu adımda ne yapayım?" sorusuna araç çağırarak cevap verir. Her iki yolda da her adım diske
yazılır ve görev ancak çekirdeğin ölçütüyle biter.
"""
from __future__ import annotations

import json
import os
import threading

from . import depo as D
from . import kurallar as K
from . import mesajlar as M
from .araclar import (OKUMA, YAZMA, AracHatasi, AracKaydi, KaynakMesgul, MasaustuYok, yazma_yurut)
from .ayar import Ayar
from .model import GECICI, KOTA, Arac, Istek, ModelHatasi, ModelKatmani
from .recete import Bekle, ModelDevralsin, Recete, ReceteBaglami, ReceteBitti, eslestir

SISTEM = """Sen K.A.O.S. Dijital Personel'in muhakeme parçasısın. Bir muhasebe ofisinde, yetkilinin verdiği işi
programda (Luca/ETA) gerçekten yapıp doğruluyorsun. İşi sen sürdürürsün; yeni "devam" emri beklenmez.

Çalışma biçimi:
- Her turda bir ya da birkaç araç çağır. Yalnız metin yazmak işi ilerletmez.
- Programa dokunmadan önce hedef_belirle ile firmayı (ve dönemi) belirle. Çekirdek her çağrıda programdaki
  etkin firmanın bu hedef olduğunu doğrular.
- İşi kalemlere böl (kalem_ekle). Her belge/satır/alt iş bir kalemdir. Her araç çağrısında ilgili kalemi ver.
- Kalem sınıfları: 1 araştırılacak, 2 uygulanacak/doğrulanacak, 3 dış bilgi/karar bekliyor, 4 yetkilinin üstlendiği,
  5 tamamlandı, 6 kaydı var ama inceleme açık.
- Bir kalemi 5'e almak için kanıt gerekir: okuma kaleminde başarılı bir okuma aracı, yazma kaleminde programdan
  geri okunmuş kayıt. Kanıtsız 5 reddedilir.
- Gerçekten eksik bilgi varsa soru_sor ile sor (kalem kendiliğinden 3 olur). Sorular toplanıp tek mesajla gider.
  Diğer yapılabilir kalemleri durdurma. Kaynak ve uygun emsal/karar yeterliyse sorma, ilerle.
- Emsalin karşılamadığı esaslı yorumla kayıt yapma; önce soru_sor ile öneriyi ve gerekçeyi sor.
- Program uzun bir işlemi sürdürüyorsa (numaralama, gönderim, kabul bekleme) bekle aracıyla süre iste; boş tur atma.
- Veri, tutar, hesap uydurma. Aynı sonuçsuz çağrıyı tekrarlama.
- Bütün kalemler 3-6 arasına gelince bitir aracını kısa bir sonuç özetiyle çağır. Özet yetkiliye gider:
  2-4 kısa cümle, sade Türkçe, model/araç adı yok.
"""

CEKIRDEK_ARACLARI = [
    Arac("hedef_belirle", "Bu görevin çalışacağı firmayı ve dönemi belirle. Programa dokunan araçlardan önce çağır.",
         {"type": "object", "properties": {"firma": {"type": "string"}, "donem": {"type": "string"}},
          "required": ["firma"]}),
    Arac("kalem_ekle", "İşe yeni bir kalem ekle (belge, satır ya da alt iş).",
         {"type": "object", "properties": {
             "kalem": {"type": "string", "description": "kısa benzersiz kimlik, ör. fatura-1"},
             "baslik": {"type": "string"},
             "tur": {"type": "string", "enum": [OKUMA, YAZMA],
                     "description": "yazma: programa kayıt gerektirir; okuma: yalnız bilgi/kontrol"}},
          "required": ["kalem", "baslik", "tur"]}),
    Arac("kalem_sinifla", "Kalemin sınıfını değiştir (1-6).",
         {"type": "object", "properties": {
             "kalem": {"type": "string"}, "sinif": {"type": "integer", "minimum": 1, "maximum": 6},
             "dayanak": {"type": "string", "description": "kaynak belge, emsal, yetkili kararı ya da yorum"}},
          "required": ["kalem", "sinif", "dayanak"]}),
    Arac("soru_sor", "Yetkiliye gerçekten eksik bir bilgiyi sor. Mükellef, belge/satır, tutar ve gereken bilgiyi yaz.",
         {"type": "object", "properties": {
             "soru": {"type": "string"}, "kalemler": {"type": "array", "items": {"type": "string"}}},
          "required": ["soru", "kalemler"]}),
    Arac("karar_kaydet", "Yetkilinin verdiği mükellef kararını kalıcı hafızaya yaz.",
         {"type": "object", "properties": {
             "mukellef": {"type": "string"}, "kosul": {"type": "string"},
             "tercih": {"type": "string"}, "dayanak": {"type": "string"}},
          "required": ["mukellef", "kosul", "tercih", "dayanak"]}),
    Arac("bekle", "Program uzun bir işlemi sürdürüyorsa belirtilen süre bekle, sonra kaldığın yerden devam et.",
         {"type": "object", "properties": {"sebep": {"type": "string"}, "saniye": {"type": "integer", "minimum": 5}},
          "required": ["sebep", "saniye"]}),
    Arac("bitir", "Bütün kalemler 3-6 arasındaysa işi kapat. Özet yetkiliye gider.",
         {"type": "object", "properties": {"ozet": {"type": "string"}}, "required": ["ozet"]}),
]
CEKIRDEK_ADLARI = {a.ad for a in CEKIRDEK_ARACLARI}


def _js(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str, sort_keys=True)


def _kisa(v, n: int = 600) -> str:
    s = v if isinstance(v, str) else _js(v)
    return s if len(s) <= n else s[:n] + "…"


class Isci:
    def __init__(self, depo: D.Depo, model: ModelKatmani, araclar: AracKaydi, ayar: Ayar,
                 ad: str | None = None, log=print, receteler: list[Recete] | None = None):
        self.depo = depo
        self.model = model
        self.araclar = araclar
        self.ayar = ayar
        self.ad = ad or f"isci-{os.getpid()}-{threading.get_ident()}"
        self.log = log
        self.receteler = receteler or []
        self._ertele: tuple[str, float] | None = None  # (sebep, saniye): tur sonunda dış beklemeye geç

    # ------------------------------------------------------------------ sahiplenme
    def sahiplen(self) -> str | None:
        t = D.simdi()
        with self.depo.islem():
            # dış beklemesi dolan görevleri uyandır
            self.depo.x("UPDATE tasks SET status=?, updated_at=? WHERE status=? AND wait_until<=?",
                        D.RUNNING, t, D.WAITING_EXTERNAL, t)
            r = self.depo.q1(
                "SELECT id FROM tasks WHERE status IN (?,?) AND (lock_until IS NULL OR lock_until<? OR lock_owner=?) "
                "ORDER BY updated_at LIMIT 1", D.ACCEPTED, D.RUNNING, t, self.ad)
            if not r:
                return None
            self.depo.x("UPDATE tasks SET lock_owner=?, lock_until=? WHERE id=?",
                        self.ad, t + self.ayar.kilit_suresi_sn, r["id"])
            return r["id"]

    def _kilidi_yenile(self, tid: str, ek_sn: float = 0.0) -> None:
        self.depo.x("UPDATE tasks SET lock_until=? WHERE id=? AND lock_owner=?",
                    D.simdi() + self.ayar.kilit_suresi_sn + ek_sn, tid, self.ad)

    def _kilidi_birak(self, tid: str) -> None:
        self.depo.x("UPDATE tasks SET lock_owner=NULL, lock_until=NULL WHERE id=? AND lock_owner=?", tid, self.ad)
        self.depo.x("DELETE FROM app_locks WHERE task_id=?", tid)

    def bir_kez(self) -> str | None:
        """Bir görevi sahiplen ve yapılabilir durumdan çıkana kadar sürdür."""
        tid = self.sahiplen()
        if not tid:
            return None
        try:
            while True:
                durum = self.tur(tid)
                if durum not in (D.RUNNING,):
                    break
                self._kilidi_yenile(tid)
        finally:
            self._kilidi_birak(tid)
        return tid

    # ------------------------------------------------------------------ bir tur
    def tur(self, tid: str) -> str:
        self._ertele = None
        g = self.depo.gorev(tid)
        if g["status"] not in D.YAPILABILIR:
            return g["status"]
        if g["status"] == D.ACCEPTED:
            self.depo.x("UPDATE tasks SET status=?, started_at=COALESCE(started_at, ?), updated_at=? WHERE id=?",
                        D.RUNNING, D.simdi(), D.simdi(), tid)
            g = self.depo.gorev(tid)

        # tavanlar
        if g["model_calls"] >= (g["max_calls"] or 10 ** 9):
            return self._takildi(g, f"model çağrısı tavanı ({g['max_calls']}) doldu")
        if g["started_at"] and D.simdi() - g["started_at"] > (g["max_seconds"] or 10 ** 9):
            return self._takildi(g, "süre tavanı doldu")

        mesajlar = self.depo.q("SELECT text, attachments FROM task_messages WHERE task_id=? ORDER BY at", tid)
        gorev_metni = " ".join((m["text"] or "") + " " + (m["attachments"] or "") for m in mesajlar)

        # reçete: bilinen işlem sırasını kod yürütür
        rs = json.loads(g["recipe"]) if g["recipe"] else None
        if rs is None:
            ekler = [e for m in mesajlar for e in json.loads(m["attachments"] or "[]")]
            r = eslestir(self.receteler, " ".join(m["text"] or "" for m in mesajlar), ekler)
            rs = {"ad": r.ad if r else None, "adim": 0, "durum": {}, "bitti": False, "devir": None}
            self.depo.x("UPDATE tasks SET recipe=? WHERE id=?", _js(rs), tid)
        if rs["ad"] and not rs["bitti"] and not rs["devir"]:
            return self._recete_turu(tid, g, rs)

        # genel model döngüsü
        araclar = CEKIRDEK_ARACLARI + [a.model_araci() for a in self.araclar.araclar.values()]
        kural_metni, kural_hash, turler = K.sec(self.ayar.kurallar, gorev_metni, self.ayar.program)
        if not g["kind"]:
            self.depo.x("UPDATE tasks SET kind=? WHERE id=?", ",".join(turler) or "genel", tid)
        istek = Istek(profil="muhakeme", sistem=SISTEM + "\n\nOfis kuralları:\n" + (kural_metni or "(yok)"),
                      mesaj=self.baglam(tid), araclar=araclar)
        n = self._sonraki_adim(tid)
        try:
            cevap = self.model.cagir(istek)
        except ModelHatasi as h:
            if h.sinif in (GECICI, KOTA):
                return self._dis_bekle(g, f"model geçici olarak yanıt vermiyor ({h.sinif})")
            return self._takildi(g, f"model hatası: {h.aciklama[:120]}")

        self.depo.x("UPDATE tasks SET model_calls=model_calls+1, updated_at=? WHERE id=?", D.simdi(), tid)
        self.depo.kullanim_yaz(tid, n, "muhakeme", cevap.kullanim)

        kayitlar = []
        bitir_ozet = None
        yazma_reddi = False
        for cg in cevap.cagrilar:
            # adım arasında yetkili komutu (iptal/beklet) geldiyse dur; yazma ortasında kesilmez
            if self.depo.gorev(tid)["status"] != D.RUNNING:
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi, "sonuc": {"hata": "görev durduruldu, çalıştırılmadı"}})
                break
            if self._ertele:
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi, "sonuc": {"hata": "bekleme istendi, çalıştırılmadı"}})
                continue
            if cg.ad == "bitir":
                bitir_ozet = str(cg.girdi.get("ozet") or "")
                kayitlar.append({"arac": "bitir", "girdi": cg.girdi, "sonuc": {"durum": "değerlendirilecek"}})
                continue
            a = self.araclar.get(cg.ad)
            if a and a.yan_etki == YAZMA and not cevap.yazma_izni:
                yazma_reddi = True
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi,
                                 "sonuc": {"hata": "Yedek model programa yazamaz; ana model dönünce yapılacak."}})
                continue
            sonuc = self._calistir(tid, cg.ad, cg.girdi)
            kayitlar.append({"arac": cg.ad, "girdi": cg.girdi, "sonuc": sonuc})

        with self.depo.islem():
            self.depo.x("INSERT INTO steps(task_id,n,at,model,calls,note,rules) VALUES(?,?,?,?,?,?,?)",
                        tid, n, D.simdi(), f"{cevap.kullanim.saglayici}/{cevap.kullanim.model}",
                        _js(kayitlar), (cevap.metin or "")[:2000], f"{self.ayar.kural_surumu}#{kural_hash}")
            if bitir_ozet is not None:
                self.depo.x("UPDATE tasks SET summary=? WHERE id=?", bitir_ozet, tid)
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            return g["status"]
        if yazma_reddi:
            return self._dis_bekle(g, "ana model yanıt vermiyor, yedek model yazma yapamaz")
        if self._ertele:
            self._ilerleme_guncelle(tid)
            return self._dis_bekle(g, self._ertele[0], self._ertele[1])
        return self._degerlendir(tid, bitir_istendi=bitir_ozet is not None, arac_cagrildi=bool(cevap.cagrilar))

    def _sonraki_adim(self, tid: str) -> int:
        return (self.depo.q1("SELECT COALESCE(MAX(n),0) AS m FROM steps WHERE task_id=?", tid)["m"]) + 1

    # ------------------------------------------------------------------ reçete turu
    def _recete_turu(self, tid: str, g, rs: dict) -> str:
        recete = next((r for r in self.receteler if r.ad == rs["ad"]), None)
        if recete is None or rs["adim"] >= len(recete.adimlar):
            rs["devir"] = "reçete artık tanımlı değil"
            self.depo.x("UPDATE tasks SET recipe=? WHERE id=?", _js(rs), tid)
            return D.RUNNING
        if not g["kind"]:
            self.depo.x("UPDATE tasks SET kind=? WHERE id=?", recete.ad, tid)
        adim = recete.adimlar[rs["adim"]]
        b = ReceteBaglami(self, tid, rs["durum"])
        bekle = False
        model_hatasi: ModelHatasi | None = None
        try:
            adim.calis(b)
            rs["adim"] += 1
            if rs["adim"] >= len(recete.adimlar):
                rs["bitti"] = True
        except ReceteBitti:
            rs["bitti"] = True
        except Bekle:
            bekle = True
        except ModelDevralsin as h:
            rs["devir"] = str(h)
        except ModelHatasi as h:
            model_hatasi = h

        with self.depo.islem():
            self.depo.x("INSERT INTO steps(task_id,n,at,model,calls,note,rules) VALUES(?,?,?,?,?,?,?)",
                        tid, self._sonraki_adim(tid), D.simdi(), f"recete:{recete.ad}/{adim.ad}",
                        _js(b.cagrilar), "", self.ayar.kural_surumu)
            self.depo.x("UPDATE tasks SET recipe=?, updated_at=? WHERE id=?", _js(rs), D.simdi(), tid)
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            return g["status"]
        self._ilerleme_guncelle(tid)
        if model_hatasi is not None:
            if model_hatasi.sinif in (GECICI, KOTA):
                return self._dis_bekle(g, f"model geçici olarak yanıt vermiyor ({model_hatasi.sinif})")
            return self._takildi(g, f"model hatası: {model_hatasi.aciklama[:120]}")
        if self._ertele:
            return self._dis_bekle(g, self._ertele[0], self._ertele[1])
        if rs["devir"]:
            self.depo.x("UPDATE tasks SET last_note=? WHERE id=?",
                        f"Bilinen işlem sırası (reçete: {recete.ad}) bu işi tamamlayamadı: {rs['devir']}. "
                        f"Yapılanlar adımlarda görünüyor; kalan işi sen tamamla.", tid)
            return D.RUNNING
        if bekle or rs["bitti"]:
            kalemler = self.depo.kalemler(tid)
            acik = [k for k in kalemler if k["klass"] in (D.ARASTIRILACAK, D.UYGULANACAK)]
            if kalemler and not acik:
                return self._kapat(g, kalemler)
            rs["devir"] = "reçete durdu ama yapılabilir kalem kaldı"
            self.depo.x("UPDATE tasks SET recipe=?, last_note=? WHERE id=?", _js(rs),
                        "Bilinen işlem sırası bitti ama açık kalemler var; kalan işi sen tamamla.", tid)
        return D.RUNNING

    # ------------------------------------------------------------------ araç çalıştırma
    def _tekrar_mi(self, tid: str, ad: str, girdi: dict) -> bool:
        imza = _js({"arac": ad, "girdi": girdi})
        sayac: dict[str, int] = {}
        for s in self.depo.q("SELECT calls FROM steps WHERE task_id=?", tid):
            for c in json.loads(s["calls"] or "[]"):
                if _js({"arac": c["arac"], "girdi": c["girdi"]}) == imza:
                    k = _js(c["sonuc"])
                    sayac[k] = sayac.get(k, 0) + 1
        return any(v >= 2 for v in sayac.values())

    def _kaynak_kilitle(self, tid: str, kaynak: str, sure: float) -> None:
        """Uygulama kilidi: aynı Luca/ETA oturumunu aynı anda tek görev kullanır."""
        t = D.simdi()
        with self.depo.islem():
            r = self.depo.q1("SELECT * FROM app_locks WHERE resource=?", kaynak)
            if r and r["task_id"] != tid and r["until"] > t:
                raise KaynakMesgul(f"{kaynak} şu an başka bir görevde ({r['task_id']}); biraz sonra yeniden denenecek")
            self.depo.x("INSERT OR REPLACE INTO app_locks(resource,task_id,owner,until) VALUES(?,?,?,?)",
                        kaynak, tid, self.ad, t + sure)

    def _calistir(self, tid: str, ad: str, girdi: dict) -> dict:
        try:
            if ad in CEKIRDEK_ADLARI:
                return self._cekirdek_araci(tid, ad, girdi)
            a = self.araclar.get(ad)
            if not a:
                return {"hata": f"böyle bir araç yok: {ad}"}
            if self._tekrar_mi(tid, ad, girdi):
                return {"hata": "Bu çağrı aynı girdiyle iki kez aynı sonucu verdi; tekrar çalıştırılmadı. Başka yol dene ya da sor."}
            kalem = str(girdi.get("kalem") or "").strip()
            if not kalem:
                return {"hata": "kalem zorunlu"}
            arg = {k: v for k, v in girdi.items() if k != "kalem"}
            on_ek = ""
            if a.kaynak:
                self._kaynak_kilitle(tid, a.kaynak, a.zaman_asimi + self.ayar.kilit_suresi_sn)
                k = self.araclar.kaynaklar.get(a.kaynak)
                if k and not a.hedefsiz:
                    g = self.depo.gorev(tid)
                    hedef = json.loads(g["target"]) if g["target"] else None
                    if not hedef:
                        return {"hata": "Önce hedef_belirle ile firmayı (ve dönemi) belirle; bu araç firma belli olmadan çalışmaz."}
                    if k.hedef_oku() != hedef:
                        k.hedef_sec(hedef)
                        if k.hedef_oku() != hedef:
                            return {"hata": f"Programda hedef seçilemedi: {hedef}. Kayıt yapılmadı."}
                    on_ek = f"{hedef.get('firma')}|{hedef.get('donem', '')}:"
            if not self.depo.kalem(tid, kalem):
                self._kalem_ekle(tid, kalem, kalem, a.yan_etki)
            self._kilidi_yenile(tid, ek_sn=a.zaman_asimi)  # uzun araç sürerken görev kilidi düşmesin
            if a.yan_etki == YAZMA:
                return yazma_yurut(self.depo, tid, kalem, a, arg, on_ek=on_ek)
            sonuc = a.yurut(arg)
            self.depo.x("UPDATE task_items SET evidence=COALESCE(evidence, ?), updated_at=? WHERE task_id=? AND item_id=?",
                        _js({"okuma": ad, "sonuc": _kisa(sonuc, 300)}), D.simdi(), tid, kalem)
            return {"durum": "tamam", "sonuc": sonuc}
        except KaynakMesgul as h:
            self._ertele = (str(h), self.ayar.kaynak_mesgul_bekle_sn)
            return {"hata": str(h)}
        except MasaustuYok as h:
            self._ertele = (f"masaüstü oturumuna ulaşılamıyor: {h}", 60.0)
            return {"hata": str(h)}
        except AracHatasi as h:
            return {"hata": str(h)}
        except Exception as h:  # araç kodu hatası modele sebep olarak döner, döngü düşmez
            self.log(f"[{tid}] {ad} beklenmeyen hata: {h!r}")
            return {"hata": f"araç hatası: {h}"}

    def _kalem_ekle(self, tid: str, kalem: str, baslik: str, tur: str) -> None:
        self.depo.x("INSERT OR IGNORE INTO task_items(task_id,item_id,title,kind,klass,updated_at) VALUES(?,?,?,?,?,?)",
                    tid, kalem, baslik, tur, D.ARASTIRILACAK, D.simdi())

    def _cekirdek_araci(self, tid: str, ad: str, g: dict) -> dict:
        if ad == "hedef_belirle":
            firma = str(g.get("firma") or "").strip()
            if not firma:
                return {"hata": "firma boş"}
            hedef = {"firma": firma}
            if g.get("donem"):
                hedef["donem"] = str(g["donem"])
            self.depo.x("UPDATE tasks SET target=?, updated_at=? WHERE id=?", _js(hedef), D.simdi(), tid)
            return {"durum": "hedef belirlendi", "hedef": hedef}
        if ad == "bekle":
            try:
                sn = float(g.get("saniye") or 60)
            except (TypeError, ValueError):
                sn = 60.0
            sn = max(5.0, min(sn, self.ayar.en_fazla_bekle_sn))
            self._ertele = (str(g.get("sebep") or "uzun işlem sürüyor"), sn)
            return {"durum": f"{int(sn)} sn beklenecek"}
        if ad == "kalem_ekle":
            if self.depo.kalem(tid, str(g.get("kalem"))):
                return {"durum": "zaten_var"}
            tur = g.get("tur") if g.get("tur") in (OKUMA, YAZMA) else YAZMA
            self._kalem_ekle(tid, str(g["kalem"]), str(g.get("baslik") or g["kalem"]), tur)
            return {"durum": "eklendi"}
        if ad == "kalem_sinifla":
            k = self.depo.kalem(tid, str(g.get("kalem")))
            if not k:
                return {"hata": "kalem yok; önce kalem_ekle"}
            try:
                s = int(g.get("sinif"))
            except (TypeError, ValueError):
                return {"hata": "sinif 1-6 arası tam sayı olmalı"}
            if s not in D.SINIF_ADI:
                return {"hata": "sinif 1-6 arası olmalı"}
            kanit = json.loads(k["evidence"]) if k["evidence"] else None
            if s in (D.TAMAM, D.INCELEME_ACIK):
                if k["kind"] == YAZMA and not (kanit and "yazma" in kanit):
                    return {"hata": "Reddedildi: bu yazma kaleminin programdan geri okunmuş kaydı yok. Önce kaydı yap ve doğrula."}
                if k["kind"] == OKUMA and not kanit:
                    return {"hata": "Reddedildi: bu kalem için başarılı bir okuma yok. Önce ilgili aracı çalıştır."}
            if s == D.YETKILIDE:
                cevapli = self.depo.q1("SELECT 1 FROM questions WHERE task_id=? AND answer IS NOT NULL AND item_ids LIKE ?",
                                       tid, f'%"{k["item_id"]}"%')
                if not cevapli:
                    return {"hata": "Reddedildi: 4. sınıf yalnız yetkili bu kalemi üstlendiğini açıkça söylediyse. "
                                    "Önce soru_sor ile sor; cevap gelince işaretle."}
            if s == D.DIS_BILGI:
                soru = self.depo.q1("SELECT 1 FROM questions WHERE task_id=? AND answer IS NULL AND item_ids LIKE ?",
                                    tid, f'%"{k["item_id"]}"%')
                if not soru:
                    return {"hata": "Reddedildi: 3. sınıf için önce soru_sor ile somut soruyu kaydet."}
            self.depo.x("UPDATE task_items SET klass=?, basis=?, updated_at=? WHERE task_id=? AND item_id=?",
                        s, str(g.get("dayanak") or ""), D.simdi(), tid, k["item_id"])
            return {"durum": "guncellendi", "sinif": s}
        if ad == "soru_sor":
            kalemler = [str(x) for x in (g.get("kalemler") or [])]
            soru = str(g.get("soru") or "").strip()
            if not soru:
                return {"hata": "soru boş"}
            if self.depo.q1("SELECT 1 FROM questions WHERE task_id=? AND text=?", tid, soru):
                return {"durum": "bu soru zaten soruldu"}
            with self.depo.islem():
                self.depo.x("INSERT INTO questions(id,task_id,text,item_ids,asked_at) VALUES(?,?,?,?,?)",
                            D.yeni_id("s-"), tid, soru, json.dumps(kalemler), D.simdi())
                for kid in kalemler:
                    self.depo.x("INSERT OR IGNORE INTO task_items(task_id,item_id,title,kind,klass,updated_at) VALUES(?,?,?,?,?,?)",
                                tid, kid, kid, YAZMA, D.DIS_BILGI, D.simdi())
                    self.depo.x("UPDATE task_items SET klass=?, updated_at=? WHERE task_id=? AND item_id=? AND klass IN (1,2)",
                                D.DIS_BILGI, D.simdi(), tid, kid)
            return {"durum": "soru kaydedildi; yapılabilir başka kalem yoksa tek mesajla gönderilecek"}
        if ad == "karar_kaydet":
            self.depo.x("INSERT INTO decisions(taxpayer,condition,choice,basis,task_id,at) VALUES(?,?,?,?,?,?)",
                        g.get("mukellef"), g.get("kosul"), g.get("tercih"), g.get("dayanak"), tid, D.simdi())
            return {"durum": "kaydedildi"}
        return {"hata": "bilinmeyen çekirdek aracı"}

    # ------------------------------------------------------------------ değerlendirme
    def _imza(self, tid: str) -> str:
        """Gerçek ilerlemenin parmak izi: kalem sınıfları ve kanıtlar, sorular, kararlar, hedef ve
        programdan gelen her YENİ başarılı sonuç. Uzun süren numaralama/gönderimde araç her seferinde
        farklı bir durum döndürdüğü sürece (ör. 12/40 → 19/40) bu ilerleme sayılır; takılma sayılmaz."""
        g = self.depo.gorev(tid)
        k = [(r["item_id"], r["klass"], bool(r["evidence"])) for r in self.depo.kalemler(tid)]
        s = self.depo.q1("SELECT COUNT(*) c FROM questions WHERE task_id=?", tid)["c"]
        d = self.depo.q1("SELECT COUNT(*) c FROM decisions WHERE task_id=?", tid)["c"]
        basarili = set()
        for st in self.depo.q("SELECT calls FROM steps WHERE task_id=?", tid):
            for c in json.loads(st["calls"] or "[]"):
                if c["arac"] in CEKIRDEK_ADLARI:
                    continue
                if isinstance(c["sonuc"], dict) and "hata" in c["sonuc"]:
                    continue
                basarili.add(_js(c))
        return _js([sorted(k), s, d, len(basarili), g["target"]])

    def _ilerleme_guncelle(self, tid: str) -> int:
        g = self.depo.gorev(tid)
        imza = self._imza(tid)
        onceki = g["sig"] if g["sig"] is not None else _js([[], 0, 0, 0, None])  # ilk tur boş durumla kıyaslanır
        if imza == onceki:
            ilerlemesiz = (g["no_progress"] or 0) + 1
            self.depo.x("UPDATE tasks SET no_progress=? WHERE id=?", ilerlemesiz, tid)
        else:
            ilerlemesiz = 0
            self.depo.x("UPDATE tasks SET sig=?, no_progress=0, last_progress_at=? WHERE id=?", imza, D.simdi(), tid)
        return ilerlemesiz

    def _degerlendir(self, tid: str, bitir_istendi: bool, arac_cagrildi: bool) -> str:
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            return g["status"]  # tur sırasında iptal/beklet geldi
        kalemler = self.depo.kalemler(tid)
        acik = [k for k in kalemler if k["klass"] in (D.ARASTIRILACAK, D.UYGULANACAK)]
        if kalemler and not acik:
            return self._kapat(g, kalemler)

        notlar = []
        if bitir_istendi:
            if not kalemler:
                notlar.append("Bitirme reddedildi: hiç kalem yok. İşi kalemlere böl ve gerçekten yap.")
            else:
                notlar.append("Bitirme reddedildi: açık kalemler var: " +
                              ", ".join(f"{k['item_id']} ({D.SINIF_ADI[k['klass']]})" for k in acik))
        if not arac_cagrildi:
            notlar.append("Bu turda hiç araç çağrılmadı. Yalnız metin işi ilerletmez.")

        ilerlemesiz = self._ilerleme_guncelle(tid)
        self.depo.x("UPDATE tasks SET last_note=?, updated_at=? WHERE id=?", " ".join(notlar) or None, D.simdi(), tid)
        g = self.depo.gorev(tid)
        son = g["last_progress_at"] or g["started_at"] or D.simdi()
        if ilerlemesiz >= self.ayar.ilerlemesiz_tur_siniri and D.simdi() - son >= self.ayar.ilerlemesiz_sure_sn:
            return self._takildi(g, f"{ilerlemesiz} turdur yeni bilgi, kayıt ya da kanıt yok")
        return D.RUNNING

    def _kapat(self, g, kalemler) -> str:
        tid = g["id"]
        g = self.depo.gorev(tid)
        gonderilmemis = self.depo.q("SELECT * FROM questions WHERE task_id=? AND sent=0 AND answer IS NULL", tid)
        bekleyen = self.depo.q("SELECT * FROM questions WHERE task_id=? AND answer IS NULL", tid)
        hepsi_tamam = all(k["klass"] == D.TAMAM for k in kalemler)
        with self.depo.islem():
            if bekleyen:
                if gonderilmemis:
                    anahtar = f"{tid}:sorular:" + ",".join(sorted(s["id"] for s in gonderilmemis))
                    self.depo.outbox_ekle(anahtar, tid, g["sender"], g["channel"], "soru",
                                          M.sorular([s["text"] for s in gonderilmemis]))
                    self.depo.x("UPDATE questions SET sent=1 WHERE task_id=? AND sent=0", tid)
                self.depo.durum_yaz(tid, D.WAITING_INFORMATION, "yetkiliden bilgi bekleniyor")
                return D.WAITING_INFORMATION
            ozet = g["summary"] or ""
            if hepsi_tamam:
                self.depo.durum_yaz(tid, D.COMPLETED, "bütün kalemler doğrulandı")
                self.depo.outbox_ekle(f"{tid}:completed", tid, g["sender"], g["channel"], "sonuc",
                                      M.sonuc(ozet, kalemler))
                return D.COMPLETED
            self.depo.durum_yaz(tid, D.PARTIAL, "yapılabilir kalem kalmadı, açık kalemler var")
            sayi = self.depo.q1("SELECT COUNT(*) c FROM outbox WHERE task_id=? AND kind='kismi_sonuc'", tid)["c"]
            self.depo.outbox_ekle(f"{tid}:partial:{sayi}", tid, g["sender"],
                                  g["channel"], "kismi_sonuc", M.kismi(ozet, kalemler))
            return D.PARTIAL

    def _takildi(self, g, sebep: str) -> str:
        tid = g["id"]
        with self.depo.islem():
            self.depo.durum_yaz(tid, D.STUCK, sebep)
            sayi = self.depo.q1("SELECT COUNT(*) c FROM outbox WHERE task_id=? AND kind='takildi'", tid)["c"]
            self.depo.outbox_ekle(f"{tid}:stuck:{sayi}", tid, g["sender"], g["channel"], "takildi", M.takildi(sebep))
        return D.STUCK

    def _dis_bekle(self, g, sebep: str, saniye: float | None = None) -> str:
        tid = g["id"]
        if saniye is None:
            sira = self.depo.q1("SELECT COUNT(*) c FROM steps WHERE task_id=? AND note LIKE '[dış bekleme]%'", tid)["c"]
            saniye = self.ayar.dis_bekleme_sn[min(sira, len(self.ayar.dis_bekleme_sn) - 1)]
            with self.depo.islem():
                self.depo.x("INSERT INTO steps(task_id,n,at,model,calls,note) VALUES(?,?,?,?,?,?)",
                            tid, self._sonraki_adim(tid), D.simdi(), "", "[]", f"[dış bekleme] {sebep}")
        self.depo.x("UPDATE tasks SET status=?, wait_until=?, last_note=?, updated_at=? WHERE id=?",
                    D.WAITING_EXTERNAL, D.simdi() + saniye, sebep, D.simdi(), tid)
        return D.WAITING_EXTERNAL

    # ------------------------------------------------------------------ bağlam
    def baglam(self, tid: str) -> str:
        g = self.depo.gorev(tid)
        p = [f"# Görev {tid}", f"Durum: {g['status']} · model çağrısı {g['model_calls']}/{g['max_calls']}",
             f"Hedef: {g['target'] or '(belirlenmedi: hedef_belirle)'}"]
        p.append("\n## Yetkiliden gelen mesajlar")
        for m in self.depo.q("SELECT * FROM task_messages WHERE task_id=? ORDER BY at", tid):
            ek = json.loads(m["attachments"] or "[]")
            p.append(f"- [{m['kind']}] {m['text'] or ''}" + (f" (ekler: {', '.join(map(str, ek))})" if ek else ""))
        p.append("\n## Kalemler")
        kalemler = self.depo.kalemler(tid)
        if not kalemler:
            p.append("(henüz kalem yok: işi kalemlere böl)")
        for k in kalemler:
            kanit = "kanıt var" if k["evidence"] else "kanıt yok"
            p.append(f"- {k['item_id']} [{k['kind']}] sınıf {k['klass']} ({D.SINIF_ADI[k['klass']]}), {kanit}: "
                     f"{k['title']}" + (f" · dayanak: {k['basis']}" if k["basis"] else ""))
        sorular = self.depo.q("SELECT * FROM questions WHERE task_id=? ORDER BY asked_at", tid)
        if sorular:
            p.append("\n## Sorular")
            for s in sorular:
                p.append(f"- {s['text']} → " + (f"CEVAP: {s['answer']}" if s["answer"] else "cevap bekleniyor"))
        # Yalnız bu görevin mükellefine (hedef firma) ait ya da bu görevde alınmış kararlar girer;
        # başka mükellefin kararı bağlama karışmaz.
        firma = (json.loads(g["target"]) if g["target"] else {}).get("firma")
        kararlar = self.depo.q("SELECT * FROM decisions WHERE task_id=? OR taxpayer=? ORDER BY at DESC LIMIT 20",
                               tid, firma or "")
        if kararlar:
            p.append("\n## Mükellef kararları (kalıcı hafıza)")
            for d in kararlar:
                p.append(f"- {d['taxpayer']}: {d['condition']} → {d['choice']} (dayanak: {d['basis']})")
        adimlar = self.depo.q("SELECT * FROM steps WHERE task_id=? ORDER BY n DESC LIMIT ?", tid, self.ayar.son_adim_sayisi)
        if adimlar:
            son_n = adimlar[0]["n"]
            p.append(f"\n## Son {len(adimlar)} adım (eskiden yeniye)")
            for s in reversed(adimlar):
                p.append(f"### Adım {s['n']}" + (f" · not: {_kisa(s['note'], 300)}" if s["note"] else ""))
                for c in json.loads(s["calls"] or "[]"):
                    # son iki adımın sonuçları geniş verilir (model okuduğu belgenin tamamını görsün),
                    # eskiler kısaltılır
                    sinir = 6000 if s["n"] >= son_n - 1 else 600
                    p.append(f"- {c['arac']}({_kisa(c['girdi'], 300)}) → {_kisa(c['sonuc'], sinir)}")
        if g["last_note"]:
            p.append(f"\n## Çekirdeğin notu\n{g['last_note']}")
        p.append("\nSıradaki adımı araç çağırarak yap.")
        return "\n".join(p)
