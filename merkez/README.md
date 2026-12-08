# merkez

KAOS Dijital Personel'in merkez tarafı: üç Cloudflare Worker'ı. Aralarındaki sözleşme `../mimari/MERKEZ-PROTOKOLU.md`.

| Klasör | Worker | Ne yapar |
| --- | --- | --- |
| `gate/` | `kaos-gate` | Ofis servisi ile panel arasındaki canlı hat (WebSocket): komut ve mesaj aktarımı |
| `model/` | `kaos-model` | Model geçidi: ofisler modele buradan ulaşır; ofis başına sayaç, günlük tavan, askıya alma |
| `panel/` | `kaos-panel` | Arayüz + API + kayıt. Kalıcı veri yalnız Durable Object SQLite deposunda |

Test betikleri her klasörün `test/` altındadır ve yerelde çalışan `wrangler dev` sunucusuna karşı koşar.
Panelin ayrıntısı `panel/README.md` içinde. Kapı ve model geçidi için ayrı README henüz yazılmadı.

## Durum (9 Aralık 2026)

- Yalnız yerelde denendi. Cloudflare'e yayınlanmadı.
- Panel incelemesi sürüyor; bilinen kusurlar `../degisiklikler/ALAZ.md` en üst kayıtta.

## Sır

`.dev.vars`, Worker sırları ve hesap kimliği bu klasöre girmez (`.gitignore` bunları dışarıda tutar).
