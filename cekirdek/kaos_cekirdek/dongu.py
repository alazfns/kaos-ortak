"""Kesintisiz döngü işçisi (MIMARI.md bölüm 5).

Döngü bizimdir. Bilinen işlem sırası varsa (reçete) adımları kod yürütür, model yalnız yorum
gereken dar soruda çağrılır. Reçete yoksa ya da iş reçeteye uymuyorsa genel model döngüsü çalışır:
model "bu adımda ne yapayım?" sorusuna araç çağırarak cevap verir. Her iki yolda da her adım diske
yazılır ve görev ancak çekirdeğin ölçütüyle biter.
"""
from __future__ import annotations

import hashlib
import json
import os
import uuid

from . import depo as D
from . import kurallar as K
from . import mesajlar as M
from .araclar import (BELIRSIZ, ENGELLENDI, OKUMA, SURUYOR, TAMAMLANDI, TEKRAR_DENENEBILIR, YAZMA, AracHatasi,
                      AracKaydi, KaynakMesgul, MasaustuYok, SahiplikKaybi, SonucBelirsiz, Suruyor,
                      TekrarDenenebilir, sema_hatasi, sema_uydur, sureli, yapardim_kayitlari, yazma_taklit, yazma_yurut)
from .ayar import Ayar
from .model import GECICI, KOTA, Arac, Istek, ModelHatasi, ModelKatmani
from .recete import Bekle, ModelDevralsin, Recete, ReceteBaglami, ReceteBitti, eslestir
from .yurutucu import cagri_baglami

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
- Soru sormadan önce hafiza_ara ile bu mükellefin kararlarına ve önceki cevaplarına bak (programdaki eski kayıtlar
  için emsal_ara aracı varsa onu kullan). Bulunan emsalin kapsamı
  (belge, satır niteliği, dönem) bu kalemle örtüşüyorsa uygula ve dayanağa yaz; örtüşmüyorsa kör uygulama.
- Gerçekten eksik bilgi varsa soru_sor ile sor (kalem kendiliğinden 3 olur). Sorular toplanıp tek mesajla gider.
  Diğer yapılabilir kalemleri durdurma. Kaynak ve uygun emsal/karar yeterliyse sorma, ilerle.
- Emsalin karşılamadığı esaslı yorumla kayıt yapma; önce soru_sor ile öneriyi ve gerekçeyi sor.
- Program uzun bir işlemi sürdürüyorsa (numaralama, gönderim, kabul bekleme) bekle aracıyla süre iste; boş tur atma.
- Veri, tutar, hesap uydurma. Aynı sonuçsuz çağrıyı tekrarlama.
- Bütün kalemler 3-6 arasına gelince bitir aracını kısa bir sonuç özetiyle çağır. Özet yetkiliye gider:
  2-4 kısa cümle, sade Türkçe, model/araç adı yok.
- Devam edemiyorsan sessizce bırakma, yalnız metin yazıp turu bitirme: durum_bildir ile hangi kalemde kaldığını ve
  neden durduğunu bildir. Bilgi eksikse önce soru_sor, program uzun işlem sürdürüyorsa bekle kullan.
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
    Arac("soru_sor", "Yetkiliye gerçekten eksik bir bilgiyi sor. Mükellef, belge/satır, tutar ve gereken bilgiyi yaz. "
                     "Önce hafiza_ara ile bak. Aynı mükellefte aynı koşul daha önce cevaplandıysa soru gitmez, kayıtlı cevap döner.",
         {"type": "object", "properties": {
             "soru": {"type": "string"}, "kalemler": {"type": "array", "items": {"type": "string"}},
             "kosul": {"type": "string", "description": "sorunun konusu, karar_kaydet'teki koşulla aynı biçimde (ör. 'market | temizlik malzemesi')"}},
          "required": ["soru", "kalemler"]}),
    Arac("hafiza_ara", "Bu mükellefin yerel hafızasında ara: geçerli kararlar, daha önce cevaplanmış sorular ve doğrulanmış kayıtlar. "
                      "Yalnız bu mükellef ve ofis geneli kararlar döner; başka mükellefinki dönmez. Sonuç yoksa bu yalnız yerel hafızada "
                      "yok demektir, programdaki eski kayıtları ayrıca programın aracıyla ara.",
         {"type": "object", "properties": {
             "mukellef": {"type": "string"},
             "arama": {"type": "string", "description": "satır niteliği, ürün/hizmet, işlem türü gibi anahtar kelimeler"}},
          "required": ["mukellef", "arama"]}),
    Arac("karar_kaydet", "Yetkilinin verdiği mükellef kararını kalıcı hafızaya yaz.",
         {"type": "object", "properties": {
             "mukellef": {"type": "string"}, "kosul": {"type": "string"},
             "tercih": {"type": "string"}, "dayanak": {"type": "string"},
             "kapsam": {"type": "string", "enum": ["mukellef", "ofis"],
                        "description": "mukellef: yalnız bu mükellef (varsayılan); ofis: ofisin bütün mükellefleri"},
             "belgeler": {"type": "array", "items": {"type": "string"},
                          "description": "kararın verildiği belge/satırlar (ör. 'A-1 satır 3'); kapsam değişince karar kör uygulanmaz"}},
          "required": ["mukellef", "kosul", "tercih", "dayanak"]}),
    Arac("bekle", "Program uzun bir işlemi sürdürüyorsa belirtilen süre bekle, sonra kaldığın yerden devam et.",
         {"type": "object", "properties": {"sebep": {"type": "string"}, "saniye": {"type": "integer", "minimum": 5}},
          "required": ["sebep", "saniye"]}),
    Arac("bitir", "Bütün kalemler 3-6 arasındaysa işi kapat. Özet yetkiliye gider.",
         {"type": "object", "properties": {"ozet": {"type": "string"}}, "required": ["ozet"]}),
    Arac("durum_bildir", "İşi sürdüremiyorsan sessizce bırakma: nerede kaldığını ve neden durduğunu bildir. "
                         "Yalnız kayıttır; izin, karar ya da kalem sınıfı değiştirmez.",
         {"type": "object", "properties": {
             "sebep": {"type": "string", "enum": ["yarim_kaldi", "bilgi_gerekli", "dis_bekleme", "teknik_engel"],
                       "description": "yarim_kaldi: işi bitiremeden bıraktım; bilgi_gerekli: eksik bilgi var (önce soru_sor); "
                                      "dis_bekleme: dış bir sonucu bekliyorum; teknik_engel: araç/program engeli"},
             "kalem": {"type": "string", "description": "kaldığın kalem"},
             "aciklama": {"type": "string", "description": "kısa; yalnız ofiste kalır"}},
          "required": ["sebep"]}),
]
# durum_bildir sebebi → durma sebebi. None: çekirdek kendi gözlemiyle sınıflar (model sınıfı yükseltemez, yalnız
# "beklenen bir şey var" diyerek anında sürdürmeyi kapatabilir).
MODEL_SEBEBI = {"yarim_kaldi": None, "bilgi_gerekli": "bilgi_bekleniyor", "dis_bekleme": "dis_bekleme",
                "teknik_engel": "teknik_engel"}
MODEL_DURDU_NOTU = {"model_durdu": "iş yarım kaldı", "arac_hatasi": "programdan hata alındı",
                    "bilgi_bekleniyor": "eksik bilgi var", "dis_bekleme": "dış bir sonuç bekleniyor",
                    "teknik_engel": "teknik bir engel var"}
CEKIRDEK_ADLARI = {a.ad for a in CEKIRDEK_ARACLARI}
CEKIRDEK_SEMA = {a.ad: a.sema for a in CEKIRDEK_ARACLARI}


def _js(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str, sort_keys=True)


def _tarih(t) -> str | None:
    import datetime
    return datetime.datetime.fromtimestamp(t).strftime("%Y-%m-%d") if t else None


def _kisa(v, n: int = 600) -> str:
    s = v if isinstance(v, str) else _js(v)
    return s if len(s) <= n else s[:n] + "…"


class Isci:
    def __init__(self, depo: D.Depo, model: ModelKatmani, araclar: AracKaydi, ayar: Ayar,
                 ad: str | None = None, log=print, receteler: list[Recete] | None = None,
                 masaustu_hazir=None):
        self.depo = depo
        self.model = model
        self.araclar = araclar
        self.ayar = ayar
        self.ad = ad or f"isci-{os.getpid()}-{uuid.uuid4().hex[:8]}"  # her işçi nesnesi ayrı sahiptir
        self._nesil: dict[str, int] = {}  # kaynak → bu işçinin aldığı kilit nesli
        self.log = log
        self.receteler = receteler or []
        self._ertele: tuple[str, float] | None = None  # (sebep, saniye): tur sonunda dış beklemeye geç
        self._ertele_tur: str | None = None            # bekleme türü (D.BEKLEME_MASAUSTU) ya da None
        self._ertele_kod: str | None = None            # beklemenin durma sebebi (D.DURMA_SEBEPLERI) ya da None
        self._bildirim: dict | None = None             # modelin bu turdaki durum_bildir çağrısı (güvenilmez girdi)
        # masaustu_hazir() → kullanıcının masaüstü oturumuna şu an ulaşılabiliyor mu? Çekirdeği çalıştıran servis
        # verir. Verildiyse: masaüstü yokken masaüstü aracı hiç çalıştırılmaz ve bu yüzden bekleyen iş, masaüstü
        # dönene kadar uyandırılmaz (model çağrısı harcanmaz, iş "takıldı"ya düşmez, süre tavanı işlemez).
        # Verilmediyse masaüstü yokluğu sıradan bir engel gibi işlenir.
        self.masaustu_hazir = masaustu_hazir

    # ------------------------------------------------------------------ sahiplenme
    def sahiplen(self) -> str | None:
        if self.depo.ofis_durdu():   # acil durdurma: hiçbir görev sahiplenilmez, bekleyenler uyandırılmaz
            return None
        t = D.simdi()
        masaustu = self._masaustu_var()
        with self.depo.islem():
            if masaustu is False:
                # Masaüstünü bekleyen iş, masaüstü dönmeden uyandırılmaz. Bekleme bir dakikayı geçtiyse yetkiliye
                # bir kez haber verilir (kısa kopmalarda mesaj gitmez).
                for r in self.depo.q(
                        "SELECT id, sender, channel FROM tasks WHERE status=? AND wait_kind=? AND wait_until<=? AND "
                        "NOT EXISTS (SELECT 1 FROM outbox o WHERE o.key = tasks.id || ':masaustu_bekliyor')",
                        D.WAITING_EXTERNAL, D.BEKLEME_MASAUSTU, t):
                    self.depo.outbox_ekle(f"{r['id']}:masaustu_bekliyor", r["id"], r["sender"], r["channel"], "bilgi",
                                          M.masaustu_bekliyor())
                self.depo.x("UPDATE tasks SET status=?, updated_at=? WHERE status=? AND wait_until<=? "
                            "AND COALESCE(wait_kind,'')<>?", D.RUNNING, t, D.WAITING_EXTERNAL, t, D.BEKLEME_MASAUSTU)
            else:
                if masaustu is True:
                    # Masaüstü geri geldi: bekleyen iş süresi dolmadan uyanır. Beklenen süre çalışma süresinden
                    # sayılmaz (gece kilitli kalan bilgisayar süre tavanını tüketmez).
                    self.depo.x("UPDATE tasks SET status=?, started_at=started_at+(?-updated_at), wait_until=NULL, "
                                "wait_kind=NULL, last_note=?, updated_at=? WHERE status=? AND wait_kind=?",
                                D.RUNNING, t, "Masaüstü oturumu yeniden kullanılabilir: yarım kalan çağrıyı yinele.", t,
                                D.WAITING_EXTERNAL, D.BEKLEME_MASAUSTU)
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

    def _masaustu_var(self) -> bool | None:
        """True / False; servis bildirmiyorsa ya da cevap veremiyorsa None (bilinmiyor)."""
        if self.masaustu_hazir is None:
            return None
        try:
            return bool(self.masaustu_hazir())
        except Exception as h:
            self.log(f"[işçi] masaüstü durumu okunamadı: {h!r}")
            return None

    def _kilidi_yenile(self, tid: str, ek_sn: float = 0.0) -> None:
        self.depo.x("UPDATE tasks SET lock_until=? WHERE id=? AND lock_owner=?",
                    D.simdi() + self.ayar.kilit_suresi_sn + ek_sn, tid, self.ad)

    def _kilidi_birak(self, tid: str) -> None:
        self.depo.x("UPDATE tasks SET lock_owner=NULL, lock_until=NULL WHERE id=? AND lock_owner=?", tid, self.ad)
        # Satır silinmez: nesil sayacı kaynağın ömrü boyunca artar.
        self.depo.x("UPDATE app_locks SET until=0 WHERE task_id=? AND owner=?", tid, self.ad)
        self._nesil.clear()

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
                if self.depo.ofis_durdu():   # görev RUNNING kalır; "devam" gelince kaldığı adımdan sürer
                    self.log(f"[{tid}] ofis durduruldu: adım tamamlandı, yeni adım başlatılmadı")
                    break
                self._kilidi_yenile(tid)
        except SahiplikKaybi as h:
            # Kilit başka işçiye geçmiş: hiçbir şey yazmadan, durumu değiştirmeden bırak.
            self.log(f"[{tid}] bırakıldı: {h}")
        finally:
            self._kilidi_birak(tid)
        return tid

    # ------------------------------------------------------------------ bir tur
    def tur(self, tid: str) -> str:
        self._ertele, self._ertele_tur, self._ertele_kod, self._bildirim = None, None, None, None
        g = self.depo.gorev(tid)
        if g["status"] not in D.YAPILABILIR:
            return g["status"]
        if g["status"] == D.ACCEPTED:
            self.depo.x("UPDATE tasks SET status=?, started_at=COALESCE(started_at, ?), updated_at=? WHERE id=?",
                        D.RUNNING, D.simdi(), D.simdi(), tid)
            g = self.depo.gorev(tid)

        # tavanlar
        if g["model_calls"] >= (g["max_calls"] or 10 ** 9):
            return self._takildi(g, f"model çağrısı tavanı ({g['max_calls']}) doldu", "cagri_tavani")
        if g["started_at"] and D.simdi() - g["started_at"] > (g["max_seconds"] or 10 ** 9):
            return self._takildi(g, "süre tavanı doldu", "sure_tavani")

        # süren bir işlem varsa model çağrılmaz: çekirdek aynı aracı kendi yoklar
        if g["poll"]:
            return self._yoklama_turu(tid, g)

        mesajlar = self.depo.q("SELECT text, attachments FROM task_messages WHERE task_id=? ORDER BY at", tid)
        gorev_metni = " ".join((m["text"] or "") + " " + (m["attachments"] or "") for m in mesajlar)

        # reçete: bilinen işlem sırasını kod yürütür
        rs = json.loads(g["recipe"]) if g["recipe"] else None
        if rs is None:
            ekler = [e for m in mesajlar for e in json.loads(m["attachments"] or "[]")]
            # Saha onayı almamış (canli=False) reçete gerçek ofiste eşleşmez; iş genel döngüye gider.
            adaylar = [x for x in self.receteler if x.canli or self.ayar.deneme_receteleri]
            r = eslestir(adaylar, " ".join(m["text"] or "" for m in mesajlar), ekler)
            rs = {"ad": r.ad if r else None, "adim": 0, "durum": {}, "bitti": False, "devir": None}
            self.depo.x("UPDATE tasks SET recipe=? WHERE id=?", _js(rs), tid)
        if rs["ad"] and not rs["bitti"] and not rs["devir"]:
            return self._recete_turu(tid, g, rs)

        # genel model döngüsü
        araclar = CEKIRDEK_ARACLARI + [a.model_araci() for a in self.araclar.araclar.values()]
        kural_metni, kural_hash, turler = K.sec(self.ayar.kurallar, gorev_metni, self.ayar.program)
        if not g["kind"]:
            self.depo.x("UPDATE tasks SET kind=? WHERE id=?", ",".join(turler) or "genel", tid)
        n = self._sonraki_adim(tid)
        istek = Istek(profil="muhakeme", sistem=SISTEM + "\n\nOfis kuralları:\n" + (kural_metni or "(yok)"),
                      mesaj=self.baglam(tid), araclar=araclar, etiket={"gorev": tid, "adim": n})
        try:
            cevap = self.model.cagir(istek)
        except ModelHatasi as h:
            if h.sinif in (GECICI, KOTA):
                return self._dis_bekle(g, f"model geçici olarak yanıt vermiyor ({h.sinif})", kod="kota")
            return self._takildi(g, f"model hatası: {h.aciklama[:120]}", "model_hatasi")

        self.depo.x("UPDATE tasks SET model_calls=model_calls+1, updated_at=? WHERE id=?", D.simdi(), tid)
        self.depo.kullanim_yaz(tid, n, "muhakeme", cevap.kullanim)

        kayitlar = []
        bitir_ozet = None
        yazma_reddi = False
        yokla = None
        for cg in cevap.cagrilar:
            # adım arasında yetkili komutu (iptal/beklet) geldiyse dur; yazma ortasında kesilmez
            if self.depo.gorev(tid)["status"] != D.RUNNING:
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi,
                                 "sonuc": {"hata": "görev durduruldu, çalıştırılmadı", "denenmedi": True}})
                break
            if self.depo.ofis_durdu():
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi,
                                 "sonuc": {"hata": "ofis durduruldu, çalıştırılmadı", "denenmedi": True}})
                break
            if self._ertele:
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi,
                                 "sonuc": {"hata": "bekleme istendi, çalıştırılmadı", "denenmedi": True}})
                continue
            if cg.ad == "bitir":
                bitir_ozet = str(cg.girdi.get("ozet") or "")
                kayitlar.append({"arac": "bitir", "girdi": cg.girdi, "sonuc": {"durum": "değerlendirilecek"}})
                continue
            a = self.araclar.get(cg.ad)
            if a and a.yan_etki == YAZMA and not cevap.yazma_izni:
                yazma_reddi = True
                kayitlar.append({"arac": cg.ad, "girdi": cg.girdi,
                                 "sonuc": {"hata": "Yedek model programa yazamaz; ana model dönünce yapılacak.",
                                           "denenmedi": True}})
                continue
            sonuc = self._calistir(tid, cg.ad, cg.girdi)
            kayitlar.append({"arac": cg.ad, "girdi": cg.girdi, "sonuc": sonuc})
            if sonuc.get("hal") == SURUYOR:
                yokla = {"arac": cg.ad, "girdi": cg.girdi, "ilk": D.simdi(), "ilerleme": sonuc.get("ilerleme")}

        with self.depo.islem():
            if yokla:
                self.depo.x("UPDATE tasks SET poll=? WHERE id=?", _js(yokla), tid)
            self.depo.x("INSERT INTO steps(task_id,n,at,model,calls,note,rules) VALUES(?,?,?,?,?,?,?)",
                        tid, n, D.simdi(), f"{cevap.kullanim.saglayici}/{cevap.kullanim.model}",
                        _js(kayitlar), (cevap.metin or "")[:2000], f"{self.ayar.kural_surumu}#{kural_hash}")
            if bitir_ozet is not None:
                self.depo.x("UPDATE tasks SET summary=? WHERE id=?", bitir_ozet, tid)
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            return g["status"]
        if yazma_reddi:
            return self._dis_bekle(g, "ana model yanıt vermiyor, yedek model yazma yapamaz", kod="yedek_model")
        if self._ertele:
            self._ilerleme_guncelle(tid, say=self._ertele_tur is None)
            return self._dis_bekle(g, self._ertele[0], self._ertele[1], self._ertele_tur, kod=self._ertele_kod)
        return self._degerlendir(tid, bitir_istendi=bitir_ozet is not None, arac_cagrildi=bool(cevap.cagrilar),
                                 bildirim=self._bildirim)

    def _yoklama_turu(self, tid: str, g) -> str:
        """Süren işlemi modelsiz yokla. İşlem bitene kadar model çağrısı harcanmaz; bitince döngü
        hemen sürer. İlerleme değişiyorsa takılma sayılmaz; tavan aracın `surec_tavani_sn` değeridir."""
        y = json.loads(g["poll"])
        sonuc = self._calistir(tid, y["arac"], y["girdi"], yoklama=True)
        kayit = _js([{"arac": y["arac"], "girdi": y["girdi"], "sonuc": sonuc}])
        son = self.depo.q1("SELECT n, model FROM steps WHERE task_id=? ORDER BY n DESC LIMIT 1", tid)
        with self.depo.islem():
            if son and son["model"] == "yoklama":   # art arda yoklamalar tek adımda tutulur
                self.depo.x("UPDATE steps SET at=?, calls=? WHERE task_id=? AND n=?", D.simdi(), kayit, tid, son["n"])
            else:
                self.depo.x("INSERT INTO steps(task_id,n,at,model,calls,note,rules) VALUES(?,?,?,?,?,?,?)",
                            tid, self._sonraki_adim(tid), D.simdi(), "yoklama", kayit, "", self.ayar.kural_surumu)
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            return g["status"]
        if sonuc.get("hal") == SURUYOR:
            a = self.araclar.get(y["arac"])
            if sonuc.get("ilerleme") != y.get("ilerleme"):
                y["ilerleme"] = sonuc.get("ilerleme")
                self.depo.x("UPDATE tasks SET last_progress_at=?, no_progress=0 WHERE id=?", D.simdi(), tid)
            if a and D.simdi() - y["ilk"] > a.surec_tavani_sn:
                self.depo.x("UPDATE tasks SET poll=NULL WHERE id=?", tid)
                return self._takildi(g, f"{y['arac']} işlemi {int(a.surec_tavani_sn // 60)} dakikada bitmedi "
                                        f"(son durum: {sonuc.get('ilerleme') or sonuc.get('gozlem') or '?'})", "islem_bitmedi")
            self.depo.x("UPDATE tasks SET poll=? WHERE id=?", _js(y), tid)
            return self._dis_bekle(g, self._ertele[0] if self._ertele else "işlem sürüyor",
                                   float(sonuc.get("sonra_sn") or 30), self._ertele_tur, kod=self._ertele_kod)
        self.depo.x("UPDATE tasks SET poll=NULL WHERE id=?", tid)
        if self._ertele:   # yoklama sırasında kaynak meşgul / masaüstü yok
            self.depo.x("UPDATE tasks SET poll=? WHERE id=?", _js(y), tid)
            return self._dis_bekle(g, self._ertele[0], self._ertele[1], self._ertele_tur, kod=self._ertele_kod)
        return self._degerlendir(tid, bitir_istendi=False, arac_cagrildi=True)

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
                        tid, self._sonraki_adim(tid), D.simdi(), f"recete:{recete.ad}@{recete.surum}/{adim.ad}",
                        _js(b.cagrilar), "", self.ayar.kural_surumu)
            self.depo.x("UPDATE tasks SET recipe=?, updated_at=? WHERE id=?", _js(rs), D.simdi(), tid)
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            return g["status"]
        self._ilerleme_guncelle(tid, say=self._ertele_tur is None)
        if model_hatasi is not None:
            if model_hatasi.sinif in (GECICI, KOTA):
                return self._dis_bekle(g, f"model geçici olarak yanıt vermiyor ({model_hatasi.sinif})", kod="kota")
            return self._takildi(g, f"model hatası: {model_hatasi.aciklama[:120]}", "model_hatasi")
        if self._ertele:
            return self._dis_bekle(g, self._ertele[0], self._ertele[1], self._ertele_tur, kod=self._ertele_kod)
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
                    r = c["sonuc"]
                    # Süren işlemin yoklaması ve "kaynak meşgul" tekrarı sonuçsuz tekrar sayılmaz. Hiç denenmemiş
                    # çağrı da (bekleme istendi, yedek model yazamadı, masaüstü yoktu) sayılmaz: engel kalkınca
                    # aynı çağrı yinelenebilmelidir.
                    if isinstance(r, dict) and (r.get("hal") == SURUYOR or r.get("mesgul") or r.get("denenmedi")):
                        continue
                    k = _js(r)
                    sayac[k] = sayac.get(k, 0) + 1
        return any(v >= 2 for v in sayac.values())

    def _kaynak_kilitle(self, tid: str, kaynak: str, sure: float) -> None:
        """Uygulama kilidi: aynı Luca/ETA oturumunu aynı anda tek görev kullanır. Kilit her el
        değiştirdiğinde nesli artar; yazmadan hemen önce nesil yeniden denetlenir (_sahiplik_kontrol)."""
        t = D.simdi()
        with self.depo.islem():
            r = self.depo.q1("SELECT * FROM app_locks WHERE resource=?", kaynak)
            benim = bool(r) and r["task_id"] == tid and r["owner"] == self.ad
            if r and r["until"] > t and not benim:
                if r["task_id"] != tid:
                    raise KaynakMesgul(f"{kaynak} şu an başka bir görevde ({r['task_id']}); biraz sonra yeniden denenecek",
                                       self.ayar.kaynak_mesgul_bekle_sn)
                raise SahiplikKaybi(f"{kaynak} kilidi aynı görev için başka bir işçide ({r['owner']})")
            nesil = r["gen"] if (benim and r["until"] > t and self._nesil.get(kaynak) == r["gen"]) else ((r["gen"] if r else 0) or 0) + 1
            self.depo.x("INSERT OR REPLACE INTO app_locks(resource,task_id,owner,until,gen) VALUES(?,?,?,?,?)",
                        kaynak, tid, self.ad, t + sure, nesil)
            self._nesil[kaynak] = nesil

    def _sahiplik_kontrol(self, tid: str, kaynak: str | None) -> None:
        """Düğmeye basmadan hemen önce: görev ve kaynak kilidi hâlâ bu işçide mi, görev hâlâ sürüyor mu?"""
        t = D.simdi()
        if self.depo.ofis_durdu():
            raise AracHatasi("ofis durduruldu; kayıt yapılmadı")
        g = self.depo.gorev(tid)
        if g["status"] != D.RUNNING:
            raise AracHatasi("görev durduruldu; kayıt yapılmadı")
        if g["lock_owner"] != self.ad or (g["lock_until"] or 0) < t:
            raise SahiplikKaybi(f"görev kilidi artık bu işçide değil (sahip: {g['lock_owner']})")
        if kaynak:
            r = self.depo.q1("SELECT * FROM app_locks WHERE resource=?", kaynak)
            if not r or r["task_id"] != tid or r["owner"] != self.ad or r["gen"] != self._nesil.get(kaynak) \
                    or r["until"] < t:
                raise SahiplikKaybi(f"{kaynak} kilidi artık bu işçide değil")

    def _calistir(self, tid: str, ad: str, girdi: dict, yoklama: bool = False) -> dict:
        """Aracı çağrı bağlamıyla çalıştırır: masaüstü yürütücüye giden komut görevi ve kaynağın kilit neslini taşır.
        Nesil işlev olarak verilir, çünkü kilit gövdenin ortasında alınır ve çağrı anında okunmalıdır."""
        a = self.araclar.get(ad) if isinstance(ad, str) else None
        kaynak = a.kaynak if a else None
        with cagri_baglami(gorev=tid, kaynak=kaynak, kilit_nesli=lambda: self._nesil.get(kaynak)):
            return self._calistir_ic(tid, ad, girdi, yoklama)

    def _calistir_ic(self, tid: str, ad: str, girdi: dict, yoklama: bool = False) -> dict:
        try:
            if not isinstance(girdi, dict):
                return {"hata": "Girdi bir nesne olmalı; araç çalıştırılmadı.", "hal": ENGELLENDI}
            if ad in CEKIRDEK_ADLARI:
                girdi = sema_uydur(CEKIRDEK_SEMA[ad], girdi)
                h = sema_hatasi(CEKIRDEK_SEMA[ad], girdi)
                if h:
                    return {"hata": f"Girdi şemaya uymuyor ({h}); araç çalıştırılmadı.", "hal": ENGELLENDI}
                return self._cekirdek_araci(tid, ad, girdi)
            a = self.araclar.get(ad)
            if not a:
                return {"hata": f"böyle bir araç yok: {ad}", "hal": ENGELLENDI}
            girdi = sema_uydur(a.model_araci().sema, girdi)
            h = sema_hatasi(a.model_araci().sema, girdi)
            if h:
                return {"hata": f"Girdi şemaya uymuyor ({h}); araç çalıştırılmadı.", "hal": ENGELLENDI}
            if self.depo.gorev(tid)["status"] != D.RUNNING:
                return {"hata": "görev durduruldu, çalıştırılmadı", "hal": ENGELLENDI}
            if not yoklama and self._tekrar_mi(tid, ad, girdi):
                return {"hata": "Bu çağrı aynı girdiyle iki kez aynı sonucu verdi; tekrar çalıştırılmadı. Başka yol dene ya da sor.",
                        "hal": ENGELLENDI}
            kaynak = self.araclar.kaynaklar.get(a.kaynak) if a.kaynak else None
            if (a.masaustu or (kaynak is not None and kaynak.masaustu)) and self._masaustu_var() is False:
                raise MasaustuYok("kullanıcı oturumu kapalı ya da kilitli")   # araç hiç çalıştırılmaz
            kalem = str(girdi["kalem"]).strip()
            arg = {k: v for k, v in girdi.items() if k != "kalem"}
            on_ek = ""
            if a.kaynak:
                self._kaynak_kilitle(tid, a.kaynak, a.zaman_asimi + self.ayar.kilit_suresi_sn)
                k = self.araclar.kaynaklar.get(a.kaynak)
                if k and not a.hedefsiz:
                    g = self.depo.gorev(tid)
                    hedef = json.loads(g["target"]) if g["target"] else None
                    if not hedef:
                        return {"hata": "Önce hedef_belirle ile firmayı (ve dönemi) belirle; bu araç firma belli olmadan çalışmaz.",
                                "hal": ENGELLENDI}
                    if not k.uyuyor(hedef):
                        k.hedef_sec(hedef)
                        if not k.uyuyor(hedef):
                            return {"hata": f"Programda hedef seçilemedi: {hedef}. Kayıt yapılmadı.", "hal": ENGELLENDI}
                    on_ek = f"{hedef.get('firma')}|{hedef.get('donem', '')}:"
            if not self.depo.kalem(tid, kalem):
                self._kalem_ekle(tid, kalem, kalem, a.yan_etki)
            self._kilidi_yenile(tid, ek_sn=a.zaman_asimi)  # uzun araç sürerken görev kilidi düşmesin
            if a.yan_etki == YAZMA and self.ayar.yalniz_izle:
                # Yazma araçlarının tek geçidi burası (model döngüsü, reçete ve yoklama hep _calistir'den gelir):
                # yalnız izle kipinde düğmeye hiç basılmaz.
                r = yazma_taklit(self.depo, tid, kalem, a, arg, on_ek=on_ek)
                r["hal"] = TAMAMLANDI
                return r
            if a.yan_etki == YAZMA:
                r = yazma_yurut(self.depo, tid, kalem, a, arg, on_ek=on_ek,
                                yazmadan_once=lambda: self._sahiplik_kontrol(tid, a.kaynak))
                r["hal"] = TAMAMLANDI
                return r
            sonuc = sureli(lambda: a.yurut(arg), a.zaman_asimi)
            self.depo.x("UPDATE task_items SET evidence=COALESCE(evidence, ?), updated_at=? WHERE task_id=? AND item_id=?",
                        _js({"okuma": ad, "sonuc": _kisa(sonuc, 300)}), D.simdi(), tid, kalem)
            return {"durum": "tamam", "hal": TAMAMLANDI, "sonuc": sonuc}
        except SahiplikKaybi:
            raise
        except Suruyor as s:
            self._ertele = (f"{ad} sürüyor" + (f" ({s.ilerleme})" if s.ilerleme else ""), s.sonra_sn)
            return {"hal": SURUYOR, "islem": s.islem, "ilerleme": s.ilerleme, "gozlem": s.gozlem, "sonra_sn": s.sonra_sn}
        except MasaustuYok as h:
            self._ertele = (f"masaüstü oturumuna ulaşılamıyor: {h}", 60.0)
            self._ertele_kod = "masaustu_yok"
            sonuc = {"hata": str(h), "hal": ENGELLENDI, "yetenek": "masaustu_yok"}
            if self._masaustu_var() is False:
                # Yokluk servisçe doğrulandı: çağrı denenmedi sayılır, iş masaüstü dönene kadar bekler.
                self._ertele_tur = D.BEKLEME_MASAUSTU
                sonuc["denenmedi"] = True
            return sonuc
        except TekrarDenenebilir as h:  # KaynakMesgul dahil
            self._ertele = (str(h), h.sonra_sn)
            r = {"hata": str(h), "hal": TEKRAR_DENENEBILIR}
            if isinstance(h, KaynakMesgul):
                r["mesgul"] = True
            return r
        except SonucBelirsiz as h:
            return {"hata": str(h), "hal": BELIRSIZ}
        except AracHatasi as h:
            return {"hata": str(h), "hal": ENGELLENDI}
        except Exception as h:  # araç kodu hatası modele sebep olarak döner, döngü düşmez
            self.log(f"[{tid}] {ad} beklenmeyen hata: {h!r}")
            return {"hata": f"araç hatası: {h}", "hal": ENGELLENDI}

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
                # Sonucu belirsiz kalan yazma (program "kaydettim" dedi ya da cevap kayboldu) yeniden yazılmaz; çekirdeğin
                # kendi mesajı kalemi 6 yapmasını ister. Kanıt yok ama belirsiz yazma kaydı var: yalnız 6'ya izin verilir.
                belirsiz = s == D.INCELEME_ACIK and self.depo.q1(
                    "SELECT 1 FROM side_effects WHERE task_id=? AND item_id=? AND state IN ('belirsiz','yurutuldu')", tid, k["item_id"])
                if k["kind"] == YAZMA and not (kanit and "yazma" in kanit) and not belirsiz:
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
            firma = self._hedef_firma(tid)
            kosul = str(g.get("kosul") or "").strip() or None
            onceki = self._onceki_cevap(tid, firma, soru, kosul)
            if onceki:
                return onceki
            with self.depo.islem():
                self.depo.x("INSERT INTO questions(id,task_id,text,item_ids,asked_at,taxpayer,cond) VALUES(?,?,?,?,?,?,?)",
                            D.yeni_id("s-"), tid, soru, json.dumps(kalemler), D.simdi(), firma, kosul)
                for kid in kalemler:
                    self.depo.x("INSERT OR IGNORE INTO task_items(task_id,item_id,title,kind,klass,updated_at) VALUES(?,?,?,?,?,?)",
                                tid, kid, kid, YAZMA, D.DIS_BILGI, D.simdi())
                    self.depo.x("UPDATE task_items SET klass=?, updated_at=? WHERE task_id=? AND item_id=? AND klass IN (1,2)",
                                D.DIS_BILGI, D.simdi(), tid, kid)
            return {"durum": "soru kaydedildi; yapılabilir başka kalem yoksa tek mesajla gönderilecek"}
        if ad == "karar_kaydet":
            kapsam = g.get("kapsam") if g.get("kapsam") in ("mukellef", "ofis") else "mukellef"
            with self.depo.islem():
                # Aynı mükellef + aynı koşul için yeni karar eskisinin yerine geçer (eski silinmez, kapatılır).
                eski = self.depo.x("UPDATE decisions SET replaced_at=? WHERE taxpayer=? AND condition=? AND replaced_at IS NULL",
                                   D.simdi(), g.get("mukellef"), g.get("kosul")).rowcount
                belgeler = [str(x) for x in (g.get("belgeler") or []) if str(x).strip()]
                self.depo.x("INSERT INTO decisions(taxpayer,condition,choice,basis,task_id,at,scope,authority,docs) "
                            "VALUES(?,?,?,?,?,?,?,?,?)", g.get("mukellef"), g.get("kosul"), g.get("tercih"),
                            g.get("dayanak"), tid, D.simdi(), kapsam, self.depo.gorev(tid)["sender"],
                            json.dumps(belgeler, ensure_ascii=False) if belgeler else None)
            return {"durum": "kaydedildi" + (", önceki kararın yerine geçti" if eski else "")}
        if ad == "hafiza_ara":
            return self._hafiza_ara(str(g.get("mukellef") or ""), str(g.get("arama") or ""))
        if ad == "durum_bildir":
            # Güvenilmez girdi: yalnız kayıt ve sebep sınıfı. Kalem sınıfı, yetki ya da karar değişmez.
            kalem = str(g.get("kalem") or "").strip()
            self._bildirim = {"sebep": g["sebep"], "kalem": kalem if kalem and self.depo.kalem(tid, kalem) else None,
                              "aciklama": str(g.get("aciklama") or "")}
            return {"durum": "bildirim kaydedildi; iş ilerlemediyse burada durur ve denetçiye bildirilir"}
        return {"hata": "bilinmeyen çekirdek aracı"}

    # ------------------------------------------------------------------ hafıza (emsal ve önceki cevaplar)
    def _hedef_firma(self, tid: str) -> str | None:
        g = self.depo.gorev(tid)
        return (json.loads(g["target"]) if g and g["target"] else {}).get("firma") or None

    def _onceki_cevap(self, tid: str, firma: str | None, soru: str, kosul: str | None) -> dict | None:
        """Aynı mükellefte aynı koşul (ya da birebir aynı soru) daha önce cevaplandıysa soru yeniden gitmez.
        Önce geçerli karar, sonra başka görevde cevaplanmış soru aranır. Mükellef belli değilse aranmaz:
        bir mükellefin cevabı diğerine uygulanmaz."""
        if not firma:
            return None
        if kosul:
            d = self.depo.q1("SELECT * FROM decisions WHERE replaced_at IS NULL AND condition=? AND "
                             "(lower(taxpayer)=lower(?) OR scope='ofis') ORDER BY at DESC LIMIT 1", kosul, firma)
            if d:
                return {"durum": "sorulmadı: bu koşul için geçerli karar var", "kaynak": "karar", "tercih": d["choice"],
                        "dayanak": d["basis"], "tarih": _tarih(d["at"]), "belgeler": json.loads(d["docs"] or "[]"),
                        "not": "kapsam (belge, satır niteliği, dönem) bu kalemle örtüşmüyorsa farkı yazarak yeni soru sor"}
        sart, deger = ("cond=?", kosul) if kosul else ("lower(text)=lower(?)", soru)
        s = self.depo.q1(f"SELECT * FROM questions WHERE task_id<>? AND answer IS NOT NULL AND lower(taxpayer)=lower(?) "
                         f"AND {sart} ORDER BY answered_at DESC LIMIT 1", tid, firma, deger)
        if s:
            return {"durum": "sorulmadı: bu soru bu mükellefte daha önce cevaplandı", "kaynak": "önceki cevap",
                    "cevap": s["answer"], "soru": s["text"], "tarih": _tarih(s["answered_at"]), "gorev": s["task_id"],
                    "not": "kapsam değiştiyse farkı yazarak yeni soru sor; cevabı kalıcı yapmak için karar_kaydet"}
        return None

    def _hafiza_ara(self, mukellef: str, arama: str) -> dict:
        mukellef = mukellef.strip()
        if not mukellef:
            return {"hata": "mukellef boş"}
        kelimeler = [k for k in arama.casefold().replace("|", " ").split() if len(k) >= 3]

        def uyar(*metinler) -> bool:
            m = " ".join(str(x or "") for x in metinler).casefold()
            return not kelimeler or any(k in m for k in kelimeler)

        bulunan = []
        for d in self.depo.q("SELECT * FROM decisions WHERE replaced_at IS NULL AND (lower(taxpayer)=lower(?) OR scope='ofis') "
                             "ORDER BY at DESC LIMIT 200", mukellef):
            if uyar(d["condition"], d["choice"], d["basis"], d["docs"]):
                bulunan.append({"tur": "karar", "kosul": d["condition"], "tercih": d["choice"], "dayanak": d["basis"],
                                "belgeler": json.loads(d["docs"] or "[]"), "tarih": _tarih(d["at"]), "gorev": d["task_id"],
                                "kapsam": d["scope"]})
        for s in self.depo.q("SELECT * FROM questions WHERE answer IS NOT NULL AND lower(taxpayer)=lower(?) "
                             "ORDER BY answered_at DESC LIMIT 200", mukellef):
            if uyar(s["text"], s["cond"], s["answer"]):
                bulunan.append({"tur": "önceki cevap", "soru": s["text"], "kosul": s["cond"], "cevap": s["answer"],
                                "tarih": _tarih(s["answered_at"]), "gorev": s["task_id"]})
        for r in self.depo.q("SELECT e.tool, e.input, e.updated_at, e.task_id, t.target FROM side_effects e "
                             "JOIN tasks t ON t.id=e.task_id WHERE e.state='dogrulandi' ORDER BY e.updated_at DESC LIMIT 500"):
            firma = (json.loads(r["target"]) if r["target"] else {}).get("firma") or ""
            if firma.casefold() == mukellef.casefold() and uyar(r["input"]):
                bulunan.append({"tur": "doğrulanmış kayıt", "arac": r["tool"], "girdi": json.loads(r["input"] or "{}"),
                                "tarih": _tarih(r["updated_at"]), "gorev": r["task_id"]})
        return {"mukellef": mukellef, "arama": arama, "sayi": len(bulunan), "bulunan": bulunan[:12],
                "not": ("yerel hafızada sonuç yok; bu programda kayıt olmadığı anlamına gelmez" if not bulunan else
                        "emsali uygulamadan önce kapsamı (belge, satır niteliği, dönem) bu kalemle karşılaştır")}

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

    def _ilerleme_guncelle(self, tid: str, say: bool = True) -> int:
        """`say=False`: ilerleme varsa kaydedilir ama ilerlemesiz tur sayılmaz (iş kendi dışındaki bir sebeple,
        ör. masaüstü yokluğu yüzünden durduysa bu onun takılması değildir)."""
        g = self.depo.gorev(tid)
        imza = self._imza(tid)
        onceki = g["sig"] if g["sig"] is not None else _js([[], 0, 0, 0, None])  # ilk tur boş durumla kıyaslanır
        if imza == onceki:
            ilerlemesiz = (g["no_progress"] or 0) + (1 if say else 0)
            self.depo.x("UPDATE tasks SET no_progress=? WHERE id=?", ilerlemesiz, tid)
        else:
            ilerlemesiz = 0
            self.depo.x("UPDATE tasks SET sig=?, no_progress=0, last_progress_at=? WHERE id=?", imza, D.simdi(), tid)
        return ilerlemesiz

    def _durma_sinifi(self, tid: str) -> str:
        """Çekirdeğin kendi gözlemi: son model adımındaki program araçlarının hepsi hata verdiyse araç hatası,
        yoksa personel işi yarım bırakmıştır (araçsız/boş cevap, sonuçsuz tekrar, reddedilen bitirme)."""
        son = self.depo.q1("SELECT calls FROM steps WHERE task_id=? AND model<>'' AND model<>'yoklama' "
                           "ORDER BY n DESC LIMIT 1", tid)
        cagrilar = [c for c in json.loads(son["calls"] or "[]") if c.get("arac") not in CEKIRDEK_ADLARI] if son else []
        if cagrilar and all(isinstance(c.get("sonuc"), dict) and "hata" in c["sonuc"] for c in cagrilar):
            return "arac_hatasi"
        return "model_durdu"

    def _durma_kaydi(self, tid: str, kod: str, kaynak: str = "cekirdek", kalem: str | None = None,
                     not_: str | None = None, tekil: bool = False) -> bool:
        """Kalıcı durma kaydı: görev, son adım, kaldığı kalem, sabit sebep kodu, durumun parmak izi. Çağıranın
        işleminin içinde çalışabilir (kendi işlemini açmaz). Denetçi ve tetikçi bu kaydı hemen işler
        (tetikci.bildirim_isle); dakikalık tur yedektir."""
        if not kalem:
            k = self.depo.q1("SELECT item_id FROM task_items WHERE task_id=? AND klass IN (?,?) ORDER BY rowid LIMIT 1",
                             tid, D.ARASTIRILACAK, D.UYGULANACAK)
            kalem = k["item_id"] if k else None
        adim = self._sonraki_adim(tid) - 1
        imza = hashlib.sha256(self._imza(tid).encode("utf-8")).hexdigest()[:16]
        return self.depo.durma_yaz(tid, kod, kaynak, adim or None, kalem, imza, not_, tekil=tekil)

    def _degerlendir(self, tid: str, bitir_istendi: bool, arac_cagrildi: bool, bildirim: dict | None = None) -> str:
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
        if bildirim is not None:
            # Model "durdum" dedi. Sebebi çekirdeğin sınıfını yükseltemez: "yarım kaldı" çekirdeğin kendi gözlemine
            # bırakılır; model yalnız beklenen bir şey olduğunu söyleyerek anında sürdürmeyi kapatabilir.
            kod = MODEL_SEBEBI.get(bildirim["sebep"]) or self._durma_sinifi(tid)
            if ilerlemesiz > 0:   # bu turda ilerleme yok: boş turlar harcamadan burada dur
                return self._takildi(g, f"devam edemedim: {MODEL_DURDU_NOTU[kod]}", kod, kaynak="model",
                                     kalem=bildirim["kalem"], not_=bildirim["aciklama"])
            self._durma_kaydi(tid, kod, "model", bildirim["kalem"], bildirim["aciklama"])
        son = g["last_progress_at"] or g["started_at"] or D.simdi()
        if ilerlemesiz >= self.ayar.ilerlemesiz_tur_siniri and D.simdi() - son >= self.ayar.ilerlemesiz_sure_sn:
            return self._takildi(g, f"{ilerlemesiz} turdur yeni bilgi, kayıt ya da kanıt yok", self._durma_sinifi(tid))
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
                self._durma_kaydi(tid, "bilgi_bekleniyor", tekil=True)
                return D.WAITING_INFORMATION
            ozet = g["summary"] or ""
            if self.ayar.yalniz_izle:
                ozet = M.yapardim(ozet, yapardim_kayitlari(self.depo, tid))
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

    def _takildi(self, g, sebep: str, kod: str, kaynak: str = "cekirdek", kalem: str | None = None,
                 not_: str | None = None) -> str:
        tid = g["id"]
        with self.depo.islem():
            self.depo.durum_yaz(tid, D.STUCK, sebep)
            self._durma_kaydi(tid, kod, kaynak, kalem, not_)
            sayi = self.depo.q1("SELECT COUNT(*) c FROM outbox WHERE task_id=? AND kind='takildi'", tid)["c"]
            self.depo.outbox_ekle(f"{tid}:stuck:{sayi}", tid, g["sender"], g["channel"], "takildi", M.takildi(sebep))
        return D.STUCK

    def _dis_bekle(self, g, sebep: str, saniye: float | None = None, tur: str | None = None, kod: str | None = None) -> str:
        """`kod`: bu bekleme bir durmaysa (kota, yedek model, masaüstü yok) sebebi; olağan bekleme (bekle aracı, süren
        işlem, kaynak meşgul) durma sayılmaz ve kaydedilmez. Aynı sebep aynı durumla yinelenirse kayıt bir kez yazılır."""
        if kod:
            self._durma_kaydi(g["id"], kod, tekil=True)
        tid = g["id"]
        if saniye is None:
            sira = self.depo.q1("SELECT COUNT(*) c FROM steps WHERE task_id=? AND note LIKE '[dış bekleme]%'", tid)["c"]
            saniye = self.ayar.dis_bekleme_sn[min(sira, len(self.ayar.dis_bekleme_sn) - 1)]
            with self.depo.islem():
                self.depo.x("INSERT INTO steps(task_id,n,at,model,calls,note) VALUES(?,?,?,?,?,?)",
                            tid, self._sonraki_adim(tid), D.simdi(), "", "[]", f"[dış bekleme] {sebep}")
        self.depo.x("UPDATE tasks SET status=?, wait_until=?, wait_kind=?, last_note=?, updated_at=? WHERE id=?",
                    D.WAITING_EXTERNAL, D.simdi() + saniye, tur, sebep, D.simdi(), tid)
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
        kararlar = self.depo.q("SELECT * FROM decisions WHERE replaced_at IS NULL AND "
                               "(task_id=? OR taxpayer=? OR scope='ofis') ORDER BY at DESC LIMIT 20", tid, firma or "")
        if kararlar:
            p.append("\n## Mükellef kararları (kalıcı hafıza)")
            for d in kararlar:
                belgeler = json.loads(d["docs"] or "[]")
                p.append(f"- {d['taxpayer']}: {d['condition']} → {d['choice']} (dayanak: {d['basis']}"
                         + (", ofis geneli" if d["scope"] == "ofis" else "")
                         + (f", kapsadığı belgeler: {', '.join(belgeler)}" if belgeler else "") + ")")
        if firma:
            n = self.depo.q1("SELECT COUNT(*) c FROM questions WHERE answer IS NOT NULL AND task_id<>? AND lower(taxpayer)=lower(?)",
                             tid, firma)["c"]
            if n:
                p.append(f"\n(Bu mükellefte başka işlerde cevaplanmış {n} soru var; sormadan önce hafiza_ara ile bak.)")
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
