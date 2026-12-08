# K.A.O.S. mimari ve kurulum değerlendirmesi — 8 Aralık 2026

Cloudflare Workers, D1 ve R2 ile ayrı VDS olmadan gerçek bir merkez paneli kurmak mümkündür; ancak incelenen `denk_cloud` kaynağı üretime hazır değildir ve mevcut haliyle VDS içeren bir çalışma yolu da sunar. En düşük riskli yol, etkin kaynağı kesinleştirdikten sonra ayrı Worker ve D1 üzerinde yalnız gerçek görev/durum olaylarını okuyan, iş başlatma ve muhasebe yazma yetkisi olmayan bir gölge panel kurmak; kod ve kabul kapıları geçmeden mevcut ofisleri taşımamaktır.

## İncelenen kaynakların söylediği

Devir rehberi, üç ayrı kaynak hattını tanımlar: Kaosarc ofis paneli, SAOL paneli ve `denk_cloud` merkezi. Bu dizinler aynı dağıtım değildir. İki panelde 0001–0009 migration numaraları örtüşse de sonraki tabloları ve anlamları farklıdır. Migration klasörlerini birleştirmek aynı numarayı aynı şema sanma ve veri yapısını bozma riski taşır. Herhangi bir paralel kurulum kendi Worker’ı ve kendi D1 veritabanıyla başlamalıdır. Kaynak belgelerindeki 07 planı hedef mimari olarak tanımlanır; tamamlanmış yayın olarak değil.

İş standardının merkezileştirilmesi doğru yöndür: ortak kurallar tek sürüm/hash ile dağıtılmalı, ofis ve mükellef farkları yapılandırma/karar dosyasında tutulmalı, geçmiş ve mali kanıtlar korunmalıdır. Kalıcı görev deposu, tek yürütücü kilidi, her adım sonrası checkpoint, tekrar işleme karşı benzersiz kimlik ve bildirim outbox’ı gerekir. Model turunun bitmesi görevin bitmesi değildir. Muhasebe kaydı yalnız yetkili yerel araçtan geçip gerçek kaynaktan geri okunduğunda tamamlandı sayılmalıdır.

`denk_cloud` Worker/D1/R2, ofis ve kullanıcı ayrımı, görevler, yerel Windows ajanı, token ölçümü ve AI geçidi içerir. Örnek `wrangler` ayarında `glm-5.3-flash` modeli seçilidir. Bu, Cloudflare hesabında etkin provider veya üretim modelinin bu olduğunu kanıtlamaz; gerçek API adresi ve anahtar ayrı yapılandırılır. AI geçidi istemcinin model/provider’ı değiştirmesini engeller ve kendiliğinden başka sağlayıcıya geçmez. Modelin `completed` yanıtı muhasebe kaydı yapıldığı anlamına gelmez.

Arşivdeki `denk_cloud/central` ise Node/VDS üzerinde çalışan bir primary runtime içerir. Belgede devam eden replikasyon, otomatik devralma/devretme, bağımsız yedek merkezi ve ölçülmüş failover kabul testleri açık işler olarak listelenmiştir. Bu çalışma yolu tamamlanmış bir yüksek erişilebilirlik çözümü değildir.

## Sunucu gerekli mi?

Yeni Worker + D1/R2 + Cloudflare Workflows mimarisindeki merkez paneli için ayrı bir VPS/VDS şart değildir. ETA ve Windows Authentication kullanan ajan ise ofiste, SQL/ETA erişimi olan bir Windows bilgisayarda çalışmalıdır. Ajanı Windows hizmeti olarak çalıştırmak mümkündür; fakat hizmet hesabının SQL ve ETA izinleri ayrıca doğrulanmalıdır. Oturum açmış kullanıcının yetkileri hizmet hesabına kendiliğinden geçmez.

Mevcut `denk_cloud` coordinator/VDS yolunu aynen seçersek sunucu gerekir. Sunucusuz mimari, o yolu Cloudflare’a yüklemek kadar basit değildir. Coordinator işini Workflows/Queues ve ofis ajanına taşıyacak kod değişikliği, checkpoint/lease/idempotency tasarımı ve yeniden kabul testleri gerekir. VDS ancak Cloudflare’dan bağımsız bir merkez, özel host süreci veya ayrı yedek merkez gerçekten gerekli olduğunda seçilmelidir.

## Cloudflare ücretsiz katmanının sınırları

Workers Free günde 100.000 istek ve istek başına 10 ms CPU verir. Günlük sınıra ulaşıldığında istekler durur; ücretsiz plan kesintisiz hizmet garantisi değildir.[1] [2] D1 Free günlük 5 milyon satır okuma, 100.000 satır yazma ve toplam 5 GB depolama sağlar. Okunan satır sayısı sorgu ve indekslere bağlıdır; sınır aşımı gerekli okumaları ve yazmaları engelleyebilir.[3]

R2 Free aylık 10 GB-month depolama, 1 milyon Class A ve 10 milyon Class B işlem içerir. Belge yükleme, silme ve indirme yoğunluğu gerçek maliyeti etkiler; bu nedenle dosya boyutu ve işlem sayaçları ölçülmelidir.[4] Queues Free günde 10.000 işlemle sınırlıdır. Mesajı yazma, okuma ve silme tipik olarak üç işlem sayılır; tekrar denemeler de kota tüketir.[5]

Workflows Free günde 3.000 adım, hesap başına 100 eşzamanlı instance, adım başına 10 ms CPU ve tamamlanan durum için üç günlük saklama sunar. Workers Paid hesap başına aylık $5’ten başlar. Bu plana Workflows için aylık 500.000 adım ve 1 GB-month durum saklama dahildir; aşan adımlar $0.80/100.000, saklama $0.20/GB-month’tur.[6] [7] Workflows bekleyen görev durumlarını kalıcı yönetebilir. OCR, görüntü işleme, büyük veri hesabı veya uzun model işlemleri Free Worker’da yapılmamalı; ofis ajanında ya da uygun ücretli çalışma ortamında yürütülmelidir.

Ücretsiz katman düşük kullanımda gerçek iş taşıyabilir, ancak kota aşımı kesintiye yol açabilir. Ofislerin günlük/aylık istek, D1 satır, R2 depolama, Queue ve Workflow tüketimi henüz ölçülmedi. Bu yüzden sıfır maliyet veya kesintisiz çalışma sözü verilemez. İlk optimizasyon, her panel yenilemesinde tüm geçmişi indirmek yerine cursor, pagination, son değişiklik olayları, indeksler ve gerçek kullanım makbuzları kullanmaktır.

Cloudflare hesabıyla birlikte bir `workers.dev` alt alanı verilir; Worker’ı özel alan adını Cloudflare’a taşımadan yayımlamak mümkündür.[16] Cloudflare, `workers.dev` adresini kişisel/hobi projeleri için tanımlar ve iş açısından kritik üretim Workers’ı için kendi alan adını kullanan route veya özel alan adı önerir.[16] `workers.dev` adresi etkin olduğunda herkese açık olabilir. Gerçek görev durumlarını gösteren panelde Cloudflare Access ile kimlik doğrulaması zorunlu tutulmalıdır.[16]

Worker’ı kendi alan adıyla bağlamak için Cloudflare’da etkin DNS zone gerekir. Cloudflare Registrar alan adlarını kayıt maliyetine sunar; yeni alan adı kaydı yine de ücretlidir.[8] [9] Salt-okunur paralel paneli doğrulama aşamasında, Access korumasıyla `workers.dev` kullanılabilir. Ofislerde gerçek üretim kullanımı için mevcut uygun alan adında route/alt alan adı veya ayrı bir özel alan adı seçilmelidir. Yeni alan adı, mevcut alan adı uygun değilse ya da ayrı marka ve erişim sınırı gerekiyorsa alınmalıdır.

## Tek API ile çoklu model kullanımı

Tek bir iç AI geçidi API anahtarlarını kullanıcı ve ofis bilgisayarlarından saklar; provider ve model seçimini merkezden sınırlar. İncelenen gateway istemcinin provider/model değiştirmesini engelliyor. Önerim, tüm görevleri modele göndermek değil, model kullanımı gereken görev sınıfları için sunucu tarafında kontrollü yönlendirme kurmaktır. UBL/XML alanlarını deterministik parser çıkarmalı; model yalnız belirsiz sınıflandırma ve açıklamalara çağrılmalıdır. Daha karmaşık yorumlar taslak üretir, muhasebe yazma izni oluşturmaz.

Fiyatı somutlaştırmak için, her biri 2.000 input ve 500 output token kullanan 10.000 çağrının metin bedeli GPT-5 nano’da yaklaşık $3, DeepSeek Flash’te cache miss/off-peak tarifeyle yaklaşık $6, peak saatte yaklaşık $12, Z.ai GLM-5.3-Flash’te yaklaşık ¥30’dur. Bu hesap görsel/OCR, araç çağrısı, vergiler ve hatalı sonuçtan doğan ek işleri içermez. GPT-5 nano’nun listesi $0.05/M input ve $0.40/M output’tur. DeepSeek fiyatı saat ve cache durumuna, Z.ai fiyatı ise RMB tarifesine bağlıdır.[10] [11] [12]

En düşük token fiyatı tek başına en iyi model kararını vermez. Aynı izinli ve kişisel bilgileri maskelenmiş geçmiş iş kümesinde alan doğruluğu, JSON/schema geçerliliği, gecikme, tekrar deneme oranı ve toplam iş maliyeti ölçülmelidir. Uzun kural metinleri her çağrıda yeniden gönderilmemeli; sürüm/hash ile saklanıp yalnız görevle ilgili bölümler ve o işin kanıtı eklenmelidir. Doğruluk için gereken kaynak, kural ve doğrulamalar token tasarrufu uğruna atlanmamalıdır.

Tek gateway’in riski, provider kesintisi, kota ve veri saklama politikasını tek yerde toplamasıdır. İkinci sağlayıcı yedeği gerekiyorsa yalnız yan etkisiz, salt-okunur veya idempotent adımlarda ve sonuç oluşmadan devreye girmelidir. Belirsiz mali yazım, commit veya gönderim diğer modele körlemesine tekrar verilmemelidir. Yedek model aynı schema ve ayrı kabul testlerinden geçmelidir. İncelenen gateway otomatik retry/fallback yapmıyor. Anthropic veya Gemini için sağlayıcıya özgü API adaptörü ve yetenek testleri gerekir.

Veri politikası sağlayıcıya göre değişir. OpenAI API verileri varsayılan olarak model eğitiminde kullanılmaz; kötüye kullanım kayıtlarında içerik 30 güne kadar tutulabilir. Zero Data Retention ayrı onay gerektirir.[14] Anthropic ticari/API girdilerini ve çıktılarını varsayılan olarak model eğitiminde kullanmadığını belirtir.[15] Gemini API’nin ücretsiz AI Studio kullanımındaki içerik ürün geliştirmede kullanılabilir; müşteri faturası, maaş veya vergi belgesi bu ücretsiz katmana gönderilmemelidir.[13] DeepSeek ve Z.ai’nin müşteri verisi saklama şartları burada sözleşme düzeyinde doğrulanmadı. Bu şartlar ve uygun API hesabı belirlenmeden müşteri belgesi gönderilmemelidir.

## Kod ve test incelemesinin sonucu

İnceleme yalnız `.kaos-review` içindeki kopyalarda yapıldı. Üretim Worker’ına, Cloudflare D1’e, ETA/Luca’ya, ofis bilgisayarına veya müşteri belgesine bağlanılmadı. Bu nedenle canlı kurulum ya da canlı iş testi yapılmış değildir.

`denk_cloud` için `npm ci --ignore-scripts` tamamlandı. TypeScript kontrolü `src/index.ts:2189` satırında `reading` durumunu yalnız `ready` kabul eden işleve geçiren type error ile durdu. Bu derleme sorunu giderilmeden release yapılmamalıdır.

Vitest sonucu 80 dosyadan 66’sı geçti, 14’ü başarısız oldu; 1.828 testten 1.785’i geçti, 39’u başarısız, 4’ü atlandı. HTTP adapter, audit ve replica testlerinin bir bölümü yerel localhost bağlantısındaki `connect EACCES` nedeniyle çalışamadı; bu sonuçlar koddaki kusuru kanıtlamaz. Buna karşılık invoice parser/writer parity testleri, geçerli ondalık miktar ve yüksek hassasiyetli satır tutarlarını reddetti. Muhasebe tutarını koruma şartına etkisi olduğu için bu hata düzeltilip testler yeniden çalıştırılmalıdır.

Accounting context API, eksik veya INSERT izni olmayan scope’a sahip bazı ajanları kullanılabilir hedef gibi listeliyor ve kendi testleriyle çelişiyor. Fatura yazma endpoint’i daha sonra capability ve scope’u tekrar denetlediğinden, bu tek başına yazma kontrolünün aşıldığını kanıtlamaz. Ancak panelin reddedilecek hedef önermesi iş akışı hatasıdır. `coordinator-step-lease.test.ts` hatasındaki `ReferenceError`, test harness’in `runTool` fonksiyonunu onu içe aktaran `agentStepFailure` yardımcısı olmadan çalıştırmasından kaynaklanıyor; modülün kendisinde import mevcut, bu nedenle production kod hatası sayılmamalıdır. Kalan invoice, AI abort ve plan API test uyumsuzlukları da release öncesi incelenip geçmelidir.

Kaosarc bağımlılık kurulumu ve testi tamamlanmadı. SAOL kurulumu Windows `EPERM` hatasıyla durdu. Bu iki panel için başarılı test sonucu yoktur. Migration’ları tahminle birleştirmek veya iki paneli doğrudan aynı Worker’a dağıtmak güvenli değildir.

## Önerilen devreye alma sırası

1. Salt-okunur erişimle etkin Worker/URL’yi, D1’i, ofis kimliklerini ve çalışan branch’i doğrulayın. Sonra tek bir yetkili kaynak seçin. Benzer klasör veya alan adı canlı sistemin eşdeğeri olduğunu göstermez.
2. Seçilen kaynak kodunu ayrı Worker, ayrı D1 ve ayrı sırlarla kurun. Mevcut sistemle migration, kimlik bilgisi veya görev kuyruğu paylaşmayın. Paralel panel yalnız gerçek iş/durum olaylarını okusun; görev başlatma ve muhasebe yazma yetkisi yalnız bir panelde kalsın.
3. `reading/ready` derleme hatasını, fatura ondalık hassasiyetini ve eligible-agent hedef listesini düzeltin. `EACCES` testlerini izinli localhost test ortamında çalıştırın ve 80 test dosyasının tamamını yeniden sınayın.
4. Windows kimlik doğrulamasını, SQL salt-okunur keşfini, bağlantı kopmasını, tekrar denemeyi, çift mesajı, belirsiz yazma sonrası geri okumayı, durdurma/iptal/outbox ve kural hash’ini kabul testlerine ekleyin. Mali yazma testi yalnız seçilen ofisin izniyle gerçek hedefte çalışmalı ve kayıt kaynak sistemden geri okunmalıdır.
5. Token, gecikme, D1/R2/Workflow ve Queue tüketimini `office_id + task_id + görev türü + provider/model` bazında ölçün. Ücretsiz kota riskini kabul etmiyorsanız aylık $5 tabanlı Workers Paid planını değerlendirin.
6. Gölge panelin gerçek olayları eksiksiz gösterdiğini ve hiçbir mali iş başlatmadığını doğrulayın. Ardından tek ofiste, tek aktif yürütücüyle gerçek kabul testi yapın. Eski paneli devreden çıkarma, geriye dönük veri aktarımı ve rollback ayrıca planlanmalıdır.

**Bu incelemede production yayını, DNS değişikliği veya ofis kurulumu yapılmadı.** Bunun nedeni izin eksikliği değil; hangi kaynağın yetkili olduğu, hedef Cloudflare hesabı/D1/alan adı ve release testleri henüz belirlenmemiştir. Bu kararlar netleşip release engelleri kapatıldıktan sonra ayrı ve gerçek çalışan sisteme geçmek güvenlidir.

## Kullanılan kaynaklar

[1]: https://developers.cloudflare.com/workers/platform/pricing/ "Cloudflare Workers pricing"
[2]: https://developers.cloudflare.com/workers/platform/limits/ "Cloudflare Workers limits"
[3]: https://developers.cloudflare.com/d1/platform/pricing/ "Cloudflare D1 pricing"
[4]: https://developers.cloudflare.com/r2/pricing/ "Cloudflare R2 pricing"
[5]: https://developers.cloudflare.com/queues/platform/pricing/ "Cloudflare Queues pricing"
[6]: https://developers.cloudflare.com/workflows/reference/pricing/ "Cloudflare Workflows pricing"
[7]: https://developers.cloudflare.com/workflows/reference/limits/ "Cloudflare Workflows limits"
[8]: https://developers.cloudflare.com/workers/configuration/routing/custom-domains/ "Cloudflare Workers custom domains"
[9]: https://www.cloudflare.com/products/registrar/ "Cloudflare Registrar"
[16]: https://developers.cloudflare.com/workers/configuration/routing/workers-dev/ "Cloudflare workers.dev"
[10]: https://developers.openai.com/api/docs/pricing "OpenAI API pricing"
[11]: https://api-docs.deepseek.com/quick_start/pricing/ "DeepSeek API pricing"
[12]: https://docs.bigmodel.cn/cn/guide/start/pricing "Z.ai GLM pricing"
[13]: https://ai.google.dev/gemini-api/docs/pricing "Gemini API pricing and data use"
[14]: https://developers.openai.com/api/docs/guides/your-data "OpenAI API data controls"
[15]: https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training "Anthropic commercial data and model training"
