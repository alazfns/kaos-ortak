# kaos-model

KAOS Dijital Personel'in model geçidi: ofisin model isteğini merkezde tanımlı sağlayıcıya iletir, sayar, tavan uygular.
Sağlayıcı anahtarı yalnız buradadır; ofiste model anahtarı durmaz. Sözleşme:
[`mimari/MERKEZ-PROTOKOLU.md`](../../mimari/MERKEZ-PROTOKOLU.md) bölüm 4. Kapı: `../gate`, panel: `../panel`.

## Yapı

| Dosya | Ne |
| --- | --- |
| `src/index.ts` | Worker ve `OfisModel` (ofis başına bir Durable Object): kimlik, takma ad → model eşlemesi, sağlayıcı çağrısı, sayaç, günlük tavan, hız sınırı, yönetim uçları |
| `test/e2e.mjs` | Uçtan uca test (yalnız Node 22 yerleşikleri), 67 denetim; yerelde ve yayında aynı dosya (`AYLIK_VAR_TEST=1` ile `AYLIK_TAVAN` varsayılan denetimi de koşar: sunucuyu `--var AYLIK_TAVAN:1` ile başlatıp yalnız o denetimlere bakın, diğerleri tavan yüzünden düşer) |
| `wrangler.jsonc` | Yayın ayarı: `AI` bağı (Workers AI), `PROFILLER`, `SAGLAYICILAR`; tek sır `MODEL_SECRET` |
| `wrangler.yerel.jsonc` | Yerel ayar: Workers AI bağı yok, modelsiz deneme sağlayıcısı (`SAHTE_SAGLAYICI=1`, model adı `yanki`) |

Kurallar:

- **Ofis model seçemez.** İstek bir takma ad taşır (`kaos-muhakeme`, `kaos-siniflandirma`); hangi sağlayıcı ve modele
  gideceği `PROFILLER` değişkenindedir. Sağlayıcının model adıyla gelen istek 400 alır.
- **Bir takma ad = bir sağlayıcı + bir model.** Geçit sessizce başka modele geçmez; cevabın `model` alanı gerçek modeli
  söyler (`workers-ai/@cf/meta/…`).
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

Yayındaki eşleme (9 Aralık 2026): iki takma ad da Workers AI `@cf/meta/llama-3.3-70b-instruct-fp8-fast`. Bu model
araç çağrısı yapıyor, ama şemada tam sayı olan alanı metin olarak veriyor; çevrim çekirdekte yapılır
(`mimari/ARAC-SOZLESMESI.md` bölüm 2). Başka bir sağlayıcı (`openai` türü: OpenAI uyumlu her uç) `SAGLAYICILAR`
değişkenine eklenir, anahtarı Worker sırrı olur.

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
2. `npx wrangler deploy -c model/wrangler.jsonc --secrets-file <git dışı dosya>`. Workers AI bağı ek yetki ya da
   ücretli plan istemedi; ücretsiz kota günde 10.000 nörondur, aşılınca çağrı hata verir.
3. Doğrulama, yayındaki geçide karşı aynı test (Workers AI'ya tek küçük gerçek çağrı ve araç çağrısı yoklaması yapar):
   `MODEL_URL=https://kaos-model.<hesap>.workers.dev MODEL_SECRET=<dosyadan> MODEL_CANLI=1 node model/test/e2e.mjs`
4. Model adı ya da sağlayıcı değişince `POST /v1/yonetim/dene {"takma"}` ile model adının geçerli olduğu ve araç
   çağrısı döndüğü yoklanır; test bunu kendisi de yapar.

Sıra: kapıdan sonra, panelden önce (panelin service binding'i `MODEL` bu Worker'ın var olmasını ister).

## Bilinen sınırlar

- Yalnız bir model denendi. Yeni bir model, gerçek zincirde en az bir okuma ve bir yazma işi koşulmadan
  "destekleniyor" sayılmaz (`mimari/MIMARI.md` bölüm 20).
- Ofisten gelen istek bir `User-Agent` taşımalıdır; Cloudflare, Python'un varsayılan istemci adını Worker'a
  ulaşmadan 403 (`error code: 1010`) ile reddeder.
- Yük altında ve günlük nöron kotası dolduğunda davranış ölçülmedi.
