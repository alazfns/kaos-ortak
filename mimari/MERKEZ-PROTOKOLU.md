# Merkez–ofis protokolü (sürüm 1)

Bu belge merkezdeki üç Worker ile ofis servisinin birbirine ne söylediğini tanımlar. Kod bu belgeye göre yazılır;
belge ile kod ayrışırsa hata koddadır ya da belge düzeltilir, ikisi birlikte commit edilir.

İlgili belgeler: bütün resim [MIMARI.md](MIMARI.md), araç ve iş durumu [ARAC-SOZLESMESI.md](ARAC-SOZLESMESI.md).

## 1. Parçalar

```
yetkili (panel sekmesi)          yetkili (WhatsApp)
      │ https + wss                    │
      ▼                                ▼
┌──────────── MERKEZ (Cloudflare) ───────────┐   ┌──────────── OFİS (Windows) ─────────────┐
│ kaos-panel  arayüz + API + kayıt           │   │ WhatsApp köprüsü (dosya kuyruğu)        │
│ kaos-gate   anlık mesaj kapısı             │◄──┤ kaos-ofis servisi                       │
│ kaos-model  model geçidi (anahtar burada)  │   │   çekirdek (görev deposu, döngü)        │
└────────────────────────────────────────────┘   │   araç eklentileri (ETA, Luca, ...)     │
        ▲ hepsi ofisten DIŞARI açılan bağlantı   │   masaüstü yürütücü (kullanıcı oturumu) │
        └────────────────────────────────────────┴─────────────────────────────────────────┘
```

| Parça | Ne yapar | Ne yapmaz |
| --- | --- | --- |
| `kaos-gate` | Panel sekmesi ile ofis arasında anlık mesaj, acil komut ve canlı olay taşır. Ofis başına bir Durable Object. | Veritabanı tutmaz; yalnız ofis "aldım" diyene kadar bekleyen mesaj ve son olaylar. |
| `kaos-model` | Ofisin model isteğini merkezde tanımlı sağlayıcıya iletir, sayar, tavan uygular. Sağlayıcı anahtarı yalnız buradadır. | Mesaj içeriğini saklamaz. Sessizce başka modele geçmez. |
| `kaos-panel` | Arayüz, sahip oturumu, ofis ve cihaz kaydı, eşleştirme, görev üst verisi, komut takibi. | Belge içeriği almaz. Model çağrısının yolunda değildir: panel düşerse ofis ve model geçidi çalışır. |
| `kaos-ofis` | Ofis bilgisayarındaki servis: çekirdeği çalıştırır, merkeze ve köprüye bağlanır. | Dışarıdan bağlantı kabul etmez (port açılmaz). |

Üç Worker ayrı yayınlanır. Birinin bozuk sürümü ötekini düşürmez (MIMARI.md K1).
Kalıcı veri yalnız Durable Object SQLite deposundadır; D1, KV, R2, Queues kullanılmaz.

## 2. Kimlik ve anahtarlar

Sırlar Worker sırrıdır, repoya girmez: `GATE_SECRET` (gate + panel), `MODEL_SECRET` (model + panel),
`PANEL_SECRET` (panel), `KURULUM_KODU` (panel; ilk sahip hesabı açılınca işlevsizdir).

`H(sır, metin)` = HMAC-SHA256, küçük harf onaltılık. `ofis` = ofis kimliği (UUID v4, küçük harf). `nesil` = cihaz kimlik nesli (1'den başlar).

| Anahtar | Türetme | Kim kullanır |
| --- | --- | --- |
| Kapı ofis anahtarı | `H(GATE_SECRET, "office:"+ofis+":"+nesil)`; `nesil=0` için eski biçim `H(GATE_SECRET, "office:"+ofis)` | ofis → gate |
| Sahip bileti | `ofis+"."+bitis+"."+H(GATE_SECRET, "owner:"+ofis+"."+bitis)`, `bitis` = unix sn | sekme → gate |
| Model anahtarı | `H(MODEL_SECRET, "model:"+ofis+":"+nesil)`; belirteç `ofis+"."+nesil+"."+anahtar` | ofis → model |
| Cihaz panel anahtarı | `H(PANEL_SECRET, "cihaz:"+ofis+":"+nesil)` | ofis → panel |
| Yönetim imzası | `zaman+"."+H(sır, "admin:"+zaman+"."+sha256hex(imzalanan))`, başlık `X-KAOS-Yonetim`. `imzalanan`: POST'ta gövde, GET'te `yol + sorgu` (ör. `/v1/yonetim/kullanim?ofis=…&gun=…`) | panel → gate, panel → model |

**İptal:** her servis ofis başına `nesil_min` tutar; `nesil < nesil_min` olan kimlik reddedilir. Panel "cihazı iptal et"
dediğinde nesli bir artırır ve gate ile modele yönetim çağrısıyla bildirir. Bildirim ulaşmazsa panel bunu gizlemez
(komut kaydı "iletilemedi" kalır ve yeniden denenir).

**Saat:** imzalı her istek zaman taşır. Ofis, saat farkını sunucunun `Date` başlığından ölçer ve imzada düzeltilmiş
zamanı kullanır; ofis bilgisayarının saati yanlış diye bağlantı kesilmez. Kabul penceresi: kapı ±120 sn, panel ±300 sn.

**İstemci adı:** ofisten merkeze giden her HTTP ve WebSocket isteği bir `User-Agent` taşır (`kaos-ofis/1`,
`kaos-cekirdek/1`). Cloudflare, Python'un varsayılan istemci adını Worker'a ulaşmadan 403 (`error code: 1010`) ile
reddeder; bu cevap Worker'ın kendi 403 `iptal` cevabıyla karıştırılmamalıdır (gövdesi JSON değildir).

## 3. Kapı (`kaos-gate`)

Bağlantılar: `GET /v1/office?office=&gen=&ts=&sig=` (ofis; `sig = H(ofis anahtarı, ofis+"."+ts)`, `gen` yoksa 0) ve
`GET /v1/owner?t=<bilet>` (sekme). Yanlış her şeye gövdesiz 404. Metin `ping` → `pong` (nesne uyanmadan).

| Yön | Çerçeve | Anlam |
| --- | --- | --- |
| sekme → kapı | `{"t":"send","id":uuid,"text"}` | Yetkilinin mesajı. Aynı `id` yeniden gönderilmez (7 gün). |
| kapı → ofis | `{"t":"msg","id","text","at"}` | Ofis `ack` diyene kadar kapıda bekler, yeniden bağlanınca yeniden gelir. |
| ofis → kapı | `{"t":"ack","id"}` · `{"t":"status","id","state":"accepted\|running\|waiting"}` · `{"t":"reply","id","text","outcome":"answered\|failed"}` | Mesaj makbuzu, durumu, cevabı. |
| sekme → kapı | `{"t":"cmd","id":uuid,"ad","gorev"}` | Acil komut. `ad`: `ofis_durdur`, `ofis_devam`, `gorev_duraklat`, `gorev_devam`, `gorev_iptal`, `tani`, `tetikci_ac`, `tetikci_kapat`, `gorev_tetikle`, `ekran_izin_ac`, `ekran_izin_kapat`. |
| kapı → ofis | `{"t":"cmd","id","ad","gorev","at"}` | Hemen iletilir; ofis `cmd-ack` diyene kadar bekler. Mesaj kuyruğunun arkasında beklemez. |
| ofis → kapı | `{"t":"cmd-ack","id","ok":bool,"sonuc":"kısa metin"}` | Komut uygulandı ya da reddedildi. |
| ofis → kapı | `{"t":"evt","k":tür,"v":{...}}` (≤ 8 KB) | Canlı olay (bölüm 6). Açık sekmelere yayılır; son 40'ı tutulur (bellekte; depoya en çok 30 sn'de bir). |
| ofis → kapı | `{"t":"say","id":uuid,"tur","gorev","text"}` | Ofisin kendiliğinden yazdığı mesaj (kabul, soru, sonuç). |
| sekme → kapı | `{"t":"ekran","ac":bool}` | Ekran izleme isteği (bölüm 11). Durumsuz aktarılır; ofis bağlı değilse sekmeye `{"t":"kare","hata":"cevrimdisi"}` döner. Dakikada en çok 30. |
| kapı → ofis | `{"t":"ekran","ac":bool}` | `ac:true`: ofis en çok 30 sn kare yollar (sekme 10 sn'de bir yeniler); `ac:false`: durur. |
| ofis → kapı | `{"t":"kare","b64","w","h","n"}` (≤ 420 000 karakter) ya da `{"t":"kare","hata":"izin_kapali\|masaustu_yok"}` | Ekran karesi (JPEG, base64). **Saklanmaz**, yalnız o an açık sekmelere aktarılır. Ofisten gelen başka her çerçeve 64 KB ile sınırlıdır. |
| kapı → sekme | `kare` (yukarıdaki alanlar + `at`) | |
| kapı → sekme | `hello` (`online`, `closed`, `pending`, `recent`, `events`, `cmds`) · `presence` (`online`, `closed`) · `status` · `reply` · `cmd-status` (`queued\|sent\|applied\|rejected\|duplicate`) · `evt` · `say` · `error` | |

Yönetim: `POST /v1/admin/office` gövde `{"office","gen_min","closed"}` + `X-KAOS-Yonetim` (sır `GATE_SECRET`).
`closed:true` ya da düşük nesil, açık ofis bağlantısını 4403 `revoked` ile kapatır ve yenilerini 404 ile reddeder.

**Varlık (`presence`):** ofis bağlanınca `{"online":true,"closed":false}`, kopunca `{"online":false}`, ofis kapatılınca
`{"online":false,"closed":true}`, yeniden açılınca `{"online":<o anki>,"closed":false}` açık sekmelere duyurulur.
Sekme "kapı bu ofisi kapattı" bilgisini sayfa yenilemeden alır ve bırakır. `closed` alanı olmayan bir `presence`
kapalılık hakkında bir şey söylemez.

**Yeniden oynatma:** yeni bağlanan sekme `hello` içinde son 40 canlı olayı (`events`) alır. Bu olaylar panelin kalıcı
kaydına çoktan girmiş olabilir; arayüz aynı kullanım olayını iki kez toplamamak için bölüm 5.2'deki `sayilan_kullanim`
listesine bakar.
Yeniden oynatma listeleri (`events`, `recent`) bellekte tutulur ve depoya en çok 30 sn'de bir yazılır (11 Aralık 2026,
tüketim); kapı nesnesi çöker ya da yeniden yüklenirse son ≤ 30 sn'lik canlı olay yeniden oynatılmaz. Bu kabul edilir:
kalıcı kayıt paneldedir. Bekleyen mesaj ve komut her zaman hemen yazılır.

**Mesaj teslim durumu** mesajın akıbetidir, işin güncel durumu değildir ve geri gitmez: `queued` (ofis bağlı değil,
kapıda bekliyor) → `sent` (ofise iletildi) → ofis `ack` → `accepted` / `running` / `waiting` (iş açıldı) → `reply`
(`answered` ya da `failed`). Arayüz bunları "Sırada", "İletildi", "Ofis aldı", "İşleme alındı", "Yanıtlandı" /
"Yanıtlanamadı" diye gösterir; iş sonradan takılsa da mesajın etiketi "İşleme alındı" kalır.

## 4. Model geçidi (`kaos-model`)

`POST /v1/chat/completions`, `Authorization: Bearer <ofis>.<nesil>.<anahtar>`. Gövde OpenAI sohbet biçiminin alt kümesi:
`model` (takma ad), `messages` (`system`, `user`), `tools` (`{"type":"function","function":{name,description,parameters}}`),
`max_tokens`, `temperature`. İsteğe bağlı başlıklar: `X-KAOS-Gorev`, `X-KAOS-Adim`, `X-KAOS-Istek`.

Çekirdek her turda bağlamı iş deposundan yeniden kurduğu için istek tek atımlıktır: araç sonucu mesajı taşınmaz.

- **Takma ad → model eşlemesi merkezdedir** (`PROFILLER` değişkeni; ofis başına geçersiz kılınabilir). Ofis model seçemez.
  Varsayılan takma adlar: `kaos-muhakeme`, `kaos-siniflandirma`, `kaos-yedek`.
- **Bir takma ad = bir sağlayıcı + bir model.** Geçit sessizce başka modele geçmez; yedeğe geçiş kararı çekirdeğindir
  (yedek model yazma kararı veremez kuralı orada uygulanır). Cevabın `model` alanı gerçek modeli söyler: `saglayici/model`.
- Sağlayıcı türleri: `workers-ai` (hesabın kendi AI bağı, anahtar yok), `openai` (OpenAI uyumlu her uç) ve `anthropic`
  (Claude, yerel Messages API; geçit OpenAI biçimine çevirir). Anahtarlar Worker sırrıdır (Anthropic: `ANTHROPIC_API_KEY`).
  Ayrıntı ve ofisi Claude'a alma çağrısı: [`merkez/model/README.md`](../merkez/model/README.md) "Sağlayıcılar".
- Cevap OpenAI biçimidir: `choices[0].message.{content,tool_calls[]}`, `usage.{prompt_tokens,completion_tokens}`
  (`anthropic` türünde `prompt_tokens` önbellek okuma/yazma dahil toplam girdi, ayrıntı `usage.prompt_tokens_details`;
  `completion_tokens` düşünme belirteçleri dahil).
- İçerik saklanmaz. Sayaç yalnız sayı tutar: gün, takma ad, model, çağrı, giriş/çıkış belirteci, hata. Bilinmeyen kullanım sıfır yazılmaz, `bilinmiyor` sayılır.
- **Geçidin günü UTC ile döner** (Türkiye saatiyle 03:00); günlük tavan da bu güne göredir. Panelin kendi kullanım
  kaydı Türkiye gününe göredir (bölüm 5.2). İki sayaç bağımsızdır ve aynı sayıyı göstermek zorunda değildir:
  iş açılmadan yapılan çağrılar (gelen mesajın sınıflandırılması) yalnız geçidin sayacında görünür.
- **Araç girdisi türleri:** bazı modeller (Workers AI'daki Llama 3.3) şemada tam sayı olan alanı metin olarak verir
  (`"sinif": "5"`). Geçit cevabı değiştirmez; çevrim çekirdekte, şema denetiminden önce yapılır
  ([ARAC-SOZLESMESI.md](ARAC-SOZLESMESI.md) bölüm 2).

| HTTP | `error.code` | Çekirdekte karşılığı |
| --- | --- | --- |
| 400 | `istek`, `icerik` (model isteği reddetti) | kalıcı hata |
| 401 | `kimlik` | kalıcı hata (anahtar yanlış) |
| 403 | `iptal` | kalıcı hata (cihaz kimliği iptal edilmiş) |
| 429 | `gunluk_tavan`, `aylik_tavan`, `hiz`, `saglayici_kota` (+ `Retry-After`) | kota: yedeğe geçilir, o da yoksa dış bekleme |
| 503 | `askida`, `saglayici`, `kapali`, `yapilandirma` (model yapılandırılmamış: anahtar/sağlayıcı/model adı) | geçici: dış bekleme, kendiliğinden yeniden denenir |

Yönetim (`X-KAOS-Yonetim`, sır `MODEL_SECRET`): `POST /v1/yonetim/ofis`
`{"ofis","nesil_min","askida","gunluk_tavan","aylik_tavan","profiller"}` (`profiller` o ofisin takma ad haritasının
tamamını yazar; yalnız o ofisi etkiler) · `GET /v1/yonetim/kullanim?ofis=&gun=` · `POST /v1/yonetim/dene`
`{"takma","ofis"?}` (sağlayıcıya araç çağrılı deneme isteği atar; `ofis` verilirse o ofisin eşlemesiyle).

## 5. Panel (`kaos-panel`)

### 5.1 Cihaz uçları (ofis → panel)

`POST /api/cihaz/esle` kimliksizdir: `{"kod","cihaz":{"ad","isletim","surum"}}` →
`{"ofis","ad","nesil","gate":{"url","anahtar"},"model":{"url","belirtec"},"panel":{"url","anahtar"},"deneme":bool}`.
`deneme` yöneticinin deneme ofisi işaretidir (bölüm 12); ofis yalnız `true` değerini açık sayar, alan yoksa kapalıdır.
Aktivasyon kodlu eşleşmede de cevap aynıdır (işaret iki yoldan da iner).
Kod 12 karakterdir, 30 gün geçerlidir, bir kez kullanılır. Yanlış, eski, kullanılmış kodun hepsi aynı 404'tür.
Eşleştirme kodu WhatsApp QR'ı değildir.

**Aktivasyon kodu (uzaktan kurulum, 10 Aralık):** kod `{"aktivasyon": true}` ile üretildiyse eşleştirme ayrıca 6 rakamlı
aktivasyon kodunu ister: gövdeye `"aktivasyon":"123456"` eklenir. Verilmediyse `403 {"hata":"aktivasyon_gerekli"}`, yanlışsa
`403 {"hata":"aktivasyon","kalan":n}`; 5 yanlışta kod silinir (sonrası 404). Aktivasyon kodu bağlantıda ve komutta yer almaz,
panelde yalnız üretildiği an gösterilir, depoda kodun özetine bağlı HMAC olarak durur.

**Makine kilidi (10 Aralık):** `cihaz.makine` bilgisayarın izidir (64 onaltılık; `ofis/kaos_ofis/makine.py`: Windows MachineGuid ve
anakart SMBIOS UUID özetinden). Panel izi eşleştirmede kaydeder; kimlik o bilgisayara kilitlenir.

Diğer cihaz uçları imzalıdır: başlıklar `X-KAOS-Ofis`, `X-KAOS-Nesil`, `X-KAOS-Zaman`,
`X-KAOS-Imza = H(cihaz panel anahtarı, YÖNTEM+"\n"+yol+"\n"+zaman+"\n"+sha256hex(gövde))`.
Ofis ayrıca `X-KAOS-Makine` başlığında bilgisayarın izini gönderir; gönderdiyse imzalanan metnin sonuna `"\n"+iz` eklenir.
Kimlik bir ize kilitliyse başka izle ya da izsiz gelen istek, imzası doğru olsa da `403 {"hata":"makine"}` alır ve ofis
detayında `makine_red` (ilk, son, sayı) olarak görünür; ofis servisi bunu iptal gibi işler ve durur. Kilitten önce eşleşmiş
ofis (iz kaydı yok) izsiz kabul edilir ve gönderdiği ilk ize kilitlenir. Kapı ve model geçidi izi denetlemez (açık iş).

| Uç | Gövde | Cevap |
| --- | --- | --- |
| `GET /api/zaman` (kimliksiz) | | `{"zaman": unix_sn}` |
| `POST /api/cihaz/kalp` (5 dakikada bir, açılışta, durum değişince) | `{"surum","durum":{...},"sayilar":{...}}` | `{"zaman","ofis_durumu":"etkin\|askida","komutlar":[{"id","ad","gorev"}]}` |
| `POST /api/cihaz/olaylar` (en çok 100 olay) | `{"olaylar":[{"id","zaman","tur","gorev","veri"}]}` | `{"alinan":[id,...]}`; aynı `id` ikinci kez sayılmaz (`gorev` ve `adim` eş-güçlüdür, yeniden işlenmesi aynı sonucu verir; diğer türler kimlikle tekilleştirilir) |
| `POST /api/cihaz/mesajlar` | `{"anahtar","yon":"gelen\|giden","tur","gorev","metin","zaman"}` | `{"tamam":true}`; aynı `anahtar` ikinci kez yazılmaz |

`durum` alanları birbirinin kanıtı sayılmaz, ayrı ayrı bildirilir:
`{"kapi":"bagli|kopuk","whatsapp":"hazir|qr|kapali|yok","muhasebe":{"program","durum":"hazir|oturum_yok|bilinmiyor"},
"model":"hazir|hata|bilinmiyor","masaustu":"var|yok","personel":"calisiyor|durduruldu","son_hareket":unix_sn}`.

Kalp atışı cevabındaki `komutlar`, kapıdan iletilememiş bekleyen komutlardır: kapı düşse bile komut en geç bir kalp
atışı sonra ofise ulaşır. Ofis aynı `id`'yi bir kez uygular.

### 5.2 Sahip uçları (arayüz → panel)

Oturum: `kaos_oturum` çerezi (HttpOnly, Secure, SameSite=Strict). Durum değiştiren istekler `Content-Type: application/json`
ve `X-KAOS: 1` başlığı ister; `Origin` panelin kendi adresi değilse reddedilir.

| Uç | Ne |
| --- | --- |
| `GET /api/ben` | `{"kurulu","giris","kullanici"}` |
| `POST /api/kurulum` | İlk sahip: `{"kod","kullanici","parola"}`. Sahip varsa 404. |
| `POST /api/giris` · `POST /api/cikis` | Parola PBKDF2-SHA256 ile saklanır; hesap başına deneme sınırı. |
| `POST /api/davet` (oturumlu) | `{"kod","bitis","sure"}`: başka bir kişinin kendi hesabını açması için tek kullanımlık kod, 7 gün geçerli. Depoda yalnız özeti durur. |
| `POST /api/davet-kabul` (oturumsuz) | `{"kod","kullanici","parola"}` → hesap + oturum. Yanlış / kullanılmış / süresi geçmiş kod 403 `davet_kodu`; alınmış ad 409 `kullanici_var` (kod yanmaz); IP başına 5 hatalı deneme. Sahip yokken de çalışır (ilk hesap davetle açılabilir). |
| `POST /api/yonetim/davet` | Hesap gerektirmez; başlık `X-KAOS-Yonetim: zaman.H(PANEL_SECRET, "admin:"+zaman+".davet")`, ±300 sn. Yayını yapan, panel sırrıyla davet kodu üretir. İmzasız ya da yanlış imza gövdesiz 404. |
| `GET /api/ofisler` · `POST /api/ofisler` `{"ad","program"}` | Liste (durum özetiyle) · yeni ofis + eşleştirme kodu |
| `GET /api/ofisler/{id}` | Ofis, cihaz, durum, sayılar |
| `POST /api/ofisler/{id}/esleme-kodu` | Yeni eşleştirme kodu (eskisi geçersiz). `{"aktivasyon":true}`: cevapta ayrıca 6 rakamlı `aktivasyon` |
| `POST /api/ofisler/{id}/cihaz-iptal` | Nesli artırır, gate ve modele bildirir |
| `POST /api/ofisler/{id}/aski` `{"askida":bool}` | Ofisi askıya alır / açar (modele ve kapıya bildirilir) |
| `POST /api/ofisler/{id}/bilet` | `{"url","bilet","bitis"}`: kapıya bağlanmak için kısa ömürlü bilet |
| `POST /api/ofisler/{id}/komut` `{"id","ad","gorev"}` | Komutu kaydeder (durum `bekliyor`); sekme aynı `id` ile kapıdan da yollar |
| `GET /api/ofisler/{id}/gorevler?durum=&once=` · `GET .../gorevler/{gid}` | Görev listesi (imleçli) · görev + adımlar |
| `GET /api/ofisler/{id}/mesajlar?once=` | Sohbet geçmişi (imleçli) |
| `GET /api/ofisler/{id}/denetim?sonuc=&once=&adet=` | Denetim: hüküm sayımı, her işin son hükmü (görev türü ve son tetiklemesiyle), tetikçi sayımı ve son tetiklemeler (`tetik`), denetim kaydı (her hüküm değişikliği bir satır, sayfalı) |
| `POST /api/ofisler/{id}/deneme` `{"acik":bool}` | Deneme ofisi işareti (yalnız yönetici; bölüm 12). Cevap `{"deneme","deneme_gecmis":[{"acik","zaman"}]}`; ayrıntıda da görünür |
| `GET /api/ofisler/{id}/kullanim?gun=` | Model kullanımı: ofisin bildirdiği kullanım olayları (gün sınırı Türkiye saati) ve ayrıca model geçidinin kendi sayacı (gün sınırı UTC) |

`GET .../gorevler/{gid}` cevabı `{"gorev","adimlar","daha_eski","sayilan_kullanim"}` taşır. `sayilan_kullanim`, bu
görevin toplamlarına zaten girmiş son 100 kullanım olayının kimliğidir; arayüz kapıdan yeniden oynatılan bir kullanım
olayını bu listede görürse ikinci kez toplamaz.

Hata cevapları JSON'dur: `{"hata":"<sınıf>","neden":"<alan ya da kısa kod>"}` (ör. 400 `{"hata":"istek","neden":"cihaz.ad"}`).
Oturumsuz istek 401, köken ya da `X-KAOS` başlığı eksik durum değiştiren istek 403, sınır aşımı 429 (`Retry-After`),
sırlar eksikse 503. Bilinmeyen yol ve yanlış / eski / kullanılmış eşleştirme kodu gövdesiz 404'tür.

Komut ömürleri: kapı bekleyen komutu 15 dakika tutar (kapı yalnız anlık yoldur); panel komut kaydını kalp atışı
cevabıyla 24 saat boyunca iletmeyi dener, ulaşmazsa kayıt "süresi doldu" olur (arayüzde "iletilemedi").

Kapıya ve model geçidine yönetim çağrısının yolu: `GATE_YONETIM_URL` / `MODEL_YONETIM_URL` doluysa o adres (yerel
deneme ve test), boşsa service binding (`GATE` / `MODEL`; yayın). İkisi de yoksa çağrı "iletilemedi" olarak kaydedilir.

Liste uçları imleçlidir; hiçbir uç bütün geçmişi ya da bütün ofislerin ayrıntısını tek istekte döndürmez.

**Ofis listesinin tazeliği:** liste, her ofisin `Dizin`'deki özetinden okunur (ofis nesneleri uyandırılmaz). Özet
(`son_kalp`, durum, etkin iş, askı, nesil) değişince yazılır; `son_kalp` her kalp atışında (≈ 5 dk) değiştiği için her
kalpte yazılır. Bu bilerek seyreltilmedi: arayüzün çevrimiçi eşiği 11 dk'dır (iki kalp kaçarsa), `son_kalp` daha seyrek
yazılsa çevrimiçi ofis listede çevrimdışı görünürdü. Maliyeti ofis başına kalpte bir satır yazmadır. Etkin iş sayısı
ofis nesnesinde önbellektedir; yalnız bir görevin durumu değişince yeniden sayılır.
Arayüz açık sekmede veriyi kapıdan gelen olayla günceller; saniyede bir yoklama yoktur.

## 6. Olaylar (ofis → merkez)

Ofis servisi olayları çekirdeğin iş deposundan okur, kendi kuyruğuna yazar ve iki yoldan gönderir:
kalıcı kayıt için panele (`/api/cihaz/olaylar`, tekilleştirilir, panel yokken yerelde birikir) ve canlı görünüm için
kapıya (`evt`, en iyi çaba). Süren işin adım olayları panele toplu gider (varsayılan 30 saniyede bir,
`olay_araligi_sn`; 11 Aralık 2026'ya kadar 10 sn; 50 olay birikince ya da kalp atışında da gider); komut sonucu ve bir
işin durması ya da bitmesi bekletilmez. Canlı görünüm bu yüzden kapıdan,
kalıcı kayıt panelden gelir; kapı düşükken panel en çok bir aralık geriden gösterir.

| `tur` | `veri` |
| --- | --- |
| `gorev` | `{"durum","kanal","olusturma","guncelleme","model_cagri","arac_cagri","kalem":{"1":n,...,"6":n},"tur","not"}` |
| `adim` | `{"n","zaman","kaynak":"model\|recete\|yoklama","araclar":[{"ad","hal"}]}` |
| `kullanim` | `{"adim","profil","saglayici","model","giris","onbellek","cikis"}` |
| `komut` | `{"id","ad","ok","sonuc"}` |
| `tani` | `{"ozet":{...}}` (yalnız sayı ve evet/hayır; firma adı, veritabanı adı gitmez) |
| `denetim` | `{"sonuc":"bitti\|supheli\|eksik\|takildi\|geciken\|iptal","iddia","zaman","bulgular":[{"kod","sayi"}],"kalem":{"1":n,...}}` (denetçinin hükmü; bulgu kodu sabit, hangi kalemde olduğu ofiste kalır. Takılan işte son durma bildiriminin sebebi `durma_<kod>` bulgusu olarak gelir, `sayi` o sebeple kaç kez durduğudur; kodlar `cekirdek/kaos_cekirdek/depo.py` `DURMA_SEBEPLERI`. Olay türü yenisi yok: eski panel kodu ham gösterir) |
| `tetik` | `{"hukum","eylem","sira","en_fazla","sonuc","kaynak","zaman"}` (tetikçinin kararı; `eylem`: `surdur`, `dogrulat`, `hatirlat`; `sonuc`: `yapildi`, `tavan`, `vazgecti`, `uygun_degil`; `kaynak`: `otomatik`, `panel`, `yerel`. Yalnız sabit kod ve sayı gider) |

**Merkeze ne gitmez:** belge dosyası, belge içeriği, fatura satırı, firma ve mükellef adı, VKN/TCKN, veritabanı adı.
Kalıcı panel kaydı yalnız üst veridir: durum, sayı, araç adı, sonuç hali. Yetkilinin kendi sohbeti (yazdığı mesaj ve
personelin ona yazdığı kısa cevap) panelde saklanır; bu, yetkilinin WhatsApp'ta da gördüğü metindir.
Canlı görünümde adım notu göstermek ofis ayarıdır (`canli_ayrinti`, varsayılan kapalı).

## 7. Komutlar ve acil durdurma

| Komut | Ofisteki etkisi |
| --- | --- |
| `ofis_durdur` | Kalıcı "durduruldu" işareti: işçi yeni adım başlatmaz, yazma öncesi sahiplik denetimi yazmayı engeller. Süren araç çağrısı öldürülmez (yarım yazma bırakmamak için). Gelen mesajlar kabul edilmeye devam eder. |
| `ofis_devam` | İşareti kaldırır. |
| `gorev_duraklat` · `gorev_devam` · `gorev_iptal` | Yetkilinin WhatsApp'tan yazdığı "beklet / devam / iptal" ile aynı yol. |
| `tani` | Salt-okur tanı çalışır, özeti olay olarak döner. |
| `tetikci_kapat` · `tetikci_ac` | Tetikçiyi kalıcı olarak kapatır/açar (servis yeniden başlasa da sürer). Denetim kapanmaz; yalnız personelin kendiliğinden yeniden tetiklenmesi durur. |
| `gorev_tetikle` | Denetçinin dikkat çektiği işi şimdi tetikler: takılan iş sürdürülür, kanıtı eksik "bitti" işinin kalemleri yeniden doğrulatılır, cevap bekleyen işte yetkiliye hatırlatılır. Deneme sınırına bakmaz; model/süre tavanı ve durum denetimi geçerlidir. |
| `ekran_izin_ac` · `ekran_izin_kapat` | Ekran izleme izninin kalıcı işareti (bölüm 11). Varsayılan kapalı. |

Komut üç yoldan ulaşabilir ve `id` ile bir kez uygulanır: kapı (anında), kalp atışı cevabı (kapı düşükse), yetkili WhatsApp'ı.
Model çağrılarını kesmek acil durdurma değildir; durdurma ofiste, yerelde ve kalıcı uygulanır.

## 8. Kesinti davranışı

| Ne düştü | Ne olur |
| --- | --- |
| Panel | Ofis çalışır; model geçidi ve kapı çalışır. Olaylar yerelde birikir, panel dönünce tekilleştirilerek gider. |
| Kapı | Panelden anlık mesaj ve canlı görünüm yok; WhatsApp yolu ve kalp atışıyla komut çalışır. |
| Model geçidi | Çekirdek yedek sürücüye geçer (tanımlıysa); yoksa görev `waiting_external` olur, artan aralıkla yeniden dener. |
| İnternet | Reçeteli işler ve süren araç çağrıları yerelde biter; model gereken adımlar bekler. Hiçbir kayıt kaybolmaz. |
| Ofis servisi | Yeniden açılışta yarım yazmalar programdan okunarak kapatılır; teslimi belirsiz mesaj yeniden gönderilmez. |

## 9. Ücretsiz plan sınırları (Cloudflare belgeleri, 9 Aralık 2026'da okundu)

Workers: günde 100.000 istek, istek başına 10 ms işlemci. Durable Objects (yalnız SQLite): günde 100.000 istek,
13.000 GB-sn süre, 5 milyon satır okuma, 100.000 satır yazma, toplam 5 GB. Gelen WebSocket mesajı 20'de 1 sayılır;
uykudaki bağlantı süre harcamaz. Workers AI: günde 10.000 nöron, aşılınca çağrı hata verir. Sınırlar 00:00 UTC'de sıfırlanır.

Bu sayılar yük altında ölçülmedi. "Asla dolmaz" denmez: ofis başına kalp atışı 5 dakikada birdir (günde 288 istek),
arayüz yoklama yapmaz, olaylar toplu gider. Gerçek ofis sayısıyla ölçüm kabul listesindedir.

## 10. Yayın

Sıra: `kaos-gate` → `kaos-model` → `kaos-panel` (panelin service binding hedefleri önce var olmalıdır). Sırlar git
dışı bir dosyadan `wrangler deploy --secrets-file` ile verilir; yayın adresleri (`PANEL_URL`, `GATE_URL`, `MODEL_URL`)
repoya yazılmaz, yayın komutunda `--var` ile verilir. Hesap kimliği ve gerçek adresler bu repoda yer almaz; belgelerde
`https://kaos-panel.<hesap>.workers.dev` gibi yer tutucu kullanılır. Adım adım: `merkez/panel/README.md` "Yayın",
`merkez/gate/README.md`, `merkez/model/README.md`.

Yayından sonra doğrulama: `gate/test/e2e.mjs` (`GATE_URL`, `GATE_SECRET` ile), `model/test/e2e.mjs` (`MODEL_URL`,
`MODEL_SECRET`, `MODEL_CANLI=1` ile; Workers AI'ya tek küçük gerçek çağrı ve araç çağrısı yoklaması yapar).
Panelin testi yayındaki panele karşı koşulmaz (taze durum ve kurulum kodu ister); yayındaki panel hesapsız uçlarla
yoklanır, gerisi sahibin kendi oturumuyla denenir.

## 11. Ekran izleme (yalnız görüntü)

Panelin "Ekran" bölümü ofis bilgisayarının o anki ekranını gösterir. Fare ve klavye gönderilmez.

- **İzin ofis başınadır, varsayılan kapalıdır.** `ekran_izin_ac` / `ekran_izin_kapat` komutuyla değişir, ofiste kalıcı işaret
  olarak durur ve kalp atışında `durum.ekran_izni` (bool) ile bildirilir. Komut panelin komut kaydına girer (kim, ne zaman).
- İzin kapalıyken ofis kare yollamaz; `{"t":"kare","hata":"izin_kapali"}` der.
- Akış istek üzerinedir: sekme `ekran ac:true` yollar ve 10 sn'de bir yeniler; ofis son istekten 30 sn sonra kendiliğinden
  durur. Sekme kapanınca, bölümden çıkılınca ya da kapı kopunca akış en geç 30 sn içinde biter.
- **Ofiste görünür işaret:** akış açıkken ofis bilgisayarının bildirim alanında (saat yanında) bir uyarı simgesi durur ve
  akış başlarken bir kez "KAOS: ekran panelden izleniyor" balonu çıkar; akış durunca simge kalkar
  (`ofis/kaos_ofis/ekran_gosterge.py`, Shell_NotifyIconW). İşaret kurulamazsa ya da akış sürerken düşerse kare yollanmaz:
  `{"t":"kare","hata":"gosterge_yok"}`. Öbür hata adları: `izin_kapali`, `masaustu_yok`, `kare_buyuk`, kapıdan `cevrimdisi`.
- İzin her yakalamadan önce ve her gönderimden hemen önce yeniden sorulur: izin kapatıldıktan sonra kare gitmez.
  Ofis kareler arasında en az 1,5 sn bekler (aç/kapat yarışında da).
- **Kapıda sınırlar:** ofisten gelen `kare` çerçeveleri (hata dahil) en çok 3 sn'de 3 (ortalama saniyede 1, küçük patlama
  payı); fazlası sessizce düşer. Sahip bağlantısı yalnız bağlanırken 5 dakikalık biletle doğrulanır; bu yüzden bileti
  bitmiş sekme `ekran ac:true` yollarsa kapı bağlantıyı `4401 ticket-expired` ile kapatır (panel istemcisi yeniden
  bağlanırken oturumla yeni bilet alır; çıkış yapılmışsa alamaz). `ac:false` her zaman geçer. Görüntülü kare yalnız bileti
  taze ya da en çok 15 sn önce bitmiş sekmelere gider (pay, panelin 10 sn'lik yenilemesinden büyüktür).
- Kare **hiçbir yerde saklanmaz**: kapı yalnız o an açık sekmelere aktarır, panel deposuna girmez, günlüğe yazılmaz.
- Bölüm 6'daki "merkeze ne gitmez" listesinin bilinçli istisnasıdır: ekranda firma adı, belge, tutar görünebilir.
  Bu yüzden gerçek ofiste izin yalnız ofisin bilgisi ve onayıyla açılır; deneme bilgisayarları dışında varsayılan kapalı kalır.

## 12. Deneme ofisi

Deneme bilgisayarında, kurulumdan sonra elle dosya düzenlemeden ajanın sabit bir deneme aracıyla çalışması için.

- **İşaret panelde, yalnız yöneticide:** `POST /api/ofisler/{id}/deneme {"acik":bool}` (yönetici oturumu ya da `X-KAOS-Api`
  imzası; `araclar/merkez.py deneme <ofis> ac|kapat`). Varsayılan kapalı. Ofis kaydında `deneme` ve son 20 değişiklik
  (`deneme_gecmis`, zamanıyla) tutulur.
- **Ofise eşleşme cevabıyla iner** (`deneme: true`, bölüm 5.1; olağan ve aktivasyon kodlu eşleşmede aynı). Ofis bunu `ofis.json` içinde `deneme_ofisi` olarak saklar ve
  her eşleşmede panelin o anki değeriyle yeniden yazar. İşaret sonradan değişirse etkisi için yeni eşleştirme kodu (yeni
  kurulum bağlantısı) gerekir. Kalp atışı ya da komutla değişmez: çalışan servise uzaktan araç eklenmez.
- **Açtıkları sabittir ve kodda yazılıdır** (`ofis/kaos_ofis/ayarlar.py`): yalnız `not_defteri` eklentisi; ofise özel kural
  dosyası yoksa kurulumla gelen `ofis/kurallar/ortak.json` (adımlara sürüm `ortak:<sürüm>` yazılır); sınıflandırıcıya
  "Not Defteri isteği de iştir" eki; panel sohbeti (iş olarak sınıflanmayan panel mesajına modelin araçsız, tek turluk kısa
  cevabı). Uzaktan "herhangi bir eklentiyi aç" yolu yoktur.
- `yetkililer`, `ofis_durdur`, `yalniz_izle` ve bölüm 6'daki "merkeze ne gitmez" kuralı deneme aracına da uygulanır:
  merkeze yalnız araç adı ve sonuç hâli gider; yazılan metin ve dosya adı gitmez.
- Gerçek muhasebe ofisinde işaret kapalı kalır; kapalıyken davranış bu bölümden önceki hâliyle aynıdır.
