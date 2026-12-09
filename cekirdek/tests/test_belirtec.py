"""Belirteç sayımı: önbellek okuma/yazma alanlarının sağlayıcı cevabından okunması ve usage şeması."""
from __future__ import annotations

import os
import sqlite3
import tempfile
import unittest
from unittest import mock

from yardimci import SahteProgram  # noqa: F401  (yol ayarı için)

from kaos_cekirdek import depo as D
from kaos_cekirdek import model as M
from kaos_cekirdek.model import Anthropic, Arac, Istek, Kullanim, OpenAIUyumlu

ISTEK = Istek(profil="muhakeme", sistem="s", mesaj="m", araclar=[])


def _openai(usage: dict) -> Kullanim:
    r = {"model": "m-1", "choices": [{"message": {"content": "x"}}], "usage": usage}
    with mock.patch.object(M, "_post", return_value=r):
        return OpenAIUyumlu("http://x/v1", "a", "m-1", saglayici="deneme").cagir(ISTEK).kullanim


def _anthropic(usage: dict) -> Kullanim:
    r = {"model": "c-1", "content": [{"type": "text", "text": "x"}], "usage": usage}
    with mock.patch.object(M, "_post", return_value=r):
        return Anthropic("a", "c-1", taban_url="http://x").cagir(ISTEK).kullanim


class KullanimOkuma(unittest.TestCase):
    def test_anthropic_onbellek_yazma_ve_okuma(self):
        k = _anthropic({"input_tokens": 50, "output_tokens": 9, "cache_read_input_tokens": 5,
                        "cache_creation_input_tokens": 700})
        self.assertEqual((k.giris, k.onbellek, k.cikis, k.yazma), (50, 5, 9, 700))

    def test_anthropic_alan_yoksa_sifir(self):
        k = _anthropic({"input_tokens": 3, "output_tokens": 1})
        self.assertEqual((k.onbellek, k.yazma), (0, 0))

    def test_gemini_uyumlu_cached_tokens(self):
        # Gemini'nin OpenAI uyumlu ucu: usage.prompt_tokens_details.cached_tokens
        k = _openai({"prompt_tokens": 1200, "completion_tokens": 80, "total_tokens": 1280,
                     "prompt_tokens_details": {"cached_tokens": 900}})
        self.assertEqual((k.giris, k.onbellek, k.cikis, k.yazma), (1200, 900, 80, 0))

    def test_openai_yazma_alani_varsa_okunur(self):
        k = _openai({"prompt_tokens": 100, "completion_tokens": 5,
                     "prompt_tokens_details": {"cached_tokens": 10, "cache_write_tokens": 60}})
        self.assertEqual((k.onbellek, k.yazma), (10, 60))

    def test_deepseek_tipi_cache_hit(self):
        k = _openai({"prompt_tokens": 100, "completion_tokens": 5, "prompt_cache_hit_tokens": 64})
        self.assertEqual(k.onbellek, 64)

    def test_bozuk_alanlar_cokertmez(self):
        k = _openai({"prompt_tokens": "12", "completion_tokens": None,
                     "prompt_tokens_details": {"cached_tokens": "abc", "cache_write_tokens": -5}})
        self.assertEqual((k.giris, k.onbellek, k.cikis, k.yazma), (12, 0, 0, 0))
        k = _openai({"prompt_tokens": 7, "completion_tokens": 1, "prompt_tokens_details": None})
        self.assertEqual((k.giris, k.onbellek), (7, 0))


class UsageSemasi(unittest.TestCase):
    def test_yazma_sutunu_yazilir_ve_okunur(self):
        d = D.Depo(":memory:")
        d.kullanim_yaz("g1", 1, "muhakeme", Kullanim("anthropic", "c-1", 50, 5, 9, 700))
        d.kullanim_yaz("g1", 2, "muhakeme", Kullanim("sahte", "s", 10, 0, 2))
        satirlar = d.q("SELECT step, cache_write FROM usage ORDER BY id")
        self.assertEqual([(r["step"], r["cache_write"]) for r in satirlar], [(1, 700), (2, 0)])

    def test_eski_veritabani_sutun_eklenerek_yukselir(self):
        yol = os.path.join(tempfile.mkdtemp(prefix="kaos-test-"), "v5.db")
        e = sqlite3.connect(yol)
        e.executescript(D.SEMA.replace(", cache_write INTEGER", ""))
        e.execute("INSERT INTO usage(task_id,step,profile,provider,model,input,cached,output,at) "
                  "VALUES('g-eski',1,'muhakeme','a','m',10,2,3,1.0)")
        e.execute("PRAGMA user_version=5")
        e.commit()
        self.assertNotIn("cache_write", {r[1] for r in e.execute("PRAGMA table_info(usage)")})
        e.close()
        d = D.Depo(yol)
        self.assertEqual(d.q1("PRAGMA user_version")[0], D.SURUM)
        eski = d.q1("SELECT input, cached, cache_write FROM usage WHERE task_id='g-eski'")
        self.assertEqual((eski["input"], eski["cached"], eski["cache_write"]), (10, 2, None), "eski satır korunur, yazma NULL")
        d.kullanim_yaz("g-yeni", 1, "muhakeme", Kullanim("a", "m", 1, 0, 1, 4))
        self.assertEqual(d.q1("SELECT cache_write FROM usage WHERE task_id='g-yeni'")[0], 4)
        self.assertTrue(os.path.exists(yol + ".yedek-v5"), "yükseltmeden önce yedek alınır")


if __name__ == "__main__":
    unittest.main()
