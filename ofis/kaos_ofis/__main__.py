"""Komut satırı: python -m kaos_ofis <komut>

  esle             bu bilgisayarı panelde açılan ofise bağlar (tek kullanımlık kodla)
  calistir         servisi çalıştırır (ön planda; kurulumda oturum açılışına bağlanır)
  kapat            çalışan servisi düzgünce kapatır (süren araç çağrısının bitmesini bekler)
  durum            görevlerin ve kuyrukların kısa özeti (servise dokunmaz)
  tani             kurulum denetimi: neresi hazır, neresi değil (hiçbir şey değiştirmez)
  deneme           yerel zinciri ağ ve program olmadan sınar
  ofis-durdur      ACİL DURDURMA: yeni adım başlamaz, programa yazılmaz (merkez olmadan da çalışır)
  ofis-devam       durdurulan ofisi yeniden çalıştırır
  yurutucu         masaüstü yürütücüsü (servis ayrı oturumdaysa kullanıcı oturumunda çalışır)
  eklenti-denetle  bir araç eklentisini sözleşmeye göre denetler
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import platform
import socket
import sqlite3
import sys
import tempfile
import time
import uuid

from . import SURUM, eklenti, kendini_sina, makine, tani
from .ayarlar import OfisAyari, guvenli_adres
from .panel_istemci import PanelHatasi, PanelIstemci, esle
from .sifre import KimlikHatasi


def _hata(mesaj: str) -> int:
    print(f"HATA: {mesaj}", file=sys.stderr)
    return 1


def _servis():
    from . import servis   # çekirdeği yükler; yalnız gereken komutlarda alınır
    return servis


# --------------------------------------------------------------------------- esle
def _esle(a) -> int:
    from kaos_cekirdek import depo as D
    s = _servis()
    ayar = OfisAyari.oku(a.dizin)
    if s.calisiyor_mu(ayar):
        return _hata("servis çalışıyor; eşleştirmeden önce kapatın: python -m kaos_ofis kapat")
    panel = (a.panel or ayar.panel_url or "").strip().rstrip("/")
    if not panel:
        return _hata("panel adresi gerekli: --panel https://…")
    if not guvenli_adres(panel):
        return _hata("panel adresi https:// ile başlamalı (anahtarlar bu bağlantıdan gelir)")
    kod = (a.kod or "").strip()
    if not kod:
        try:
            kod = input("Panelde üretilen eşleştirme kodu: ").strip()
        except EOFError:
            kod = ""
    if not kod:
        return _hata("eşleştirme kodu gerekli (panelde ofis sayfasından üretilir, tek kullanımlıktır)")
    iz = makine.parmak()
    cihaz = {"ad": (a.cihaz_adi or socket.gethostname())[:60], "isletim": f"{platform.system()} {platform.release()}"[:60],
             "surum": SURUM}
    if iz:
        cihaz["makine"] = iz
    try:
        j = esle(panel, kod, cihaz, aktivasyon=(a.aktivasyon or "").strip() or None)
    except PanelHatasi as h:
        _hata(h.aciklama)
        # Kurulum penceresi bu kodlara bakar: 3 = aktivasyon kodu gerekli, 4 = aktivasyon kodu yanlış.
        return {"aktivasyon_gerekli": 3, "aktivasyon": 4}.get(h.kod, 1)
    gate, model = j.get("gate") or {}, j.get("model") or {}
    ayar.ofis, ayar.ad, ayar.nesil = str(j["ofis"]), str(j.get("ad") or ""), int(j["nesil"])
    ayar.panel_url = panel
    ayar.gate_url, ayar.model_url = str(gate.get("url") or ""), str(model.get("url") or "")
    if a.program:
        ayar.program = a.program
    # Deneme ofisi işareti yalnız panelden gelir (yönetici verir); her eşleşmede panelin o anki değeri yazılır.
    # Yalnız açık `true` kabul edilir: alan yoksa (eski panel) ya da başka bir değerse kapalıdır.
    # Aktivasyon kodlu eşleşme de aynı cevabı döndürür; işaret iki yoldan da ofise iner.
    ayar.deneme_ofisi = j.get("deneme") is True
    # Önce kimlik, sonra ayar: ayar dosyası yeni nesli gösteriyorsa anahtarı da yerindedir.
    korumali = ayar.kimlik_yaz({"panel_anahtar": j["panel"]["anahtar"], "gate_anahtar": gate.get("anahtar") or "",
                                "model_belirtec": model.get("belirtec") or "", "makine": iz})
    ayar.yaz()
    if os.path.exists(ayar.db_yolu):
        depo = D.Depo(ayar.db_yolu)
        if depo.ofis_durumu("iptal") == "1":      # önceki kimlik iptal edilmişti: yeni eşleştirme onu kapatır
            depo.ofis_durumu_yaz("iptal", "0")
            if depo.ofis_durumu("durduruldu_sebep") == "iptal":
                depo.ofis_durumu_yaz("durduruldu", "0")
                depo.ofis_durumu_yaz("durduruldu_sebep", "")
        durdu = depo.ofis_durdu()
        depo.kapat()
    else:
        durdu = False
    print(f"Eşleşti: {ayar.ad or ayar.ofis} (nesil {ayar.nesil}).")
    print(f"  veri klasörü : {ayar.dizin}")
    print(f"  kimlik       : {'Windows korumasıyla saklandı' if korumali else 'DÜZ DOSYA (yalnız geliştirme)'}")
    print(f"  makine kilidi: {'bu bilgisayara kilitlendi (iz …' + makine.kisa(iz) + ')' if iz else 'YOK (bilgisayarın izi okunamadı)'}")
    print(f"  kapı         : {'var' if ayar.gate_url and gate.get('anahtar') else 'YOK (anlık mesaj ve canlı görünüm kapalı)'}")
    print(f"  model geçidi : {'var' if ayar.model_url and model.get('belirtec') else 'YOK (servis başlamaz)'}")
    if ayar.deneme_ofisi:
        print("  DENEME OFİSİ: Not Defteri deneme aracı ve ortak kurallar açık (panelden işaretli)")
    if durdu:
        print("  DİKKAT: ofis durdurulmuş durumda. Çalıştırmak için: python -m kaos_ofis ofis-devam")
    print("Sıradaki adım: python -m kaos_ofis tani   sonra   python -m kaos_ofis calistir")
    return 0


# --------------------------------------------------------------------------- calistir / kapat
def _baslangic_hatasi(dizin: str | None, mesaj: str) -> None:
    """Servis penceresiz (pythonw) çalıştığında hata ekrana çıkmaz: <veri>/gunluk/baslangic-hata.log dosyasına da yazılır.
    Kurulum dosyası servis ayağa kalkmazsa bu dosyayı gösterir."""
    try:
        yol = os.path.join(dizin or OfisAyari.oku(None).dizin, "gunluk")
    except Exception:
        from .ayarlar import varsayilan_dizin
        yol = os.path.join(varsayilan_dizin(), "gunluk")
    try:
        os.makedirs(yol, exist_ok=True)
        with open(os.path.join(yol, "baslangic-hata.log"), "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {mesaj}\n")
    except OSError:
        pass


def _calistir(a) -> int:
    try:
        from kaos_cekirdek import BaskaSurecCalisiyor
        s = _servis()
    except Exception as h:
        _baslangic_hatasi(a.dizin, f"program yüklenemedi: {type(h).__name__}: {h}")
        raise
    try:
        s.Servis(a.dizin).calistir()
    except s.ServisHatasi as h:
        _baslangic_hatasi(a.dizin, f"servis başlamadı: {h}")
        return _hata(str(h))
    except BaskaSurecCalisiyor:
        return _hata("bu veri klasöründe servis zaten çalışıyor; ikincisi başlatılmadı")
    except Exception as h:
        import traceback
        _baslangic_hatasi(a.dizin, "servis beklenmedik hatayla durdu:\n" + traceback.format_exc())
        raise
    return 0


def _kapat(a) -> int:
    s = _servis()
    ayar = OfisAyari.oku(a.dizin)
    dosya = os.path.join(ayar.dizin, s.KAPAT_DOSYASI)
    if not s.calisiyor_mu(ayar):
        print("Servis çalışmıyor.")
        return 0
    with open(dosya, "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S"))
    print("Kapatma isteği verildi; süren araç çağrısının bitmesi bekleniyor…")
    son = time.time() + float(a.bekle)
    while time.time() < son:
        if not s.calisiyor_mu(ayar):
            print("Servis kapandı.")
            return 0
        time.sleep(0.5)
    return _hata(f"servis {int(a.bekle)} sn içinde kapanmadı (uzun bir araç çağrısı sürüyor olabilir); istek geçerli, beklemeye devam edebilirsiniz")


# --------------------------------------------------------------------------- acil durdurma (yerel)
def _ofis_komutu(a, ad: str) -> int:
    from kaos_cekirdek import depo as D, komut_uygula
    ayar = OfisAyari.oku(a.dizin)
    if not os.path.exists(ayar.db_yolu):
        return _hata("iş deposu henüz yok (servis hiç çalışmamış)")
    depo = D.Depo(ayar.db_yolu)
    try:
        if ad == "ofis_devam" and depo.ofis_durumu("iptal") == "1":
            return _hata("cihaz kimliği merkezden iptal edilmiş; önce yeniden eşleştirin (python -m kaos_ofis esle)")
        ok, sonuc = komut_uygula(depo, str(uuid.uuid4()), ad, None, "yerel")
        if ok and ad == "ofis_devam":
            depo.ofis_durumu_yaz("durduruldu_sebep", "")
    finally:
        depo.kapat()
    print(sonuc)
    return 0 if ok else 1


# --------------------------------------------------------------------------- durum
def _durum(a) -> int:
    s = _servis()
    ayar = OfisAyari.oku(a.dizin)
    print(f"Ofis        : {ayar.ad or '-'} ({(ayar.ofis[:8] + '…') if ayar.ofis else 'eşleştirilmemiş'}), nesil {ayar.nesil}")
    print(f"Veri        : {ayar.dizin}")
    print(f"Servis      : {'çalışıyor' if s.calisiyor_mu(ayar) else 'ÇALIŞMIYOR'}")
    if not os.path.exists(ayar.db_yolu):
        print("İş deposu   : henüz yok")
        return 0
    try:
        db = sqlite3.connect(f"file:{ayar.db_yolu}?mode=ro", uri=True, timeout=5)
        db.row_factory = sqlite3.Row

        def bir(sql: str, *p):
            return db.execute(sql, p).fetchone()[0]

        def ofis_durumu(k: str):
            try:
                r = db.execute("SELECT v FROM office_state WHERE k=?", (k,)).fetchone()
            except sqlite3.Error:
                return None
            return r["v"] if r else None

        durdu, iptal = ofis_durumu("durduruldu") == "1", ofis_durumu("iptal") == "1"
        print(f"Personel    : {'DURDURULDU' + (' (cihaz kimliği iptal edilmiş)' if iptal else '') if durdu else 'çalışıyor'}")
        gorevler = db.execute("SELECT status, COUNT(*) c FROM tasks GROUP BY status ORDER BY c DESC").fetchall()
        print("Görevler    : " + (", ".join(f"{r['status']} {r['c']}" for r in gorevler) or "yok"))
        print(f"Giden kutusu: {bir('SELECT COUNT(*) FROM outbox WHERE state=?', 'kuyrukta')} bekleyen, "
              f"{bir('SELECT COUNT(*) FROM outbox WHERE state=?', 'teslim_belirsiz')} teslimi belirsiz")
        print(f"Açık yazma  : {bir('SELECT COUNT(*) FROM side_effects WHERE state<>?', 'dogrulandi')} niyet (0 olmalı; değilse programdan kontrol edin)")
        son = bir("SELECT MAX(updated_at) FROM tasks")
        print(f"Son hareket : {time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(son)) if son else '-'}")
        db.close()
    except sqlite3.Error as h:
        return _hata(f"iş deposu okunamadı: {h}")
    if os.path.exists(ayar.servis_db_yolu):
        try:
            sdb = sqlite3.connect(f"file:{ayar.servis_db_yolu}?mode=ro", uri=True, timeout=5)
            print(f"Merkeze gidecek: {sdb.execute('SELECT COUNT(*) FROM olay').fetchone()[0]} olay, "
                  f"{sdb.execute('SELECT COUNT(*) FROM mesaj').fetchone()[0]} sohbet satırı")
            sdb.close()
        except sqlite3.Error:
            pass
    return 0


# --------------------------------------------------------------------------- tani
def _denetim(a) -> int:
    """Denetçinin kaydı: işlerin gerçekten bitip bitmediği. Şüpheli iş varsa çıkış kodu 1."""
    from kaos_cekirdek import denetci, tetikci
    from kaos_cekirdek import depo as D
    ayar = OfisAyari.oku(a.dizin)
    if not os.path.exists(ayar.db_yolu):
        print("İş deposu henüz yok: denetlenecek iş yok.")
        return 0
    depo = D.Depo(ayar.db_yolu)
    try:
        if a.simdi:
            denetci.denetle(depo)
        o = denetci.ozet(depo)
        o["tetikci"] = tetikci.ozet(depo)
        o["tetikci"]["kurallar"] = tetikci.kurallar(ayar.cekirdek_ayari())
        o["tetikci"]["acik"] = o["tetikci"]["acik"] and o["tetikci"]["kurallar"]["acik"]
    finally:
        depo.kapat()
    if a.json:
        print(json.dumps(o, ensure_ascii=False, indent=2))
        return 1 if o["sayim"][denetci.SUPHELI] else 0
    print(f"Denetlenen iş: {o['toplam']}")
    for h, ad in denetci.HUKUM_ADI.items():
        print(f"  {ad:<36}: {o['sayim'].get(h, 0)}")
    tk = o["tetikci"]
    print()
    print(f"Tetikçi: {'açık' if tk['acik'] else 'KAPALI'}  (tetiklenen {tk['sayim'][tetikci.YAPILDI]}, "
          f"vazgeçilen {tk['sayim'][tetikci.VAZGECTI]}, tavana dayanan {tk['sayim'][tetikci.TAVAN]})")
    for h in (denetci.TAKILDI, denetci.SUPHELI, denetci.GECIKEN):
        r = tk["kurallar"][h]
        print(f"  {denetci.HUKUM_ADI[h]:<36}: " + ("işlem yok" if r["eylem"] == tetikci.YOK else
              f"{tetikci.EYLEM_ADI[r['eylem']].lower()}, en fazla {r['en_fazla']} kez, {int(r['bekle_sn'] // 60)} dk arayla"))
    for s in tk["son"][:10]:
        print(f"  - {time.strftime('%d.%m %H:%M', time.localtime(s['zaman']))}  {s['gorev']}  {tetikci.EYLEM_ADI[s['eylem']]} "
              f"({s['sira']}/{s['en_fazla'] or '-'}, {s['kaynak']}): {tetikci.SONUC_ADI[s['sonuc']]}")
    if not o["dikkat"]:
        print()
        print("Dikkat isteyen iş yok.")
        return 0
    print()
    print("Dikkat isteyen işler:")
    for d in o["dikkat"]:
        print(f"- {d['gorev']}  {denetci.HUKUM_ADI[d['hukum']]}  (personelin dediği: {d['iddia']}, "
              f"{time.strftime('%d.%m.%Y %H:%M', time.localtime(d['zaman']))})")
        for b in d["bulgular"]:
            kalemler = ", ".join(d["ayrinti"].get(b["kod"]) or [])
            print(f"    {denetci.BULGULAR[b['kod']][1]}" + (f": {kalemler}" if kalemler else ""))
    return 1 if o["sayim"][denetci.SUPHELI] else 0


def _tani(a) -> int:
    s = _servis()
    ayar = OfisAyari.oku(a.dizin)
    kimlik = None
    if ayar.eslesti():
        try:
            kimlik = ayar.kimlik()
        except KimlikHatasi as h:
            print(f"uyarı: {h}", file=sys.stderr)
    sessiz = lambda _m: None  # noqa: E731
    try:
        _, ek = s.eklentileri_yukle(ayar, ayar.cekirdek_ayari(), sessiz)
    except Exception as h:
        ek = None
        print(f"uyarı: eklentiler yüklenemedi ({type(h).__name__}: {h})", file=sys.stderr)
    canli: dict = {}
    if kimlik and guvenli_adres(ayar.panel_url):
        try:
            canli["saat_farki"] = PanelIstemci(ayar.panel_url, ayar.ofis, ayar.nesil, kimlik["panel_anahtar"]).zaman_olc()
        except PanelHatasi:
            pass
    wa = ayar.whatsapp or {}
    if wa.get("acik") and wa.get("dizin"):
        from .kopru import Kopru
        from .servis_depo import ServisDepo
        sdb = ServisDepo(ayar.servis_db_yolu)
        canli["kopru"] = Kopru(wa["dizin"], sdb, ayar.whatsapp_yetkilileri(), ayar.calisma, sessiz).durum()
        sdb.kapat()
    else:
        canli["kopru"] = "yok"
    satirlar = tani.calistir(ayar, kimlik, ek, canli)
    calisiyor = s.calisiyor_mu(ayar)
    satirlar.insert(2, {"ad": "servis", "hal": tani.IYI if calisiyor else tani.UYARI,
                        "aciklama": "çalışıyor" if calisiyor else "çalışmıyor (python -m kaos_ofis calistir)", "deger": calisiyor})
    if a.json:
        print(json.dumps(satirlar, ensure_ascii=False, indent=2))
    else:
        tani.yazdir(satirlar)
    return 1 if any(x["hal"] == tani.KOTU for x in satirlar) else 0


# --------------------------------------------------------------------------- yürütücü
def _yurutucu(a) -> int:
    from kaos_cekirdek import AracKaydi
    from kaos_cekirdek.yurutucu import Yurutucu
    s = _servis()
    ayar = OfisAyari.oku(a.dizin)
    taban = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".kaos")
    yerel = a.yerel or os.path.join(taban, "KAOS", "yurutucu")
    os.makedirs(yerel, exist_ok=True)
    log = s.Gunluk(yerel, on_ek="yurutucu")
    try:
        _, ek = s.eklentileri_yukle(ayar, ayar.cekirdek_ayari(), log)
    except Exception as h:
        return _hata(f"eklentiler yüklenemedi: {type(h).__name__}: {h}")
    kayit = AracKaydi([x for x in ek.araclar if x.masaustu], [k for k in ek.kaynaklar if k.masaustu])
    if not kayit.araclar and not kayit.kaynaklar:
        return _hata("masaüstü aracı tanımlayan eklenti yok; yürütücüye gerek yok")
    log(f"[yürütücü] {len(kayit.araclar)} masaüstü aracı, kullanıcı {getpass.getuser()}; servis bekleniyor")
    y, bilgi, uyarildi = None, None, False
    try:
        while True:
            yeni = s.yurutucu_bilgisi(ayar.dizin)
            if yeni is None and not uyarildi:
                uyarildi = True
                log("[yürütücü] servis henüz yürütücü ucunu açmamış (ya da dosya okunamıyor); bekleniyor")
            # Servis yeniden başlayıp başka porta geçtiyse: yalnız bağlı değilken ve çalışan komut yokken yeniden kurulur.
            if yeni is not None and (y is None or (yeni != bilgi and not y.bagli.is_set() and y.bosta())):
                if y is not None:
                    y.durdur()
                anahtar, port = yeni
                y = Yurutucu(kayit, ("127.0.0.1", port), anahtar, os.path.join(yerel, "komutlar.db"), log=log).baslat()
                bilgi = yeni
                log(f"[yürütücü] servise bağlanılıyor: 127.0.0.1:{port}")
            time.sleep(3)
    except KeyboardInterrupt:
        pass
    finally:
        if y is not None:
            y.durdur()
    return 0


# --------------------------------------------------------------------------- eklenti-denetle
def _eklenti_denetle(a) -> int:
    from kaos_cekirdek import Ayar
    yol = os.path.abspath(a.dosya)
    ad = os.path.splitext(os.path.basename(yol))[0]
    if not os.path.isfile(yol):
        return _hata(f"dosya yok: {yol}")
    with tempfile.TemporaryDirectory(prefix="kaos-eklenti-") as gecici:
        calisma = os.path.join(gecici, "calisma")
        os.makedirs(calisma)
        ortam = {"ayar": Ayar(office_id="denetim", calisma_klasoru=calisma), "veri_dizini": gecici, "calisma_klasoru": calisma,
                 "log": lambda _m: None}
        e = eklenti.yukle({ad: {}}, [os.path.dirname(yol)], ortam, lambda _m: None)
        for x in e.araclar:
            print(f"  {x.yan_etki:<6} {x.ad:<34} kaynak={x.kaynak or '-':<16} masaüstü={'evet' if x.masaustu else 'hayır'} "
                  f"zaman aşımı={int(x.zaman_asimi)} sn")
        for k in e.kaynaklar:
            print(f"  kaynak {k.ad:<34} masaüstü={'evet' if k.masaustu else 'hayır'}")
        for u in e.uyarilar:
            print(f"UYARI {u}")
        for h in e.hatalar:
            print(f"HATA  {h}")
    if e.hatalar:
        print("\nEklenti YÜKLENMEZ: yukarıdaki hatalar düzeltilmeli.")
        return 1
    print(f"\nTanım sözleşmeye uyuyor: {len(e.araclar)} araç, {len(e.kaynaklar)} kaynak, {len(e.receteler)} reçete."
          "\nBu yalnız tanım denetimidir; aracın programdaki davranışı kabul testleriyle ayrıca sınanır.")
    return 0


# --------------------------------------------------------------------------- giriş
def main(argv: list[str] | None = None) -> int:
    for akis in (sys.stdout, sys.stderr):   # eski Windows konsolunda yazılamayan harf komutu düşürmesin
        try:
            akis.reconfigure(errors="replace")
        except Exception:
            pass
    p = argparse.ArgumentParser(prog="python -m kaos_ofis", description="KAOS ofis servisi", epilog=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    alt = p.add_subparsers(dest="komut", metavar="komut")

    def komut(ad: str, yardim: str):
        k = alt.add_parser(ad, help=yardim)
        k.add_argument("--dizin", help="veri klasörü (varsayılan: KAOS_OFIS_DIZIN ya da %%PROGRAMDATA%%\\KAOS\\ofis)")
        return k

    k = komut("esle", "bu bilgisayarı panelde açılan ofise bağlar")
    k.add_argument("--panel", help="panel adresi, https://…")
    k.add_argument("--kod", help="tek kullanımlık eşleştirme kodu (verilmezse sorulur)")
    k.add_argument("--aktivasyon", help="uzaktan kurulumda merkezin ayrıca söylediği aktivasyon kodu (6 rakam)")
    k.add_argument("--program", help="muhasebe programı etiketi: luca | eta")
    k.add_argument("--cihaz-adi", dest="cihaz_adi", help="panelde görünecek bilgisayar adı (varsayılan: bilgisayarın adı)")
    komut("calistir", "servisi çalıştırır")
    k = komut("kapat", "çalışan servisi düzgünce kapatır")
    k.add_argument("--bekle", type=float, default=90.0, help="en çok kaç saniye beklensin (varsayılan 90)")
    komut("durum", "görev ve kuyruk özeti")
    k = komut("denetim", "denetçi kaydı: verilen işler gerçekten bitti mi")
    k.add_argument("--simdi", action="store_true", help="kayda bakmadan önce bir denetim turu çalıştır")
    k.add_argument("--json", action="store_true", help="çıktıyı JSON olarak ver")
    k = komut("tani", "kurulum denetimi")
    k.add_argument("--json", action="store_true", help="çıktıyı JSON olarak ver")
    alt.add_parser("deneme", help="yerel zinciri ağ ve program olmadan sınar")
    komut("ofis-durdur", "acil durdurma: yeni adım başlamaz, programa yazılmaz")
    komut("ofis-devam", "durdurulan ofisi yeniden çalıştırır")
    komut("tetikci-kapat", "tetikçiyi kapatır: denetim sürer, personel kendiliğinden yeniden tetiklenmez")
    komut("tetikci-ac", "tetikçiyi yeniden açar")
    k = komut("yurutucu", "masaüstü yürütücüsü (kullanıcı oturumunda)")
    k.add_argument("--yerel", help="yürütücünün kendi klasörü (varsayılan: %%LOCALAPPDATA%%\\KAOS\\yurutucu)")
    k = alt.add_parser("eklenti-denetle", help="bir araç eklentisini sözleşmeye göre denetler")
    k.add_argument("dosya", help="eklenti dosyası (.py)")
    alt.add_parser("surum", help="sürümü yazar")

    a = p.parse_args(argv)
    if a.komut == "surum":
        print(f"kaos-ofis {SURUM}")
        return 0
    if a.komut == "deneme":
        return 0 if kendini_sina.calistir() else 1
    isleyici = {"esle": _esle, "calistir": _calistir, "kapat": _kapat, "durum": _durum, "denetim": _denetim, "tani": _tani, "yurutucu": _yurutucu,
                "eklenti-denetle": _eklenti_denetle, "ofis-durdur": lambda x: _ofis_komutu(x, "ofis_durdur"),
                "ofis-devam": lambda x: _ofis_komutu(x, "ofis_devam"),
                "tetikci-kapat": lambda x: _ofis_komutu(x, "tetikci_kapat"),
                "tetikci-ac": lambda x: _ofis_komutu(x, "tetikci_ac")}.get(a.komut or "")
    if isleyici is None:
        p.print_help()
        return 2
    return isleyici(a)


if __name__ == "__main__":
    sys.exit(main())
