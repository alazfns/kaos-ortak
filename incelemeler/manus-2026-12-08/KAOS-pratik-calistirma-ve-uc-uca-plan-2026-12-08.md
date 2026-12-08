# K.A.O.S. pratik çalıştırma ve uçtan uca doğrulama planı — 8 Aralık 2026

Önceki raporun uygulama planı gereğinden fazla “salt-okunur gölge panel” fikrine yaslandı. Geliştirme izni ve hedef bilgisayar erişimi sorun değil. Doğru hedef, gerçek kod ve gerçek sistem bağlantılarıyla bir işi baştan sona çalıştırmaktır; güvenlik sertifikasyonu, bütün ofislerin taşınması ve yeni alan adı bunun ön şartı değildir. Bu planda mockup başarı, sahte entegrasyon veya sentetik görev kabul edilmiyor.

## Karar

İlk çalışan akış için `denk_cloud` kod hattını temel almak en kısa yoldur. İçinde Cloudflare Worker/D1/R2, yerel Windows ajanı ve model geçidi zaten bulunuyor. Ayrı VDS veya yeni alan adıyla başlamaya gerek yok. Worker merkez servisi olabilir; ETA/Luca işlemleri ilgili muhasebe programına erişebilen Windows ajanında kalır.

Kaosarc ve SAOL panellerinin migration’ları doğrudan birleştirilemez. Aynı numaralar farklı şema anlamlarına geliyor. Mevcut çalışan paneli değiştirmeden bırakıp yeni hattı ayrı kaynak, ayrı Worker ve ayrı D1 üzerinde geliştirmek teknik olarak da daha doğru.

Bu karar “her şeyi salt-okunur yap” demek değildir. Uçtan uca kabul, gerçek ve yetkili bir işin gerçek ERP’ye yazılması ve kaydın tekrar okunmasıyla yapılmalıdır. İlk mali yazma, belirlenmiş tek bir gerçek görev üzerinden yapılır; bu, güvenlik kısıtı değil, işlemin doğru çalıştığını kanıtlama yöntemidir.

## Bu HP’de şu an görülen durum

Bu bilgisayarda Node.js, npm, Python 3.12, .NET, SQL Server 2022 araçları, SSMS ve `sqlcmd` bulunuyor. Wrangler ve Git komutu PATH’te bulunamadı. K.A.O.S. devir rehberinde beklenen `C:\DENK-Ofis`, `C:\DENK-Luca` ve WhatsApp köprü dizinleri bu bilgisayarda yok.

SQL Server `SQLEXPRESS` örneği kayıt defterinde görünüyor. Windows Authentication ile `localhost\SQLEXPRESS` bağlantı denemesi başarısız oldu; örneğin hizmet durumu bu oturumda okunamadı. Bu nedenle HP geliştirme için uygun bir taban, fakat şu an gerçek ETA/SQL yürütme ortamı olduğu doğrulanmış değil. İlk pratik engel izin değil, muhasebe sisteminin gerçekten erişilebilir olmamasıdır.

Bu durum, işi durdurma gerekçesi değildir. İki uygulanabilir yol var: ETA/SQL gerçekten bu bilgisayarda çalıştırılıp erişim açılır veya ajan gerçek ofis bilgisayarında çalıştırılır ve bu HP merkez geliştirici makinesi olarak kalır. Hangi makinede çalışacağına göre mimarinin kalan kısmı değişmez.

## Uçtan uca çalışan ilk sürüm

İlk hedef tek bir dikey akış olmalı: gerçek yetkili görev alınır, kalıcı `task_id` oluşturulur, belge ve görev bağlamı saklanır, uygun işlem tipi seçilir, yerel ajan gerçek Windows/ERP bağlantısını kullanır, sonuç muhasebe sistemine yazılır, yazılan kayıt geri okunur ve son durum yetkili kanala bildirilir. Model cevabı tek başına tamamlanma sayılmaz.

Bu akışta UBL/XML alanları önce deterministik kodla ayrıştırılır. Model yalnız sınıflandırma veya gerçekten belirsiz açıklama gereken yerde çağrılır. Hızlı ve ucuz model sınırlı görevlerde kullanılır; daha yetenekli modele yalnız daha zor yorumlar yönlendirilir. Her iki model aynı çıktı şemasına uyar. Provider/model seçimi istemciden değil merkezden yapılır. Farklı sağlayıcı denemeleri token fiyatıyla değil, gerçek görevlerde doğruluk, yeniden deneme sayısı, gecikme ve toplam maliyetle karşılaştırılır.

Gerçek kabul ölçütleri şunlardır:

1. Gerçek görev kaynak mesaj ve belgeleriyle sisteme bir kez girer; yeniden gönderim ikinci bir iş veya mali kayıt oluşturmaz.
2. Model adımı tamamlanınca iş bitmiş sayılmaz; Worker/ajan kalan adımları kalıcı görev kaydından sürdürür.
3. Gerçek Windows kimliğiyle doğru firma/veritabanına bağlanılır ve işlem doğru muhasebe modülünde yapılır.
4. Sonuç, kaynak ERP’den tekrar okunur; fiş numarası, satırlar ve tutar görev kanıtına bağlanır.
5. Kullanıcıya gerçek sonuç bildirilir. Zaman aşımı veya bağlantı kopması, yapılmış yazmayı ikinci kez oluşturmadan uzlaştırılır.

Otomatik birim testlerinde fixture kullanmak normaldir. Fakat bu testler uçtan uca kabul sayılmaz; kabul yalnız gerçek bağlantı, gerçek görev ve gerçek ERP cevabıyla geçer.

## Yapılacak iş sırası

1. `.kaos-review\denk_cloud` kopyasını geliştirme tabanı olarak kullan; Kaosarc ve SAOL dosyalarını içine taşımadan ayrı tut. Önceki canlı sistemi veya yarım işleri değiştirme.
2. Derlemeyi durduran `reading`/`ready` tip uyuşmazlığını düzelt. Gerçek muhasebe sonucunu etkileyen fatura ondalık hassasiyeti sorununu ve uygun olmayan ajanı hedef listesine alan accounting context hatasını da düzelt.
3. Kalıcı görev işçisi, her adım sonrası checkpoint, tek yazıcı kilidi, idempotency anahtarı ve bildirim outbox’ını gerçek akışa bağla. Bunlar plan belgesinde henüz bitmemiş başlıklar olarak listeleniyor.
4. Yerel Worker/D1 geliştirmesini aç ve mevcut testleri çalıştır. `EACCES` veren HTTP testlerini, localhost bağlantısına izinli bir ortamda yeniden koştur. İlgisiz test ortamı hataları uçtan uca gerçek kabul için bekleme nedeni olmasın; muhasebe doğruluğunu etkileyen kod hataları geçmeden mali yazma testi yapılmasın.
5. Windows Authentication ile erişilebilir gerçek ETA/SQL hedefini belirle. Bu HP’de bağlantı kurulamazsa hedef ofis bilgisayarında gerçek ajanı çalıştır. Sadece bağlantı bilgisi veya uygulama ekranı değil, doğru firma ve veritabanından gerçek cevap alınmalı.
6. Gerçek bir yetkili işi baştan sona çalıştır; muhasebe yazmasını kaynak sistemden geri oku. Tekrar deneme, çökme sonrası devam, çift mesaj ve bildirim senaryolarını aynı gerçek akışta doğrula.
7. Yerel uçtan uca akış geçince aynı Worker/D1 yazılımını ayrı Cloudflare geliştirme ortamında çalıştır. Ücretsiz katmanla başla, gerçek istek ve satır tüketimini ölç. Worker Free günlük 100.000 istekle sınırlı; günlük sınıra ulaşınca istekler durabilir.[1] D1 Free günlük 5 milyon okuma, 100.000 yazma ve toplam 5 GB depolama sağlar.[2] Workflows Free günlük 3.000 adım sunar.[3] Kota gerçek iş yüküne yetmezse ücretli Workers’a geç; kullanım ölçülmeden bütün ofislerin ücretsiz çalışacağını varsayma.
8. Yeni domain satın alma. Geliştirme için Cloudflare hesabının `workers.dev` adresi vardır; kendi alan adını bağlamadan Worker yayımlanabilir. Cloudflare `workers.dev` adresini kişisel/hobi kullanımı için tanımlar ve kritik üretim hizmetinde özel domain veya route önerir.[4] Üretim için mevcut uygun domain/alt alan adı kullanılabilir; yeni domain ancak gerçekten ayrı ad gerekiyorsa alınır.

## Sunucu ve dağıtım kararı

Ayrı VDS şu an gerekli görünmüyor. `denk_cloud` içindeki mevcut Node/VDS yolu kullanılacaksa o yürütme biçimi için sunucu gerekir. İlk çalışan hedef olarak Worker/D1/Queues/Workflows ve ofisteki Windows ajanını seçmek, ayrı VDS gereksinimini ortadan kaldırabilir. Bunun için coordinator işinin Worker/Workflow ile karşılanması ve kalıcı devam/tekrar testlerinin geçmesi gerekir.

Bu bilgisayar ofis ajanı yapılırsa ETA/SQL ile aynı ağda olmalı ve görev süresince açık kalmalıdır. Böyle bir koşul mümkün değilse ajan, muhasebe programının kurulu olduğu ofis bilgisayarında kalır; Worker yine merkez görev ve panel servisi olabilir. “Sunucu yok” demek, Windows ajanının çalışacağı bilgisayar gerekmiyor demek değildir.

## Önceki rapordan değişen karar

Önceki rapordaki güvenlik odaklı gölge panel, sistemin pratikte çalıştığını kanıtlamak için tek başına yeterli bir hedef değildi. Yeni hedef salt gösterim değil, gerçek bir uçtan uca iş akışıdır. Güvenlik sertifikasyonu ve çoklu ofis geçişini beklemeden geliştirmeye başlanabilir.

Gerçek kişisel/mali veriyi herkese açık bir `workers.dev` endpoint’ine göndermek teknik doğrulamayı hızlandırmaz; böyle bir yayını açmadan önce erişim biçimi belirlenmelidir. Bu not yerel geliştirmeyi veya gerçek ofis bilgisayarındaki Windows doğrulamasını durdurmaz.

## Kaynaklar

[1]: https://developers.cloudflare.com/workers/platform/limits/ "Cloudflare Workers limits"
[2]: https://developers.cloudflare.com/d1/platform/pricing/ "Cloudflare D1 pricing"
[3]: https://developers.cloudflare.com/workflows/reference/pricing/ "Cloudflare Workflows pricing"
[4]: https://developers.cloudflare.com/workers/configuration/routing/workers-dev/ "Cloudflare workers.dev"
