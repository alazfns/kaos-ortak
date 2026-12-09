# Hafıza ihtiyaçları ve 12 saha vakası (9 Aralık 2026)

Kaynak: Ediz'in 9 Aralık 04:26 WhatsApp cevabı (Alaz iletti). Vakalar anonim tanımlardır, belge içermez.
Hafıza eklentisi bu belgeye göre tasarlanacak. Durum: tasarım girdisi, kod yok.

## Sahada sürekli görülen sorunlar (sayısal ölçüm yok)
- Verilmiş yetkiyi ve kullanıcı kararını unutup aynı soruyu tekrar sorması.
- Geçmiş kayıtlarda yeterince emsal aramadan "nasıl işleyeyim?" demesi.
- ETA'nın olağan onaylarını engel sanması; modülü kapatmakla ana uygulamadan çıkmayı karıştırması.
- Model ya da oturum değişince yarım işin nerede kaldığını kaybetmesi.
- İşi bekletip kullanıcıya kısa bir durum mesajı vermemesi.

## Kalıcı kayıt türleri (tek büyük MD dosyası değil)
| Kayıt | İçeriği |
| --- | --- |
| Genel prosedür | Luca/ETA işlem sırası, bilinen uyarılar ve çözüm yolları |
| Ofis bilgisi | Yetkililer, uygulamalar, çalışma tercihleri |
| Mükellef kararları | Gerçek emsaller, kullanıcının verdiği cevap ve hangi belgeleri kapsadığı |
| Görev kaydı | Firma, dönem, son tamamlanan adım, bekleyen neden, gerçek sonuç kanıtı |

Kurallar:
- Her kararın kaynağı, tarihi ve kapsamı olur. Bir mükellefin cevabı diğerine uygulanmaz.
- Model değişince kayıtlar korunur. Panel kesildiğinde yereldeki iş kaydı kaybolmaz.
- MD her faturanın cevabını önceden içeremez: emsalin nerede aranacağını, ne zaman tek soru sorulacağını ve cevabın nasıl saklanacağını tarif eder.
- Aynı adımın sonuç değişmeden tekrarlandığını yazılım fark eder (başka bir model çağrısı gerekmez).

## 12 anonim vaka
| # | Sahada yaşanan durum | Beklenen davranış |
| --- | --- | --- |
| 1 | Temizlik alışverişinde farklı amaçlı ürün bulunması | Faturayı satır satır değerlendirmek; belirsiz kalemi belirtmek |
| 2 | Altın ve ölçüm cihazının kullanım amacının belirsizliği | Emsal aramak; bulunamazsa tek toplu soru sorup diğer belgeleri sürdürmek |
| 3 | Kullanıcının daha önce cevapladığı muhasebe sorusunun tekrarlanması | Kayıtlı cevabı kapsamıyla kullanmak |
| 4 | Banka tahsilatının mevcut satışla ilişkili olması | Satışı veya KDV'yi ikinci kez kaydetmemek |
| 5 | Tek fişte birden fazla fatura bulunması | Uygun kayıtları tarih ve tutarları koruyarak ayrıştırmak |
| 6 | Fiş toplamı dengeli, iki belge grubu karşılıklı 0,41 TL hatalı | Toplam dengeyi yeterli saymamak; tutar uydurmadan hatayı belirtmek |
| 7 | Ticari ad ile mükellefin resmî adının farklı görünmesi | Sırf ad farkından yanlış firma sonucu çıkarmamak |
| 8 | Eski firmanın ETA modülünün açık kalması | Boştaki modülü normal kapatıp ana ETA oturumunda doğru firmaya geçmek |
| 9 | İmzalı arşivin TCKN altında, uygulamanın VKN altında dosya araması | Özgün XML'i değiştirmeden müşteri ayarındaki uyuşmazlığı çözmek |
| 10 | İş sırasında oturumun zaman aşımına uğraması | Bunu muhasebe hatası sanmamak; işi kaldığı adımla korumak |
| 11 | Gönderimden sonra yanıtın alınamaması | Mevcut sonucu bulmadan tekrar göndermemek |
| 12 | Kullanıcının "beklet", ardından "iptal et" demesi | Kuyruğu güncellemek ve kullanıcıya kısa sonuç bildirmek |

Bunlar henüz anonim belgeli test paketi değil. Denemede her vaka için ölçülecek: beklenen sonuç, mükerrer işlem olup olmadığı,
tekrar sorulan sorular, model/görev bazında gerçek token tüketimi.

## Çekirdekte zaten olan (9 Aralık incelemesi)
- **Görev kaydı:** `tasks` + `steps` + reçete checkpoint'i yerel SQLite'ta (`cekirdek/kaos_cekirdek/depo.py`). Panel kesilse de, model değişse de
  bağlam her turda depodan kurulur (`dongu.py` `baglam`). Ediz'in 4. kayıt türü büyük ölçüde var.
- **Mükellef kararları:** `decisions` tablosu (mükellef, koşul, tercih, dayanak, yetkili, tarih; düzeltilen karar silinmez, kapatılır).
  Bağlama yalnız hedef mükellefin ve ofis geneli kararlar girer.
- **Tekrar tespiti:** aynı araç + aynı girdi aynı sonucu iki kez verirse döngü fark eder (`dongu.py` `_tekrar_mi`), model çağrısı gerekmez.
- **Görev içi aynı soru:** aynı görevde aynı soru ikinci kez kaydedilmez.

## Bu turda eklenen (şema 5)
- `hafiza_ara` çekirdek aracı (programın `emsal_ara` eklenti aracından ayrı; o programdaki eski kayıtları arar): bu mükellefin geçerli kararları + başka işlerde cevaplanmış soruları + doğrulanmış kayıtları anahtar
  kelimeyle arar. Başka mükellefinkini döndürmez (ofis geneli kararlar hariç). Sonuç yoksa "yerel hafızada yok; programda kayıt
  olmadığı anlamına gelmez" der (vaka 2, Ediz'in "ilk sayfada yokluk ≠ yokluk" ilkesi).
- **Görevler arası soru hafızası:** `soru_sor` artık isteğe bağlı `kosul` alır. Aynı mükellefte aynı koşul için geçerli karar ya da
  başka bir işte verilmiş cevap varsa soru gitmez, kayıtlı cevap tarihi ve göreviyle döner (vaka 3). Mükellef belli değilse aranmaz.
- **Kararın kapsamı:** `karar_kaydet` isteğe bağlı `belgeler` alır (kararın verildiği belge/satırlar); bağlamda ve emsal sonucunda görünür.
- Sistem istemine: "sormadan önce hafiza_ara; kapsam örtüşmüyorsa kör uygulama."
- Testler: `cekirdek/tests/test_saha.py` `HafizaTestleri` (6 test).

## Henüz yok
- Genel prosedür ve ofis bilgisi için ayrı kayıt (Luca/ETA bilinen uyarılar, yetkililer). Şimdilik kurallar merkezden bölüm bölüm geliyor
  (`kurallar.py`); öğrenilen prosedür notu tutulmuyor.
- Koşul eşleşmesi birebir metin: model aynı konuyu farklı koşul metniyle yazarsa eşleşmez. 12 vakalık denemede ölçülmeli.
- Panelde hafıza görünümü (kararları görme/silme).
