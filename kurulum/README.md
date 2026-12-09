# Kurulum paketi

Müşteri bilgisayarına **DENK K.A.O.S. Dijital Personel**'i tek seferde, en temelden kuran paket.
Kişiye özel değildir: içinde kod, anahtar, müşteri verisi yoktur. Hangi ofise bağlanacağını kurulum sırasında yazılan
eşleştirme kodu belirler. Aynı paket her müşteride kullanılır.

| Klasör / dosya | Ne |
| --- | --- |
| `paket/` | Müşteriye giden dosyalar: `KUR.cmd`, `kurulum.ps1`, `sistem-hazirligi.ps1`, `KALDIR.cmd`, `kaldir.ps1`, `DURUM.cmd`, `OKU-BENI.txt`, `marka/` |
| `paketle.py` | Paketi üretir: program kodu (`git archive HEAD ofis cekirdek`) + gömülü Python + `surum.json` (her dosyanın SHA-256'sı) → `dist/DENK-KAOS-Kurulum-<sürüm>.zip` |
| `deneme/uctan_uca.py` | Paketin uçtan uca denemesi (üret, yerelde panel aç, kur, denetle, yeniden kur, kaldır) |
| `deneme/kurulum-denemesi.yml` | Aynı denemeyi temiz Windows'ta (GitHub Actions) koşturan iş akışı |
| `gelistirici/` | Geliştirici / teknisyen bilgisayarı için araç denetimi (Git, GitHub CLI, Python, Node) |

## Sahada gidişat

1. **Panelde ofisi tanımla.** Panel → "Yeni ofis" → ad ve muhasebe programı. Panel 12 haneli eşleştirme kodu üretir (süreli, tek kullanımlık).
2. **Paketi indir.** Aynı ekranda ve ofisin Cihaz sekmesinde "Kurulum paketi" kutusu → zip iner (ya da bellekle götür).
3. **Müşteri bilgisayarında** zip'e sağ tıkla → "Tümünü ayıkla" → açılan klasörde **KUR**'a çift tıkla.
4. Kodu yaz → "Kurulumu başlat". Windows bir kez yönetici onayı ister: "Evet".
5. 8 adım yaklaşık yarım dakikada biter; sonunda kurulum raporu açılır. Panelde ofis "Çevrimiçi" olur.
6. WhatsApp ve muhasebe programı bağlantısı kurulumdan ayrıdır; mevcut WhatsApp oturumuna dokunulmaz, QR sıfırlanmaz.

Paketi üretmek ve panele koymak (yayından önce):

```
python kurulum/paketle.py --panele
```

`--panele` zip'i ve `paket.json`'u `merkez/panel/public/indir/` altına koyar (klasör git'e girmez); panel yeniden yayınlanınca
`/indir/<dosya>` adresinden iner. Paket `HEAD`'deki kodu alır: `ofis/` ya da `cekirdek/` altında kaydedilmemiş değişiklik varsa durur.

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

Hepsi tek yönetici onayında, ayrı ve küçük bir yardımcı betikle (`sistem-hazirligi.ps1`) verilir; kurulumun geri kalanı ve
servis yönetici yetkisi **olmadan** çalışır. Her izin raporda "Verildi / Yapılamadı / İstenmedi" olarak yazar, `KALDIR.cmd` hepsini geri alır.

| İzin | Neden | Varsayılan | Geri alma |
| --- | --- | --- | --- |
| `%ProgramData%\KAOS` klasöründe kurulumu yapan kullanıcıya "değiştir" | Servis veri ve günlük yazar; başka kullanıcı kurmuşsa yazamaz | açık | klasörle birlikte silinir |
| Güvenlik duvarı: paketin `python.exe` / `pythonw.exe` dosyalarına **dışarı doğru** izin | Sıkı kurallı ofislerde panele/kapıya çıkış engellenmesin. İçeri doğru port açılmaz | açık | kurallar silinir |
| Zamanlanmış görev: oturum açılınca başlat | Servis kullanıcının masaüstü oturumunda çalışmalı (Oturum 0'da masaüstü programları görünmez) | açık | görev silinir |
| Prizdeyken uyku ve hazırda bekletme kapalı | Uyuyan bilgisayar mesaj alamaz | açık (pencerede kapatılabilir) | eski değer `onceki-ayar.json`'dan geri yüklenir |
| Defender tarama istisnası (yalnız KAOS klasörü) | Bazı ofislerde canlı tarama servisi yavaşlatıyor | **kapalı** (pencerede işaretlenirse) | istisna kaldırılır |

Yönetici onayı verilmezse: klasör izni ve görev kullanıcı yetkisiyle kurulur; güvenlik duvarı kuralı ve uyku ayarı yapılmaz, rapor bunu yazar.

## Bilinen engeller

| Belirti | Sebep | Çözüm |
| --- | --- | --- |
| "Windows kişisel bilgisayarınızı korudu" | Paket imzasız; SmartScreen internetten inen imzasız dosyada uyarır | "Ek bilgi" → "Yine de çalıştır". Kalıcı çözüm kod imzalama sertifikası (yok) |
| KUR "zip'ten çıkarın" diyor | Zip'in içinden çalıştırılmış | Önce "Tümünü ayıkla" |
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
```

Deneme canlı sisteme dokunmaz: paneli o makinede rastgele sırlarla başlatır, örnek ofis açar.

### Temiz Windows denemesi

`deneme/kurulum-denemesi.yml` aynı denemeyi `--gercek` kipinde, sıfırdan açılan Windows Server 2022 ve 2025 makinelerinde koşturur
(gerçek konum, yönetici izinleri, güvenlik duvarı kuralı, uyku ayarı, kaldırma). Çalışması için dosyanın
`.github/workflows/kurulum-denemesi.yml` konumunda durması gerekir; GitHub bu konuma yalnız `workflow` izni olan oturumdan
gönderime izin verir:

```
gh auth refresh -h github.com -s workflow
git mv kurulum/deneme/kurulum-denemesi.yml .github/workflows/kurulum-denemesi.yml
```

Sonra commit ve push; iş akışı kendiliğinden başlar, kurulum raporu ve günlüğü koşunun ekinde durur.

## Ne denendi, ne denenmedi

Denendi (gerçek çıktıyla, geliştirme bilgisayarında, Windows 11):
- `uctan_uca.py` yalıtılmış kipte 23/23: paket üretimi, zip'ten açma, yerelde gerçek panel kodu, örnek ofis, `KUR.cmd` ile kurulum (22 sn),
  servisin paketin kendi Python'uyla çalışması, tanı, panele kalp atışı, tetikçi durumu, görev ayarları, yeniden kurma, kullanılmış kod, kaldırma.
- Hata yolları: bozuk paket, yanlış biçimli kod, bağlı olmayan bilgisayarda kodsuz çalıştırma, merkeze ulaşılamama, panelin reddettiği kod,
  eksik klasörden çalıştırma. Hepsi açık mesajla durdu, yarım servis bırakmadı.
- Pencerenin üç hali (başlangıç, sürüyor, tamam) görüntü olarak üretildi; marka kimliği doğru.

Denenmedi:
- **Temiz Windows'ta kurulum** ve **yönetici onaylı yol** (güvenlik duvarı kuralı, uyku ayarı, Defender istisnası, bunların geri alınması).
  İş akışı hazır, yukarıdaki izin bekleniyor.
- Pencereden elle tıklayarak kurulum, standart (yönetici olmayan) kullanıcı, Windows 10, SmartScreen davranışı, üçüncü parti antivirüs.
- Canlı panele bağlanarak kurulum ve gerçek müşteri bilgisayarı.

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
