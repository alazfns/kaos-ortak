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
| sekme → kapı | `{"t":"cmd","id":uuid,"ad","gorev"}` | Acil komut. `ad`: `ofis_durdur`, `ofis_devam`, `gorev_duraklat`, `gorev_devam`, `gorev_iptal`, `tani`, `tetikci_ac`, `tetikci_kapat`, `gorev_tetikle`. |
| kapı → ofis | `{"t":"cmd","id","ad","gorev","at"}` | Hemen iletilir; ofis `cmd-ack` diyene kadar bekler. Mesaj kuyruğunun arkasında beklemez. |
| ofis → kapı | `{"t":"cmd-ack","id","ok":bool,"sonuc":"kısa metin"}` | Komut uygulandı ya da reddedildi. |
| ofis → kapı | `{"t":"evt","k":tür,"v":{...}}` (≤ 8 KB) | Canlı olay (bölüm 6). Açık sekmelere yayılır; son 40'ı tutulur. |
| ofis → kapı | `{"t":"say","id":uuid,"tur","gorev","text"}` | Ofisin kendiliğinden yazdığı mesaj (kabul, soru, sonuç). |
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
- Sağlayıcı türleri: `workers-ai` (hesabın kendi AI bağı, anahtar yok) ve `openai` (OpenAI uyumlu her uç; anahtar Worker sırrı).
- Cevap OpenAI biçimidir: `choices[0].message.{content,tool_calls[]}`, `usage.{prompt_tokens,completion_tokens}`.
- İçerik saklanmaz. Sayaç yalnız sayı tutar: gün, takma ad, model, çağrı, giriş/çıkış belirteci, hata. Bilinmeyen kullanım sıfır yazılmaz, `bilinmiyor` sayılır.
- **Geçidin günü UTC ile döner** (Türkiye saatiyle 03:00); günlük tavan da bu güne göredir. Panelin kendi kullanım
  kaydı Türkiye gününe göredir (bölüm 5.2). İki sayaç bağımsızdır ve aynı sayıyı göstermek zorunda değildir:
  iş açılmadan yapılan çağrılar (gelen mesajın sınıflandırılması) yalnız geçidin sayacında görünür.
- **Araç girdisi türleri:** bazı modeller (Workers AI'daki Llama 3.3) şemada tam sayı olan alanı metin olarak verir
  (`"sinif": "5"`). Geçit cevabı değiştirmez; çevrim çekirdekte, şema denetiminden önce yapılır
  ([ARAC-SOZLESMESI.md](ARAC-SOZLESMESI.md) bölüm 2).

| HTTP | `error.code` | Çekirdekte karşılığı |
| --- | --- | --- |
| 400 | `istek` | kalıcı hata |
| 401 | `kimlik` | kalıcı hata (anahtar yanlış) |
| 403 | `iptal` | kalıcı hata (cihaz kimliği iptal edilmiş) |
| 429 | `gunluk_tavan`, `hiz` (+ `Retry-After`) | kota: yedeğe geçilir, o da yoksa dış bekleme |
| 503 | `askida`, `saglayici`, `kapali` | geçici: dış bekleme, kendiliğinden yeniden denenir |

Yönetim (`X-KAOS-Yonetim`, sır `MODEL_SECRET`): `POST /v1/yonetim/ofis` `{"ofis","nesil_min","askida","gunluk_tavan","profiller"}` ·
`GET /v1/yonetim/kullanim?ofis=&gun=` · `POST /v1/yonetim/dene` `{"takma"}` (sağlayıcıya araç çağrılı deneme isteği atar).

## 5. Panel (`kaos-panel`)

### 5.1 Cihaz uçları (ofis → panel)

`POST /api/cihaz/esle` kimliksizdir: `{"kod","cihaz":{"ad","isletim","surum"}}` →
`{"ofis","ad","nesil","gate":{"url","anahtar"},"model":{"url","belirtec"},"panel":{"url","anahtar"}}`.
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
| `POST /api/cihaz/olaylar` (en çok 100 olay) | `{"olaylar":[{"id","zaman","tur","gorev","veri"}]}` | `{"alinan":[id,...]}`; aynı `id` ikinci kez yazılmaz |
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
Arayüz açık sekmede veriyi kapıdan gelen olayla günceller; saniyede bir yoklama yoktur.

## 6. Olaylar (ofis → merkez)

Ofis servisi olayları çekirdeğin iş deposundan okur, kendi kuyruğuna yazar ve iki yoldan gönderir:
kalıcı kayıt için panele (`/api/cihaz/olaylar`, tekilleştirilir, panel yokken yerelde birikir) ve canlı görünüm için
kapıya (`evt`, en iyi çaba). Süren işin adım olayları panele toplu gider (varsayılan 10 saniyede bir,
`olay_araligi_sn`); komut sonucu ve bir işin durması ya da bitmesi bekletilmez. Canlı görünüm bu yüzden kapıdan,
kalıcı kayıt panelden gelir; kapı düşükken panel en çok bir aralık geriden gösterir.

| `tur` | `veri` |
| --- | --- |
| `gorev` | `{"durum","kanal","olusturma","guncelleme","model_cagri","arac_cagri","kalem":{"1":n,...,"6":n},"tur","not"}` |
| `adim` | `{"n","zaman","kaynak":"model\|recete\|yoklama","araclar":[{"ad","hal"}]}` |
| `kullanim` | `{"adim","profil","saglayici","model","giris","onbellek","cikis"}` |
| `komut` | `{"id","ad","ok","sonuc"}` |
| `tani` | `{"ozet":{...}}` (yalnız sayı ve evet/hayır; firma adı, veritabanı adı gitmez) |
| `denetim` | `{"sonuc":"bitti\|supheli\|eksik\|takildi\|geciken\|iptal","iddia","zaman","bulgular":[{"kod","sayi"}],"kalem":{"1":n,...}}` (denetçinin hükmü; bulgu kodu sabit, hangi kalemde olduğu ofiste kalır) |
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
