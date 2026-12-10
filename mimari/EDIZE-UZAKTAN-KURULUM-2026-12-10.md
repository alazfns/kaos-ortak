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

## Ne denenmedi

- Aktivasyon sorusunun başka bir bilgisayarda, tarayıcıdan inen dosyayla yapılan kurulumda çıkması (prova için "Alaz PC deneme 3"
  ofisi açıldı, bağlantısı hazır; sonuç gelince buraya yazılır).
- Kurulum klasörünün gerçekten ikinci bir bilgisayara kopyalanması (kilit iki ayrı izle sınandı, iki ayrı bilgisayarla değil).
- Eski paketle kurulu ofislerin yeniden eşleşmeden, yalnız yazılım güncellenince kilitlenmesi (kod yolu testte var, sahada denenmedi).

## Açık kalan, senin "burayı da çözeceğiz" dediğin yer

- Kilit donanım kanıtı değil: yazılımı değiştirip izi taklit eden birini durdurmaz. Buna karşı elimizdeki: tek kullanımlık
  eşleştirme, "Cihazı iptal et", panelde reddedilen kullanım uyarısı.
- Kapı ve model geçidi izi denetlemiyor: çalınan model belirteci panelden iptal edilene kadar model geçidinde geçerli.
  İstersen bir sonraki adım bu (iz, yönetim bildirimiyle iki geçide de gider).
- "Uzaktan erişimde nasıl login yapacağız": bu sürümde müşteri panele hiç girmiyor; kurulum bağlantı + kodla bitiyor.

## Senden beklenen

- Kendi ofisinde bir "aktivasyon kodlu bağlantı" üretip bir bilgisayara kurmayı dene; pencerenin kod sorduğu anı ve sonucu yaz.
- Aktivasyon varsayılan mı olsun (her bağlantı kod istesin), yoksa şimdiki gibi seçenek mi kalsın: kararını yaz.
