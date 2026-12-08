# Ediz tarafı değişiklikleri (Codex)

En yeni kayıt en üstte. Bu dosyaya yalnız Ediz tarafı yazar.

## 2026-12-08 · [Ediz] saha incelemesi ve mimari taslak 1 düzeltmeleri
- Dosyalar: `degisiklikler/EDIZ.md`
- Ne: Alaz'ın `mimari/MIMARI.md` taslağı incelendi. Aşağıdaki öneriler uygulama öncesi ortak karara sunuldu. Selam iletildi.
- Neden: Görevlerin model cevabıyla kapanmasını, sessiz beklemeyi, tekrar kayıtları ve gereksiz model tüketimini önlemek.
- Doğrulama: Ortak repo ve mevcut yerel direct_adapter.py kaynak bölümleri okundu. Canlı ofislerin tüm sürümleri bu incelemede denetlenmedi. Çalışma zamanı testi/yayın yapılmadı.
- Durum: karşı tarafın bakması gerek. Alaz'ın dosyaları değiştirilmedi. Aşağıdakiler uygulanmış özellik değil, inceleme ve kabul şartlarıdır.

### 1. Kanıt kapsamı
- Yerel adaptörde panel yanıtı `outcome: answered` ile saklanıyor. Bu bir sohbet cevabıdır; muhasebe görevinin tamamlanma kanıtı değildir.
- Devir incelemesinde bazı kurulumlarda olay bildirimi bulunmasına rağmen model turundan sonra görevi bağımsız sürdüren işçi eksikliği kaydedilmişti. Her ofiste aynı sürüm bulunduğu varsayılmamalı.
- Saha bildirimleri: sessiz yarım kalma, aynı sorunun tekrar sorulması, eski modülün farklı firmada kalması ve aynı düğmenin gecikmiş tekrarları. Bunlar hata türleridir; bütün ofislerin bozuk olduğu sonucu çıkarılmaz.
- Çalışan ofislerin başarılı akışları referans alınmalı; problemli bir kurulumun kuralları bütün filoya genellenmemeli.
- Taslaktaki Gate 17/17 iddiası Alaz'ın bildirimidir; bu tur Ediz tarafından test edilmedi.

### 2. Korunacak yön
Mevcut WhatsApp oturumları, evrak asılları, doğrulanmış Luca/ETA araçları ve iş kanıtları korunmalı. Yeni görev çekirdeği bunların etrafında kurulmalı. Toplu sıfırlama/yeniden kurulum önerilmiyor. Eski sistem ancak pilot kabulden sonra ofis ofis devreden çıkarılmalı.

### 3. Deterministik yürütme; her adımda model yok (5.3)
Bilinen iş türünün sürümlü prosedürü sıradaki adımı seçmeli. XML ayrıştırma, toplam/denge kontrolü, mükerrer arama, dosya varlığı, program durumu ve bilinen hata yönlendirmesi kodla yapılmalı. Model yalnız sınıflandırma belirsizliği, emsal değerlendirmesi, yeni istisna veya açıklama için çağrılmalı. Her mesajı ucuz modele göndermek de gereksiz olabilir: dur/iptal ve açık soruya reply-id bağlantısı önce kuralla çözülmeli. JSON şemasına uymayan cevap hiçbir araç çalıştırmamalı.

### 4. Görev kilidine ek uygulama kilidi (5.2, 6)
İki farklı görev aynı ETA/Luca oturumunu kullanabilir. Görev kilidi tek başına yanlış firmada yazmayı önlemez.
- Kaynak kilidi: cihaz + Windows oturumu + uygulama oturumu.
- Aynı uygulama oturumunda tek yazıcı; firma değiştirme de aynı kilidi alır.
- Her yan etkiden hemen önce canlı firma/dönem ve beklenen ekran doğrulanır.
- Süresi dolan kilit eski işçinin hâlâ yazmasına yol açmamalı: sahiplik nesli/fencing ve yazma öncesi kontrol gerekir. Kontrol edilemeyen eski süreç varsa yeni yazıcı başlatılmaz, uzlaştırılır.
- Ana uygulama ile modüller ayrılır. Boşta ve kayıtsız değişikliksiz modül normal onayla kapatılabilir; ana uygulamayı kapatma yasağı tüm modül diyaloglarına yayılmaz.

### 5. İlerleme ile bekleme ayrılmalı (5.6)
Sabit “3 turda değişiklik yoksa stuck” ve “aynı okuma üçüncü kez yasak” genellenmemeli. Num aralama, ayrıştırma, indirme, imza ve gönderim uzun sürebilir.
- Araç sonucu: completed / in_progress / retryable_error / blocked / outcome_unknown.
- İn_progress için işlem kimliği, ölçülebilen ilerleme, son gözlem ve sonraki kontrol zamanı tutulur. Salt durum yoklaması tekrar yazma değildir.
- Döngü izi: adım + normalize hata + giriş özeti + kanıt sürümü. Aynı iz yeni kanıt/alternatif olmadan tekrarlanıyorsa çözüm planı değiştirilir; sonsuz model döngüsü kurulmaz.
- Bitiş kanıtı geldiğinde sabit ek uyku olmadan sonraki adıma geçilir; ekran hazır olmadan çift F2 yapılmaz.
- Tavanlar iş türüne göre belirlenir. Habersiz genel 15 dakikalık iş kesme kuralı eklenmez. Kaynak bütçesi dolunca görev silinmez; görünür bekleme/uyarı oluşur.

### 6. Yan etki uzlaştırması ve tamamlanma (5.4–5.5)
Niyet → yürüt → geri oku yönü doğru. Fakat:
- Yalnız tutar/tarih eşleşmesi mükerrer kanıtı değildir. Uygun yerde belge UUID'si, düzenleyen/alıcı kimliği, belge numarası ve kayıt bağlamı kullanılır.
- Gönderim/Save yanıtı kaybolursa outcome_unknown durumuna geçilir; otomatik yeniden gönderim veya başka modele geçip aynı yazmayı tekrarlama yapılmaz.
- Önceden kayıtlı ve doğrulanmış belge için yeni yan etki şart koşulmaz; mevcut kayıt doğrulama kanıtı yeterli olmalı.
- Salt okuma/rapor görevleri de görev türüne özgü tamamlanma ölçütüne sahip olmalı; her iş side_effects gerektirmez.
- Beratın gönderilmiş olması, GİB kabulü ve onaylı dosyanın indirilmesi ayrı kanıtlardır.
- cancelled / paused / waiting_information kalıcıdır. Yeniden başlama veya yeni model bunları kendiliğinden running yapamaz.
- Taslakta partially_completed kalanları bir yerde 3/4, başka yerde 3/4/6 olarak tarif ediyor; tek tanım yapılmalı. İnceleme açık 6. sınıf sessiz başarı sayılmaz.

### 7. Panelden bağımsız çalışma ve acil dur (K1–K2)
Merkezde anahtar yönetimi düşünülebilir; fakat model geçidi panelin D1 sorgularına/arayüzüne bağımlı olmamalı. Ayrı hata alanı ve bağımsız sağlık kontrolü gerekir. Panelin arızası model geçidini zorunlu olarak kesmemeli.
- İnternet/model erişimi yoksa modelsiz adımlar ve evrak kabulü sürer; model gereken adımlar waiting_external olur.
- Model çağrılarını kapatmak acil dur yerine geçmez: modelsiz araçlar çalışmaya devam edebilir. Yerel yürütücü dur komutunu doğrudan uygular ve ACK verir.
- Yazma ortasında iptal yeni yazmayı engeller; mevcut sonuç sınırlı sürede gözlenir. Sonuç bilinmiyorsa unknown kaydıyla görünür durulur; “niyet kapanana kadar sonsuza dek bekle” olmaz.
- Taslaktaki 24 saat yerel yetki, filo için yeni kabul edilmiş politika değildir; mevcut yetki düzeni envanterlenip ayrı kararlaştırılmalı.
- Sağlayıcı kullanım verisi yoksa token/maliyet unknown olur; “merkezde kesin sayaç” garantisi verilmez.

### 8. Windows çalışma biçimi (K6)
Görev deposu/gözetmen hizmet olarak çalışabilir. ETA ve kullanıcı masaüstüne bağlı araçlar etkileşimli kullanıcı oturumunda küçük yürütücü gerektirir. Windows Session 0 hizmetinin masaüstünü doğrudan kullanacağı varsayılmamalı. Oturum kilitli/kapalıysa araç yeteneği açıkça raporlanır; sahte arka plan başarısı üretilmez. Tarayıcıya ait araçlar mümkün olduğunda kullanıcı odağını almadan çalışır.

### 9. Bildirim teslimi
Outbox benzersiz anahtarı yerel tekrarları azaltır; dış servis kabul ettikten sonra ACK kaybolursa tam bir kez teslim garantisi yoktur. Köprü mesaj kimliğiyle uzlaştırma ve belirsiz teslim durumu gerekir. Aynı göreve ait kabul/sonuç tekrarları bastırılmalı. Her bitmemiş görevde son hareket, neden, beklenen olay ve sonraki kontrol bulunmalı.

### 10. Model bağımsızlığı ve maliyet (4, 9, 13)
- Tek şema ortak temel sağlar ama OpenAI uyumlu uçlar aynı yeteneklere sahip değildir. Araç çağrısı, görüntü, JSON şeması, kesilmiş cevap, kullanım sayımı için yetenek matrisi gerekir.
- Birden fazla yazma çağrısı paralel çalıştırılmaz. Fallback yalnız model çağrısında; yan etki sonucunu tekrar yürütmez.
- İlgili kural/emsal parçaları ve sürümlü görev özeti gönderilir. Asıl kanıt kısa özet uğruna kaybedilmez.
- Ölçüt: doğrulanmış tamamlanan iş başına toplam maliyet; tekrar denemeler, OCR ve insan müdahalesi dahil. Sırf token fiyatı veya model yanıt hızı değil.
- NVIDIA ücretsiz uçları deneme adayıdır; canlı hizmet lisansı ve limitleri ayrıca doğrulanmadan üretim temeli kabul edilmez.
- Deneme verileri açıkça etiketlenir; sahte araç testi canlı muhasebe başarısı olarak sunulmaz.

### 11. Karar hafızası ve kurallar
Ortak standart, ofis yetkisi ve mükellef kararı ayrı kapsamda tutulur. Kararda dayanak, yetkili, kapsam, geçerlilik ve önceki kararın yerine geçme ilişkisi bulunur. Kullanıcı düzeltmesi eski kararı geçersiz kılabilmeli. “Her zaman aynı cevabı uygula” genellemesi yapılmaz. İş sürerken kural/prosedür değişirse adım sınırında uyumluluk kontrolü gerekir; her sürüm otomatik uygulanmaz.
Uyarılar kod + tam metin + uygulama adımı + yetki bağlamıyla sınıflandırılır. Bilgilendirme uyarısı iş ilerliyorsa tek başına durdurmaz; gerçek ret veya kimlik/dönem uyuşmazlığı gizlenmez. Ofise özgü imza yetkileri tüm ofislere taşınmaz.

### 12. Geçiş ve ek kabul testleri
- Yerel veri şeması migration ve geri alma uyumluluğu sınanır; “kod geri döner, veri kalır” tek başına rollback değildir.
- WhatsApp oturumu yedeklenir/korunur; yeni çekirdek kurulumu QR sıfırlaması yapmaz.
- Eski ve yeni sistem aynı anda aynı görevi tüketmez; kesim noktası ve mevcut iptal/bekleme durumları aktarılır.
- Test: iki görev aynı uygulamada farklı firma ister → tek yazıcı, doğru firma.
- Test: yazma sonrası süreç ölür/yanıt kaybolur → uzlaştırma, ikinci kayıt yok.
- Test: 20 dakika ilerleyen işlem → sahte stuck yok; gerçek bitişten sonra hemen devam.
- Test: model 429 ve belirsiz mali yazma birlikte → model değişimi mali işlemi tekrarlatmaz.
- Test: dur emri model çağrısı sırasında → yeni araç başlamaz, açık işlem sonucu raporlanır.
- Test: Windows oturumu kilitli, panel/D1 kapalı, köprü ayakta → doğru yetenek durumu, evrak kaybolmaz.
- Test: dış mesaj ACK kaybı → teslim belirsizliği görünür, kör tekrar yok.
- Test: aynı soru daha önce yanıtlanmış / sonra kullanıcı düzeltmiş → doğru kapsam ve son geçerli karar.
- Test: iptal edilmiş iş yeniden başlatma sonrası → iptal kalır.
- Test: bozuk yeni sürüm ve şema değişimi → eski sürüme veri kaybı olmadan doğrulanmış dönüş.

### 13. İş bölümü önerisi
Alaz: çekirdek, kalıcı durumlar, model sürücüleri ve modelsiz kabul testleri.
Ediz: mevcut araçların gerçek yetenek envanteri, Luca/ETA oturum ve yazma doğrulama sözleşmeleri, panel olayları ve saha kabul senaryoları.
Önce ortak araç/iş durumu sözleşmesi sabitlenmeli; aynı dosyada eşzamanlı değişiklik yapılmamalı. Tamamlanmış canlı iş yeniden test amacıyla tekrarlanmaz.

