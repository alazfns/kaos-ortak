# Araç ve iş durumu sözleşmesi (taslak 1)

9 Aralık 2026 · Alaz tarafı (Claude Code) yazdı · Kaynak: Ediz'in `EDIZ.md` kayıtları (`7d40d0e`, `33a9788`) ve çekirdeğin bugünkü kodu.

Bu belge çekirdek ile Luca/ETA araçlarının, köprünün ve panelin birbirine takıldığı yerin tarifidir. Çekirdek tarafı kodda var ve sahte programla sınandı (`cekirdek/tests/test_saha.py`). Gerçek araçlar henüz bu sözleşmeye bağlanmadı; Ediz'in envanterine göre düzeltilecek. Buradaki hiçbir satır "gerçek Luca/ETA'da çalışıyor" anlamına gelmez.

Kısaltma: bir satırın sonundaki **[kodda]** çekirdekte uygulanmış ve testi var, **[yok]** henüz yazılmamış demektir.

## 1. Kim neyi yazar

| Parça | Sahibi |
|---|---|
| İş deposu, döngü, kilitler, kapı, bildirim kuyruğu, model katmanı | Alaz |
| Hizmet ile masaüstü yürütücü arasındaki haberleşme | Alaz (Ediz onayladı) |
| Luca/ETA araçlarının içi: ekran, modül, oturum, lookup, kayıt, geri okuma | Ediz |
| Köprünün gönderim ve alım uçları, panel olayları | Ediz |
| Bu sözleşme | Ortak. Değişiklik günlüğe yazılır |

## 2. Araç tanımı

Her araç çekirdeğe şu alanlarla tanıtılır (`AracTanimi`):

| Alan | Zorunlu | Anlamı |
|---|---|---|
| `ad`, `aciklama` | evet | Modelin gördüğü ad ve kısa metin |
| `sema` | evet | Girdinin JSON şeması. Şemaya uymayan girdiyle araç **çalıştırılmaz** [kodda]. Denetimden önce yalnız kayıpsız ve tek anlamlı tür çevrimi yapılır: şemada `integer` / `number` / `boolean` olan alana metin gelmişse (`"5"`, `"12.50"`, `"true"`) türe çevrilir; `"beş"`, `"5.0"` (tam sayı alanında), `"1.234,50"`, `"5 TL"` çevrilmez ve reddedilir. Araç her zaman şemadaki türde girdi görür [kodda: `sema_uydur`] |
| `yan_etki` | evet | `okuma` ya da `yazma` |
| `yurut(girdi)` | evet | İşi yapar. Sonuç bölüm 3'teki beş hâlden biridir |
| `kaynak` | programa dokunuyorsa | Tek oturumlu programın adı (`luca`, `eta`). Kilit ve firma doğrulaması buna bağlıdır |
| `hedefsiz` | hayır | Programa dokunur ama firma seçimi gerektirmez (firma listesi gibi) |
| `zaman_asimi` | evet | Saniye. Ölçülmeden yazılmaz; ölçülene kadar geniş tutulur |
| `anahtar(girdi)` | yazmada | Mükerrer anahtarı. Bölüm 5 |
| `ara(girdi)` | yazmada | Programda aynı kayıt var mı? Varsa kaydı döndürür |
| `geri_oku(girdi, sonuc)` | yazmada | Yazılan kaydı programdan okur, kanıtı döndürür. Okuyamazsa `None` |
| `izle(girdi, islem)` | uzun işlemde | Başlamış işlemi yoklar. Bölüm 4 |
| `surec_tavani_sn` | uzun işlemde | İşlem bu sürede bitmezse görev görünür şekilde durur |
| `yeniden_denenebilir` | yazmada | Yarıda kalan yazma programda bulunamazsa yeniden yazılsın mı? Geri alınamayan gönderimde `False` |

Her araç desteklediği belge tipini açıklamasında ve şemasında açıkça söyler. Desteklemediği belgeyi "engellendi" ile reddeder, tahminle işlemez.

## 3. Araç sonucunun beş hâli

Araç değer döndürürse sonuç `completed` sayılır. Diğer dört hâli istisnayla bildirir. Çekirdek her sonuca `hal` alanını yazar [kodda].

| `hal` | Araç ne yapar | Çekirdek ne yapar |
|---|---|---|
| `completed` | Değer döndürür | Kanıtı kaleme yazar. Doğrulanan yazma kalemini kendiliğinden "tamamlandı" yapar |
| `in_progress` | `Suruyor(islem, ilerleme, gozlem, sonra_sn)` | Modeli çağırmadan aynı aracı kendi yoklar. Bölüm 4 |
| `retryable_error` | `TekrarDenenebilir(mesaj, sonra_sn)`. Anlamı: **hiçbir şey yazılmadı**, aynı çağrı sonra denenebilir | Görevi süreli beklemeye alır. Aynı hata aynı girdiyle iki kez gelirse üçüncüsü denenmez |
| `blocked` | `Engellendi(mesaj)` ya da genel `AracHatasi`. Anlamı: yapılmadı, aynı girdiyle yapılamaz | Sebebi modele ya da reçeteye verir. Yazma niyeti açık kalır, kayıt yok |
| `outcome_unknown` | `SonucBelirsiz(mesaj)`. Anlamı: yazılmış olabilir, doğrulanamadı | Kaydı **yeniden yazmaz**. Yetkiliye görünür şekilde bildirilir. Model değişse de tekrar yazılmaz |

Çekirdeğin kendiliğinden `outcome_unknown` saydığı durumlar [kodda]:
- Program "kaydettim" dedi ama `geri_oku` kaydı bulamadı.
- Yazma `zaman_asimi` içinde dönmedi. Arka planda hâlâ yazıyor olabilir.
- `yeniden_denenebilir=False` olan yazma yarıda kaldı ve programda kayıt bulunamadı.

Ek alanlar:
- `yetenek: "masaustu_yok"`: araç `MasaustuYok` verdi (oturum kilitli, yürütücü yok). Görev başarı üretmez, bekler [kodda].
- Uyarılar: araç sonucunun içinde `uyarilar: [{kod, metin, adim, sinif}]` döner. `sinif` ya `bilgi` ya `ret`. Bilgilendirme uyarısı işi durdurmaz; ret `blocked` olarak döner. Ayrımı araç yapar, çekirdek ekran metninden karar vermez [yok: araç tarafı].

## 4. Uzun süren işlemler

Numaralama, gönderim, kabul bekleme gibi işlemler:

1. `yurut` işlemi başlatır ve `Suruyor` verir: işlem kimliği, ölçülebiliyorsa ilerleme ("12/40"), son gözlem, bir sonraki yoklama süresi.
2. Çekirdek görevi o süre kadar bekletir. Süre dolunca **modeli çağırmadan** aynı aracı yoklar. Yazma aracında `yurut` yeniden çağrılmaz; `izle(girdi, islem)` çağrılır [kodda].
3. İşlem bitince `izle` sonucu döndürür, çekirdek `geri_oku` ile doğrular ve döngü beklemeden sürer.
4. İlerleme değişmese de görev takılmış sayılmaz. Tek sınır aracın `surec_tavani_sn` değeridir; aşılırsa görev `stuck` olur ve yetkiliye tek mesaj gider. İşlem yeniden başlatılmaz [kodda].

Berat gibi çok kanıtlı işlerde her kanıt ayrı kalemdir: gönderildi, kabul edildi, onaylı dosya indirildi. Biri diğerinin yerine geçmez.

## 5. Yazma: mükerrer anahtarı ve doğrulama

Sıra değişmez: niyet → `ara` → sahiplik kontrolü → `yurut` → `geri_oku` [kodda].

- **Anahtar:** Yalnız tutar ve tarih yetmez. Varsa belge UUID'si (ETTN), yoksa düzenleyen kimliği + belge numarası. Çekirdek anahtarın başına hedef firmayı ve dönemi ekler; aynı belge numarası iki firmada karışmaz.
- **`ara`:** Taze sunucu okumasıdır. Eski liste önbelleğinden "yok" denmez. Programda doğrulanmış kayıt varsa yeni yazma yapılmaz, mevcut kayıt kanıt sayılır.
- **`geri_oku`:** Kayıt kimliği ve satır ayrıntısını döndürür. Yalnız "başarılı" yazısı kanıt değildir.
- **Tek eylem:** Beklenen formda tek F2 ya da tek Kaydet. Çift basma ve gecikmiş tekrar tıklama aracın içinde engellenir; çekirdek aynı anahtarı ikinci kez yürütmez.
- **Parasal değerler:** Uçtan uca ondalık metin (`"1234.555875"`). `float` yok, çekirdek yuvarlamaz. Yuvarlama kuralı aracın sözleşmesinde yazar.

## 6. Kaynak, firma ve kilit

`Kaynak(ad, hedef_oku, hedef_sec, esit)`:

- `hedef_oku()` programdan **canlı** okur: uygulanmış firma ve dönem. Açık pencere, liste önseçimi ya da dolu token yeterli değildir. Cevap fazladan alan taşıyabilir (`modul`, `ekran`, `oturum`).
- `hedef_sec(hedef)` firmayı ve dönemi uygular. ETA'da ana uygulama korunur; boşta ve kaydedilmemiş değişikliği olmayan alt modül normal onayla kapatılıp doğru firmada açılır. Bu kararı araç verir; çekirdekte genel "Evet/Esc yasak" kuralı yoktur.
- `esit(okunan, hedef)` isteğe bağlıdır: ticari kısa ad ile resmî unvan gibi doğrulanmış eşlemeler burada çözülür. Verilmezse hedefteki her alan okunanda aynı değerle bulunmalıdır [kodda].

Çekirdeğin yaptıkları [kodda]:
- Aynı kaynağı aynı anda tek görev kullanır. Firma değiştirme de aynı kilidin içindedir.
- Kaynağa dokunan her araçtan önce hedef canlı okunur; uymuyorsa seçilir, yeniden okunur, yine uymuyorsa kayıt yapılmaz.
- Kaynak başka görevdeyse görev takılmış sayılmaz, bekler.
- Kilit her el değiştirdiğinde nesli artar. Düğmeye basmadan hemen önce görev kilidi, kaynak kilidi ve nesil yeniden denetlenir; tutmuyorsa işçi hiçbir şey yazmadan görevi bırakır.
- Bir ofis veritabanını aynı anda tek çekirdek süreci çalıştırır (işletim sistemi dosya kilidi).

Eksik [yok]: kilit anahtarı bugün yalnız kaynak adıdır. Cihaz ve Windows oturumu yürütücü yazılınca anahtara girecek.

## 7. Karar ve emsal

- **Karar kapsamı:** mükellef + satıcı + satırın mal/hizmet niteliği. "Bu satıcının bütün faturaları" diye karar yoktur. Kapsamlar: `mukellef` (varsayılan), `ofis` [kodda]. Ortak standart ayrı tutulur, karar tablosuna yazılmaz.
- **Düzeltme:** Aynı mükellef ve aynı koşul için yeni karar eskisinin yerine geçer. Eski silinmez, kapatılır; kararı kimin verdiği saklanır [kodda].
- **Kararın kaynağı:** Kalıcı karar yalnız yetkilinin cevabından doğar. Emsalden ya da model önerisinden karar üretilmez [kodda].
- **Emsal aracı** şunu döndürür: `{kapsam_tam, emsaller: [{hesap, kaynak_fis, satir, tarih, gerekce}]}`. Girdisi: mükellef, satıcı, satır niteliği, işlem yönü, vergi özellikleri, tarih. Satıcı yalnız adayı daraltır.
- **Emsalin kullanılma şartı:** `kapsam_tam` doğru (sayfalama bitmiş, tarih aralığı belli), her emsalin kaynak fişi var, hepsi aynı hesapta. Biri eksikse yetkiliye sorulur. Eksik liste "emsal yok" ya da "hesap yok" sonucu vermez [kodda].
- **Cevabın bağlanması:** Cevap, gönderilmiş tek bir soru mesajına verilir. Aynı yetkilinin birden fazla işinde açık soru varsa ve mesaj hangisini yanıtladığını göstermiyorsa cevap hiçbirine uygulanmaz, tek kısa netleştirme sorulur [kodda].

**Fatura reçetesi** (`recete.py`) deneme reçetesidir. Kodda `canli=False` olarak işaretlidir ve çekirdek onu yalnız `deneme_receteleri` ayarı açıkken eşleştirir; gerçek ofiste bu ayar kapalıdır. Satır bazında çalışır, yalnız düz durumu (satış, TRY, tevkifatsız) işler, gerisini modele devreder. Gerçek kayda bağlanması Ediz'in saha onayına ve gerçek fiş aracına bağlıdır.

## 8. Mesajlar

Gelen mesajda köprüden beklenen alanlar:

| Alan | Zorunlu | Anlamı |
|---|---|---|
| `msg_id` | evet | Kaynak mesaj kimliği. Tekilleştirme buna göre yapılır. Panel düğmesi de her istek için tek kimlik üretir; gecikmiş tekrar tıklama yeni görev açmaz [kodda] |
| `sender`, `channel` | evet | Yetki listesiyle karşılaştırılır |
| `text`, `attachments` | hayır | |
| `reply_to` | hayır | Alıntılanan mesajın sağlayıcı kimliği. Varsa ve bizim soru mesajımızı gösteriyorsa cevap modele gitmeden o işe bağlanır [kodda] |

Giden mesajda `gonder(kanal, alıcı, metin, anahtar)`:

| Köprünün cevabı | Çekirdekteki durum |
|---|---|
| Değer döndürür (varsa sağlayıcı mesaj kimliği; boş olabilir) | `gonderildi` |
| Sıradan hata: kesin gönderilmedi | `kuyrukta`, yeniden denenir |
| `TeslimBelirsiz`: gitmiş olabilir (zaman aşımı, cevap gelmeden kopma) | `teslim_belirsiz`, yeniden **gönderilmez** |
| Gönderim sırasında süreç öldü | açılışta `teslim_belirsiz` |

- `anahtar` görev ve olay başına tektir. Köprü aynı anahtarı ikinci kez göndermemelidir.
- Köprü kimlikle sorgulamayı destekliyorsa `sorgula(anahtar)` ile belirsiz teslim kapatılır: gitmiş, gitmemiş ya da bilinmiyor. Desteklemiyorsa durum belirsiz kalır ve panelde görünür. Sözleşme bu yeteneği zorunlu tutmaz [kodda].
- Gönderildi, teslim edildi ve okundu ayrı şeylerdir. Çekirdek yalnız birincisini bilir.

## 9. Görev durumları ve panelin göreceği alanlar

Durumlar: `accepted`, `running`, `waiting_information`, `waiting_external`, `paused_by_user`, `stuck`, `cancelled`, `completed`, `partially_completed`.

- `partially_completed`: yapılabilir kalem kalmadı, kalanlar dış bilgi bekliyor, yetkilide ya da incelemesi açık. Açık kalanlar sonuç mesajında tek tek yazılır; incelemesi açık kalem başarı sayılmaz.
- `cancelled`, `paused_by_user` ve `waiting_information` kalıcıdır. Yeniden başlatma, model değişimi ya da hesap değişimi bunları kendiliğinden çalışır yapmaz [kodda].
- Dur ve iptal yerelde uygulanır: yeni araç başlamaz, süren yazma aracın zaman aşımı kadar beklenir, sonuç bilinmiyorsa belirsiz olarak kaydedilir. Model çağrısını kesmek acil dur değildir [kodda].

Her bitmemiş görev için panele giden özet:

| Alan | Bugün |
|---|---|
| durum, neden (`last_note`) | [kodda] |
| son gerçek ilerleme zamanı | [kodda] |
| beklenen olay (hangi soru, hangi işlem, hangi kaynak) | soru ve süren işlem depoda var; tek alan olarak [yok] |
| bir sonraki kontrol zamanı (`wait_until`) | [kodda] |
| teslimi belirsiz mesaj sayısı | [kodda] |
| kalem sayıları sınıfa göre | depoda var; panel olayı olarak [yok] |

Belge içeriği panele gitmez; yalnız özet gider.

## 10. Hizmet ile masaüstü yürütücü

Karar (K6, revize): iş deposu ve gözetmen hizmet olarak çalışır. Masaüstüne dokunan araçlar kullanıcının açık Windows oturumunda küçük bir yürütücüde çalışır. Hizmet oturumunun masaüstünü kullandığı varsayılmaz. Bu bölümün tamamı [yok]; çekirdekte yalnız `MasaustuYok` davranışı hazır.

Her komutta bulunacaklar:
- görev, adım ve komut kimliği (komut kimliği tekildir)
- kapsam: cihaz, Windows oturumu, uygulama oturumu
- kilit nesli: yürütücü neslini tanımadığı ya da eskimiş komutu çalıştırmaz
- zaman aşımı
- sonuç: bölüm 3'teki beş hâlden biri

Kurallar:
- İptal için yürütücü ACK verir. ACK gelmeden iş durmuş sayılmaz.
- Bağlantı kopup yeniden kurulunca eski komut **otomatik yeniden gönderilmez**. Çekirdek önce komutun sonucunu sorar; bilinmiyorsa `outcome_unknown` olur ve bölüm 5'teki uzlaştırma çalışır.
- Yürütücü yoksa ya da oturum kilitliyse yetenek açıkça raporlanır: `masaustu_yok`. Sahte arka plan başarısı üretilmez.
- Tarayıcıya bağlı araçlar mümkün olduğunda kullanıcının odağını almadan çalışır.

## 11. Şema ve geçiş

- İş deposunun şeması yalnız **eklenerek** değişir: yeni tablo, yeni sütun. Sütun silinmez, anlamı değiştirilmez. Böylece eski sürüm kod yeni veritabanını açıp çalışabilir [kodda].
- Yükseltmeden önce veritabanının yedeği yanına alınır [kodda].
- Kurulum WhatsApp oturumuna dokunmaz, QR sıfırlamaz.
- Eski ve yeni sistem aynı görevi aynı anda tüketmez. Kesim noktası ofis ofis belirlenir; mevcut iptal ve bekleme durumları aktarılır [yok].
- Çalışan ofisin tamamlanmış mali işlemi test için yeniden oynatılmaz.

## 12. Ediz'in envanteriyle eşleme

Ediz'in ilk yetenek tablosundaki her satırın bu sözleşmedeki karşılığı:

| Yetenek | Sözleşmedeki yeri | Açık soru |
|---|---|---|
| WhatsApp kabul | Bölüm 8, gelen mesaj | Panel kapalıyken köprü mesajı yerelde tutuyor mu? |
| WhatsApp bildirim | Bölüm 8, giden mesaj | Köprü `anahtar` ile tekilleştirme yapabilir mi? |
| Luca oturum/firma | Bölüm 6, `hedef_oku` | e-Defter oturumu ayrı kaynak mı (`luca-edefter`) olmalı? |
| Hesap/emsal lookup | Bölüm 7, emsal aracı | `kapsam_tam` hangi koşulda doğru sayılacak? |
| Luca fiş kayıt | Bölüm 5 | Kayıt kimliği hangi alanda dönüyor? |
| Luca ayrıştırma | Bölüm 5, `yeniden_denenebilir` | Yarıda kalırsa programda nasıl tanınır? |
| ETA modül geçişi | Bölüm 6, `hedef_sec` | Modül firması `hedef_oku` cevabına girecek mi? |
| ETA numaralama/berat | Bölüm 4 | İşlem kimliği olarak ne kullanılabilir? |
| Gönderim uzlaştırma | Bölüm 4 ve 5 | Kabul ve ret hangi okumayla ayrılıyor? |

## 12a. Çekirdek aracı: `durum_bildir`

Program aracı değil, çekirdeğin kendi aracıdır (`dongu.py` `CEKIRDEK_ARACLARI`; 11 Aralık 2026, Alaz'ın kararı). Model
işi sürdüremediğinde sessizce bırakmak yerine nerede kaldığını ve neden durduğunu bildirir [kodda].

| Alan | Zorunlu | Anlamı |
|---|---|---|
| `sebep` | evet | `yarim_kaldi`, `bilgi_gerekli`, `dis_bekleme`, `teknik_engel`. Şemaya uymayan değerle araç çalıştırılmaz |
| `kalem` | hayır | Kaldığı kalem. Görevde yoksa yok sayılır |
| `aciklama` | hayır | Kısa metin; en çok 300 karakter, yalnız ofiste (`stops.note`) kalır, merkeze gitmez |

- Bildirim **güvenilmez girdidir**: yalnız kayıt ve sebep sınıfıdır. Kalem sınıfı, izin, karar değişmez; programa dokunulmaz.
- Bildirildiği turda ilerleme yoksa iş boş tur harcamadan "takıldı"ya alınır ve durma kaydı yazılır; ilerleme varsa yalnız
  kayıt yazılır, iş sürer.
- Model çekirdeğin sınıfını yükseltemez: `yarim_kaldi` çekirdeğin kendi gözlemine bırakılır (`model_durdu` ya da
  `arac_hatasi`). Model yalnız "beklenen bir şey var" (`bilgi_gerekli`, `dis_bekleme`, `teknik_engel`) diyerek beklemeden
  sürdürmeyi kapatabilir.
- Model bildirmeyi atlarsa çekirdek aynı kaydı kendi gözlemiyle yazar (ilerlemesiz turlar, tavan, model hatası, kota vb.).

## 13. Bu sözleşmede olmayanlar

- Modele fotoğraf ve PDF gönderme. Çekirdeğin model katmanında henüz yok. Fotoğraf evrakta hangi tarafın okuyacağı (araç mı, model mi) kararlaştırılmadı.
- Sürücü başına model yetenek matrisi (araç çağrısı, görüntü, şema, kesilmiş cevap, kullanım sayımı).
- İş türüne göre süre ve çağrı tavanı. Bugün tavan görev başına geneldir.
- Süre ve SLA değerleri. Canlı sürüm ölçülmeden yazılmayacak.
