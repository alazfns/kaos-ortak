# kaos-gate

KAOS Dijital Personel'in kapısı: panel sekmesi ile ofis servisi arasında anlık mesaj, acil komut ve canlı olay taşıyan
Worker. Sözleşme: [`mimari/MERKEZ-PROTOKOLU.md`](../../mimari/MERKEZ-PROTOKOLU.md) bölüm 3. Panel: `../panel`, model geçidi: `../model`.

## Yapı

| Dosya | Ne |
| --- | --- |
| `src/index.ts` | Worker ve `OfficeGate` (ofis başına bir Durable Object): iki WebSocket ucu, mesaj kuyruğu, komut, canlı olay, yönetim ucu |
| `test/e2e.mjs` | Uçtan uca test: Node sahip sekmesi + gerçek Python ofis istemcisi (`ofis/kaos_ofis/kapi_istemci.py`), 45 denetim |
| `wrangler.jsonc` | Tek bağ `OFFICE_GATE`; tek sır `GATE_SECRET` |

Kapı veritabanı değildir. Tuttuğu her şey kısa ömürlüdür:

| Ne | Ne kadar |
| --- | --- |
| Ofisin "aldım" demediği mesaj | ofis alana kadar |
| Görülmüş mesaj kimliği (çift gönderimi önler) | 7 gün |
| Bekleyen komut | 15 dakika (geç kalan komutu panel kalp atışıyla iletir) |
| Son durum / cevap olayı (`recent`) | son 50 |
| Canlı olay (`events`) | son 40; yeni bağlanan sekmeye yeniden oynatılır |

`recent` ve `events` bellekte tutulur, depoya en çok 30 sn'de bir yazılır (her olayda bir depo yazması yerine; bekleyen
yazma nesneyi uyutmaz). Nesne çökerse ya da yeniden yüklenirse (yayın, bellek tahliyesi) son ≤ 30 sn'nin canlı olayları
yeniden oynatılmaz; kalıcı kayıt panelde olduğu için bu kabul edilen kayıptır. Bekleyen mesaj ve komut her zaman hemen yazılır.

Yanlış her isteğe (bilinmeyen yol, sahte ya da süresi geçmiş bilet, imzasız yönetim) aynı gövdesiz 404 döner; kapı
yapısını ele vermez. Askıya alınan ya da kimlik nesli düşen ofisin açık bağlantısı 4403 `revoked` ile kapatılır.
Kapanış ve açılış açık sekmelere `presence` ile duyurulur.

## Çalıştırma (yerel)

```
cd merkez
npm run dev:gate              # wrangler dev, 127.0.0.1:8799
npx --no-install tsc --noEmit -p gate
cd gate && node test/e2e.mjs  # çalışan kapıya karşı koşar
```

`gate/.dev.vars` yerel deneme sırrını tutar (repoya girmez):

```
GATE_SECRET=<en az 32 rastgele karakter>
```

Test `GATE_URL` (varsayılan `ws://127.0.0.1:8799`) ve `GATE_SECRET` ortam değişkenlerini okur; sır verilmezse
`.dev.vars` içinden alır. Python 3.11+ gerekir (ofis istemcisi gerçek koddur, taklit değildir).

## Yayın (elle)

1. Sır: `GATE_SECRET`. Panelin `GATE_SECRET` sırrı ile **aynı** olmalıdır; panel ofis anahtarını ve sahip biletini
   bu sırla üretir. Sır git dışı bir dosyada durur.
2. `npx wrangler deploy -c gate/wrangler.jsonc` (ilk yayında sır `--secrets-file <git dışı dosya>` ile verilir).
3. Doğrulama, yayındaki kapıya karşı aynı test:
   `GATE_URL=wss://kaos-gate.<hesap>.workers.dev GATE_SECRET=<dosyadan> node test/e2e.mjs`
4. Kapı üç Worker'ın ilkidir: panelin service binding'i (`GATE`) bu Worker'ın var olmasını ister.

Protokol değişikliği içeren bir yayından önce o kapıya gerçek bir ofisin bağlı olmadığı doğrulanır. Sırrı değiştirmek
bütün ofis anahtarlarını ve açık biletleri geçersiz kılar; ofislerin yeniden eşleştirilmesi gerekir.

## Bilinen sınırlar

- Yayındaki test, ofis istemcisinin ilk bağlantısında bir kez "bağlandı" duyurusunu 15 saniye içinde göremedi
  (bekleyen mesaj yine teslim edildi); ikinci koşu 45/45 geçti. Neden kesinleştirilmedi.
- Yük altında ölçülmedi. Ücretsiz plan sınırları: protokol belgesi bölüm 9.
