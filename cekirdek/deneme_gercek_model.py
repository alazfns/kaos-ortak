"""Gerçek bir modelle uçtan uca deneme: gerçek model + SAHTE program (Luca/ETA'ya dokunmaz).

Örnek e-fatura (anonim) çalışma klasörüne yazılır, yetkili "işle" der, çekirdek iş bitene kadar
döner. Sonunda durum, adımlar, giden mesajlar ve kullanım yazdırılır.

Model seçimi ortam değişkenleriyle (anahtar asla dosyaya yazılmaz):
  OpenAI uyumlu (DeepSeek, OpenAI, Gemini OpenAI ucu, OpenRouter, Groq, Ollama...):
    KAOS_MODEL_URL=https://api.deepseek.com  KAOS_MODEL_ANAHTAR=...  KAOS_MODEL_ADI=deepseek-chat
  Claude:
    KAOS_ANTHROPIC_ANAHTAR=...  KAOS_MODEL_ADI=claude-...

Çalıştır:  python deneme_gercek_model.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

KOK = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, KOK)
sys.path.insert(0, os.path.join(KOK, "tests"))

from kaos_cekirdek import Anthropic, Ayar, AracKaydi, Cekirdek, ModelKatmani, OpenAIUyumlu  # noqa: E402
from kaos_cekirdek.standart import standart_araclar  # noqa: E402
from test_degerlendirme import ubl  # noqa: E402
from yardimci import YETKILI, SahteProgram, araclar_kur  # noqa: E402


def surucu():
    ad = os.environ.get("KAOS_MODEL_ADI", "")
    if os.environ.get("KAOS_ANTHROPIC_ANAHTAR"):
        return Anthropic(os.environ["KAOS_ANTHROPIC_ANAHTAR"], ad or "claude-sonnet-5-5")
    if os.environ.get("KAOS_MODEL_URL"):
        return OpenAIUyumlu(os.environ["KAOS_MODEL_URL"], os.environ.get("KAOS_MODEL_ANAHTAR", "yok"), ad,
                            saglayici=os.environ.get("KAOS_SAGLAYICI", "openai-uyumlu"))
    return None


def main() -> int:
    s = surucu()
    if s is None:
        print("Model ayarı yok. KAOS_MODEL_URL (+ KAOS_MODEL_ANAHTAR, KAOS_MODEL_ADI) ya da KAOS_ANTHROPIC_ANAHTAR ver.")
        return 2
    calisma = tempfile.mkdtemp(prefix="kaos-deneme-")
    with open(os.path.join(calisma, "fatura-1.xml"), "w", encoding="utf-8") as f:
        f.write(ubl())
    program = SahteProgram()
    kayit = araclar_kur(program)
    for a in standart_araclar(calisma):
        kayit.ekle(a)
    ayar = Ayar(office_id="deneme-ofis", yetkililer={YETKILI}, calisma_klasoru=calisma, program="luca",
                en_fazla_model_cagrisi=15, kurallar={
                    "genel": "Kayıt yapmadan önce belgeyi oku. Uydurma tutar yok. Hesap planında olmayan hesabı kullanma.",
                    "fatura": "Alış faturasında mal/hizmet tutarını gider ya da ilgili hesaba, KDV'yi 191'e yaz. "
                              "Bu denemede tek fiş: tutar = ödenecek tutar, hesap = 770 (yetkili kararı: genel yönetim gideri)."})
    model = ModelKatmani({"muhakeme": [s], "siniflandirma": [s]}, olay=print)
    c = Cekirdek(os.path.join(calisma, "is.db"), ayar, model, kayit)
    c.kurtar()
    r = c.kapi.gelen("m1", YETKILI, "Ekteki e-faturayı işle, 770'e yaz.", ["fatura-1.xml"])
    print("kapı:", r)
    if r.get("karar") != "gorev":
        return 1
    c.isci().bir_kez()
    g = c.depo.gorev(r["gorev"])
    print("\nDURUM:", g["status"], "| model çağrısı:", g["model_calls"], "| not:", g["last_note"])
    for st in c.depo.q("SELECT * FROM steps WHERE task_id=? ORDER BY n", r["gorev"]):
        print(f"\n--- adım {st['n']} ({st['model']})" + (f" not: {st['note'][:200]}" if st["note"] else ""))
        for cg in json.loads(st["calls"]):
            print(f"  {cg['arac']}({json.dumps(cg['girdi'], ensure_ascii=False)[:160]}) → "
                  f"{json.dumps(cg['sonuc'], ensure_ascii=False)[:200]}")
    print("\nKALEMLER:")
    for k in c.depo.kalemler(r["gorev"]):
        print(f"  {k['item_id']} sınıf {k['klass']} kanıt={'var' if k['evidence'] else 'yok'}")
    print("\nPROGRAMDAKİ FİŞLER:", program.fisler, "| yazma sayısı:", program.yazma_sayisi)
    print("\nGİDEN MESAJLAR:")
    for m in c.depo.q("SELECT kind, text FROM outbox ORDER BY created_at, rowid"):
        print(f"  [{m['kind']}] {m['text']}")
    print("\nKULLANIM:", c.kullanim_raporu())
    return 0 if g["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
