"""Yönetim komutları ve ofis geneli acil durdurma (MERKEZ-PROTOKOLU.md bölüm 7). Sahte model + sahte program."""
from __future__ import annotations

import http.server
import json
import os
import sqlite3
import tempfile
import threading
import unittest

from yardimci import YETKILI, SahteProgram, araclar_kur, kur, outbox

from kaos_cekirdek import AracTanimi, Cekirdek, OpenAIUyumlu, SahteModel, komut_uygula
from kaos_cekirdek import depo as D
from kaos_cekirdek.model import Cevap, Istek, cagri


def is_ver(c, msg="m1"):
    return c.kapi.gelen(msg, YETKILI, "Ekteki faturayı işle", ["fatura-1.pdf"])["gorev"]


def kaydet_ve_bitir(belge="A-1"):
    return [
        Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                        cagri("fis_kaydet", kalem="f1", belge_no=belge, tutar=1200.0, hesap="770")]),
        Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaynak belge"),
                        cagri("bitir", ozet="Faturanız kaydedildi.")]),
    ]


class OfisDurdurma(unittest.TestCase):
    def test_durdurulan_ofiste_isci_gorev_almaz_devamda_bitirir(self):
        c, p = kur(SahteModel(kaydet_ve_bitir()))
        self.assertEqual(komut_uygula(c.depo, "k1", "ofis_durdur"), (True, "ofis durduruldu: yeni adım başlamaz, programa yazılmaz"))
        tid = is_ver(c)  # gelen mesaj kabul edilmeye devam eder
        self.assertIsNone(c.isci().bir_kez())
        self.assertEqual(c.depo.gorev(tid)["status"], D.ACCEPTED)
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertTrue(c.durum()["durduruldu"])

        self.assertTrue(komut_uygula(c.depo, "k2", "ofis_devam")[0])
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)

    def test_durdurma_yeniden_baslatmada_surer(self):
        c, p = kur(SahteModel(kaydet_ve_bitir()))
        tid = is_ver(c)
        komut_uygula(c.depo, "k1", "ofis_durdur")
        c2 = Cekirdek(c.db_yolu, c.ayar, c.model, c.araclar, log=lambda _m: None)  # servis yeniden açıldı
        c2.kurtar()
        self.assertIsNone(c2.isci().bir_kez())
        self.assertEqual(c2.depo.gorev(tid)["status"], D.ACCEPTED)
        self.assertEqual(p.yazma_sayisi, 0)

    def test_tur_ortasinda_durdurulursa_kalan_cagrilar_calismaz_yazma_olmaz(self):
        p = SahteProgram()
        db = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
        kayit = araclar_kur(p)

        def oku_ve_durdur(_g):
            komut_uygula(D.Depo(db), "acil-1", "ofis_durdur")  # okuma sürerken merkezden durdurma geldi
            return {"hesaplar": ["770"]}

        kayit.ekle(AracTanimi(ad="plan_oku", aciklama="okur", sema={"type": "object", "properties": {}},
                              yan_etki="okuma", yurut=oku_ve_durdur))
        model = SahteModel([
            Cevap(cagrilar=[cagri("kalem_ekle", kalem="f1", baslik="Fatura 1", tur="yazma"),
                            cagri("plan_oku", kalem="f1"),
                            cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")]),
            Cevap(cagrilar=[cagri("fis_kaydet", kalem="f1", belge_no="A-1", tutar=1200.0, hesap="770")]),
            Cevap(cagrilar=[cagri("kalem_sinifla", kalem="f1", sinif=5, dayanak="kaynak belge"), cagri("bitir", ozet="Tamam.")]),
        ])
        c, _ = kur(model, db=db, program=p)
        c.araclar = kayit
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0, "durdurma geldikten sonra programa yazılmamalı")
        self.assertEqual(c.depo.gorev(tid)["status"], D.RUNNING, "görev kapanmaz, kaldığı yerde bekler")
        self.assertEqual(len(model.istekler), 1, "durdurulmuş ofiste yeni model turu başlamaz")
        adim = json.loads(c.depo.q1("SELECT calls FROM steps WHERE task_id=? ORDER BY n DESC LIMIT 1", tid)["calls"])
        self.assertEqual(adim[-1]["sonuc"], {"hata": "ofis durduruldu, çalıştırılmadı", "denenmedi": True})
        self.assertIsNone(c.depo.gorev(tid)["lock_owner"], "işçi görevi bırakmış olmalı")

        komut_uygula(c.depo, "acil-2", "ofis_devam")
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1, "devamdan sonra tam bir kayıt")

    def test_dugmeye_basmadan_hemen_once_durdurulursa_yazma_olmaz(self):
        p = SahteProgram()
        db = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "is.db")
        kayit = araclar_kur(p)
        asil_ara = kayit.araclar["fis_kaydet"].ara

        def ara_ve_durdur(g):  # mükerrer kontrolü ile yazma arasına durdurma giriyor
            komut_uygula(D.Depo(db), "acil-1", "ofis_durdur")
            return asil_ara(g)

        kayit.araclar["fis_kaydet"].ara = ara_ve_durdur
        c, _ = kur(SahteModel(kaydet_ve_bitir()), db=db, program=p)
        c.araclar = kayit
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0)
        niyet = c.depo.q1("SELECT state FROM side_effects WHERE task_id=?", tid)
        self.assertEqual(niyet["state"], "niyet", "yazma başlamadı: niyet açık, belirsiz değil")
        self.assertEqual(c.depo.gorev(tid)["status"], D.RUNNING)


class GorevKomutlari(unittest.TestCase):
    def test_ayni_komut_bir_kez_uygulanir(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        a = komut_uygula(c.depo, "k-iptal", "gorev_iptal", tid)
        b = komut_uygula(c.depo, "k-iptal", "gorev_iptal", tid)  # kapıdan sonra kalp atışıyla da geldi
        self.assertEqual(a, (True, "görev iptal edildi"))
        self.assertEqual(b, a)
        self.assertEqual(c.depo.gorev(tid)["status"], D.CANCELLED)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", D.CANCELLED], "iptal mesajı bir kez")
        self.assertEqual(c.depo.q1("SELECT COUNT(*) c FROM office_commands")["c"], 1)

    def test_eski_komutun_tekrari_sonraki_komutu_bozmaz(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        komut_uygula(c.depo, "k1", "gorev_duraklat", tid)
        komut_uygula(c.depo, "k2", "gorev_devam", tid)
        komut_uygula(c.depo, "k3", "gorev_duraklat", tid)
        self.assertEqual(komut_uygula(c.depo, "k2", "gorev_devam", tid), (True, "görev devam ediyor"))  # gecikmiş tekrar
        self.assertEqual(c.depo.gorev(tid)["status"], D.PAUSED, "gecikmiş 'devam' yeni 'beklet'i geri almamalı")

    def test_beklet_ve_devam(self):
        c, p = kur(SahteModel(kaydet_ve_bitir()))
        tid = is_ver(c)
        self.assertEqual(komut_uygula(c.depo, "k1", "gorev_duraklat", tid), (True, "görev bekletildi"))
        self.assertIsNone(c.isci().bir_kez())
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(komut_uygula(c.depo, "k2", "gorev_devam", tid), (True, "görev devam ediyor"))
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual([k for k, _ in outbox(c)], ["kabul", D.PAUSED, "devam", "sonuc"])

    def test_reddedilen_komutlar(self):
        c, _ = kur(SahteModel([]))
        tid = is_ver(c)
        self.assertEqual(komut_uygula(c.depo, "k1", "gorev_devam", tid)[0], False, "süren göreve devam uygulanmaz")
        self.assertEqual(komut_uygula(c.depo, "k2", "gorev_iptal", "g-olmayan"), (False, "görev bulunamadı"))
        self.assertEqual(komut_uygula(c.depo, "k3", "gorev_iptal", None), (False, "görev bulunamadı"))
        self.assertEqual(komut_uygula(c.depo, "k4", "dosya_sil", tid), (False, "bilinmeyen komut"))
        komut_uygula(c.depo, "k5", "gorev_iptal", tid)
        self.assertEqual(komut_uygula(c.depo, "k6", "gorev_duraklat", tid), (False, f"görev zaten kapalı ({D.CANCELLED})"))
        self.assertEqual(c.depo.gorev(tid)["status"], D.CANCELLED)

    def test_ek_isleyici_bir_kez_calisir_hatasi_yutulmaz(self):
        c, _ = kur(SahteModel([]))
        sayac = []

        def tani(_gorev):
            sayac.append(1)
            return True, "tanı tamam: 9/9"

        self.assertEqual(komut_uygula(c.depo, "t1", "tani", ek={"tani": tani}), (True, "tanı tamam: 9/9"))
        self.assertEqual(komut_uygula(c.depo, "t1", "tani", ek={"tani": tani}), (True, "tanı tamam: 9/9"))
        self.assertEqual(len(sayac), 1)

        def bozuk(_gorev):
            raise RuntimeError("gizli ayrıntı")

        ok, sonuc = komut_uygula(c.depo, "t2", "tani", ek={"tani": bozuk})
        self.assertFalse(ok)
        self.assertNotIn("gizli", sonuc, "hata ayrıntısı merkeze giden sonuca sızmaz")


class Siniflandirma(unittest.TestCase):
    def test_siniflandirma_cagrisi_konuskan_modele_yer_birakir(self):
        c, _ = kur(SahteModel([]))
        sinif = c.model.profiller["siniflandirma"][0]
        is_ver(c)
        istek = sinif.istekler[-1]
        self.assertGreaterEqual(istek.en_fazla_cikti, 200, "araç çağrısı kısa çıktı sınırında kesilmesin")
        self.assertGreaterEqual(istek.zaman_asimi, 60)


class SemaGecisi(unittest.TestCase):
    def test_surum_2_veritabani_yedeklenip_guncel_surume_yukselir(self):
        yol = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "eski.db")
        eski = sqlite3.connect(yol)
        eski.executescript(D.SEMA.replace("CREATE TABLE IF NOT EXISTS office_state(k TEXT PRIMARY KEY, v TEXT, at REAL);", "")
                           .split("CREATE TABLE IF NOT EXISTS office_commands(")[0]
                           + "CREATE INDEX IF NOT EXISTS ix_tasks_status ON tasks(status);")
        eski.execute("INSERT INTO tasks(id, status, scope) VALUES('g-eski', 'completed', 'eski iş')")
        eski.execute("PRAGMA user_version=2")
        eski.commit()
        self.assertIsNone(eski.execute("SELECT 1 FROM sqlite_master WHERE name='office_state'").fetchone())
        eski.close()

        d = D.Depo(yol)
        self.assertEqual(d.q1("PRAGMA user_version")[0], D.SURUM)
        self.assertEqual(d.gorev("g-eski")["scope"], "eski iş", "eski veri yerinde")
        self.assertFalse(d.ofis_durdu())
        self.assertTrue(komut_uygula(d, "k1", "ofis_durdur")[0])
        self.assertTrue(os.path.exists(yol + ".yedek-v2"), "yükseltmeden önce yedek alınır")
        self.assertIn("wait_kind", {r["name"] for r in d.q("PRAGMA table_info(tasks)")}, "sonradan eklenen sütun gelir")


class IstekEtiketi(unittest.TestCase):
    def _sunucu(self):
        gorulen = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                gorulen.append({k.lower(): v for k, v in self.headers.items()})
                veri = json.dumps({"choices": [{"message": {"content": "tamam"}}]}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(veri)))
                self.end_headers()
                self.wfile.write(veri)

            def log_message(self, *_a):
                pass

        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f"http://127.0.0.1:{s.server_address[1]}/v1", gorulen

    def test_gorev_ve_adim_yalniz_kendi_gecidimize_gider(self):
        taban, gorulen = self._sunucu()
        istek = Istek("muhakeme", "s", "m", etiket={"gorev": "g-abc", "adim": 4})
        OpenAIUyumlu(taban, "anahtar", "kaos-muhakeme", etiket_basliklari=True).cagir(istek)
        OpenAIUyumlu(taban, "anahtar", "baska-saglayici-modeli").cagir(istek)
        self.assertEqual((gorulen[0].get("x-kaos-gorev"), gorulen[0].get("x-kaos-adim")), ("g-abc", "4"))
        self.assertNotIn("x-kaos-gorev", gorulen[1], "üçüncü taraf sağlayıcıya görev kimliği gitmez")

    def test_dongu_istege_gorev_ve_adim_yazar(self):
        model = SahteModel(kaydet_ve_bitir())
        c, _ = kur(model)
        tid = is_ver(c)
        c.isci().bir_kez()
        self.assertEqual([i.etiket for i in model.istekler], [{"gorev": tid, "adim": 1}])


if __name__ == "__main__":
    unittest.main()
