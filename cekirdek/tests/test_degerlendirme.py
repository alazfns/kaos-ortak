"""8 Aralık değerlendirme belgesinden uygulananların testleri + sürücülerin HTTP testleri."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import unittest
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer

from yardimci import YETKILI, SahteProgram, araclar_kur, kur, outbox

from kaos_cekirdek import SahteModel
from kaos_cekirdek import depo as D
from kaos_cekirdek import kurallar as K
from kaos_cekirdek.belge import BelgeHatasi, efatura_oku_metin
from kaos_cekirdek.model import (KALICI, KOTA, Anthropic, Arac, Cevap, Istek, ModelHatasi, OpenAIUyumlu, cagri)
from kaos_cekirdek.standart import standart_araclar
from test_kabul import is_ver, kaydet_ve_bitir

# Örnek, anonim UBL-TR fatura. Gerçek mükellef/VKN değil.
ORNEK_UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
 xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
 xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
 <cbc:ProfileID>TEMELFATURA</cbc:ProfileID>
 <cbc:ID>ORN2026000000001</cbc:ID>
 <cbc:UUID>00000000-0000-0000-0000-000000000001</cbc:UUID>
 <cbc:IssueDate>2026-12-01</cbc:IssueDate>
 <cbc:InvoiceTypeCode>SATIS</cbc:InvoiceTypeCode>
 <cbc:DocumentCurrencyCode>TRY</cbc:DocumentCurrencyCode>
 <cac:AccountingSupplierParty><cac:Party>
  <cac:PartyIdentification><cbc:ID schemeID="VKN">0000000000</cbc:ID></cac:PartyIdentification>
  <cac:PartyName><cbc:Name>ORNEK TEDARIK A.S.</cbc:Name></cac:PartyName>
 </cac:Party></cac:AccountingSupplierParty>
 <cac:AccountingCustomerParty><cac:Party>
  <cac:PartyIdentification><cbc:ID schemeID="VKN">1111111111</cbc:ID></cac:PartyIdentification>
  <cac:PartyName><cbc:Name>ORNEK MUSTERI LTD</cbc:Name></cac:PartyName>
 </cac:Party></cac:AccountingCustomerParty>
 <cac:TaxTotal><cbc:TaxAmount currencyID="TRY">%(kdv)s</cbc:TaxAmount>
  <cac:TaxSubtotal><cbc:TaxableAmount currencyID="TRY">%(mh)s</cbc:TaxableAmount><cbc:TaxAmount currencyID="TRY">%(kdv)s</cbc:TaxAmount>
   <cbc:Percent>20</cbc:Percent><cac:TaxCategory><cac:TaxScheme><cbc:Name>KDV</cbc:Name><cbc:TaxTypeCode>0015</cbc:TaxTypeCode></cac:TaxScheme></cac:TaxCategory>
  </cac:TaxSubtotal></cac:TaxTotal>
 <cac:LegalMonetaryTotal>
  <cbc:LineExtensionAmount currencyID="TRY">%(mh)s</cbc:LineExtensionAmount>
  <cbc:TaxExclusiveAmount currencyID="TRY">%(mh)s</cbc:TaxExclusiveAmount>
  <cbc:TaxInclusiveAmount currencyID="TRY">%(odenecek)s</cbc:TaxInclusiveAmount>
  <cbc:PayableAmount currencyID="TRY">%(odenecek)s</cbc:PayableAmount>
 </cac:LegalMonetaryTotal>
 <cac:InvoiceLine><cbc:ID>1</cbc:ID>
  <cbc:InvoicedQuantity unitCode="KGM">1.125</cbc:InvoicedQuantity>
  <cbc:LineExtensionAmount currencyID="TRY">%(s1)s</cbc:LineExtensionAmount>
  <cac:Item><cbc:Name>Ornek urun A</cbc:Name></cac:Item>
  <cac:Price><cbc:PriceAmount currencyID="TRY">1097.383</cbc:PriceAmount></cac:Price>
 </cac:InvoiceLine>
 <cac:InvoiceLine><cbc:ID>2</cbc:ID>
  <cbc:InvoicedQuantity unitCode="C62">3</cbc:InvoicedQuantity>
  <cbc:LineExtensionAmount currencyID="TRY">30.30</cbc:LineExtensionAmount>
  <cac:Item><cbc:Name>Ornek urun B</cbc:Name></cac:Item>
  <cac:Price><cbc:PriceAmount currencyID="TRY">10.10</cbc:PriceAmount></cac:Price>
 </cac:InvoiceLine>
</Invoice>"""


def ubl(s1="1234.555875", mh="1264.855875", kdv="252.97", odenecek="1517.83"):
    return ORNEK_UBL % {"s1": s1, "mh": mh, "kdv": kdv, "odenecek": odenecek}


class BelgeTestleri(unittest.TestCase):
    def test_ondalik_miktar_ve_yuksek_hassasiyet_korunur(self):
        f = efatura_oku_metin(ubl())
        self.assertEqual(f["fatura_no"], "ORN2026000000001")
        self.assertEqual(f["satici"]["kimlik"], {"VKN": "0000000000"})
        self.assertEqual(f["satirlar"][0]["miktar"], "1.125")
        self.assertEqual(f["satirlar"][0]["tutar"], "1234.555875")  # yuvarlanmadı
        self.assertEqual(Decimal(f["satirlar"][0]["tutar"]) + Decimal("30.30"), Decimal(f["toplam"]["mal_hizmet"]))
        self.assertEqual(f["kontroller"], ["tutarlı"])
        self.assertEqual(f["vergiler"][0]["oran"], "20")

    def test_tutarsizlik_gizlenmez(self):
        f = efatura_oku_metin(ubl(mh="1300.00"))
        self.assertTrue(any("satır toplamı" in k for k in f["kontroller"]))

    def test_doctype_ve_bozuk_xml_reddedilir(self):
        with self.assertRaises(BelgeHatasi):
            efatura_oku_metin('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><Invoice/>')
        with self.assertRaises(BelgeHatasi):
            efatura_oku_metin("<Invoice><bozuk>")
        with self.assertRaises(BelgeHatasi):
            efatura_oku_metin("<Siparis/>")

    def test_arac_calisma_klasoru_disini_okuyamaz(self):
        kok = tempfile.mkdtemp(prefix="kaos-belge-")
        with open(os.path.join(kok, "f.xml"), "w", encoding="utf-8") as f:
            f.write(ubl())
        arac = standart_araclar(kok)[0]
        self.assertEqual(arac.yurut({"dosya": "f.xml"})["fatura_no"], "ORN2026000000001")
        from kaos_cekirdek.araclar import AracHatasi
        with self.assertRaises(AracHatasi):
            arac.yurut({"dosya": "../../Windows/win.ini"})


class KuralTestleri(unittest.TestCase):
    def test_yalniz_ilgili_bolumler_gider_hash_degisir(self):
        kurallar = {"genel": "GENEL", "fatura": "FATURA KURALI", "banka": "BANKA KURALI", "luca": "LUCA"}
        metin, h1, turler = K.sec(kurallar, "Ekteki e-faturayı işle", "luca")
        self.assertIn("FATURA KURALI", metin)
        self.assertNotIn("BANKA KURALI", metin)
        self.assertIn("LUCA", metin)
        self.assertEqual(turler, ["fatura"])
        _, h2, _ = K.sec(kurallar, "banka ekstresini işle", "luca")
        self.assertNotEqual(h1, h2)

    def test_adima_kural_surumu_ve_hash_yazilir_gorev_turu_kaydedilir(self):
        c, _ = kur(SahteModel(kaydet_ve_bitir()), kurallar={"genel": "G", "fatura": "F"}, kural_surumu="1.2")
        tid = is_ver(c, "Ekteki faturayı işle")["gorev"]
        c.isci().bir_kez()
        r = c.depo.q1("SELECT rules FROM steps WHERE task_id=? AND n=1", tid)["rules"]
        self.assertTrue(r.startswith("1.2#"))
        self.assertEqual(c.depo.gorev(tid)["kind"], "fatura")
        self.assertIn("F", c.model.profiller["muhakeme"][0].istekler[0].sistem)


class YedekModelTestleri(unittest.TestCase):
    def test_onaysiz_yedek_yazamaz_is_ana_modeli_bekler(self):
        ana = SahteModel([ModelHatasi(KOTA, "429")], ad="ana")
        yedek = SahteModel(kaydet_ve_bitir()[0:1], ad="yedek")  # yedek yazmaya çalışacak
        c, p = kur(ana, yedek=yedek)
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(p.yazma_sayisi, 0)
        self.assertEqual(c.depo.gorev(tid)["status"], D.WAITING_EXTERNAL)
        self.assertIn("yedek model yazma yapamaz", c.depo.gorev(tid)["last_note"])
        # ana model geri gelir: iş kaldığı yerden, tek kayıtla biter
        c.depo.x("UPDATE tasks SET wait_until=0 WHERE id=?", tid)
        c.model.profiller["muhakeme"] = [SahteModel(kaydet_ve_bitir(), ad="ana")]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)

    def test_kabul_testinden_gecmis_yedek_yazabilir(self):
        ana = SahteModel([ModelHatasi(KOTA, "429")] * 5, ad="ana")
        yedek = SahteModel(kaydet_ve_bitir(), ad="yedek")
        yedek.yedekte_yazabilir = True
        c, p = kur(ana, yedek=yedek)
        tid = is_ver(c)["gorev"]
        c.isci().bir_kez()
        self.assertEqual(c.depo.gorev(tid)["status"], D.COMPLETED)
        self.assertEqual(p.yazma_sayisi, 1)


class OlcumTestleri(unittest.TestCase):
    def test_kullanim_ofis_gorev_tur_model_bazinda(self):
        c, _ = kur(SahteModel(kaydet_ve_bitir(), ad="m1"))
        tid = is_ver(c, "Ekteki faturayı işle")["gorev"]
        c.isci().bir_kez()
        rapor = c.kullanim_raporu()
        self.assertEqual(len(rapor), 1)
        r = rapor[0]
        self.assertEqual((r["office_id"], r["task_id"], r["gorev_turu"], r["model"], r["cagri"]),
                         ("ornek-ofis", tid, "fatura", "m1", 2))


# --------------------------------------------------------------------------- sürücü HTTP testleri
class _Sunucu:
    def __init__(self, cevap_fn):
        self.istekler = []
        dis = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                uzunluk = int(self.headers.get("Content-Length") or 0)
                govde = json.loads(self.rfile.read(uzunluk))
                dis.istekler.append((self.path, {k.lower(): v for k, v in self.headers.items()}, govde))
                kod, cevap = cevap_fn(self.path, govde)
                veri = json.dumps(cevap).encode()
                self.send_response(kod)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(veri)))
                self.end_headers()
                self.wfile.write(veri)

            def log_message(self, *_a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def kapat(self):
        self.srv.shutdown()
        self.srv.server_close()


ISTEK = Istek(profil="muhakeme", sistem="sistem", mesaj="mesaj",
              araclar=[Arac("fis_kaydet", "kaydet", {"type": "object", "properties": {"tutar": {"type": "number"}}})])


class SurucuTestleri(unittest.TestCase):
    def test_openai_uyumlu_arac_cagrisi_ve_kullanim(self):
        s = _Sunucu(lambda p, g: (200, {"model": "x-1", "choices": [{"message": {"content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "fis_kaydet", "arguments": "{\"tutar\": 12.5}"}}]}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "prompt_tokens_details": {"cached_tokens": 40}}}))
        try:
            c = OpenAIUyumlu(s.url + "/v1", "anahtar-ornek", "x-1", saglayici="deneme").cagir(ISTEK)
        finally:
            s.kapat()
        self.assertEqual(c.cagrilar[0].ad, "fis_kaydet")
        self.assertEqual(c.cagrilar[0].girdi, {"tutar": 12.5})
        self.assertEqual((c.kullanim.giris, c.kullanim.onbellek, c.kullanim.cikis), (100, 40, 20))
        yol, basliklar, govde = s.istekler[0]
        self.assertEqual(yol, "/v1/chat/completions")
        self.assertEqual(basliklar["authorization"], "Bearer anahtar-ornek")
        self.assertEqual(govde["tools"][0]["function"]["name"], "fis_kaydet")

    def test_anthropic_arac_cagrisi(self):
        s = _Sunucu(lambda p, g: (200, {"model": "claude-x", "content": [
            {"type": "text", "text": "kaydediyorum"},
            {"type": "tool_use", "id": "t1", "name": "fis_kaydet", "input": {"tutar": 3}}],
            "usage": {"input_tokens": 50, "output_tokens": 9, "cache_read_input_tokens": 5}}))
        try:
            c = Anthropic("anahtar-ornek", "claude-x", taban_url=s.url).cagir(ISTEK)
        finally:
            s.kapat()
        self.assertEqual((c.metin, c.cagrilar[0].ad, c.cagrilar[0].girdi), ("kaydediyorum", "fis_kaydet", {"tutar": 3}))
        yol, basliklar, govde = s.istekler[0]
        self.assertEqual(yol, "/v1/messages")
        self.assertEqual(basliklar["x-api-key"], "anahtar-ornek")
        self.assertEqual(govde["tools"][0]["input_schema"]["properties"]["tutar"]["type"], "number")

    def test_hata_siniflari(self):
        for kod, sinif in ((429, KOTA), (402, KOTA), (401, KALICI), (400, KALICI), (503, "gecici")):
            s = _Sunucu(lambda p, g, k=kod: (k, {"error": "x"}))
            try:
                with self.assertRaises(ModelHatasi) as h:
                    OpenAIUyumlu(s.url, "a", "m").cagir(ISTEK)
                self.assertEqual(h.exception.sinif, sinif, kod)
            finally:
                s.kapat()

    def test_baglanti_yoksa_gecici(self):
        with self.assertRaises(ModelHatasi) as h:
            OpenAIUyumlu("http://127.0.0.1:9", "a", "m").cagir(Istek("muhakeme", "s", "m", zaman_asimi=3))
        self.assertEqual(h.exception.sinif, "gecici")


if __name__ == "__main__":
    unittest.main()
