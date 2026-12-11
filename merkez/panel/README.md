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
| `public/` | Arayüz: düz ES modülleri (`app.js`, `ofis.js`, `izleme.js` (Ekran bölümü), `kapi.js`, `ui.js`, `durum.js`, `api.js`), `app.css` + üstüne binen Alexandretta teması `tema.css`, yazı tipleri `yazi/` (panelden sunulur, dış istek yok), `ikonlar.svg`, `_headers` |
| `test/e2e.mjs` | Uçtan uca test (yalnız Node 22 yerleşikleri) |

**Ekran** bölümü ofis ekranını yalnız görüntü olarak gösterir (kare kapıdan gelir, saklanmaz; izin ofis başına
`ekran_izin_ac`/`ekran_izin_kapat` komutuyla, varsayılan kapalı; protokol bölüm 11). **Deneme ofisi** işareti
`POST /api/ofisler/{id}/deneme {"acik":bool}` ile (yalnız yönetici) ofis kaydına yazılır ve eşleşme cevabıyla ofise iner
(protokol bölüm 12); panelde ayrı bir düğmesi yoktur, `araclar/merkez.py deneme <ofis> ac|kapat` kullanılır.

Ofis verisi yalnız o ofisin `OfisKayit` nesnesindedir; ofisler arası yalıtım yapıdan gelir. Ofis listesi her ofisi
uyandırmasın diye `OfisKayit` özetini (son kalp, durumlar, etkin iş, askı, nesil) değişince `Dizin`'e yazar. Son kalp
her kalp atışında değiştiği için özet her kalpte yazılır; çevrimiçi eşiği (11 dk) bunu ister, seyreltilmedi (protokol 5.2).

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
bu değişken yayında tanımlanmazsa `sure_sn` yok sayılır (kod her zaman 1 saat).

## Güvenlik

- **Yönetici girişi (DENK yönetici ekranı gibi):** kullanıcı adı, hesap ve davet yok. Tek alan: yönetici parolası.
  Parola Cloudflare sırrı `YONETICI_PAROLASI` (en az 12 karakter; yoksa giriş 503 `parola_ayarli_degil`). Karşılaştırma
  iki tarafın SHA-256 özetiyle sabit sürede. Panel yalnız merkezin (biz); uzak ofisteki kimse panele girmez.
- **Deneme sınırı (15 dk pencere):** IP başına 8 hatalı giriş → 429 (`Retry-After`); doğru giriş sayacı sıfırlar.
  Eşleştirme kodu: IP başına 10 yanlış; yanlış / süresi geçmiş / kullanılmış kodun hepsi aynı gövdesiz 404.
- **Claude / araç erişimi:** `araclar/merkez.py` çerez ve parola kullanmaz; her isteği `PANEL_SECRET` ile imzalar
  (`X-KAOS-Api: zaman.H(PANEL_SECRET, "api:"+zaman+" "+YÖNTEM+" "+yol?sorgu+" "+sha256(gövde))`, ±300 sn).
- **Oturum:** 32 rastgele bayt (base64url) çerezde; depoda yalnız SHA-256 özeti. 12 saat hareketsizlik, 14 gün mutlak süre.
  Çerez `kaos_oturum; Path=/api; HttpOnly; SameSite=Strict; Secure` (`PANEL_URL` http ise yerel test için Secure atlanır).
- **Durum değiştiren sahip isteği:** `Origin` = panelin kökeni, `X-KAOS: 1`, `Content-Type: application/json`. Giriş dahil.
- **Cihaz uçları:** protokoldeki HMAC imzası, ±300 sn, `nesil` = güncel nesil ve `≥ nesil_min`; iptal edilmiş nesil 403 `iptal`.
- **Başlıklar:** her cevapta nosniff, `Referrer-Policy: no-referrer`, HSTS, `frame-ancestors 'none'`, COOP/CORP.
  HTML kabuğunda `script-src 'self'; style-src 'self'` (satır içi betik/stil yok), `connect-src 'self' <GATE_URL kökeni>`.
- Sırlar, çerez ve gövde loglanmaz; hata logu yalnız yol + hata adı.

## Saklama sınırları (ofis başına)

| Tablo | Sınır | Not |
| --- | --- | --- |
| görev | son 500 (güncellemeye göre) | silinen görevin adımları da silinir |
| adım | görev başına son 300 | |
| adım başına belirteç | görev başına son 1000 adım | görev silinince silinir; görev toplamıyla farkı arayüz "adıma bağlanamadı" diye gösterir |
| olay kimliği (tekilleştirme) | son 2000 | ofis yalnız onaylanmamış olayı yeniden gönderir; `gorev` ve `adim` satır yazmaz (eş-güçlü) |
| mesaj | son 500 | |
| komut | son 300 | 24 saatte ofise ulaşmayan komut "süresi doldu" (arayüzde "iletilemedi") |
| yönetim işlemi | son 100 | |
| denetim (işin son hükmü) | son 1000 iş | |
| denetim kaydı | son 5000 satır | ofiste tamamı durur (`audit_log`) |
| tetikleme kaydı | son 5000 satır | ofiste tamamı durur (`triggers`) |
| günlük kullanım | 120 gün | gün sınırı Türkiye saati |

Budama eşik %10 aşılınca yapılır (her yazmada değil). Satır okumasını düşük tutmak için (Durable Object SQLite okunan
satırı faturalar) tablolar her yazmada `COUNT(*)` ile taranmaz:

- Sıra numaralı tablolar (olay kimliği, mesaj, yönetim işlemi, denetim kaydı, tetikleme kaydı) yazıldıkları istekte
  `MAX(sira) - MIN(sira)` ile ölçülür (dizinden iki satır); sınırın %10 fazlasını aşınca alttan budanır.
- Görev başına adım ve adım belirteci, o istekte adım yazılan görev için `MAX(n) - MIN(n)` ile ölçülür.
- Görev, denetim (son hüküm), komut ve günlük kullanım tam budaması en çok saatte bir koşar (`meta.son_budama`);
  arada 50 yeni görev / denetim / komut satırı birikirse beklemeden koşar. Bir tablo en çok sınırın %10 fazlası ya da
  bir saatlik giriş kadar büyür.
- Etkin iş sayısı `meta.etkin_is`'te durur; yalnız bir görevin durumu değişince (ya da görev budanınca) yeniden sayılır.
- Meta yazımı değer değişmediyse yapılmaz (kalpte aynı durum, sayılar, sürüm yeniden yazılmaz).

Yerel testte (`TEST_KISA_SURE=1`) ofis ayrıntısı `tablo_sayilari` alanını da verir; e2e testi sınırları buna bakarak denetler.
Yayında bu alan yoktur.

## Olay işleme

`gorev` görevi yukarı-yazar (eski `guncelleme` ile gelen özet yok sayılır), `adim` adımı ekler (aynı `n` bir kez),
`kullanim` görev ve gün sayaçlarına eklenir (giriş ya da çıkış yoksa sıfır yazılmaz, "bilinmeyen" sayılır),
`komut` komut kaydını uygulandı/reddedildi yapar, `tani` son tanı özetini saklar, `denetim` işin son hükmünü yukarı-yazar
(eski `zaman` ile gelen hüküm yok sayılır) ve denetim kaydına bir satır ekler, `tetik` tetikleme kaydına bir satır ekler
(eylem ve sonuç sabit listeden değilse reddedilir). Aynı olay kimliği ikinci kez
işlenmez; sayaçlar çift artmaz. İstisna `gorev` ve `adim`: bunlar için tekilleştirme satırı yazılmaz, çünkü yeniden
işlenmeleri aynı sonucu verir (görev güncelleme zamanıyla yukarı-yazılır, adım aynı `n` ile bir kez eklenir). Bilinmeyen tür kaydedilir ama işlenmez. Geçersiz olay `reddedilen` listesinde döner.

## Belirteç ve tahmini tutar

Kaynak: ofisin `kullanim` olayları (`giris`, `onbellek`, `yazma`, `cikis`, `adim`). Sayım anlamı sağlayıcıya göre değişir:
Anthropic'te `giris` yalnız önbellek dışı girdidir, `onbellek` (okuma) ve `yazma` (önbellek oluşturma) ayrı kalemlerdir;
OpenAI uyumlu uçlarda (Gemini dahil) `giris` toplam girdidir ve önbellek içinde sayılır. Eski ofis sürümü `yazma`
göndermez (0 sayılır).

- **Görev ayrıntısı, ADIMLAR:** her adımın altında giriş, önbellekten okunan, önbelleğe yazılan, çıkış ve model çağrısı sayısı.
  Bir adımda birden çok çağrı olabilir (yeniden deneme, yedek model); toplanır. Adımı bildirilmeyen çağrılar görev
  toplamında kalır, adımlara bağlanamayan pay görev panelinde ayrıca yazılır.
- **Kullanım sekmesi:** gün/model/profil tablosunda önbelleğe yazılan sütunu; fiyat tanımlıysa "Tahmini tutar" sütunu ve
  bugün / bu ay / seçili dönem kartları. Tutar tahmindir, faturanın yerine geçmez; kullanımı bilinmeyen çağrı ya da
  fiyatı eksik satır varsa kart "alt sınır" der.

### FIYATLAR (model fiyat tablosu)

Fiyat kodda ve `wrangler.jsonc` içinde YOKTUR. Yönetici panel değişkeni `FIYATLAR`ı JSON metin olarak verir; tanımsız ya da
boşsa hiçbir tutar gösterilmez. **Fiyatlar sağlayıcının kendi fiyat sayfasından girilmelidir** (güncel olmayabilir,
sağlayıcı değiştirebilir); aşağıdaki sayılar yalnız biçim örneğidir, gerçek fiyat değildir.

```json
{
  "ornek-model-a":  {"giris": 1.00, "cikis": 2.00, "onbellek": 0.10},
  "ornek-claude-x": {"giris": 3.00, "cikis": 15.00, "onbellek": 0.30, "yazma": 3.75}
}
```

- Anahtar model adıdır (büyük/küçük harf önemsiz). Sağlayıcı sürümlü ad döndürürse (`ornek-model-a-20261201`) en uzun önek eşleşir.
- Tüm değerler USD ve **milyon belirteç başına**. `giris` ve `cikis` zorunlu; `onbellek` ve `yazma` isteğe bağlı: tanımsızken
  o türde belirteç kullanılmış satırın tutarı hesaplanmaz (`—`, ipucunda neden) ve toplam "alt sınır" olur. Eksik fiyat varsayılmaz.
- Geçersiz girdi (eksi, sayı olmayan) atlanır ve Kullanım sekmesinde hata olarak yazılır; bozuk JSON'da tutar gösterilmez.
- Yayında diğer değişkenler gibi her seferinde verilir (`--var`), yoksa tutar kapanır:
  `--var 'FIYATLAR:{"model-adi":{"giris":0,"cikis":0}}'` (PowerShell'de tırnaklar kaçırılmalı; git dışı bir dosyadan okumak daha kolay).
  Yerel denemede `.dev.vars` içine tek satır `FIYATLAR={...}` yazılır.

## Yönetim bildirimi (kapı + model geçidi)

Eşleştirme, cihaz iptali ve askı, kapıya (`POST /v1/admin/office {"office","gen_min","closed"}`) ve model geçidine
(`POST /v1/yonetim/ofis {"ofis","nesil_min","askida"}`) `X-KAOS-Yonetim` imzasıyla bildirilir. Yol: `GATE_YONETIM_URL` /
`MODEL_YONETIM_URL` doluysa o adres + yol (yerel), boşsa service binding (`GATE` / `MODEL`; yayın). Bildirim her zaman o anki tam
durumdur (idempotent). Ulaşmazsa işlem kaydı "iletilemedi" kalır, arayüzde hata ve sonraki deneme zamanıyla görünür;
alarm 1 dk, 5 dk, 15 dk, 1 sa, sonra 6 saatte bir yeniden dener; ofis ayrıntısı her açıldığında da (en sık 5 sn'de bir) denenir.

## Yerel zincir (üç Worker + gerçek ofis servisi)

Arayüzü elle denemek için üç Worker ayrı pencerelerde çalışır; `.dev.vars` içindeki adresler bu kapılara bakar ve
`*_YONETIM_URL` doludur (yerelde service binding yoktur):

```
cd merkez
npx --no-install wrangler dev -c gate/wrangler.jsonc        --port 8789 --ip 127.0.0.1
npx --no-install wrangler dev -c model/wrangler.yerel.jsonc --port 8788 --ip 127.0.0.1
npx --no-install wrangler dev -c panel/wrangler.jsonc       --port 8787 --ip 127.0.0.1
```

```
PANEL_URL=http://127.0.0.1:8787
GATE_URL=ws://127.0.0.1:8789
MODEL_URL=http://127.0.0.1:8788
GATE_YONETIM_URL=http://127.0.0.1:8789
MODEL_YONETIM_URL=http://127.0.0.1:8788
```

Tarayıcı `PANEL_URL` ile **aynı kökenden** açılmalıdır (`http://127.0.0.1:8787`; `localhost` yazılırsa durum
değiştiren istekler köken denetiminden 403 alır). Ofis tarafı: panelde ofis açılır, sonra `ofis/` klasöründen
`python -m kaos_ofis esle --panel http://127.0.0.1:8787 --kod <kod> --dizin <boş klasör>` ve `calistir`.
Yeniden eşleştirme sırası `kapat` → `esle` → `calistir` (servis çalışırken `esle` reddedilir).
Yerelde model sahtedir: işler birkaç adımda "takıldı"ya düşer, tamamlanan iş görülmez.

Gerçek modelle denemek için yerel panel yayındaki kapıya ve model geçidine bağlanabilir: `.dev.vars` içinde
`GATE_URL` (wss), `MODEL_URL`, iki `*_YONETIM_URL` ve iki sır geçici olarak yayındaki değerlerle değiştirilir, deneme
bitince geri alınır. Bu, yayındaki kapıda ve geçitte deneme ofisi kaydı bırakır.

## Yayın (elle)

Yayından önce kurulum paketini panele koy: `python kurulum/paketle.py --panele` (zip ve `paket.json` → `public/indir/`, git'e girmez).
Koymadan yayınlarsan panel "Bu panel yayınına kurulum paketi eklenmemiş" der; uzaktan tek dosyalık kurulum yine çalışır. Paketin anlatımı: `kurulum/README.md`.

Sıra: `kaos-gate` → `kaos-model` → `kaos-panel`. Panelin service binding'leri (`GATE`, `MODEL`) hedef Worker'lar
var olmadan yayınlanamaz.

1. **Sırlar** git dışı bir JSON dosyasında tutulur ve yayın komutuna oradan verilir; sohbete, repoya, komut
   satırına yazılmaz:
   `{"PANEL_SECRET": "…", "GATE_SECRET": "…", "MODEL_SECRET": "…"}`
   `PANEL_SECRET` en az 32 rastgele karakter (yoksa API 503 verir), `GATE_SECRET` kaos-gate ile, `MODEL_SECRET`
   kaos-model ile aynı. `YONETICI_PAROLASI` bu dosyaya girmez: Alaz kendisi `wrangler secret put` ile girer (adım 6).
2. **Adresler repoya yazılmaz**, yayın komutunda verilir. `wrangler.jsonc` içindeki `vars` boş kalır:

   ```
   cd merkez
   npx wrangler deploy -c panel/wrangler.jsonc --secrets-file <git dışı dosya>      --var PANEL_URL:https://kaos-panel.<hesap>.workers.dev      --var GATE_URL:wss://kaos-gate.<hesap>.workers.dev      --var MODEL_URL:https://kaos-model.<hesap>.workers.dev
   ```

   `--var` değerleri her yayında yeniden verilmelidir; verilmezse sonraki yayın `wrangler.jsonc` içindeki boş değerlere
   döner ve panel kendi kökenini tanımaz (durum değiştiren her istek 403 alır).
3. `GATE_YONETIM_URL` ve `MODEL_YONETIM_URL` yayında **boş** kalır: panel kapıya ve model geçidine service binding
   ile ulaşır. Doluysa adres önceliklidir (yerel deneme ve test bunu kullanır).
4. `TEST_KISA_SURE` yayında TANIMLANMAZ.
5. Yayından sonra hesapsız yoklama: `/` 200, `GET /api/ben` → `{"kurulu":…,"giris":false}`, `GET /api/ofisler` 401,
   kökensiz `POST /api/giris` 403, cevap başlıklarında CSP (`connect-src` içinde kapının wss kökeni), HSTS, nosniff.
6. Yönetici parolasını Alaz kendisi girer (parola sohbete, repoya, komut satırına yazılmaz; komut sorar):
   `npx wrangler secret put YONETICI_PAROLASI -c panel/wrangler.jsonc` (merkez klasöründen). En az 12 karakter.
7. Yönetici girdikten sonra denenecekler: ofis açma (kapıya ve geçide yönetim bildirimi "iletildi" olmalı), eşleştirme,
   bir iş, askı, cihaz iptali.

Panelin testi (`test/e2e.mjs`) yayındaki panele karşı koşulmaz: taze durum ister; yönetici parolasını her koşuda rastgele kendisi üretir.
