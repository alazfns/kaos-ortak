# cekirdek: KAOS ofis çekirdeği (A1)

Modelden bağımsız, iş bitene kadar kendi başına süren döngü. Tasarım: [`../mimari/MIMARI.md`](../mimari/MIMARI.md).
Python 3.11+, **yalnız standart kütüphane** (ofise ek paket kurulmaz).

Durum (9 Aralık 2026): 102 test sahte model + sahte programla geçiyor. Gerçek modelle (Workers AI, merkezdeki model geçidi üzerinden) sınama defterinde bir okuma işi uçtan uca tamamlandı; ayrıntı `../mimari/MIMARI.md` bölüm 20. Gerçek Luca/ETA ve canlı ofiste **denenmedi**. Sahte araç testi müşteri işinin yapıldığına kanıt değildir.

Araç, köprü ve panel bu çekirdeğe [`../mimari/ARAC-SOZLESMESI.md`](../mimari/ARAC-SOZLESMESI.md) ile takılır.

## Parçalar
| Dosya | Ne |
|---|---|
| `kaos_cekirdek/depo.py` | SQLite iş deposu: görev, kalem, adım, yazma niyeti, soru, karar, gelen/giden mesaj, kullanım |
| `kaos_cekirdek/model.py` | Model sözleşmesi + sürücüler: `OpenAIUyumlu` (OpenAI, DeepSeek, Gemini OpenAI ucu, OpenRouter, Groq, Ollama), `Anthropic`, test için `SahteModel`. Yedek zinciri; onaysız yedek yazamaz |
| `kaos_cekirdek/araclar.py` | Araç sözleşmesi; sonucun beş hâli (`Suruyor`, `TekrarDenenebilir`, `Engellendi`, `SonucBelirsiz`); girdi şema denetimi (öncesinde kayıpsız tür çevrimi: `sema_uydur`); yazma = niyet → mükerrer kontrolü → sahiplik kontrolü → yürüt → geri oku; açılışta yarım niyetleri programdan okuyup kapatma |
| `kaos_cekirdek/recete.py` | Bilinen iş sırasını kodun yürüttüğü reçeteler. İçindeki e-fatura reçetesi **deneme**dir (`canli=False`), gerçek ofiste eşleşmez |
| `kaos_cekirdek/kapi.py` | Yetki (boş liste = kimse), tekilleştirme, dur/beklet/iptal/devam, ek toplama, iş/sohbet/cevap ayrımı, tek kabul |
| `kaos_cekirdek/dongu.py` | İşçi: sahiplen, tur (reçete / modelsiz yoklama / model), checkpoint, "bitti" ölçütü (kural 11'in 6 sınıfı), program kilidi ve nesli, firma doğrulaması, ilerlemesizlik ve tavanlar, dış bekleme |
| `kaos_cekirdek/kurallar.py` | Görev türüne göre kural bölümü seçimi + hash |
| `kaos_cekirdek/belge.py`, `standart.py` | Deterministik e-fatura (UBL-TR) okuyucu ve aracı |
| `kaos_cekirdek/cekirdek.py` | Hepsini birleştiren servis, outbox gönderimi ve teslim durumları, tek süreç kilidi, kullanım raporu |
| `tests/` | `test_kabul` (mimari 13.2), `test_degerlendirme` (dış değerlendirme, sürücü HTTP), `test_saha` (Ediz incelemesinin istediği senaryolar) |
| `deneme_gercek_model.py` | Gerçek model + sahte programla uçtan uca deneme |

## Test
```
cd cekirdek/tests
python -B -m unittest test_kabul test_degerlendirme test_saha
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
- Sözleşme Ediz'in araç envanterine göre düzeltilir; gerçek Luca/ETA araçları ondan sonra bağlanır.
- Hizmet ile masaüstü yürütücü arasındaki haberleşme (Alaz tarafı).
- Modele fotoğraf/PDF gönderme ve sürücü yetenek matrisi.
- WhatsApp köprüsünün gelen/giden klasörleri `calistir_sonsuz` içindeki `gelen_oku` / `gonder` fonksiyonlarına bağlanır.
- Gate (panel) bağlantısı, kalp atışı, acil dur.
