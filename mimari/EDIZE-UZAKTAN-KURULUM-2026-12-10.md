# Ediz'e: uzaktan kurulum (aktivasyon kodu) ve makine kilidi · 2026-12-10

Ses kaydındaki üç maddeye karşılık. Birincisi (karşı tarafta paneli açıp o ofisin paketini indirmek) zaten vardı ve iki
bilgisayarla prova edildi. Bu belge diğer ikisi için.

## Ne kuruldu

1. **Panele girmeden uzaktan kurulum, kişiye özel bağlantı + aktivasyon kodu.**
   Panel → ofis → "Ofisi kur" penceresi → "Uzaktan kurulum (aktivasyon kodlu bağlantı)" → "Aktivasyon kodlu bağlantı üret".
   Çıkan bağlantı o ofise özeldir ve tek başına çalışmaz: kurulum bağlanma adımında 6 rakamlı kodu sorar. Kodu bizden alır
   (bağlantıyla birlikte gönderilmez). Paketi kim indirirse indirsin kodsuz çalışmaz; 5 yanlış denemede bağlantı ölür.
   Olağan (aktivasyonsuz) bağlantı yerinde kurulum için duruyor: orada tek tık yeter.
2. **Yazılım yalnız gittiği makinede çalışır (makine kilidi).**
   Eşleştirmede bilgisayarın izi panele ve korumalı kimlik dosyasına yazılır. Başka bilgisayara taşınan kurulum başlamaz;
   anahtar çıkarılıp başka yerden kullanılırsa panel reddeder ve ofisin Cihaz bölümünde uyarı gösterir.

Ayrıntı: `kurulum/README.md` ("Uzaktan kurulum ve makine kilidi"), `mimari/MERKEZ-PROTOKOLU.md` bölüm 5.1.

## Ne denendi

- Ofis testleri 43/43, panel uçtan uca 205/205 (aktivasyon ve kilit denetimleri dahil).
- Gerçek paketle bu bilgisayarda yalıtılmış kurulum (`kurulum/deneme/uctan_uca.py`) 37/37: kodsuz ve yanlış kodla bağlanmadı,
  doğru kodla bağlandı; aynı anahtar izsiz ve başka izle panelden `403 makine` aldı.
- Kurulum penceresindeki aktivasyon sorusu tek başına açılıp denendi.
- 10 Aralık 12:31, pencereli gerçek kurulum, canlı panel, merkezdeki bilgisayarın kendisinde: aktivasyonlu bağlantıyla kurulum
  6. adımda kodu sordu, Alaz kodu elle yazdı, kurulum bağlandı ve tamamlandı; panelde kimlik nesli 2 ve "Makine kilidi: Bu
  bilgisayara kilitli". Tarayıcıdan indirme adımı bu denemede yoktu (dosya panelden doğrudan indirildi).
- **İkinci gerçek bilgisayarda, tarayıcıdan inen dosyayla prova (10 Aralık 13:11, DESKTOP-E3TAEAP):** "Alaz PC deneme 3" ofisi
  için aktivasyonlu bağlantı WhatsApp'la gönderildi, kullanıcı bağlantıya tıklayıp tarayıcıdan indirdi, çalıştırdı, aktivasyon
  kodunu ayrı mesajdan okuyup girdi; kurulum bağlandı. Panelde çevrimiçi, "Bu bilgisayara kilitli (iz …8bbe44a3)" — laptopun
  izinden (…55d64286) farklı, yani kilit gerçekten makineye bağlanıyor. **Not:** bu makinede, indirilen `.cmd` için Windows
  "Dosya Aç - Güvenlik Uyarısı / Yayımcı doğrulanamadı / Bilinmeyen Yayımcı" penceresi çıktı; kullanıcı "Çalıştır" deyince kuruldu.

## Ekran görüntüleri (10 Aralık, gerçek kurulum)

| Görüntü | Ne gösteriyor |
| --- | --- |
| ![](ekran-2026-12-10/01-kurulum-aktivasyon-bekliyor.png) | Aktivasyonlu bağlantıyla kurulum: ilk beş adım kendiliğinden geçti, 6. adımda (Ofise bağlama) aktivasyon kodunu bekliyor. |
| ![](ekran-2026-12-10/02-aktivasyon-sorusu.png) | Aktivasyon kodu sorusu. Bu görüntü pencerenin tek başına denemesinden; yazılı rakamlar deneme girdisi, gerçek kod değil, kırmızı uyarı eksik kod denemesinden kaldı. Gerçek kurulumdaki pencere aynısıydı, görüntüsü saklanmadı. |
| ![](ekran-2026-12-10/03-kurulum-tamam.png) | Kod girildikten sonra: "bağlandı: Alaz PC deneme", kurulum tamamlandı, tanı 12 denetim 0 sorun. |
| ![](ekran-2026-12-10/04-panel-makine-kilidi.jpg) | Panelde Cihaz bölümü: kimlik nesli 2, "Makine kilidi: Bu bilgisayara kilitli", izin son 8 hanesi. |

İkinci bilgisayarda çıkan "Bilinmeyen Yayımcı" uyarısının fotoğrafı repoya konmadı (fotoğrafta kişisel sohbet ve kurulum bağlantıları görünüyor).

## Ne denenmedi

- Kurulum klasörünün gerçekten ikinci bir bilgisayara kopyalanması (kilit iki ayrı izle sınandı, iki ayrı bilgisayarla değil).
- Eski paketle kurulu ofislerin yeniden eşleşmeden, yalnız yazılım güncellenince kilitlenmesi (kod yolu testte var, sahada denenmedi).

## Açık kalan, senin "burayı da çözeceğiz" dediğin yer

- Kilit donanım kanıtı değil: yazılımı değiştirip izi taklit eden birini durdurmaz. Buna karşı elimizdeki: tek kullanımlık
  eşleştirme, "Cihazı iptal et", panelde reddedilen kullanım uyarısı.
- Kapı ve model geçidi izi denetlemiyor: çalınan model belirteci panelden iptal edilene kadar model geçidinde geçerli.
  İstersen bir sonraki adım bu (iz, yönetim bildirimiyle iki geçide de gider).
- "Uzaktan erişimde nasıl login yapacağız": bu sürümde müşteri panele hiç girmiyor; kurulum bağlantı + kodla bitiyor.

## Yayımcı imzası / kod imzalama (karar verildi: sertifika alınacak)

Sahadaki tek pürüz: indirilen kurulum dosyası için Windows "Bilinmeyen Yayımcı / Yayımcı doğrulanamadı" uyarısı çıkıyor
(yukarıdaki ikinci-bilgisayar provasında görüldü). Müşteri bunu görünce kurulumu bırakabilir.

Neden yazılımla çözülmez: bu uyarı, dosya çalışmadan **önce** Windows'un yayımcı imzasını denetlemesi. Dosyada geçerli imza
olmadığı için her müşterinin makinesinde, orada hiçbir ayar değişmeden çıkar. Kurulumun kendi uyarısını bastırması mümkün değil.
Müşteri makinesinde SmartScreen / indirme uyarısını kapatmak **yapılmaz**: müşteriyi koruyan ayarı zayıflatır ve yönetici hakkı
ister ("tek tık" hedefine de aykırı).

Gerçek çözüm — iki parça:
1. **`.cmd` yerine imzalanabilir küçük bir `.exe` başlatıcı.** Komut dosyaları (`.cmd`/`.bat`) Authenticode ile imzalanamaz,
   o yüzden ne olursa olsun "Bilinmeyen Yayımcı" der. Aynı işi yapan (paketi indir, SHA-256 doğrula, KUR.cmd'yi çağır) bir `.exe`
   başlatıcı yazılacak. **Henüz yazılmadı** — sertifika gelince yazılacak (kullanıcı kararı: şimdilik yapma, repoda kayıtlı dursun).
2. **Şirket adına kod imzalama sertifikası** (kimlik doğrulamalı, ücretli; firma alacak — karar verildi, alınacak):
   - OV (standart): uyarıda "Bilinmeyen Yayımcı" yerine şirket adı çıkar; SmartScreen güveni zamanla oluşur.
   - EV (genişletilmiş): SmartScreen ilk günden güvenir, uyarı hiç çıkmaz; daha pahalı, donanım anahtarıyla gelir.

Sertifika geldiğinde `.exe` paketleme sırasında `signtool` ile imzalanır. **Sertifika ve parolası repoya girmez** (Asla kuralı);
paketleme imzayı yerel sertifika deposundan / dışarıdan verilen yoldan okur. Sertifika olmadan uyarı müşteride kaldırılamaz.

## Senden beklenen

- Kendi ofisinde bir "aktivasyon kodlu bağlantı" üretip bir bilgisayara kurmayı dene; pencerenin kod sorduğu anı ve sonucu yaz.
- Aktivasyon varsayılan mı olsun (her bağlantı kod istesin), yoksa şimdiki gibi seçenek mi kalsın: kararını yaz.
