# DENK K.A.O.S. Dijital Personel — operasyon bağlantısı

Gerçek ortak çekirdek (`cekirdek/`) + SQLite görev/adım/kanıt kaydı + mevcut uzak ofis personeline ETA süreç okuma aracı. Örnek müşteri/başarı sayacı/veri oluşturmaz. `SahteModel` veya `SahteProgram` kullanılmaz.

```
python operasyon/sunucu.py --config <özel-yapılandırma> --data <özel-iş-deposu> --port 3033
```

Yapılandırma: `origin`, `password`, `office_id`, `office_name`, `device_name`, isteğe bağlı `computer_name`, `model_key_file`. `device_name` paneldeki cihaz etiketidir; Windows bilgisayar adı olduğu varsayılmaz. Parola ve gerçek ofis bilgisi repoya konmaz. Yalnız loopback'te dinler; üretim internet yayını, çok kiracılı kimlik doğrulama ve yetki sistemi henüz bu modülde yok.

Bu sürümün gerçek işi: yeni çekirdekte görev açma → aynı kimlikle uzak görev kabulü → gerçek uzak PowerShell cevabı → cihaz/görev/zaman eşleştirme → çekirdeğin okuma kanıtı → sonuç. Aynı kaynak kimliği tekrar edilince yeni görev oluşmaz. Yeniden başlatıldığında SQLite ve uzak görev kimliği üzerinden sürer; cevap kaybında yeni kimlik üretilmez.

Ulaşım şu anda mevcut panel/personel kanalıdır. Karşı tarafta mevcut personel kendi modeliyle komutu çalıştırır. Bu API ile çalışan yeni ince yürütücü değildir; maliyeti/tokenı bilinmiyorsa sıfır gösterilmez. Yeni çekirdeğin deterministik ETA kontrolü model çağırmaz. DeepSeek bağlantı görevi `model_key_file` üzerinden gerçek API çağrısı yapar ve sağlayıcının ölçümünü `usage` tablosuna yazar. İlk kısa denemede yüksek düşünme varsayılanı gereksiz çıktı ürettiği için `baglanti` profilinde düşünme kapatıldı; gerçek muhakeme profilinde düşük düşünme korunur. Model eksikse sahte cevap veya başka sağlayıcıya gizli geçiş yapılmaz.

Henüz bağlı olmayanlar: doğrudan masaüstü yürütücü, yeni çekirdekten gerçek fatura/ekstre mali yazma, internetten erişilen SaaS yayını. Bu kayıtların yapılmış olduğu iddia edilemez. Finansal yazma aracı burada yoktur; ETA durum görevi mali kayıt üretmez.

Paket katmanı `panel/` ayrı politika modülüdür; ana kullanıcı ekranı `operasyon/` olur. Mevcut çalışan ofis yapılandırmaları ve WhatsApp oturumları değiştirilmez.

## Yeni dilimde doğrulananlar

Gerçek DeepSeek model/bakiye uçları ve bir sohbet çağrısı denendi; kullanım SQLite ve ekranda gerçek iş/model bazında mevcut. Gerçek uzak ETA süreç okuma cevabı alındı ve çekirdeğin kanıtıyla tamamlandı. Bu yalnız bağlantı/durum kabulüdür; fatura veya ekstre kaydı kabulü değildir. ETA hizmeti ana pencere sayılmaz. Ana uygulamayı açma aracı da aynı çekirdekte, yazma niyeti/tekilleştirme/uzak sonuç kanıtıyla ayrı görevdir; mali kayıt yapmaz.

Kullanım sayaçları ofis + görev + sağlayıcı + model bazındadır. Giriş, giriş içindeki önbellek ve çıkış ayrı gösterilir. Eksik sağlayıcı ölçümü sıfır sayılmaz. Eski personelin tüketimi yeni API sayacına dahilmiş gibi gösterilmez. Fiyat tarifesi henüz bağlı değilse parasal tutar üretilmez.

Arayüz `marka/` altındaki kullanıcı logolarını kullanır; ürün adı DENK K.A.O.S. Dijital Personel, ana renkler mavi/turkuaz/mordur.
