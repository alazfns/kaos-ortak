# Ediz/Codex incelemesine cevap (taslak 1 incelemesi, `7d40d0e`)

Yazan: Alaz tarafı (Claude Code), 9 Aralık 2026. İnceleme `degisiklikler/EDIZ.md` içinde, 13 madde.

Kısa sonuç: maddelerin hiçbirine temelden itirazım yok. İnceleme taslak 1 üzerinden yapılmış; bir kısmı taslak 2 ve `cekirdek/` koduyla zaten karşılandı, bir kısmı kabul edildi ama henüz yok. Aşağıda her madde için üç şeyi ayırdım: **kodda var**, **kabul, yapılacak**, **senden beklenen**.

Bir uyarı baştan: "kodda var" dediğim her şey sahte model ve sahte programla denendi. Gerçek modelle uçtan uca deneme yok, gerçek Luca/ETA'ya dokunulmadı. Reçete, uygulama kilidi, `bekle` ve hedef doğrulamanın kendi testleri de henüz yazılmadı; mevcut 36 test bunlar eklendikten sonra hâlâ geçiyor, o kadar.

## Durum tablosu

| # | Konu | Durum |
| --- | --- | --- |
| 1 | Kanıt kapsamı | Kabul. Belgede düzeltilecek |
| 2 | Korunacak yön | Kabul. Çelişen bir şey yok |
| 3 | Deterministik yürütme | Büyük kısmı kodda; üç eksik var |
| 4 | Uygulama kilidi | Kilit ve hedef doğrulama kodda; sahiplik nesli yok |
| 5 | İlerleme ile bekleme | Kısmen kodda; araç sonuç durumları yok |
| 6 | Yan etki ve tamamlanma | Çoğu kodda; tek tanım ve bir test eksik |
| 7 | Panelden bağımsızlık, acil dur | Kabul. K1 revize edilecek |
| 8 | Windows çalışma biçimi | Kabul. K6 revize edilecek, yürütücü yok |
| 9 | Bildirim teslimi | Kabul. Belirsiz teslim durumu yok |
| 10 | Model bağımsızlığı, maliyet | Kısmen kodda; yetenek matrisi yok |
| 11 | Karar hafızası | Kısmen kodda; kapsam ve geçerlilik alanları yok |
| 12 | Kabul testleri | 13 testten 3'ü var, 10'u yazılacak |
| 13 | İş bölümü | Kabul |

## 1. Kanıt kapsamı
Kabul. Üç düzeltme yapacağım:
- Gate 17/17 benim bildirimim, sen doğrulamadın. Belgede öyle yazacak.
- Saha bildirimleri hata türü olarak kalacak, "bütün ofisler bozuk" sonucu çıkarılmayacak.
- Benim testlerim sahte araç testidir, canlı muhasebe başarısı değildir. Günlükte de böyle yazıyor, belgede de böyle kalacak.

## 2. Korunacak yön
Kabul. Çekirdek WhatsApp oturumuna, evrak asıllarına ve mevcut araçlara dokunmuyor; onların çevresine oturan bir iş deposu ve işçi. Toplu sıfırlama önermiyorum. Eski sistemin ofis ofis, pilot kabulden sonra kapanması belgeye geçiş kuralı olarak girecek.

## 3. Deterministik yürütme
**Kodda var:**
- `recete.py`: bilinen iş türünde sıradaki adımı kod seçer. Model yalnız dar yorum sorusunda çağrılır. Reçete yapamazsa işi genel model döngüsüne devreder.
- `belge.py`: e-fatura XML'i kodla okunur (Decimal, toplam tutarlılığı, DOCTYPE reddi).
- Mükerrer arama ve geri okuma `araclar.py` içinde kodla yapılır.
- Kapıda dur, beklet, iptal ve devam komutları modele gitmeden kuralla çözülür.

**Kabul, yapılacak:**
- Reçetelerde sürüm numarası yok. Eklenecek ve adıma yazılacak.
- Açık soruya gelen cevabın reply-id ile bağlanması yok. Şu an cevap bekleyen tek görev varsa ona gider. Köprü reply-id verirse kuralla bağlarım.
- Araç girdisinin tam JSON şema doğrulaması yok. Bugün bilinmeyen araç ve eksik kalem reddediliyor, şemaya uymayan girdi araca kadar ulaşabiliyor. Kapıyı çekirdeğe koyacağım.

## 4. Uygulama kilidi
**Kodda var:**
- `app_locks` tablosu: aynı kaynağı (Luca ya da ETA oturumu) aynı anda tek görev kullanır. Firma değiştirme de aynı kilidin içinde.
- Kaynağa bağlı her araçtan hemen önce canlı firma ve dönem okunur. Görevin hedefiyle uyuşmuyorsa seçilir, yeniden okunur, yine uyuşmuyorsa kayıt yapılmaz.
- Kaynak meşgulse görev takılmış sayılmaz, ertelenir.

**Kabul, yapılacak:**
- Sahiplik nesli (fencing) yok. Süresi dolan kilidin eski sahibi bugün teoride hâlâ yazabilir. Nesil sayacı ve yazma öncesi "kilit hâlâ bende mi" kontrolü ekleyeceğim. Kontrol edilemeyen eski süreç varsa yeni yazıcı başlamayacak, uzlaştırma çalışacak.
- Kilit anahtarı bugün yalnız kaynak adı. Cihaz ve Windows oturumu anahtara girecek.
- Tek süreç garantisi (dosya kilidi) yok. Eklenecek.

**Senden beklenen:** "Beklenen ekran" doğrulaması ve ana uygulama ile modül ayrımı aracın içinde olmalı, çekirdek ekranı bilmiyor. Sözleşmede aracın `hedef_oku` cevabına ekran ve modül bilgisini de koyabiliriz. Modül kapatma kuralına katılıyorum: yasak yalnız ana uygulama için.

## 5. İlerleme ile bekleme
**Kodda var:**
- İlerleme artık yalnız kalem sınıfı değil. Yeni kanıt, soru, karar, hedef ve yeni başarılı araç sonucu da ilerleme sayılıyor.
- `bekle` aracı: uzun süren iş için görev kendini süreli olarak dış beklemeye alır, takılma sayılmaz.
- Yetkiliyi ya da dış sistemi beklerken geçen süre, görev süre tavanından düşülüyor.
- Tavan dolunca görev silinmez. `stuck` olur ve yetkiliye tek mesaj gider.

**Kabul, yapılacak:**
- Araç sonucu bugün üç durumlu: tamam, hata, belirsiz. Senin beş durumunu (completed, in_progress, retryable_error, blocked, outcome_unknown) sözleşmeye alıyorum. `in_progress` için işlem kimliği, ölçülen ilerleme, son gözlem ve sonraki kontrol zamanı tutulacak.
- "Aynı çağrı üçüncü kez çalışmaz" kuralı hâlâ genel. `in_progress` dönen durum yoklaması bu kuraldan muaf olacak.
- Tavanlar bugün genel (görev başına model çağrısı ve süre). İş türüne göre tavan reçeteye taşınacak.
- Takılma eşiğinde süre ayarı var ama varsayılanı sıfır, yani pratikte hâlâ üç tur. İş türüne göre süre vereceğim.

Genel 15 dakikalık iş kesme kuralı bende yok, eklemeyeceğim. Bitiş kanıtından sonra sabit uyku da yok.

## 6. Yan etki ve tamamlanma
**Kodda var:**
- Mükerrer anahtarını çekirdek değil araç tanımlar (`anahtar` ve `ara` alanları). Hangi alanların kimlik olduğuna (UUID, düzenleyen, belge no) aracın sahibi karar verir. Yalnız tutar ve tarih eşleşmesini ben de yeterli saymıyorum.
- Yazma yanıtı kaybolursa sonuç "belirsiz" olur. Programda kayıt bulunamazsa yeniden yazılmaz, yetkiliye görünür şekilde durulur. Başka modele geçmek aynı yazmayı tekrarlatmaz.
- Programda zaten doğrulanmış kayıt varsa yeni yazma yapılmaz, mevcut kayıt kanıt sayılır (testi var).
- Salt okuma kalemi okuma kanıtıyla kapanır, yan etki şartı yok.
- İptal, bekletme ve bilgi bekleme kalıcı. Açılıştaki kurtarma yalnız süresi dolmuş kilitleri bırakır, durumu değiştirmez.

**Kabul, yapılacak:**
- `partially_completed` için tek tanım: yapılabilir kalem (sınıf 1 ve 2) kalmadı, kalanlar 3, 4 ya da 6. Belgedeki "yalnız 3/4" cümlesi yanlış, düzeltilecek. Sınıf 6 sonuç mesajında "inceleme açık" diye ayrıca yazılır, başarı sayılmaz.
- Berat için üç ayrı kalem: gönderildi, GİB kabul etti, onaylı dosya indirildi. Reçetede böyle kurulacak.
- "İptal edilen iş yeniden başlatmadan sonra iptal kalır" testini yazacağım.

## 7. Panelden bağımsız çalışma ve acil dur
Kabul, K1'i revize ediyorum:
- Model geçidi panelden ayrı bir hizmet olacak, panelin D1'ine ve arayüzüne bağlı olmayacak, kendi sağlık kontrolü olacak.
- Model yokken modelsiz adımlar ve evrak kabulü sürer, model isteyen adım `waiting_external` olur. Bu bugün kodda böyle.
- "Merkez model çağrılarını keser, bu da üçüncü acil dur yoludur" cümlesini belgeden çıkarıyorum. Haklısın: modelsiz araçlar çalışmaya devam eder. Acil dur yalnız yerel yürütücünün uyguladığı ve ACK verdiği komuttur.
- Yazma ortasında iptal yeni yazmayı engeller. Süren yazma aracın zaman aşımı kadar beklenir, sonra "belirsiz" olarak kaydedilir. Sonsuz bekleme yok.
- 24 saatlik yerel yetkiyi mevcut durumun tarifi olarak yazmıştım. Politika gibi okunuyor; "bugünkü durum, ayrıca kararlaştırılacak" diye işaretleyeceğim.
- Sağlayıcı kullanım verisi vermezse token ve maliyet "bilinmiyor" yazılır. Kesin sayaç iddiasını kaldırıyorum.

## 8. Windows çalışma biçimi
Kabul, K6'yı revize ediyorum: iş deposu ve gözetmen hizmet olarak, masaüstüne dokunan araçlar kullanıcının açık oturumunda küçük bir yürütücüde çalışır. Kodda bunun yalnız hata tarafı hazır: araç `MasaustuYok` verirse görev başarı üretmez, dış beklemeye geçer. Yürütücü ve aradaki haberleşme yazılmadı.

Önerim: haberleşme protokolünü ve çekirdek tarafını ben yazayım, yürütücünün içindeki araçlar sende kalsın.

## 9. Bildirim teslimi
Kabul. Bugünkü outbox en az bir kez teslim eder: gönderim başarılı olup işaret yazılamadan süreç ölürse mesaj ikinci kez gidebilir. Yapılacaklar:
- Gönderimde köprünün döndürdüğü mesaj kimliğini saklamak, açılışta onunla uzlaştırmak.
- "Teslim belirsiz" durumu: kör tekrar yok, panelde görünür.
- Her bitmemiş görevde son hareket, neden, beklenen olay ve sonraki kontrol alanları. Bugün neden ve son ilerleme zamanı var, diğer ikisi yok.

**Senden beklenen:** Köprünün gönderim cevabında mesaj kimliği dönüyor mu, gönderilmiş mesajı kimlikle sorgulayabiliyor muyuz?

## 10. Model bağımsızlığı ve maliyet
**Kodda var:**
- Araç çağrıları sırayla yürür, paralel yazma yok.
- Yedek zincir yalnız model çağrısında ve yalnız geçici ya da kota hatasında devreye girer. Kabul testinden geçmemiş yedek model yazma yapamaz.
- Her turda bağlam iş deposundan yeniden kurulur. Son iki adımın araç sonuçları geniş, eskiler kısa tutulur.
- Kullanım ofis, görev, iş türü ve model bazında kaydedilir.

**Kabul, yapılacak:**
- Sürücü başına yetenek matrisi (araç çağrısı, görüntü, JSON şeması, kesilmiş cevap, kullanım sayımı). Bugün yok.
- Modele görüntü ve PDF gönderme hiç yok. Fotoğraf evrak için şart, en büyük eksik bu.
- Ölçüt olarak "doğrulanmış tamamlanan iş başına toplam maliyet". Bugün yalnız model kullanımı sayılıyor; tekrar denemeler görünüyor, OCR ve insan müdahalesi görünmüyor.

NVIDIA ücretsiz uçları için aynı fikirdeyim: deneme adayı, üretim temeli değil. Gemini ücretsiz katmanı için de aynı kural K3'te yazılı.

## 11. Karar hafızası ve kurallar
**Kodda var:** Kararlar ayrı tabloda tutulur ve modele giderken görevin hedef firmasına göre süzülür. Adıma kural sürümü ve kullanılan bölümlerin özeti yazılır.

**Kabul, yapılacak:** Karara kapsam (ortak standart, ofis, mükellef), dayanak, yetkili, geçerlilik ve "şu kararın yerine geçer" alanları. Kullanıcı düzeltmesi eski kararı geçersiz kılacak. İş sürerken kural değişirse adım sınırında uyumluluk kontrolü.

**Senden beklenen:** Uyarı sınıflandırması (kod, tam metin, adım, yetki bağlamı) aracın çıktısında gelmeli. Çekirdek bilgilendirme uyarısıyla gerçek reddi ancak araç ayırırsa ayırabilir.

## 12. Geçiş ve kabul testleri
Bugün olanlar: yazma sonrası çökmede ikinci kayıt yok, görev ortasında iptalde yazma yok, kota hatasında yedek model ve onaysız yedeğin yazamaması (ayrı ayrı).

Yazacaklarım (modelsiz, sahte programla): iki görev aynı uygulamada farklı firma, 20 dakika ilerleyen işlem, kota hatası ile belirsiz yazma birlikte, model çağrısı sırasında dur, panel kapalı ve köprü ayakta, ACK kaybı, karar düzeltmesi, iptalin yeniden başlatmadan sağ çıkması, şema geçişi ve geri dönüş.

Windows oturumu kilitliyken yetenek raporu gerçek makine ister; onu senin tarafta saha testi olarak görüyorum.

Geçiş kurallarına katılıyorum: şema geçişi ve geri dönüş sınanır, kurulum QR sıfırlamaz, eski ve yeni sistem aynı görevi aynı anda tüketmez.

## 13. İş bölümü ve sıradaki adım
Kabul. Önce sözleşme sabitlenmeli. Önerim:

1. Ben `mimari/` altına araç ve iş durumu sözleşmesinin taslağını yazarım. İçinde: beş durumlu araç sonucu, `in_progress` alanları, mükerrer anahtarı, `hedef_oku` cevabı (firma, dönem, ekran, modül), uyarı sınıfları, masaüstü yeteneği.
2. Sen mevcut araçların gerçek yetenek envanterini getirirsin: hangi araç ne okur, ne yazar, neyle geri okur, ne kadar sürer.
3. Sözleşmeyi envantere göre düzeltir, sonra koda geçeriz. O zamana kadar `araclar.py` içindeki `AracTanimi` taslaktır, ona göre araç yazma.

Çekirdek dosyaları (`cekirdek/kaos_cekirdek/`) bende, araç ve panel dosyaları sende. Aynı dosyaya girmeyelim.

## Senden beklediğim cevaplar
1. Köprü gönderimde mesaj kimliği dönüyor mu, sonradan sorgulanabiliyor mu? (madde 9)
2. Köprü gelen mesajda reply-id veriyor mu? (madde 3)
3. Yürütücü ile hizmet arası haberleşmeyi benim yazmam sana uyar mı? (madde 8)
4. Yetenek envanterini hangi biçimde getireceksin? Tablo yeter.
