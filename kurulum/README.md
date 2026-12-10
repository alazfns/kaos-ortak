# Kurulum paketi

Müşteri bilgisayarına **DENK K.A.O.S. Dijital Personel**'i tek seferde, en temelden kuran paket.
Kişiye özel değildir: içinde kod, anahtar, müşteri verisi yoktur. Hangi ofise bağlanacağını kurulum sırasında yazılan
eşleştirme kodu belirler. Aynı paket her müşteride kullanılır.

| Klasör / dosya | Ne |
| --- | --- |
| `paket/` | Müşteriye giden dosyalar: `KUR.cmd`, `kurulum.ps1`, `sistem-hazirligi.ps1`, `KALDIR.cmd`, `kaldir.ps1`, `DURUM.cmd`, `OKU-BENI.txt`, `marka/` |
| `paketle.py` | Paketi üretir: program kodu (`git archive HEAD ofis cekirdek`) + gömülü Python + `surum.json` (her dosyanın SHA-256'sı) → `dist/DENK-KAOS-Kurulum-<sürüm>.zip` |
| `deneme/uctan_uca.py` | Paketin uçtan uca denemesi (üret, yerelde panel aç, kur, denetle, yeniden kur, kaldır) |
| `../.github/workflows/kurulum-denemesi.yml` | Aynı denemeyi temiz Windows'ta (GitHub Actions) koşturan iş akışı |
| `gelistirici/` | Geliştirici / teknisyen bilgisayarı için araç denetimi (Git, GitHub CLI, Python, Node) |

## Deneme dönemi kararı: Windows onayları (Alaz, 2026-12-09)

Kurulumu okuyan ya da çalıştıran herkes (insan, Claude, Codex) için geçerlidir:

- Şu an kurulumun denendiği bilgisayarlar **bizim kendi makinelerimizdir**; denemeyi biz yapıyoruz. Bu makinelerde Windows'un
  güvenlik onayları engel sayılmaz, onaylanır: yönetici onayı (UAC) "Evet", SmartScreen "Ek bilgi → Yine de çalıştır",
  tarayıcının indirme uyarısı "Sakla", güvenlik duvarı sorusu "İzin ver". Bunlar için durup ayrıca izin sorulmaz.
- Bu dönemde tek ölçü **kurulumun çalışmasıdır**: panelden başlar, bağlanır, panel ofis sayfasında açılır, ofis çevrimiçi olur.
- Kurulum bu yüzden onay sormadan kurar (ayrıntı "Windows izinleri" bölümünde).
- Sıkılaştırma (imzalı paket, SmartScreen itibarı, antivirüs denemeleri, izinlerin daraltılması) kurulum çalıştıktan sonra ayrı iştir;
  atlanmış değil, sıraya konmuştur. Kurulumun Windows'ta neyi değiştirdiği aşağıdaki izin tablosunda ve her kurulumun raporunda yazar.
- Kapsam: yalnız kendi deneme makinelerimiz. Müşteri bilgisayarına geçmeden önce bu not yeniden ele alınır.
- Değişmeyenler: repoya sır ve müşteri verisi girmez, parola ve anahtar otomasyonla yazılmaz, canlıya alma elle ve haberli yapılır (`AGENTS.md`).

## Sahada gidişat

Kurulum **panelden** başlar ve **tek tıktır**. Paket elden ya da bellekle taşınmaz, kod elle yazılmaz, Windows onay sormaz.
Merkez ofisi panelde açar, çıkan kurulum bağlantısını kurulacak bilgisayara gönderir; orada bağlantıya tıklanır, inen dosya açılır.

1. **Merkezde, panelde ofisi tanımla:** Panel → "Yeni ofis" → ad ve muhasebe programı. "Ofisi kur" penceresi açılır
   (sonradan: ofisin sayfası → Cihaz → "Bu bilgisayara kur").
2. **"Kurulum bağlantısını kopyala"** de ve bağlantıyı kurulacak bilgisayara gönder (WhatsApp yeterli). Bağlantı o ofise özeldir,
   içinde tek kullanımlık kod vardır. Kurulum panelin açık olduğu bilgisayara yapılacaksa aynı penceredeki "Bu bilgisayara kur" yeter.
3. **Kurulacak bilgisayarda bağlantıya tıkla, inen `DENK-KAOS-Kurulum` dosyasını aç.** Windows "bilgisayarınızı korudu" derse
   "Ek bilgi → Yine de çalıştır". Dosya kurulum paketini panelden kendisi indirir (10,8 MB), özetini denetler, açar ve kurulumu
   kod girilmiş olarak başlatır. Panele o bilgisayarda giriş yapmak gerekmez.
   **Windows dosyayı hiç açmıyorsa** ("Bir Uygulama Denetimi ilkesi bu dosyayı engelledi": Windows 11 Akıllı Uygulama Denetimi açık)
   aynı pencerede "Windows dosyayı engellerse" altındaki komut kullanılır: kopyala → Windows + R → Ctrl + V → Enter.
4. 8 adım yaklaşık yarım dakikada biter. Kurulum bitince **panel o ofisin sayfasında açılır**; ofis "Çevrimiçi" olur.
5. WhatsApp ve muhasebe programı bağlantısı kurulumdan ayrıdır; mevcut WhatsApp oturumuna dokunulmaz, QR sıfırlanmaz.

Akıllı Uygulama Denetimi açık bilgisayarda gerçek tek tık ancak **imzalı kurulum dosyasıyla** olur (kod imzalama sertifikası gerekir;
henüz yok). O zamana kadar o bilgisayarlarda komut yolu kullanılır. Elle kurulum (zip'i indir, ayıkla, `KUR`'a çift tıkla, kodu yaz)
en son yedektir ve aynı engele takılır.

Betiği ve dosyayı panel üretir (`merkez/panel/src/kurulum-dosyasi.ts`; komut için `/kur/<KOD>/ps`, dosya için `/kur/<KOD>`). Yayında paket yoksa aynı adres eski tek dosyalık
kurulumu verir (Python ve programı internetten kurar). Paketi üretmek ve panele koymak (yayından önce):

```
python kurulum/paketle.py --panele
```

`--panele` zip'i ve `paket.json`'u `merkez/panel/public/indir/` altına koyar (klasör git'e girmez); panel yeniden yayınlanınca
`/indir/<dosya>` adresinden iner. Paket `HEAD`'deki kodu alır: `ofis/` ya da `cekirdek/` altında kaydedilmemiş değişiklik varsa durur.

## Uzaktan kurulum (aktivasyon kodu) ve makine kilidi (Alaz, 2026-12-10)

İki kurulum yolu var; ikisi de aynı paketi kurar:

| Yol | Ne zaman | Nasıl |
| --- | --- | --- |
| **Yerinde** | Kurulumu biz yapıyoruz (bilgisayarın başındayız) | Kurulum bağlantısı tek başına yeter: tıkla, aç, kurulur |
| **Uzaktan** | Bağlantı kurulumu bizim yapmayacağımız bir yere gidiyor | "Ofisi kur" penceresi → "Uzaktan kurulum" → "Aktivasyon kodlu bağlantı üret" |

Aktivasyon kodlu bağlantı tek başına çalışmaz: kurulum "Ofise bağlama" adımında 6 rakamlı aktivasyon kodunu sorar.
Bağlantı gönderilir (WhatsApp), kod ayrı bir yoldan söylenir (telefon). Bağlantı başkasının eline geçse de kod olmadan kurulum
bağlanmaz. Kod 5 kez yanlış girilirse bağlantı ölür; panelden yenisi üretilir. Kod panelde yalnız üretildiği an görünür.
Sessiz kurulumda `-Aktivasyon 123456` verilir.

**Makine kilidi:** kurulan yazılım yalnız kurulduğu bilgisayarda çalışır. Eşleştirmede bilgisayarın izi (Windows bilgisayar
kimliği ve anakart kimliğinin özeti) panele bildirilir ve kimlik dosyasına yazılır:

* Kurulum klasörü başka bilgisayara kopyalanırsa kimlik dosyası açılmaz (Windows koruması), açılsa da iz tutmadığı için servis
  "bu kurulum başka bir bilgisayarda eşleştirilmiş" diyerek başlamaz.
* Anahtar o bilgisayardan elle çıkarılıp başka yerde kullanılırsa panel isteği reddeder (`403 makine`) ve ofisin Cihaz
  bölümünde "kimlik başka bir bilgisayardan kullanılmak istendi" uyarısı çıkar. Asıl bilgisayar çalışmaya devam eder.
* Kilitten önce kurulmuş ofisler yeni paket kurulunca ilk çalışmada bulundukları bilgisayara kilitlenir.
* Panelde: Cihaz → "Makine kilidi" satırı (izin son 8 karakteri). Tanıda: "ofis kimliği var, bu bilgisayara kilitli".

Sınırı: bu bir kilittir. Yazılımı değiştirip izi taklit eden birini durdurmaz; kapı ve model geçidi izi henüz denetlemez
(çalınan model belirteci panelden "Cihazı iptal et" ile kesilir). Donanım kanıtı (TPM) yoktur.

## Kurulumun 8 adımı

| # | Adım | Ne yapar | Olmazsa |
| --- | --- | --- | --- |
| 1 | Bilgisayar ve paket denetimi | Windows sürümü, boş alan, paketteki her dosyanın özeti, merkeze erişim ve saat farkı | Bozuk/eksik paket ya da merkeze ulaşılamıyorsa durur, hiçbir şey kurmaz |
| 2 | Windows izinleri | Tek yönetici onayıyla aşağıdaki tablodaki izinler | Onay verilmezse sınırlı kipte sürer (uyarı) |
| 3 | Çalışma ortamı | Paketteki Python 3.12.10'u `%ProgramData%\KAOS\python` altına açar, imzasını doğrular. Sistemdeki Python'a dokunmaz, PATH'e eklemez | Durur |
| 4 | Program dosyaları | `ofis` + `cekirdek` kodunu kurar; önceki sürümü `.onceki` olarak saklar | Durur |
| 5 | Yerel sınama | `kaos_ofis deneme`: yerel zincir 13 denetim | Durur, servis başlatılmaz |
| 6 | Ofise bağlama | Kodu panele gönderir, cihaz kimliğini alır. Zaten bağlıysa atlar | Kod yanlış/süresi dolmuşsa durur; bağlı bilgisayarda yalnız uyarır |
| 7 | Otomatik başlatma | Oturum açılınca başlayan görev (kullanıcının masaüstü oturumunda, sınırlı yetkiyle, çökerse 3 kez yeniden) | Görev kurulamazsa Başlangıç kısayoluna düşer |
| 8 | Başlatma ve doğrulama | Servisi başlatır, art arda canlılık yoklar, `tani` çalıştırır | Servis ayakta kalmazsa hata |

Yeniden çalıştırmak güncellemedir: bağlantı ve veri korunur, kod yazmak gerekmez.
Çıkış kodları: 0 tamam, 1 kurulamadı, 2 girdi hatası, 3 pencere açılamadı. `KUR.cmd -Sessiz -Kod XXXX-XXXX-XXXX` penceresiz kurar.

## Windows izinleri

**Kurulum Windows'tan yönetici onayı sormadan kurar** (10 Aralık, Alaz'ın kararı: "sormaman lazım"). Klasör, uyku ayarı ve
otomatik başlatma kullanıcı yetkisiyle yapılır; dışarı doğru bağlantı Windows güvenlik duvarında zaten açıktır, ayrı kural gerekmez.
Sistemin güvenlik ayarı gevşetilmez; yalnız gerekmeyen onay sorulmaz. Onay penceresi ancak şu hallerde açılır: klasöre yazılamıyorsa
(önceki kurulumu başka kullanıcı yapmışsa), güvenlik duvarı dışarı bağlantıyı engelleyecek biçimde ayarlıysa, uyku ayarı kullanıcı
yetkisiyle değişmiyorsa ya da Defender istisnası işaretlendiyse. O durumda izinler ayrı ve küçük bir yardımcı betikle
(`sistem-hazirligi.ps1`) verilir ve bir kez verildikten sonra yeniden sorulmaz (`kurulum\izinler.json`; `-IzinleriYenile` yeniden sorar).
Kurulumun geri kalanı ve servis yönetici yetkisi **olmadan** çalışır. Her izin raporda "Verildi / Yapılamadı / İstenmedi" olarak yazar, `KALDIR.cmd` hepsini geri alır.

| İzin | Neden | Varsayılan | Geri alma |
| --- | --- | --- | --- |
| `%ProgramData%\KAOS` klasöründe kurulumu yapan kullanıcıya "değiştir" | Servis veri ve günlük yazar; başka kullanıcı kurmuşsa yazamaz | açık | klasörle birlikte silinir |
| Güvenlik duvarı: paketin `python.exe` / `pythonw.exe` dosyalarına **dışarı doğru** izin | Sıkı kurallı ofislerde panele/kapıya çıkış engellenmesin. İçeri doğru port açılmaz | açık | kurallar silinir |
| Zamanlanmış görev: oturum açılınca başlat | Servis kullanıcının masaüstü oturumunda çalışmalı (Oturum 0'da masaüstü programları görünmez) | açık | görev silinir |
| Prizdeyken uyku ve hazırda bekletme kapalı | Uyuyan bilgisayar mesaj alamaz | açık (pencerede kapatılabilir) | eski değer `onceki-ayar.json`'dan geri yüklenir |
| Defender tarama istisnası (yalnız KAOS klasörü) | Bazı ofislerde canlı tarama servisi yavaşlatıyor | **kapalı** (pencerede işaretlenirse) | istisna kaldırılır |

Onay gerekip de verilmezse (2 dakikada "Evet" denmezse Windows pencereyi kendiliğinden kapatır): program yine kurulur, rapor eksik kalanı yazar.
`KALDIR.cmd` de aynı kurala uyar: geri alınacak güvenlik duvarı kuralı yoksa onay sormaz.

## Bilinen engeller

| Belirti | Sebep | Çözüm |
| --- | --- | --- |
| "Windows kişisel bilgisayarınızı korudu" | Paket imzasız; SmartScreen internetten inen imzasız dosyada uyarır | "Ek bilgi" → "Yine de çalıştır". Kalıcı çözüm kod imzalama sertifikası (yok) |
| KUR "zip'ten çıkarın" diyor | Zip'in içinden çalıştırılmış | Önce "Tümünü ayıkla" |
| İnen `DENK-KAOS-Kurulum.cmd` ya da zip'ten çıkan `KUR` hiç açılmıyor; "Bir Uygulama Denetimi ilkesi bu dosyayı engelledi" | Windows 11 Akıllı Uygulama Denetimi açık: internetten inen `.cmd` dosyasını onay sormadan engeller (10 Aralık'ta geliştirme bilgisayarında görüldü) | Dosya yerine paneldeki **kurulum komutunu** kullan (Windows + R). Elle kurulumda zip'i açmadan önce sağ tık → Özellikler → "Engeli kaldır" |
| Tarayıcı dosyayı hemen indirmiyor | Tarayıcı nereye kaydedileceğini soruyor ya da `.cmd` için "zararlı olabilir" uyarısı veriyor | Kurulum komutunu kullan; dosya şartsa "Kaydet" / "Sakla" |
| Kurulum "yönetici onayı verilmedi, sınırlı kurulum" diyor | Windows'un yönetici onay penceresi 2 dakika içinde "Evet" denmezse kendiliğinden kapanır | Program yine kurulur ve çalışır. İzinler için kurulumu yeniden çalıştır (kod gerekmez) ve "Evet" de |
| Başlatıcı "paket indirilemedi" diyor | O bilgisayardan panele erişim yok ya da indirme yarıda kesildi | İnterneti denetle, dosyayı yeniden çalıştır |
| Başlatıcı "paket eksik ya da bozuk" diyor | İnen paketin özeti panelin bildirdiğiyle aynı değil (yarım indirme, araya giren vekil) | Dosyayı yeniden çalıştır; sürerse ağdaki vekil/antivirüs incelenir |
| Kurulum "kod kabul edilmedi" diyor | Dosya daha önce kullanılmış ya da sonradan yeni kod üretilmiş | Panelde yeniden "Bu bilgisayara kur" |
| Adım 1 "merkeze ulaşılamıyor" | İnternet yok ya da ofis güvenlik duvarı `*.workers.dev` adresini engelliyor | Ağı düzelt; paket merkezsiz kurmaz |
| Adım 1 "saat farkı" | Bilgisayar saati yanlış; imzalı istekler reddedilir | Windows saatini eşitle |
| Adım 6 "kod kabul edilmedi" | Kod kullanılmış ya da süresi dolmuş | Panelde "Yeniden eşleştir" ile yeni kod |
| Antivirüs `python.exe`'yi karantinaya alıyor | Üçüncü parti antivirüs | KAOS klasörünü istisnaya ekle; Defender için pencerede kutu var |
| Servis oturum kapanınca duruyor | Görev kullanıcı oturumuna bağlı (bilerek) | Bilgisayar açık ve oturum açık kalmalı; kilitli ekran sorun değil |

Tanı: kurulu bilgisayarda `%ProgramData%\KAOS\kurulum\DURUM.cmd`. Kurulum günlüğü ve raporu aynı klasörde.

## Deneme

```
python kurulum/deneme/uctan_uca.py            # yalıtılmış: geçici klasöre kurar, yönetici onayı istemez
python kurulum/deneme/uctan_uca.py --gercek   # müşterideki gibi; yalnız atılabilir, temiz Windows'ta (yükseltilmiş kabuk)
python kurulum/deneme/uctan_uca.py --pencereli # ilk kurulumu gerçek kurulum penceresiyle yapar (pencereyi okur ve kapatır)
```

Deneme canlı sisteme dokunmaz: paneli o makinede rastgele sırlarla başlatır, örnek ofis açar.
Kurulumu müşterideki gibi yapar: paketi yerel panelin `/indir/` yoluna koyar, panelden o ofisin başlatıcısını indirir ve onu çalıştırır.
Paket boşluklu ve Türkçe karakterli bir klasöre de açılıp oradan çalıştırılır.

### Temiz Windows denemesi

`.github/workflows/kurulum-denemesi.yml` aynı denemeyi `--gercek` kipinde, sıfırdan açılan Windows Server 2022 ve 2025 makinelerinde koşturur
(gerçek konum, yönetici izinleri, güvenlik duvarı kuralı, uyku ayarı, kaldırma). `kurulum/`, `ofis/` ya da `cekirdek/` değişip `main`'e
gönderilince kendiliğinden, GitHub'da Actions sekmesinden de elle başlar. Kurulum raporu, günlüğü ve üretilen paket koşunun ekinde durur.
İş akışı dosyasını değiştiren gönderim `workflow` izni olan GitHub oturumu ister (`gh auth refresh -h github.com -s workflow`).

## Ne denendi, ne denenmedi

Denendi (gerçek çıktıyla):
- **Aktivasyon kodu ve makine kilidi** (10 Aralık, `uctan_uca.py`, bu bilgisayarda yalıtılmış klasöre gerçek paketle, 37/37):
  aktivasyon kodsuz ve yanlış kodla kurulum bağlanmadı, doğru kodla bağlandı; kod günlüğe yazılmadı; panelde kimlik bu bilgisayara
  kilitli göründü; aynı anahtarla izsiz ve başka izle gönderilen istek `403 makine` aldı, panel bunu saydı. Kurulum penceresindeki
  aktivasyon sorusu tek başına açılıp denendi (eksik kodda uyarı, 6 rakamda devam, vazgeçte iptal). Ofis testleri 43/43,
  panel testi 205/205. **Denenmedi:** pencereli kurulumun içinde aktivasyon sorusu başka bilgisayarda (aynı bilgisayarda
  denendi, alttaki madde), kurulum klasörünün gerçekten ikinci bir bilgisayara kopyalanması, eski paketle kurulu ofisin
  yeniden eşleşmeden yalnız yazılım güncellemesiyle kilitlenmesi.
- **Aktivasyon kodlu bağlantı, pencereli gerçek kurulum, tek bilgisayarda** (10 Aralık 12:24-12:31, merkezdeki bilgisayarın
  kendisinde, canlı panel): eski paketle kurulu "Alaz PC deneme" ofisi için panelden aktivasyon kodlu bağlantı üretildi,
  kurulum dosyası çalıştırıldı. İlk beş adım kendiliğinden geçti (yönetici onayı gerekmedi), 6. adımda "Aktivasyon kodu"
  sorusu çıktı; kodu Alaz elle yazdı, "bağlandı: Alaz PC deneme", kurulum tamamlandı (tanı 12 denetim, 0 sorun). Panelde
  kimlik nesli 2, "Makine kilidi: Bu bilgisayara kilitli", izin son 8 hanesi tanıdakiyle aynı, kalp atışı geldi. Kurulum
  günlüğünde kod ve aktivasyon kodu yıldızlı. **Bu denemede olmayan:** tarayıcıdan indirme adımı (Brave "nereye kaydedeyim"
  penceresi açtı, dosya panelden doğrudan indirildi; dosyada internetten indirildi işareti yoktu).
- **Aktivasyon kodlu bağlantı, tarayıcıdan inen dosyayla, ikinci gerçek bilgisayarda** (10 Aralık 13:11, DESKTOP-E3TAEAP):
  "Alaz PC deneme 3" ofisi için aktivasyonlu bağlantı WhatsApp'la gönderildi; kullanıcı bağlantıya tıklayıp tarayıcıdan indirdi,
  çalıştırdı, aktivasyon kodunu ayrı mesajdan okuyup girdi; kurulum bağlandı. Panelde çevrimiçi, "Bu bilgisayara kilitli
  (iz …8bbe44a3)" — laptopun izinden (…55d64286) farklı, kilit makineye bağlanıyor. **Pürüz:** indirilen `.cmd` için Windows
  "Bilinmeyen Yayımcı" uyarısı çıktı; kullanıcı "Çalıştır" deyince kuruldu. Çözümü kod imzalama — bkz. aşağıdaki "Açık" maddesi.

Açık (karar verildi, henüz yapılmadı):
- **Yayımcı imzası / kod imzalama.** İndirilen kurulum dosyası için Windows "Bilinmeyen Yayımcı" uyarısı çıkıyor; müşteri bunu
  görünce bırakabilir. Yazılımla kaldırılamaz (uyarı dosya çalışmadan önce, imza denetiminde çıkar) ve müşteri makinesinde
  SmartScreen kapatılmaz. Kalıcı çözüm: `.cmd` yerine imzalanabilir küçük bir `.exe` başlatıcı + şirket adına kod imzalama
  sertifikası (OV: şirket adı görünür; EV: uyarı hiç çıkmaz). Firma sertifikayı alacak; `.exe` başlatıcı sertifika gelince
  yazılacak. Sertifika ve parolası repoya girmez. Ayrıntı: `mimari/EDIZE-UZAKTAN-KURULUM-2026-12-10.md`.
- **İki bilgisayarla prova, bağlantı yoluyla** (10 Aralık): ofis merkezdeki bilgisayardan canlı panelde açıldı, kurulum bağlantısı
  WhatsApp ile ikinci bilgisayara (Windows 11) gönderildi, orada bağlantıya tıklanıp inen dosya açıldı. Ofis panelde "Çevrimiçi" oldu,
  cihaz adı ve eşleşme saati göründü, panelden uzaktan tanı 12 denetimde 0 sorun verdi. O bilgisayarda Windows'un indirme ve açma
  sırasında ne sorduğu kayda geçmedi.
- **Gerçek bilgisayarda, canlı panelden, komut yoluyla** (10 Aralık, Alaz'ın Windows 11 bilgisayarı, Akıllı Uygulama Denetimi açık,
  paket `34e3431`): panelde ofis açıldı, kurulum komutu Windows + R'deki gibi çalıştırıldı. 8 adım bitti, ofis canlı panelde
  "Çevrimiçi" oldu (kapı bağlı, personel çalışıyor), kurulum bitince panel tarayıcıda o ofisin sayfasında açıldı, `DURUM.cmd`
  12 denetimde 0 sorun verdi. Panelin sohbet kutusundan gönderilen deneme mesajı ofise ulaştı, gerçek modelle yanıtlandı.
  İlk koşuda yönetici onayına 2 dakika içinde "Evet" denmediği için kurulum sınırlı bitti; bunun üzerine kurulum onay sormaz hale
  getirildi. Son koşu (paket `f794ebe`): onay penceresi çıkmadı, "3 izin tamam, yönetici onayı gerekmedi", 8 adımın hepsi tamam, 25 sn.
- **Aynı bilgisayarda dosya yolu tutmadı:** panelden inen `DENK-KAOS-Kurulum.cmd`, "internetten indirildi" işaretiyle açılınca
  Akıllı Uygulama Denetimi tarafından onay sorulmadan engellendi. Komut yolu bunun için eklendi.
- **Temiz Windows'ta sıfırdan** (GitHub Actions, Windows Server 2022 ve 2025): `uctan_uca.py --gercek` (panelden inen dosyayla) ve
  `--gercek --pencereli` (panelden kopyalanan komutla, gerçek kurulum penceresi). Son sonuç için `degisiklikler/ALAZ.md` en üst kayıt.
  Yönetici izinleriyle kurulum, 4 izin, servis, panele bağlanma, güvenlik duvarı kuralları, klasör izni, uyku ayarı, yeniden kurma, kaldırma.
- Geliştirme bilgisayarında yalıtılmış kipte 25/25, pencereli (komut yolu) 27/27; paket boşluklu ve Türkçe karakterli klasörden.
- Hata yolları: bozuk paket, yanlış biçimli kod, bağlı olmayan bilgisayarda kodsuz çalıştırma, merkeze ulaşılamama, panelin reddettiği kod,
  eksik klasörden çalıştırma. Hepsi açık mesajla durdu, yarım servis bırakmadı.
- PowerShell 7 penceresinden başlatma (temiz koşuda kusur olarak çıktı, düzeltildi).
- Panel `e2e.mjs` 181/181; "Ofisi kur" penceresi canlı panelde görüldü.

Denenmedi:
- Onaysız yolun tutmadığı bilgisayar (klasörü başka kullanıcı kurmuş, güvenlik duvarı dışarıyı engelliyor): o zaman onay penceresi
  açılır; korumalı masaüstünde olduğu için otomasyon basamaz, insan basmalı.
- Onaysız kurulmuş bilgisayarda `KALDIR.cmd` (onay sormaması gerekir; gerçek bilgisayarda denenmedi).
- Akıllı Uygulama Denetimi kapalı bir Windows'ta dosya yolu (SmartScreen "Yine de çalıştır" adımı).
- Standart (yönetici olmayan) kullanıcı, Windows 10, temiz Windows 11 masaüstü.
- Defender istisnası seçeneği, üçüncü parti antivirüs.
- WhatsApp köprüsü ve muhasebe programıyla birlikte gerçek müşteri bilgisayarı; gerçek bir işin (görev) baştan sona yürümesi.

## Ediz tarafı ne yapmış, burada ne farklı

Ediz tarafında hazır bir kurulum paketi yok; incelenenler `origin/codex/veri-girisi-pilot` dalındaki `marka/` (logolar, ürün adı, renkler)
ve `operasyon/` (eski DENK paneline köprü, saha ilkeleri) idi. Ondan alınanlar:

- Ürün adı ve görünüm: "DENK K.A.O.S. Dijital Personel", mavi → turkuaz → mor şerit, iki logo; "ajan", model ya da araç adı müşteriye gösterilmez.
- Saha ilkeleri: mevcut WhatsApp oturumu korunur, QR sıfırlanmaz, toplu yeniden kurulum yapılmaz, her bilgisayarda aynı sürüm varsayılmaz,
  Oturum 0 masaüstünü çalıştırmaz (bu yüzden servis Windows hizmeti değil, oturum açılınca başlayan görevdir).

Farklı yapılanlar:

- Uzaktan tek dosyalık kurulum (`/kur/<KOD>`) internetten Python ve kod indirir; paket her şeyi yanında taşır ve özetle doğrular.
  Müşteride internet yavaşsa ya da indirme engelliyse de kurar; uzaktan yol panelde ikinci seçenek olarak duruyor.
- Sistemdeki Python'a güvenilmez, kurulmaz, değiştirilmez: paket kendi gömülü Python'unu kullanır.
- Yönetici yetkisi yalnız gereken dört iş için, bir kez ve ayrı betikte istenir; servis yönetici olarak çalışmaz.
- Her kurulum rapor ve günlük bırakır; her izin geri alınabilir; yeniden çalıştırma güvenlidir.
