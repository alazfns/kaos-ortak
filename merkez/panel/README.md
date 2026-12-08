# kaos-panel

KAOS Dijital Personel merkez paneli: sahibin ofisleri izlediği ve yönettiği ekran + API + kayıt.
Sözleşme: [`mimari/MERKEZ-PROTOKOLU.md`](../../mimari/MERKEZ-PROTOKOLU.md) bölüm 5. Kapı: `../gate`, model geçidi: `../model`.

## Yapı

| Dosya | Ne |
| --- | --- |
| `src/index.ts` | Worker: yönlendirme, köken/X-KAOS/Content-Type denetimi, çerez özeti, kapı bileti, güvenlik başlıkları, HTML kabuğunun CSP'si |
| `src/dizin.ts` | `Dizin` (tekil DO): sahipler, oturumlar, ofis listesi + özet, eşleştirme kodları, hatalı deneme kayıtları |
| `src/ofis.ts` | `OfisKayit` (ofis başına DO): cihaz, nesil, durum, görev, adım, olay, mesaj, komut, kullanım, yönetim bildirimi |
| `src/yonetim.ts` | Kapı / model geçidi yönetim çağrısı (`X-KAOS-Yonetim` imzası) |
| `src/ortak.ts` | HMAC, SHA-256, Crockford kodu, imleç, cevap kalıpları, `KURULUM_KOMUTU` (tek sabit) |
| `public/` | Arayüz: düz ES modülleri (`app.js`, `ofis.js`, `kapi.js`, `ui.js`, `durum.js`, `api.js`), `app.css`, `ikonlar.svg`, `_headers` |
| `test/e2e.mjs` | Uçtan uca test (yalnız Node 22 yerleşikleri) |

Ofis verisi yalnız o ofisin `OfisKayit` nesnesindedir; ofisler arası yalıtım yapıdan gelir. Ofis listesi her ofisi
uyandırmasın diye `OfisKayit` özetini (son kalp, durumlar, etkin iş, askı, nesil) değişince `Dizin`'e yazar.

Statik dosyalar Workers Static Assets ile sunulur; Worker yalnız `/api/*`, `/` ve `/index.html` için çalışır
(`run_worker_first`). Statik dosyaların güvenlik başlıkları `public/_headers` dosyasından gelir.

## Çalıştırma (yerel)

```
cd merkez
npx --no-install wrangler dev -c panel/wrangler.jsonc --port 8797 --ip 127.0.0.1
npx --no-install tsc --noEmit -p panel
node panel/test/e2e.mjs
```

`panel/.dev.vars` yerel test sırlarını tutar (repoya girmez). Biçim:

```
PANEL_SECRET=<en az 32 karakter>
GATE_SECRET=...            # kaos-gate ile aynı
MODEL_SECRET=...           # kaos-model ile aynı
KURULUM_KODU=...           # ilk sahip hesabı için
PANEL_URL=http://127.0.0.1:8797
GATE_URL=ws://127.0.0.1:8799
MODEL_URL=http://127.0.0.1:8798
GATE_YONETIM_URL=http://127.0.0.1:8796/kapi    # testin sahte yönetim sunucusu
MODEL_YONETIM_URL=http://127.0.0.1:8796/model
PBKDF2_TUR=100000
TEST_KISA_SURE=1           # YALNIZ YEREL: eşleştirme kodunun süresi istekle kısaltılabilir
```

**Test:** `node panel/test/e2e.mjs`. 8797'de panel çalışıyorsa ona karşı koşar (sahip kurulmamış, taze durum
olmalı); çalışmıyorsa `wrangler dev`i geçici bir `--persist-to` klasörüyle kendisi başlatır ve kapatır. Kapı ve model
geçidinin yönetim ucu yerine 8796'da sahte bir sunucu açar ve panelin yönetim imzasını orada doğrular.
Süresi geçmiş kod testi `TEST_KISA_SURE=1` iken `POST /api/ofisler/{id}/esleme-kodu {"sure_sn":1}` ile yapılır;
bu değişken yayında tanımlanmazsa `sure_sn` yok sayılır (kod her zaman 15 dakika).

## Güvenlik

- **Parola:** PBKDF2-SHA256, `PBKDF2_TUR` (varsayılan ve üst sınır 100000: Workers WebCrypto daha fazlasını desteklemez),
  kayıt `pbkdf2$sha256$tur$tuz$ozet` (base64url). Özet `Dizin` içinde hesaplanır (Worker'ın 10 ms sınırı dışında).
  Olmayan kullanıcıda da aynı süre harcanır. Karşılaştırmalar sabit sürelidir.
- **Deneme sınırı (15 dk pencere):** kullanıcı adı + IP çifti 5 hata → 429 (`Retry-After`); IP toplamı 20 hata → 429.
  Başarılı giriş o çiftin ve IP'nin sayacını sıfırlar (sınır sahibi kilitlemek için kullanılamaz). Kurulum kodu: IP başına 5.
  Eşleştirme kodu: IP başına 10 yanlış; yanlış / süresi geçmiş / kullanılmış kodun hepsi aynı gövdesiz 404.
- **Oturum:** 32 rastgele bayt (base64url) çerezde; depoda yalnız SHA-256 özeti. 12 saat hareketsizlik, 14 gün mutlak süre.
  Çerez `kaos_oturum; Path=/api; HttpOnly; SameSite=Strict; Secure` (`PANEL_URL` http ise yerel test için Secure atlanır).
- **Durum değiştiren sahip isteği:** `Origin` = panelin kökeni, `X-KAOS: 1`, `Content-Type: application/json`. Giriş ve kurulum dahil.
- **Cihaz uçları:** protokoldeki HMAC imzası, ±300 sn, `nesil` = güncel nesil ve `≥ nesil_min`; iptal edilmiş nesil 403 `iptal`.
- **Başlıklar:** her cevapta nosniff, `Referrer-Policy: no-referrer`, HSTS, `frame-ancestors 'none'`, COOP/CORP.
  HTML kabuğunda `script-src 'self'; style-src 'self'` (satır içi betik/stil yok), `connect-src 'self' <GATE_URL kökeni>`.
- Sırlar, çerez ve gövde loglanmaz; hata logu yalnız yol + hata adı.

## Saklama sınırları (ofis başına)

| Tablo | Sınır | Not |
| --- | --- | --- |
| görev | son 500 (güncellemeye göre) | silinen görevin adımları da silinir |
| adım | görev başına son 300 | |
| olay kimliği (tekilleştirme) | son 2000 | ofis yalnız onaylanmamış olayı yeniden gönderir |
| mesaj | son 500 | |
| komut | son 300 | 24 saatte ofise ulaşmayan komut "süresi doldu" (arayüzde "iletilemedi") |
| yönetim işlemi | son 100 | |
| günlük kullanım | 120 gün | gün sınırı Türkiye saati |

Budama eşik %10 aşılınca yapılır (her yazmada değil).

## Olay işleme

`gorev` görevi yukarı-yazar (eski `guncelleme` ile gelen özet yok sayılır), `adim` adımı ekler (aynı `n` bir kez),
`kullanim` görev ve gün sayaçlarına eklenir (giriş ya da çıkış yoksa sıfır yazılmaz, "bilinmeyen" sayılır),
`komut` komut kaydını uygulandı/reddedildi yapar, `tani` son tanı özetini saklar. Aynı olay kimliği ikinci kez
işlenmez; sayaçlar çift artmaz. Bilinmeyen tür kaydedilir ama işlenmez. Geçersiz olay `reddedilen` listesinde döner.

## Yönetim bildirimi (kapı + model geçidi)

Eşleştirme, cihaz iptali ve askı, kapıya (`POST /v1/admin/office {"office","gen_min","closed"}`) ve model geçidine
(`POST /v1/yonetim/ofis {"ofis","nesil_min","askida"}`) `X-KAOS-Yonetim` imzasıyla bildirilir. Yol: service binding
(`GATE` / `MODEL`) varsa o, yoksa `GATE_YONETIM_URL` / `MODEL_YONETIM_URL` + yol. Bildirim her zaman o anki tam
durumdur (idempotent). Ulaşmazsa işlem kaydı "iletilemedi" kalır, arayüzde hata ve sonraki deneme zamanıyla görünür;
alarm 1 dk, 5 dk, 15 dk, 1 sa, sonra 6 saatte bir yeniden dener; ofis ayrıntısı her açıldığında da (en sık 5 sn'de bir) denenir.

## Yayın (elle)

1. Sırlar: `wrangler secret put PANEL_SECRET` (≥32 rastgele karakter), `GATE_SECRET` (kaos-gate ile aynı),
   `MODEL_SECRET` (kaos-model ile aynı), `KURULUM_KODU`.
2. `wrangler.jsonc` → `vars`: `PANEL_URL` (https), `GATE_URL` (wss), `MODEL_URL` (https).
3. `services` bloğunu açın (`GATE` → kaos-gate, `MODEL` → kaos-model). Açılmazsa `*_YONETIM_URL` doldurulmalı.
4. `TEST_KISA_SURE` yayında TANIMLANMAZ.
5. İlk girişte kurulum kodu ile sahip hesabı açılır; sonra `KURULUM_KODU` işlevsizdir.
