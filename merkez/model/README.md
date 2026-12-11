# kaos-model

KAOS Dijital Personel'in model geçidi: ofisin model isteğini merkezde tanımlı sağlayıcıya iletir, sayar, tavan uygular.
Sağlayıcı anahtarı yalnız buradadır; ofiste model anahtarı durmaz. Sözleşme:
[`mimari/MERKEZ-PROTOKOLU.md`](../../mimari/MERKEZ-PROTOKOLU.md) bölüm 4. Kapı: `../gate`, panel: `../panel`.

## Yapı

| Dosya | Ne |
| --- | --- |
| `src/index.ts` | Worker ve `OfisModel` (ofis başına bir Durable Object): kimlik, takma ad → model eşlemesi, sağlayıcı çağrısı, sayaç, günlük tavan, hız sınırı, yönetim uçları |
| `test/e2e.mjs` | Uçtan uca test (yalnız Node 22 yerleşikleri), 91 denetim (bölüm 15: `127.0.0.1:8799`'da kendi açtığı sahte Anthropic ucu); yerelde ve yayında aynı dosya (`AYLIK_VAR_TEST=1` ile `AYLIK_TAVAN` varsayılan denetimi de koşar: sunucuyu `--var AYLIK_TAVAN:1` ile başlatıp yalnız o denetimlere bakın, diğerleri tavan yüzünden düşer) |
| `wrangler.jsonc` | Yayın ayarı: `PROFILLER` (Gemini), `SAGLAYICILAR` (`gemini`, `anthropic`), `AI` bağı (Workers AI; varsayılan eşlemede kullanılmıyor); sırlar `MODEL_SECRET`, `GEMINI_API_KEY` |
| `wrangler.yerel.jsonc` | Yerel ayar: Workers AI bağı yok, modelsiz deneme sağlayıcısı (`SAHTE_SAGLAYICI=1`, model adı `yanki`), sahte Anthropic ucuna giden `anthropic` sağlayıcısı (gerçek olmayan düz anahtar) |

Kurallar:

- **Ofis model seçemez.** İstek bir takma ad taşır (`kaos-muhakeme`, `kaos-siniflandirma`); hangi sağlayıcı ve modele
  gideceği `PROFILLER` değişkenindedir. Sağlayıcının model adıyla gelen istek 400 alır.
- **Bir takma ad = bir sağlayıcı + bir model.** Geçit sessizce başka modele geçmez; cevabın `model` alanı gerçek modeli
  söyler (ör. `gemini/gemini-3.5-flash`).
- **İçerik saklanmaz.** Sayaç yalnız sayı tutar. Kullanımı bilinmeyen çağrı sıfır yazılmaz, ayrı sayılır.
- **Sınırlar:** ofis başına dakikada 60 istek (61. istek 429 `hiz`), isteğe bağlı günlük belirteç tavanı (429
  `gunluk_tavan` + `Retry-After`) ve **aylık belirteç tavanı** (429 `aylik_tavan` + ay sonuna kadar `Retry-After`; gövdede
  ayrıca `{"hata":"aylik_tavan"}`). Gün ve ay UTC ile döner. Aylık tavan ofis başına yönetim ucundan yazılır
  (`POST /v1/yonetim/ofis {"ofis","aylik_tavan":N}`, `0` = bu ofiste tavan yok) ya da varsayılan olarak `AYLIK_TAVAN`
  değişkeninden gelir: tek sayı (`"2000000"`, her ofis) ya da `{"<ofis_id>": N, "*": N}`; ofis ayarı değişkenin önündedir;
  ikisi de yoksa tavan yoktur (eski davranış). Tavan, çağrı başında bu ayki toplamla denetlenir: son çağrı tavanı aşabilir
  (çağrının kendisi kesilmez). `X-KAOS-Kalan` günlük ve aylık kalanın küçüğünü verir; `/v1/yonetim/kullanim` cevabı `ay_toplam`
  ve `aylik_tavan_etkin` taşır. Çekirdek 429'u (`model.py`) kota sınıfına koyar: iş "model geçici olarak yanıt vermiyor (kota)"
  diye dış beklemeye geçer ve artan aralıkla yeniden dener.
- Yanlış ya da imzasız yönetim isteği gövdesiz 404 alır.

Varsayılan eşleme `wrangler.jsonc` içindeki `PROFILLER`'dadır. Yayında (11 Aralık 2026, kullanım kaydından doğrulandı):

| Takma ad | Sağlayıcı / model |
| --- | --- |
| `kaos-muhakeme` | `gemini/gemini-3.5-flash` |
| `kaos-siniflandirma` | `gemini/gemini-3.5-flash-lite` |

Gemini, Google'ın OpenAI uyumlu ucundan çağrılır (`SAGLAYICILAR.gemini`, sır `GEMINI_API_KEY`). `wrangler.jsonc` içindeki
`AI` bağı (Workers AI) duruyor ama varsayılan eşlemede kullanılmıyor; `workers-ai` sağlayıcısı yalnız bir profil onu
seçerse çağrılır. Eski not: Workers AI Llama 3.3 şemada tam sayı olan alanı metin olarak veriyordu; çevrim çekirdekte
yapılır (`mimari/ARAC-SOZLESMESI.md` bölüm 2).

## Sağlayıcılar

`SAGLAYICILAR` değişkeni: `{"<ad>": {"taban", "anahtar": "<SIR_ADI>", "tur"?: "openai"|"anthropic", "surum"?}}`.
Anahtarın kendisi değil, Worker sırrının **adı** yazılır. Profil (`PROFILLER` ya da ofis profili):
`{"saglayici", "model", "en_fazla_cikti"?, "en_az_cikti"?, "caba"?}`.

- `openai` (varsayılan): OpenAI uyumlu her uç, `<taban>/chat/completions`, `Authorization: Bearer`.
- `anthropic`: Claude, yerel Messages API (`<taban>/messages`, `x-api-key`, `anthropic-version: 2026-10-21`; `surum` ile
  değişir). OpenAI uyumlu ucu bilerek kullanılmaz: Anthropic belgesi onu "test ve karşılaştırma içindir, üretim için
  değil" diye tanımlıyor ve araç şemasındaki `strict`'i yok sayıyor
  (https://platform.claude.com/docs/en/api/openai-sdk). Geçit çevirir: `system`/`developer` mesajları üstteki `system`'e,
  `tools[].function.parameters` → `input_schema`, `tool_use` ↔ `tool_calls` (kimlik korunur), `tool` mesajları → tek
  `user` mesajında `tool_result`. `temperature`, `thinking` ve `tool_choice` gönderilmez (Opus 5.5'te ilk ikisi ve zorunlu
  araç seçimi 400 verir; düşünme hep açıktır). `caba` → `output_config.effort` (Opus 5.5 varsayılanı `medium`).
  Kullanım: `prompt_tokens` = `input_tokens + cache_read + cache_creation` (önbellek ayrıntısı `prompt_tokens_details`'te),
  `completion_tokens` = `output_tokens` (düşünme belirteçleri dahil, faturalanan). Cevaptaki düşünme blokları ofise gitmez.
  Model reddi (`stop_reason: refusal`) 400 `icerik` olur; faturalanan belirteci sayaca ve tavana yazılır.
- Hata eşlemesi (iki tür): sağlayıcı 429 → 429 `saglayici_kota`; 5xx/529 → 503 `saglayici`; 400/413/422 → 400 `istek`;
  anahtar sırrı yok, sağlayıcı tanımsız, ya da (anthropic) 401/403/404 → 503 `yapilandirma` ("model yapılandırılmamış").
  503 çekirdekte geçicidir: anahtar konunca iş kendiliğinden yürür. Sağlayıcının hata gövdesi ofise aktarılmaz.
- Düşünmesi kapatılamayan modelde düşünme de `max_tokens`'tan yer. Çekirdek varsayılanı 2048 olduğundan Opus profiline
  `en_az_cikti` (ör. 4096) konur; `en_fazla_cikti` üst sınırdır.

## Bir ofisi Opus'a almak (yalnız o ofis)

Varsayılan `PROFILLER` değişmez; ofis profili onun önündedir. Profil haritası **bütünüyle** yazılır (eksik takma ad
`PROFILLER`'dan gelir). Aylık tavan aynı çağrıda konur (maliyet freni; tavan çağrı başında denetlenir, son çağrı aşabilir):

```
POST /v1/yonetim/ofis   (X-KAOS-Yonetim imzalı)
{"ofis": "<deneme ofis kimliği>",
 "profiller": {
   "kaos-muhakeme":      {"saglayici": "anthropic", "model": "claude-opus-5-5", "en_az_cikti": 4096, "en_fazla_cikti": 16000, "caba": "medium"},
   "kaos-siniflandirma": {"saglayici": "anthropic", "model": "claude-opus-5-5", "en_az_cikti": 2048, "en_fazla_cikti": 4096, "caba": "low"}},
 "aylik_tavan": 3000000, "gunluk_tavan": 300000}
```

Yoklama: `POST /v1/yonetim/dene {"takma": "kaos-muhakeme", "ofis": "<kimlik>"}` (ofisin eşlemesiyle tek araç çağrılı
deneme; anahtar yoksa `{"tamam": false, "kod": "yapilandirma"}`). Geri almak: aynı uca `{"ofis", "profiller": {}}`.

## Çalıştırma (yerel)

```
cd merkez
npx --no-install wrangler dev -c model/wrangler.yerel.jsonc --port 8798 --ip 127.0.0.1
npx --no-install tsc --noEmit -p model
node model/test/e2e.mjs
```

`model/.dev.vars` yerel deneme sırrını tutar (repoya girmez):

```
MODEL_SECRET=<en az 32 rastgele karakter>
```

Yerelde model yoktur: deneme sağlayıcısı ilk aracı sabit bir girdiyle çağırır. Bu, zincirin taşıdığını gösterir;
bir işin gerçekten yapıldığını göstermez. Yerelde gerçek modelle iş tamamlanmaz.

## Yayın (elle)

1. Sır: `MODEL_SECRET`. Panelin `MODEL_SECRET` sırrı ile **aynı** olmalıdır; panel ofisin model belirtecini bu sırla
   üretir. Sır git dışı bir dosyada durur.
2. `npx wrangler deploy -c model/wrangler.jsonc --secrets-file <git dışı dosya>` (dosyada `MODEL_SECRET`;
   `GEMINI_API_KEY` aynı dosyada ya da `wrangler secret put GEMINI_API_KEY -c model/wrangler.jsonc` ile). Workers AI bağı yalnız bir profil `workers-ai` seçerse kullanılır (ücretsiz kota günde 10.000 nöron).
3. Doğrulama, yayındaki geçide karşı aynı test (eşlemedeki modele tek küçük gerçek çağrı ve araç çağrısı yoklaması yapar):
   `MODEL_URL=https://kaos-model.<hesap>.workers.dev MODEL_SECRET=<dosyadan> MODEL_CANLI=1 node model/test/e2e.mjs`
4. Model adı ya da sağlayıcı değişince `POST /v1/yonetim/dene {"takma"}` ile model adının geçerli olduğu ve araç
   çağrısı döndüğü yoklanır; test bunu kendisi de yapar.
5. Anthropic için: `npx wrangler secret put ANTHROPIC_API_KEY -c model/wrangler.jsonc` (ya da git dışı sır dosyasına
   ekleyip 2. adım), sonra deploy, sonra yukarıdaki "Bir ofisi Opus'a almak" çağrısı ve `dene` yoklaması.

Sıra: kapıdan sonra, panelden önce (panelin service binding'i `MODEL` bu Worker'ın var olmasını ister).

## Bilinen sınırlar

- Anthropic türü yalnız yerel sahte uca karşı denendi; gerçek API'ye hiç çağrı yapılmadı.
- Yalnız bir model denendi. Yeni bir model, gerçek zincirde en az bir okuma ve bir yazma işi koşulmadan
  "destekleniyor" sayılmaz (`mimari/MIMARI.md` bölüm 20).
- Ofisten gelen istek bir `User-Agent` taşımalıdır; Cloudflare, Python'un varsayılan istemci adını Worker'a
  ulaşmadan 403 (`error code: 1010`) ile reddeder.
- Yük altında ve sağlayıcı kotası dolduğunda davranış ölçülmedi.
- **Makbuz tablosu** (çağrı başına bir satır, son 2000) her çağrıda değil, 50 çağrıda bir (ve nesne her uyanışta ilk
  çağrıda) budanır; tablo en çok ~2050 satıra çıkar. `/izin` (askı, nesil, tavan) bilerek önbelleğe alınmaz: askı ve
  tavan her çağrıda o anki değerle denetlenir.
