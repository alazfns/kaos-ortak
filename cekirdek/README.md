# cekirdek: KAOS ofis çekirdeği (A1)

Modelden bağımsız, iş bitene kadar kendi başına süren döngü. Tasarım: [`../mimari/MIMARI.md`](../mimari/MIMARI.md).
Python 3.11+, **yalnız standart kütüphane** (ofise ek paket kurulmaz).

Durum (9 Aralık 2026): 36 test sahte model + sahte programla geçiyor. Gerçek model, gerçek Luca/ETA ve canlı ofiste **denenmedi**.

## Parçalar
| Dosya | Ne |
|---|---|
| `kaos_cekirdek/depo.py` | SQLite iş deposu: görev, kalem, adım, yazma niyeti, soru, karar, gelen/giden mesaj, kullanım |
| `kaos_cekirdek/model.py` | Model sözleşmesi + sürücüler: `OpenAIUyumlu` (OpenAI, DeepSeek, Gemini OpenAI ucu, OpenRouter, Groq, Ollama), `Anthropic`, test için `SahteModel`. Yedek zinciri; onaysız yedek yazamaz |
| `kaos_cekirdek/araclar.py` | Araç sözleşmesi; yazma = niyet → mükerrer kontrolü → yürüt → geri oku; açılışta yarım niyetleri programdan okuyup kapatma |
| `kaos_cekirdek/kapi.py` | Yetki (boş liste = kimse), tekilleştirme, dur/beklet/iptal/devam, ek toplama, iş/sohbet/cevap ayrımı, tek kabul |
| `kaos_cekirdek/dongu.py` | İşçi: sahiplen, tur, checkpoint, "bitti" ölçütü (kural 11'in 6 sınıfı), ilerlemesizlik ve tavanlar, dış bekleme |
| `kaos_cekirdek/kurallar.py` | Görev türüne göre kural bölümü seçimi + hash |
| `kaos_cekirdek/belge.py`, `standart.py` | Deterministik e-fatura (UBL-TR) okuyucu ve aracı |
| `kaos_cekirdek/cekirdek.py` | Hepsini birleştiren servis, outbox gönderimi, kullanım raporu |
| `tests/` | Kabul testleri (mimari 13.2), değerlendirme önerileri, sürücü HTTP testleri |
| `deneme_gercek_model.py` | Gerçek model + sahte programla uçtan uca deneme |

## Test
```
cd cekirdek/tests
python -B -m unittest test_kabul test_degerlendirme
```

## Gerçek modelle deneme (program sahte, Luca/ETA'ya dokunmaz)
```
# yerel model (veri dışarı çıkmaz):
ollama pull qwen2.5:7b
set KAOS_MODEL_URL=http://127.0.0.1:11434/v1
set KAOS_MODEL_ADI=qwen2.5:7b
python cekirdek/deneme_gercek_model.py

# ya da API: KAOS_MODEL_URL + KAOS_MODEL_ANAHTAR + KAOS_MODEL_ADI, veya KAOS_ANTHROPIC_ANAHTAR
```

## Sırada (Ediz tarafı ile)
- Gerçek Luca/ETA araçları bu sözleşmeyle yazılır (`AracTanimi`: yazma araçlarında `anahtar`, `ara`, `geri_oku` zorunlu).
- WhatsApp köprüsünün gelen/giden klasörleri `calistir_sonsuz` içindeki `gelen_oku` / `gonder` fonksiyonlarına bağlanır.
- Gate (panel) bağlantısı, kalp atışı, acil dur.
