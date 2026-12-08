# KAOS Dijital Personel: yeni mimari (taslak 3)

9 Aralık 2026 · Alaz tarafı (Claude Code) yazdı · Durum: **Çekirdek (`cekirdek/`, 102 test), ofis servisi (`ofis/`, 34 test) ve merkezin üç Worker'ı (`merkez/`) yazıldı; merkez Cloudflare'de yayında ve zincir gerçek bir modelle (Workers AI) bir kez uçtan uca çalıştı (bölüm 20). Gerçek Luca/ETA ve canlı ofiste denenmedi; program hâlâ sınama defteridir ve bu, müşteri işinin yapıldığına kanıt değildir.** Bölüm 18: 8 Aralık dış değerlendirmesinden alınanlar. Bölüm 19: Ediz tarafının iki incelemesinden sonra değişenler. Araçların, köprünün ve panelin çekirdeğe nasıl takıldığı ayrı belgede: [`ARAC-SOZLESMESI.md`](ARAC-SOZLESMESI.md).

**Geçiş ilkesi (Ediz, 9 Aralık):** Çalışan ofislerin köprüsü, WhatsApp oturumu, evrak asılları ve kanıtlı araçları korunur. Yeni çekirdek bunların çevresine kurulur; toplu sıfırlama yok. Sorunlu bir kurulumun davranışı bütün filoya genellenmez. Eski sistem ofis ofis, pilot kabulden sonra kapanır. Yeni bir bileşen ancak ölçülmüş bir ihtiyacı karşılıyorsa eklenir.
Ediz'in devir rehberinin (8 Aralık, "Tam Devir Rehberi") hedeflerini ve eksiklerini temel alır. Rehberdeki ofis adları, sırlar ve müşteri bilgisi bu repoya bilerek alınmadı (repo herkese açık).

Okuyucu: Alaz, Ediz ve ikisinin modeli (Claude, Codex). Belge tek kaynak olsun diye yazıldı; bir karar değişirse burada değişir.

---

## 0. Kısa özet

- **Akış aynı kalıyor:** Yetkili kişi → WhatsApp ya da panel → ofis köprüsü → ofis çekirdeği (adaptör + model) → Luca / DENK-Luca ya da ETA (kaydı yapar, geri okuyup doğrular) → doğrulanmış sonuç yetkiliye.
- **Değişen üç şey:**
  1. **Model değiştirilebilir bir parça oluyor.** Döngüyü, iş kaydını, kuralları ve doğrulamayı biz tutuyoruz. Bilinen iş türünde adımları kod yürütür (reçete), model yalnız dar yorum sorusunda çağrılır; bilinmeyen işte model "bu adımda ne yapayım?" sorusuna cevap verir. Codex oturumu, Claude oturumu ya da herhangi bir sağlayıcının kendi ajan aracı sistemin parçası değil.
  2. **İş bitene kadar kendi başına çalışan döngü ("içeride" çalışma).** Model turu bitince iş yarıda kalmıyor. Görevin durumu ofisteki veritabanında; çökme, yeniden başlatma, model hatası olsa da iş kaldığı adımdan sürüyor. "Bitti" kararını model değil sistem veriyor.
  3. **Tek çekirdek, tek merkez.** Her ofise aynı kod, ofis farkı yalnız ayarda. Tek panel (`panel.denkmuhasebe.com.tr`), anlık iletişim gate üzerinden.

---

## 1. İlkeler (bunlar tartışmaya açılmadan değişmez)

| # | İlke | Neden |
|---|---|---|
| 1 | **Modelden bağımsızlık.** Çekirdek hiçbir sağlayıcıya özel özellik kullanmaz. Model, aynı sözleşmeyi konuşan bir sürücünün arkasındadır. | KAOS Codex oturumuna, bizim eski işler Claude/n8n'e bağlıydı; ikisinde de "ağzımız yandı". |
| 2 | **Döngü bizim.** İş durumu, plan, adımlar, kanıtlar ve kararlar ofisin veritabanında tutulur, konuşma geçmişinde değil. | Rehber: "Konuşma iş kaydı değildir." Tur bitince iş kaybolmamalı. |
| 3 | **Kodla zorlanabilen kural yönergeye yazılmaz, koda yazılır.** Tek kabul mesajı, tekilleştirme, iş dışı sessizlik, "bitti" ölçütü, yetkili listesi, yazma öncesi mükerrer kontrolü kodda. Modele yalnız muhakeme gerektiren kurallar gider. | Yönerge modelden modele farklı uygulanır; kod uygulanmaz diye bir şey yok. |
| 4 | **Doğrulanmış sonuç.** Yazma işi, programdan geri okunmadan "yapıldı" sayılmaz. | Rehber kural 9 ve 11. |
| 5 | **Az kademe.** Ofiste tek servis, merkezde tek panel. Yeni katman eklemek gerekçe ister. | 8 Aralık kararı: az kademe, tek merkez, standart sonuç. |
| 6 | **Müşteri verisi ofiste kalır.** Merkeze iş özeti, sayaç ve durum gider; asıl belge gitmez. Modele giden veri ayrı karar konusudur (bölüm 11). | KVKK ve muhasebe ofisinin güveni. |
| 7 | **Model serbest komut çalıştırmaz.** Model yalnız tanımlı araçları çağırır; her aracın yan etkisi, yetkisi ve doğrulaması kodda tanımlıdır. | Bugünkü "tam yetkili model oturumu" denetlenemiyor ve test edilemiyor. |

---

## 2. Genel resim

```
                        ┌──────────────────────────── MERKEZ (Cloudflare) ────────────────────────────┐
                        │  Panel Worker (panel.denkmuhasebe.com.tr)          Gate (ofis başına 1 DO)   │
                        │  - ofis, cihaz, yetkili listesi                    - anlık mesaj / komut      │
                        │  - kural sürümleri, ürün sürümü (manifest)         - "dur", "iptal", "beklet" │
                        │  - iş özetleri, sayaçlar, abonelik                 - çevrimiçi / son görülme  │
                        │  - model geçidi (öneri, bölüm 4.4)                                            │
                        └───────────────▲───────────────────────────────▲──────────────────────────────┘
                                        │ seyrek eşitleme (HTTPS)        │ tek uzun bağlantı (WSS, ofisten dışarı)
┌───────────────────────────────────────┼────────── OFİS BİLGİSAYARI (Windows) ─┼──────────────────────────┐
│                                       │                                       │                          │
│  WhatsApp köprüsü (Node, mevcut) ──►  ┌──────────────── OFİS ÇEKİRDEĞİ (tek servis) ─────────────────┐   │
│                                       │                                                             │   │
│                                       │  Kapı: yetki · tekilleştirme · kapsam · ek toplama          │   │
│                                       │        │                                                    │   │
│                                       │        ▼                                                    │   │
│                                       │  İş deposu (SQLite): görevler · adımlar · kanıtlar ·        │   │
│                                       │                      kararlar · outbox · sayaç              │   │
│                                       │        │                       ▲                            │   │
│                                       │        ▼                       │ checkpoint (her adım)      │   │
│                                       │  Döngü işçisi ──► Model katmanı ──► (API, sağlayıcı fark etmez)│
│                                       │        │                                                    │   │
│                                       │        ▼                                                    │   │
│                                       │  Araç katmanı: Luca (DENK-Luca) · ETA (SQL) · dosya/OCR ·   │   │
│                                       │                emsal arama · mükellef kararları             │   │
│                                       │        │                                                    │   │
│                                       │        ▼                                                    │   │
│                                       │  Bildirim outbox ──► WhatsApp köprüsü / Gate                │   │
│                                       │  Gözetmen: sağlık, yeniden başlatma, durum ekranı           │   │
│                                       └─────────────────────────────────────────────────────────────┘   │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

Bugünkü yapıyla fark: Ofisteki "yerel adaptör + model oturumu" kutusu ikiye ayrılıyor. Döngü, iş deposu, kurallar ve araçlar çekirdekte. Model ise çekirdeğin çağırdığı bir hizmet.

---

## 3. Ofis çekirdeği: parçalar

Ofiste **tek bir Windows servisi** çalışır (öneri: Python; bugünkü adaptör, `eta_engine.py` ve ETA araçları zaten Python). WhatsApp köprüsü (Node) ve DENK-Luca (C#) ayrı süreç olarak kalır; çekirdek onlarla yerel olarak konuşur.

| Parça | Görevi | Bugünkü karşılığı |
|---|---|---|
| Kapı | Gelen her mesajı süzer: yetkili mi, daha önce işlendi mi, iş mi sohbet mi, hangi göreve ait | `direct_adapter.py` içinde dağınık |
| İş deposu | Görevin tek doğru kaydı | `personel-is-takibi.json` + görev dosyaları (model yazıyor) |
| Döngü işçisi | Görevi sahiplenir, adım adım yürütür, bitene ya da gerçekten beklemeye düşene kadar sürdürür | **Yok** (rehberin "en önemli eksik" dediği) |
| Model katmanı | Modeli sağlayıcıdan bağımsız çağırır | Codex CLI oturumu |
| Araç katmanı | Programlara güvenli, tanımlı erişim | Model oturumunun serbest erişimi + DENK-Luca + `eta_engine.py` |
| Bildirim outbox | Durum geçişi başına tek mesaj, teslim takibi | `agent-outbox` (köprü) |
| Gözetmen | Sağlık, yeniden başlatma, durum ekranı | Mevcut gözetmen |

---

## 4. Model katmanı (modelden bağımsızlık)

### 4.1 Tek sözleşme
Çekirdek modelle yalnız şu sözleşmeyle konuşur. Sağlayıcıya özel her şey sürücünün içinde kalır.

```
istek:
  profil:      "muhakeme" | "okuma" | "siniflandirma"     (hangi model, merkez ayarından gelir)
  sistem:      kurallar + görev özeti (düz metin)
  mesajlar:    [{rol, içerik, ekler?}]
  araçlar:     [{ad, açıklama, giriş_şeması (JSON Schema)}]
  sınırlar:    {en_fazla_çıktı, zaman_aşımı_sn}

cevap:
  tür:         "metin" | "araç_çağrıları" | "hata"
  metin?:      string
  araç_çağrıları?: [{çağrı_id, ad, girdi}]
  kullanım:    {giriş, önbellek, çıkış, model, sağlayıcı, istek_id}
  hata?:       {sınıf: "geçici" | "kota" | "içerik" | "kalıcı", açıklama}
```

### 4.2 Sürücüler
- **OpenAI uyumlu sürücü:** OpenAI, DeepSeek, OpenRouter, Gemini'nin OpenAI uyumlu ucu ve yerel model sunucuları (vLLM, Ollama) bu biçimi konuşur. Tek sürücü çoğunu kapsar.
- **Anthropic sürücüsü:** Claude için ayrı.
- Yeni sağlayıcı = yeni sürücü dosyası. Çekirdekte değişiklik yok.
- Sürücü kabul testi: aynı 20 sabit çağrı (araç çağırma, uzun metin, görüntü okuma, hata) her sürücüde geçmeden sürücü kullanılmaz.

### 4.3 Profiller ve yedek zinciri
- **muhakeme:** plan, emsal değerlendirme, kayıt kararı. En güçlü model.
- **okuma:** fatura, fiş, banka ekstresi görüntüsü/PDF okuma. Görüntü destekli model.
- **siniflandirma:** "bu mesaj iş mi?", "bu cevap hangi soruya?" Ucuz, hızlı model.
- Her profilin merkezde tanımlı **sabit bir modeli** ve bir **yedeği** var. Yedek yalnız "geçici" ve "kota" hatalarında devreye girer; yedeğe geçiş iş kaydına yazılır. **Yedek model programa yazma kararı veremez** (okuma, araştırma, soru hazırlama yapabilir); yazma isteği gelirse görev `waiting_external`'a geçer ve ana modeli bekler. Bir yedek, ancak aynı deneme setinden ve kabul testlerinden ayrıca geçerse "yedekte yazabilir" işaretlenir.
- Model seçimi ofis başına değil, merkezde ve sürümlü (8 Aralık kararı: "seçilen model merkeze sabitlenir"). Model değişikliği = yeni sürüm, önce deneme seti (bölüm 13).

### 4.4 Anahtar nerede durur? (öneri: merkezde "model geçidi")
İki yol var:

| | A) Model geçidi merkezde (öneri) | B) Anahtar ofiste |
|---|---|---|
| Nasıl | Ofis, modele merkezdeki küçük bir Worker üzerinden gider. Anahtar yalnız merkezde. | Her ofiste sağlayıcı anahtarı. |
| Acil kesme | Merkezde tek düğme: ofis ya da tüm filo anında durur. | Her ofise ayrı ulaşmak gerekir. |
| Sayaç / bütçe | Gerçek kullanım merkezde, kesin. İş türüne göre makbuz. | Ofis raporlar, eksik kalabilir. |
| Anahtar sızıntısı | Ofis bilgisayarı ele geçse anahtar yok. | Her ofis bir sızıntı noktası. |
| Bedeli | Bir ağ adımı daha (Cloudflare, gecikme küçük). Belge içeriği merkezden **geçer** (saklanmaz). | Bir kademe az. |

Öneri A, çünkü anahtarın ofiste durmaması ve kullanımın tek yerde görülmesi rehberin açık eksikleri. Karar Alaz ve Ediz'de (bölüm 16).

Üç düzeltme (Ediz incelemesi):
- **Geçit panelden bağımsızdır.** Panelin veritabanına ve arayüzüne bağlı değildir, kendi sağlık kontrolü vardır. Panel arızası model erişimini kesmez.
- **Model çağrısını kesmek acil dur değildir.** Modelsiz araçlar çalışmaya devam eder. Acil dur yalnız yerel çekirdeğin uyguladığı komuttur (bölüm 10).
- **Sayaç kesin değildir.** Sağlayıcı kullanım verisi vermezse token ve maliyet "bilinmiyor" yazılır.

### 4.5 Bu katmana girmeyenler
- Sağlayıcının kendi "ajan" ürünleri (Codex CLI, Claude Code, Assistants vb.): kendi döngüsünü ve hafızasını tutuyor, bizim kaydımızın dışında kalıyor.
- Sağlayıcıya özel hafıza, dosya deposu, sunucu tarafı araçları.
- Modelin ofiste oturum açması. **Kurulumdan model girişi adımı tamamen kalkar.**

---

## 5. Kesintisiz döngü (çekirdeğin kalbi)

### 5.1 Görev durumları
Rehberin hedef durumları aynen alınır, ikisi eklenir:

```
received → accepted → running ⇄ waiting_information
                         │   ⇄ waiting_external
                         │   ⇄ paused_by_user
                         ├──► verification_required ──► running
                         ├──► stuck (yeni)            → yetkiliye tek mesaj, insan kararı bekler
                         ├──► cancelled
                         └──► completed  |  partially_completed (yeni: yapılabilir kalem yok, kalanlar 3/4/6. sınıfta)
```

Geçişleri yalnız çekirdek yapar. Model "bitti" dese de durum değişmez; çekirdek bölüm 5.4'teki ölçüte bakar.

### 5.2 İş kaydı (SQLite tabloları, özet)

| Tablo | İçerik |
|---|---|
| `tasks` | görev kimliği, ofis, mükellef, dönem, kapsam, kaynak mesaj, yetkili, durum, plan sürümü, kilit sahibi + kilit süresi, süre/maliyet tavanı |
| `task_items` | görevdeki her belge/satır: asıl dosya, belge kimliği, **sınıf** (kural 11'in 6 sınıfı), dayanak, fiş no |
| `steps` | her adım: sıra, model çağrısı özeti, araç çağrıları, sonuç, kullanım, süre |
| `side_effects` | her yazma işlemi: niyet → çalıştırıldı → geri okundu (bölüm 5.5) |
| `questions` | sorulan soru, ilgili belgeler, mesaj kimliği, cevap, karar |
| `decisions` | mükellef karar hafızası: tarih, yetkili, koşul, hesap tercihi, dayanak |
| `messages_in` | gelen mesaj kimlikleri (tekilleştirme) |
| `outbox` | `task_id + transition_id` benzersiz, teslim seviyesi |
| `usage` | model kullanım makbuzu (adım, profil, model, token) |

Asıl belgeler diskte (`Calismalar/<görev>/asil/`), kayıtta yalnız yolu ve özeti.

### 5.3 Bir döngü turu

```
1. SAHİPLEN   Yapılabilir görevi atomik kilitle (tek yürütücü; kilit süreli, işçi yaşarken yenilenir).
2. KONTROL    Durum hâlâ running mi? İptal/beklet geldi mi? Süre/maliyet tavanı aşıldı mı?
3. BAĞLAM     Görev kaydından taze bağlam kur: kapsam, açık belgeler ve sınıfları, son N adımın özeti,
              ilgili mükellef kararları, ilgili kurallar. (Uzayıp giden sohbet yok; her tur kayıttan kurulur.)
4. KARAR      Model katmanını çağır: "sıradaki adım ne?" → araç çağrısı ya da metin.
5. YÜRÜT      Araçları çalıştır (bölüm 6). Yazma işiyse bölüm 5.5'in sırası.
6. KAYDET     Adımı, sonucu, sınıf değişikliklerini, kullanımı tek işlemde (transaction) yaz = checkpoint.
7. DEĞERLENDİR Çekirdek ölçüte bakar (5.4): devam / beklemeye al / bitir / takıldı.
8. Devam ise 2'ye dön. Değilse kilidi bırak, gerekiyorsa outbox'a tek mesaj yaz.
```

Bağlamın her turda kayıttan kurulması iki şey kazandırır: görev saatlerce sürebilir (bağlam şişmez) ve görevin ortasında model değişebilir (yeni model aynı kayıttan devam eder).

### 5.4 "Bitti" ölçütü (kodda)
Rehberin kural 11'indeki altı sınıf, her `task_items` satırında bir alan olarak tutulur:

1. araştırılacak · 2. uygulanacak/doğrulanacak · 3. dış bilgi/karar bekleyen · 4. yetkilinin üstlendiği · 5. tamamlanmış · 6. kaydı var, inceleme açık

- 1. ya da 2. sınıfta satır varsa görev **bitemez**, döngü sürer.
- Bir satır 5. sınıfa ancak `side_effects` tablosunda o satırın **geri okunmuş** kaydı varsa geçer.
- Hepsi 5 ise `completed`. 1-2 boş, kalanlar 3, 4 ya da 6 ise: cevap bekleyen soru varsa `waiting_information`, yoksa `partially_completed`. Tek tanım budur. Kalanlar sonuç mesajında tek tek yazılır; 6. sınıf ("inceleme açık") başarı sayılmaz.
- 4. sınıf ("yetkilinin üstlendiği") ancak yetkili o kalem için sorulan soruya cevap verdiyse verilebilir.
- Salt okuma ya da rapor kalemi okuma kanıtıyla kapanır; her iş yazma gerektirmez.
- Model bir satırı "tamamlandı" diye işaretlemek isterse çekirdek kanıtı arar; yoksa reddeder ve sebebi bir sonraki tura bağlam olarak verir.

### 5.5 Yazma işlemleri: niyet → yürüt → geri oku
Luca/ETA'ya fiş kaydı, cari açma, berat gönderme gibi **geri dönüşü zor** her işlem şu sırayla yapılır:

1. **Niyet kaydı:** `side_effects`'e "şunu yazacağım" (mükellef, belge kimliği, tutar, benzersiz anahtar) yazılır.
2. **Mükerrer kontrolü:** Programdan aracın tanımladığı anahtarla (belge UUID'si, düzenleyen kimliği, belge numarası; yalnız tutar ve tarih yetmez) kayıt aranır. Varsa yazılmaz, mevcut kayıt kanıt sayılır.
3. **Sahiplik kontrolü, sonra yürüt:** Düğmeye basmadan hemen önce görev kilidi, program kilidi ve kilit nesli yeniden denetlenir. Tutmuyorsa hiçbir şey yazılmaz.
4. **Geri oku:** Kayıt programdan okunur: fiş no, satırlar, tutar, denklik.
5. **Kapat:** Niyet "doğrulandı" olur, belge 5. sınıfa geçer.

Çökme, zaman aşımı ya da elektrik kesintisinde niyet açık kalmışsa, işçi yeniden başlayınca **önce 2. ve 4. adımı** yapar (program ne diyor?). Düğmeye körlemesine tekrar basılmaz.

**Sonucu bilinmeyen yazma yeniden yazılmaz.** Program "kaydettim" deyip kayıt geri okunamadıysa, yazma süresinde dönmediyse ya da geri alınamayan bir gönderim yarıda kaldıysa kayıt "belirsiz" olur. Kendiliğinden yeniden yazılmaz, model değişse de yazılmaz; yetkiliye görünür şekilde bildirilir. Rehberin "kaydetme yanıtı kaybolur → önce gerçek program kaydı uzlaştırılır" kabul senaryosu bununla karşılanır.

### 5.6 Takılmayı ve boş dönmeyi önleme
- **Gerçek ilerleme:** İlerleme yalnız kalem sınıfı değildir: yeni kanıt, yeni soru, yeni karar, belirlenen hedef ve programdan gelen her yeni başarılı sonuç ilerlemedir. Art arda 3 model turunda bunların hiçbiri yoksa görev `stuck` olur, yetkiliye tek kısa mesaj gider.
- **Uzun işlem takılma değildir:** Araç "sürüyor" derse (numaralama, gönderim, kabul bekleme) çekirdek modeli çağırmadan aynı işlemi kendi yoklar. İlerleme değişmese de takılma sayılmaz; tek sınır aracın kendi süre tavanıdır. Bitiş kanıtı gelince beklemeden sürer.
- **Aynı çağrı tekrarı:** Aynı araç, aynı girdiyle aynı sonucu 2 kez verdiyse üçüncüsü engellenir. Süren işlemin yoklaması ve "program meşgul" beklemesi bu kuralın dışındadır.
- **Tavanlar:** görev başına en fazla süre ve en fazla model çağrısı. Yetkiliyi beklerken geçen süre sayılmaz. Tavan dolunca `stuck`, sessiz kapanma yok; görev silinmez. İş türüne göre tavan henüz yok (bugün genel). Gizli genel bir "15 dakikada kes" kuralı yoktur.
- **Kalp atışı:** Çalışan görev her adımda merkeze küçük bir durum sinyali yollar (gate üzerinden). Panel "şu görev, şu adımda, son hareket 40 sn önce" gösterir.

### 5.7 Bekleme ve dönüş
- `waiting_information`: soru `questions`'a yazılır, tek toplu mesaj gider. Cevap gelince kapı onu soruya bağlar: mesaj bizim soru mesajımızı alıntılıyorsa modele gitmeden kuralla, alıntı yoksa sınıflandırma profiliyle. Aynı yetkilinin birden fazla işinde açık soru varsa ve mesaj hangisini yanıtladığını göstermiyorsa cevap hiçbirine uygulanmaz, tek kısa netleştirme sorulur. Görev `running`'e döner, **yalnız etkilenen satırlar** yeniden değerlendirilir. Bir belge cevap beklerken bağımsız belgeler tamamlanır.
- `waiting_external`: GİB, banka, program kapalı gibi dış durumlar. Kontrol aralığı artan beklemeyle (1 dk, 5 dk, 30 dk, 2 sa).
- `paused_by_user` / `cancelled`: komut WhatsApp'tan ya da panelden (gate) gelir ve yerelde uygulanır. Döngü her araçtan önce bakar: yeni araç başlamaz. Süren yazma en fazla aracın zaman aşımı kadar beklenir; sonucu bilinmiyorsa "belirsiz" kaydedilir, sonsuz bekleme yoktur. İptal yapılmış kaydı silmez (kural 16). Bu durumlar kalıcıdır: yeniden başlatma, model ya da hesap değişimi işi kendiliğinden çalıştırmaz.

### 5.8 Servis yeniden başlayınca
1. Süresi dolmuş kilitleri bırak.
2. Açık niyetleri uzlaştır (5.5).
3. `running` görevleri kaldığı adımdan sürdür. `waiting_*` görevler beklemede kalır.
4. Outbox'ta gönderilmemiş mesajları gönder. Gönderimi yarıda kalmış mesaj yeniden gönderilmez, "teslim belirsiz" olur (bölüm 8).
5. Aynı ofis veritabanında ikinci bir çekirdek süreci başlamaz (işletim sistemi dosya kilidi).

---

## 6. Araç katmanı

### 6.1 Araç sözleşmesi
Güncel ve ayrıntılı hâli [`ARAC-SOZLESMESI.md`](ARAC-SOZLESMESI.md) belgesindedir: araç sonucunun beş hâli, uzun işlem, mükerrer anahtarı, firma ve kilit, karar ve emsal, mesaj teslimi. Aşağıdaki özet ilk taslaktan kalmadır.

Her araç kodda şöyle tanımlanır:

```
ad:            "luca.fis_kaydet"
açıklama:      modelin göreceği kısa metin
giriş_şeması:  JSON Schema
yan_etki:      "okuma" | "yazma" | "dış_gönderim"
mükerrer_anahtarı: girdiden üretilen benzersiz anahtar (yazma için zorunlu)
geri_oku:      yazmadan sonra çalışacak doğrulama aracı (yazma için zorunlu)
zaman_aşımı:   saniye
izin:          hangi ofis ayarında açık
```

### 6.2 İlk araç ailesi
| Aile | Araçlar (örnek) | Kaynak |
|---|---|---|
| `luca.*` | firma seç, hesap planı oku, fiş ara, fiş kaydet, cari ara/aç, berat adımları | DENK-Luca'yı sarar; DENK-Luca'ya dokunulmaz |
| `eta.*` | firma seç, fiş sorgula (SQL), kayıt, modül aç/kapat | `eta_engine.py` + SQL |
| `belge.*` | **e-Fatura/e-Arşiv UBL XML kodla okunur** (`efatura_oku`, yazıldı: tutarlar belgedeki hassasiyetle, tutarlılık kontrolü); model yalnız XML'i olmayan belgede (PDF/fotoğraf) ve belirsiz sınıflandırmada | yeni |
| `emsal.*` | aynı mükellefin benzer fişlerini bul, hesap kartı geçmişi | Luca/ETA okuma araçları üstünde |
| `karar.*` | mükellef kararını oku/yaz | iş deposu |
| `iletisim.*` | yetkiliye soru sor (outbox'a yazar, doğrudan göndermez) | iş deposu |

Model kabuk komutu, serbest SQL yazma, dosya silme gibi genel yetkiler **almaz**. Gerekiyorsa dar bir araç yazılır, testten geçer, sürümle dağıtılır (rehber: "ofisin yazdığı kod inceleme-test-pilot sonrasında merkeze alınır").

---

## 7. Kanallar ve kapı

- **WhatsApp:** Mevcut köprü korunur (oturum, QR, mesaj kimlikleri). Köprü yalnız mesajı diske ve çekirdeğe iletir; karar vermez.
- **Panel:** Gate üzerinden (yazıldı, 8 Aralık'ta canlı testte 17/17; henüz adaptöre bağlı değil). Eski 3 sn yoklama yolu kalkar.
- **Kapı sırası:**
  1. **Yetki:** Gönderen yetkili listede mi? **Liste boşsa kimse kabul edilmez** (kapalı varsayılan, kodda zorunlu). Liste kurulumda yazılır, merkezden eşitlenir.
  2. **Tekilleştirme:** Mesaj kimliği daha önce işlendiyse dur.
  3. **Kapsam:** İş mi? (sınıflandırma profili). Değilse sessiz kal, kayda "kapsam dışı" yaz.
  4. **Bağlama:** Açık bir soruya cevap mı, mevcut göreve ek mi, yeni görev mi?
  5. **Ek toplama:** Aynı kişiden kısa sürede gelen çoklu fotoğraf/belge tek görevde toplanır (pencere süresi ayarlı, ör. 60 sn). Ek başına mesaj yok.
  6. **Kabul:** Yeni görevde tek kısa kabul mesajı outbox'a ("sıraya aldım" ya da "başladım").

---

## 8. Bildirim

- Durum geçişi başına **en fazla bir mesaj**; `task_id + transition_id` benzersiz.
- Mesaj türleri: kabul, tek toplu soru, sonuç (tam/kısmi), takıldı, iptal/bekletme onayı. Ara ilerleme mesajı yok (panelde görünür).
- Teslim seviyeleri ayrı tutulur: kuyruğa yazıldı · sunucu kabul etti · cihaza ulaştı · okundu.
- Dil ve ton rehberin kural 3'ü (2-4 kısa cümle, "K.A.O.S. Dijital Personel" adı, model adı geçmez).
- Mesaj metnini model yazabilir, ama **ne zaman ve kaç mesaj** gideceğine çekirdek karar verir.

---

## 9. Kurallar ve hafıza

- **Kural katmanları** (rehberdeki zincir korunur): ortak standart (şu an 1.2) → ofis ek talimatı → mükellef kararları. Hepsi merkezde sürümlü ve hash'li; ofis aldığı sürümü geri bildirir.
- **Modelden bağımsız yazım:** Kurallar düz Türkçe metin; belli bir modelin biçimine (ör. `AGENTS.md` özel davranışı) dayanmaz. Bölüm 1, ilke 3'e göre kodla zorlanan kurallar metinden çıkarılır ya da "sistem bunu zaten uygular" diye kısaltılır; modelin bağlamı küçülür.
- **Her turda yalnız ilgili parça:** Bütün kural metni her adımda gönderilmez. Görev türüne göre (fatura, banka, berat, Luca, ETA) ilgili bölümler seçilir.
- **Mükellef karar hafızası:** `decisions` tablosu, yapılandırılmış (koşul, hesap, dayanak). Bağlam kurulurken ilgili mükellefin kararları eklenir; aynı soru bir daha sorulmaz.
- Mükellef kararı ortak kurala dönüşmez (rehber).

---

## 10. Merkez (panel)

Taban olarak `panel.denkmuhasebe.com.tr` (rehberde "Yeni ofis paneli", saol kaynağı) önerilir; Ediz "en son burada toplarız" dedi. Eski panel ile şema farkı (aynı numaralı migration'lar farklı tablolar) taşımadan önce haritalanır.

Merkezin tuttukları:
- Ofis, cihaz eşlemesi, yetkili listesi, abonelik ve yerel yetki süresi.
- Kural sürümleri, ürün sürüm manifesti (kod hash'i, şema sürümü, kural sürümü, model ayarı).
- Görev **özetleri** (durum, adım sayısı, son hareket, sınıf sayıları), belge içeriği değil.
- Kullanım makbuzları (model katmanından, kesin). Fiyat bilgisi yoksa token sayısı para diye gösterilmez.
- Gözlem havuzu: Luca/ETA'daki tekrar eden sorunlar (kaynak, adım, sorun, sonuç, öneri). Müşteri belgesi değil, yalnız teknik gözlem; yeni araç ihtiyacını buradan görürüz.
- Model geçidi (bölüm 4.4 kararına bağlı).

Panel yükü: Panel durum bilgisini gate'ten olay olarak alır; "birkaç saniyede bir bütün ofisler + son işler" tarzı toplu sorgu kalkar; yalnız değişen veri okunur.

**Acil kanal:** Panelden "dur" → gate → çekirdek, saniyeler içinde. Gate ya da internet yoksa yedek: yetkili WhatsApp'tan "dur". Dur komutunu yerel çekirdek uygular ve onaylar. Model çağrılarını merkezden kesmek acil dur yerine geçmez: modelsiz araçlar çalışmaya devam eder.

**Panel kesilirse:** Ofiste iş sürer, evrak kabulü sürer, olaylar sonra tekilleştirilerek gönderilir. Model geçidi panelden bağımsız olduğu için panel arızası model erişimini kesmez. Model ya da internet yoksa modelsiz adımlar sürer, model isteyen adım `waiting_external` olur. Yerel yetki süresi (bugünkü kurulumlarda 24 saat) mevcut durumun tarifidir, filo için kabul edilmiş politika değildir; yetki düzeni envanterlenip ayrıca kararlaştırılacak.

---

## 11. Veri ve gizlilik

- Asıl belgeler, mükellef kararları ve iş kaydı ofiste kalır.
- Merkeze: özet, sayaç, durum, kural ve sürüm.
- **Modele giden veri:** Belge görüntüsü ve içeriği model sağlayıcısına gider (API yolu seçildiği için kaçınılmaz). Yapılması gerekenler: sağlayıcının veri saklama ve eğitimde kullanma koşullarının **birincil kaynaktan** kontrolü, ofisle yapılacak sözleşmede açık madde, mümkünse sıfır saklama seçeneği olan uç. Bu belgede hiçbir sağlayıcı için koşul iddia edilmiyor; kontrol edilmedi.
- Sırlar (Luca/ETA giriş bilgisi, cihaz anahtarı) Windows'un korumalı deposunda (DPAPI), hiçbir zaman kayıtta, mesajda, modele giden bağlamda değil.

---

## 12. Kurulum, güncelleme, geri alma

- **Tek paket, her ofise aynı.** Ofis farkı `ofis-ayari.json`'da: ofis kimliği, program (Luca/ETA), çalışma yolları, yetkili listesi, açık araçlar.
- **Kurulum adımları:** ön kontrol (Windows, Python, Node, Luca/ETA, SQL erişimi) → panelde tek kullanımlık eşleme kodu → ayar yazılır (**yetkili listesi dahil**) → WhatsApp bağlıysa korunur → kurallar indirilir, hash geri okunur → salt okuma testi ("bilgisayar adını bildir", "firma listesini oku") → servis etkin.
- **Model girişi adımı yok** (API yolu).
- **Güncelleme:** yeni sürüm ayrı klasöre → manifest/hash doğrulama → çalışan görev varsa adım sınırında bekle → geçiş → yeni süreç sürüm/yol doğrulaması. İş deposu ve WhatsApp oturumu dokunulmaz. Bozulursa kod geri döner, veri geri dönmez.
- **Yayın sırası:** pilot ofis → gerçek kabul → küçük grup → filo (rehberdeki sıra).

---

## 13. Deneme seti ve kabul testleri

### 13.1 Model deneme seti (8 Aralık kararının ilk adımı)
- Gerçek işlerden **10-15 görev**, anonimleştirilmiş: fatura (tekli, çok satırlı, tevkifatlı), market fişi (karışık kalem), banka ekstresi, telekom faturası (devir/yuvarlama), cari yok durumu, emsal dışı yorum gerektiren belge, iş dışı mesaj, aynı mesajın iki kez gelmesi.
- Her görev için **beklenen doğru sonuç** önceden yazılır (hangi hesap, hangi tutar, soru sorulmalı mı).
- Eski paneldeki hatalı işlerin kayıtları (Ediz'den bekleniyor) sete hata türlerine göre eklenir.
- Aynı set 2-3 modelde, **gerçek Luca/ETA'ya yazmadan** (araçlar "kuru çalışma" kipinde) koşulur. Ölçülen: doğru karar oranı, gereksiz soru, eksik soru, uydurma, maliyet, süre.
- Kayıt: set, beklenen sonuçlar ve sonuç tablosu bu repoda (anonim).

### 13.2 Döngü kabul testleri (modelsiz, sahte araçlarla)
Rehberin kabul tablosu doğrudan test olur:

| Senaryo | Beklenen |
|---|---|
| Aynı mesaj iki kez | Tek görev, tek kayıt, tek bildirim |
| 15 fotoğraf tek iş | Tek görev, asıllar korunur, ek başına mesaj yok |
| Tur biter, iş eksik | İşçi ilk eksik adımdan sürer |
| Servis yazma ortasında öldürülür | Yeniden başlayınca önce program okunur, çift kayıt yok |
| Beklet / iptal | Döngü sonraki adım başında durur, tek kısa mesaj, yeniden işlenmez |
| Model "bitti" der, satır doğrulanmamış | Çekirdek reddeder, döngü sürer |
| 3 tur ilerleme yok | `stuck`, tek mesaj |
| Panel kesilir | Yerel yetkiyle sürer, olaylar sonra tekilleşir |
| Model sağlayıcı 429/503 | Yedek modele geçer, kayda yazar |
| Görev ortasında model değişir | Yeni model aynı kayıttan devam eder |
| Yetkili listesi boş | Hiçbir mesaj kabul edilmez |
| İş dışı mesaj | Sessizlik |
| WhatsApp düşer | Oturum korunarak onarım; outbox bekler, bağlanınca tek sefer gönderir |
| Kural değişir | Ortak sürüm ve mükellef kararı karışmaz; çalışan görev adım sınırında yeni sürüme geçer |
| Firma değişir | Araç eski modülde yazmaz, hedef firma her yazmadan önce doğrulanır |
| Ters bakiye / dengesizlik | Satır 3. ya da 6. sınıfa düşer, görünür raporlanır, sıradaki firma sürer |
| Sürüm bozuk | Kod geri döner, iş deposu ve yarım görevler kaybolmaz |
| Emsalsiz esaslı yorumla yazma denemesi | Çekirdek yazmayı durdurur, onay sorusuna yönlendirir |

---

## 14. Bugünkü sistemden geçiş

| Parça | Ne olur |
|---|---|
| WhatsApp köprüsü (Node) | **Kalır.** Yetki denetimi çekirdekteki kapıya bağlanır (bölüm 7). |
| DENK-Luca (C#) | **Kalır.** Çekirdek onu araç olarak sarar. |
| `eta_engine.py`, ETA araçları | **Kalır**, araç sözleşmesine sarılır. |
| Ortak standart 1.2 | **Kalır**, kodla zorlanan kısımları ayrılır (bölüm 9). |
| `direct_adapter.py` | Kapı, tekilleştirme, panel eşitleme parçaları çekirdeğe taşınır; model oturumu kısmı **kalkar**. |
| Codex / model oturumu | **Kalkar.** Yerine model katmanı. |
| `personel-is-takibi.json` | SQLite iş deposuna taşınır (tek seferlik aktarım betiği). |
| İki panel | `panel.denkmuhasebe.com.tr` taban; eski panelden ofisler sırayla taşınır, aynı iş iki panelden başlatılmaz. |
| Gate | Panele ve çekirdeğe bağlanır. |

Canlı ofisler, yeni çekirdek pilotta kabul testlerini geçene kadar bugünkü sistemle çalışmaya devam eder.

---

## 15. Aşamalar

| Aşama | İş | Bitti sayılması için |
|---|---|---|
| A0 | Deneme seti (10-15 görev + beklenen sonuçlar) | Set ve beklenen sonuçlar repoda, Ediz onayladı |
| A1 | Çekirdek iskeleti: iş deposu, döngü, kapı, outbox; **sahte model ve sahte araçlarla** | Bölüm 13.2'deki testlerin hepsi geçer. **9 Aralık: yazıldı, 36/36 test geçiyor (`cekirdek/`).** |
| A2 | Model katmanı + 2-3 sürücü, deneme setinin kuru koşusu | Sonuç tablosu; model seçimi kararı |
| A3 | Gerçek araçlar, **salt okuma**: Luca/ETA'dan firma, hesap planı, fiş okuma | Pilot ofiste salt okuma görevleri doğru |
| A4 | Yazma: niyet → yürüt → geri oku, tek pilot ofis, gerçek iş | Gerçek yetkili işte doğrulanmış kayıt + tek kabul + tek sonuç |
| A5 | Merkez: gate bağlantısı, acil dur, sayaç, sürüm dağıtımı | Panelden dur komutu canlı ofiste saniyeler içinde uygulanır |
| A6 | Filo geçişi, ofis ofis | Her ofiste kabul testi |

A1 hiçbir canlı sisteme dokunmaz; ilk günden yazılabilir.

---

## 16. Kararlar (9 Aralık 2026, Alaz tarafı verdi; Ediz itiraz ederse burada değişir)

| # | Karar | Gerekçe |
|---|---|---|
| K1 | **Model anahtarı merkezde, panelden bağımsız çalışan model geçidi üzerinden** (revize, 9 Aralık: geçit panelin veritabanına ve arayüzüne bağlı değildir). Ofiste sağlayıcı anahtarı yok. Geliştirme ve pilot süresince çekirdek doğrudan sağlayıcıya da bağlanabilir (aynı sürücü, yalnız adres değişir). | Ofiste sızacak anahtar yok, kullanım tek yerde görülür. Acil dur ayrıca yerelde uygulanır; sayaç sağlayıcı veri verdiği ölçüde kesindir. |
| K2 | **Merkez ya da internet kesilirse model çağrısı durur, iş `waiting_external`'a geçer, bağlantı gelince kaldığı adımdan sürer.** | Modelsiz muhakeme zaten yok; döngü kalıcı olduğu için kesinti iş kaybettirmez. |
| K3 | **Denenecekler:** OpenAI uyumlu bir model (DeepSeek, Ediz'in eski panelde kullandığı), Gemini (OpenAI uyumlu uç, **yalnız ücretli katman**), Claude (Anthropic sürücüsü). Deneme setinde yerel bir model (Ollama) de koşulur: veri hiç dışarı çıkmadan kıyas tabanı olur. | Üç ayrı sağlayıcı, iki sürücü biçimi: bağımsızlığı da sınar. |
| K4 | **Modele giden veri:** ofis sözleşmesine "belge içeriği yapay zekâ hizmet sağlayıcısına işlenmek üzere iletilir, saklanmaz/eğitimde kullanılmaz koşulu olan uç seçilir" maddesi. Sağlayıcı koşulları A2'de birincil kaynaktan okunur, sağlamayan sağlayıcı elenir. Ücretsiz katmanlara (ör. ücretsiz AI Studio) müşteri belgesi **hiç** gönderilmez. Saklama koşulu sözleşme düzeyinde doğrulanmamış sağlayıcıya müşteri belgesi gitmez. | KVKK ve ofis güveni; seçim kriteri baştan belli. |
| K5 | **Çekirdek dili Python, yalnız standart kütüphane.** | Mevcut adaptör ve ETA kodu Python; ofise ek paket kurmak kurulum riskini büyütüyor. |
| K6 | **İki parça** (revize, 9 Aralık): iş deposu ve gözetmen Windows hizmeti olarak çalışır; masaüstüne dokunan araçlar kullanıcının açık oturumunda küçük bir yürütücüde çalışır. Aradaki haberleşmeyi Alaz tarafı yazar. Oturum kilitli ya da yürütücü yoksa araç "masaüstü yok" der, iş bekler, sahte başarı üretilmez. Yürütücü ve haberleşme henüz yazılmadı. | Hizmet oturumundan masaüstüne erişim yok; hizmet ise oturum kapansa da evrak kabulünü ve iş kaydını ayakta tutar. ETA'nın Windows kimlik doğrulamalı SQL erişimi oturum açan kullanıcının yetkisiyle gelir. |
| K7 | **İş bölümü** (Ediz kabul etti): Alaz tarafı çekirdek (A1) + model katmanı (A2) + deneme seti aracı + hizmet ile masaüstü yürütücü arasındaki haberleşme. Ediz tarafı mevcut araçların yetenek envanteri, Luca/ETA araçları (A3-A4) ve panel/geçit (A5). Her taraf diğerinin klasörüne günlükte haber vermeden yazmaz. | Herkes bildiği kodda. |

## 18. 8 Aralık dış değerlendirmesinden alınanlar

Kaynak: "K.A.O.S. mimari ve kurulum değerlendirmesi" (8 Aralık, Alaz'ın getirdiği belge). Cloudflare ve fiyat rakamları o belgeden; bu taraf ayrıca doğrulamadı.

| Öneri | Ne yapıldı |
|---|---|
| UBL/XML alanlarını model değil kod çıkarsın; tutar hassasiyeti korunsun (incelenen eski parser ondalık miktarı ve yüksek hassasiyetli satır tutarını reddediyordu) | **Uygulandı.** `cekirdek/kaos_cekirdek/belge.py`: Decimal, yuvarlama yok, tutarsızlık listelenir. DOCTYPE/ENTITY içeren XML reddedilir. Araç yalnız ofisin çalışma klasörünü okuyabilir. Testli. |
| Yedek model yalnız yan etkisiz adımlarda; belirsiz yazım başka modele körlemesine verilmesin | **Uygulandı.** Onaysız yedek yazamaz, görev ana modeli bekler (bölüm 4.3). Belirsiz yazma zaten model değiştirse de niyet → mükerrer kontrolü → geri oku sırasından geçer. Testli. |
| Uzun kural metni her çağrıda gitmesin; sürüm/hash ile yalnız ilgili bölümler | **Uygulandı.** `kurallar.py`: genel + görev türü (fatura, banka, berat...) + program bölümü; her adıma `kural_sürümü#hash` yazılır. Testli. |
| Ölçüm: office_id + task_id + görev türü + sağlayıcı/model | **Uygulandı.** `Cekirdek.kullanim_raporu()`. Fiyat bilgisi olmadan token para diye gösterilmez. Testli. |
| Kalıcı görev deposu, tek yürütücü kilidi, checkpoint, benzersiz kimlik, outbox; model turu ≠ görev | Zaten A1'in kendisi. |
| Windows hizmet hesabının SQL/ETA yetkisi ayrıca doğrulanmalı | K6'ya işlendi (kullanıcı oturumunda çalışma kararı). |
| Gemini ücretsiz katmanına müşteri belgesi gitmesin; DeepSeek ve Z.ai saklama şartları doğrulanmadı | K3 ve K4'e işlendi. |
| Merkez için VDS şart değil; Workers + D1 (+ gerekirse Workflows/Queues) yeter. Ücretsiz kota kesinti yaratabilir, ölçülmeden "sıfır maliyet" sözü verilmez | A5 için geçerli. Merkezde ilk iş ölçüm; gerekirse aylık 5 $'lık ücretli Workers planı. |
| `workers.dev` iş açısından kritik üretim için değil; gerçek durum gösteren panel Cloudflare Access arkasında | A5 için geçerli. Gate ve panel üretimde kendi alan adında (`panel.denkmuhasebe.com.tr` altı) ve Access korumalı olur. |
| Önce gölge panel: ayrı Worker, ayrı D1, yalnız okur, iş başlatmaz, muhasebe yazmaz | A5'in ilk adımı olarak alındı: yeni panel önce gölge olarak eski sistemin olaylarını okur; iş başlatma yetkisi tek panelde kalır. |
| `denk_cloud` derleme hatası, fatura ondalık testleri, uygun-olmayan-hedef listesi | Eski kodun sorunları; yeni çekirdek bu kodu kullanmıyor. `denk_cloud`'dan parça alınırsa önce bu testler geçmeli. |

## 19. Ediz tarafının incelemelerinden sonra değişenler (9 Aralık)

Kaynak: `degisiklikler/EDIZ.md` (`7d40d0e`, `33a9788`). Madde madde cevap: [`CEVAP-2026-12-09-ediz-inceleme-1.md`](CEVAP-2026-12-09-ediz-inceleme-1.md).

| Konu | Ne değişti | Durum |
|---|---|---|
| Her adımda model yok | Bilinen iş türünde adımları kod yürütür (reçete, sürümlü). Süren işlemi çekirdek modelsiz yoklar. Dur/iptal ve alıntılı cevap kuralla çözülür | kodda, testli |
| Şemaya uymayan girdi | Araç çalıştırılmaz | kodda, testli |
| Uygulama kilidi | Aynı programı tek görev kullanır; her araçtan önce firma canlı doğrulanır; kilit nesli ve yazma öncesi sahiplik kontrolü; tek süreç kilidi | kodda, testli |
| İlerleme ile bekleme | Araç sonucunun beş hâli; uzun işlem takılma sayılmaz; aracın kendi süre tavanı | kodda, testli |
| Belirsiz yazma | Yeniden yazılmaz; model değişimi yazdırmaz; zaman aşımı belirsiz sayılır | kodda, testli |
| Bildirim teslimi | "Teslim belirsiz" durumu, kör tekrar yok, köprü destekliyorsa kimlikle uzlaştırma | kodda, testli |
| Karar hafızası | Kapsam, kararı veren, düzeltmenin eskinin yerine geçmesi | kodda, testli |
| Fatura reçetesi | Satır bazına indirildi; satıcıya göre hesap genellemesi kaldırıldı; emsal yalnız tam kapsamlı ve kaynak fişli ise kullanılır; parasal değerler ondalık metin. **Deneme reçetesi olarak kilitli**, gerçek ofiste eşleşmez | kodda, testli; gerçek kayda bağlı değil |
| Şema geçişi | Yalnız ekleyerek değişir; yükseltmeden önce yedek | kodda, testli |
| Panelden bağımsız model geçidi | K1 revize | karar; geçit yazılmadı |
| Hizmet + masaüstü yürütücü | K6 revize | karar; yürütücü yazılmadı |
| Modele fotoğraf/PDF | Model katmanında yok | açık |
| Model yetenek matrisi | Sürücü başına yok | açık |
| İş türüne göre tavan | Bugün genel | açık |
| Kural sürümü iş sürerken değişirse | Adım sınırında uyumluluk kontrolü yok | açık |

## 20. Merkez yayını ve gerçek modelle ilk çalıştırma (9 Aralık)

Merkezin üç Worker'ı Cloudflare ücretsiz planda yayınlandı: `kaos-gate` (8 Aralık'taki deneme yayınının üstüne; o yayına
gerçek bir ofis bağlı değildi), `kaos-model` ve `kaos-panel` (ilk yayın). Kalıcılık yalnız Durable Object SQLite;
model sağlayıcısı Workers AI (`@cf/meta/llama-3.3-70b-instruct-fp8-fast`), anahtar gerektirmez. Sözleşme ve yayın
adımları: [`MERKEZ-PROTOKOLU.md`](MERKEZ-PROTOKOLU.md) bölüm 10.

Ne denendi, ne çıktı:

- Yayındaki kapıya ve model geçidine karşı kendi uçtan uca testleri koştu. Yayındaki panel yalnız hesapsız uçlarla
  yoklandı; ilk sahip hesabını Alaz açar.
- Gerçek ofis servisi yayındaki kapıya ve model geçidine bağlanıp sınama defteriyle bir okuma işini gerçek modelle
  tamamladı (4 model çağrısı, 9 saniye). Bu çalıştırmada panel yerelde koşuyordu; yayındaki panelin kapıya ve geçide
  service binding ile ulaşması henüz denenmedi.
- **Yerelde görünmeyen iki kusur yayında çıktı ve düzeltildi.** (1) Cloudflare, Python'un varsayılan istemci adını
  Worker'a ulaşmadan 403 ile reddediyordu; çekirdeğin model çağrısı ve servisin tanı isteği istemci adı taşımıyordu.
  Tanı bunu yanlışlıkla "cihaz kimliği iptal edilmiş" diye gösteriyordu. (2) Model, şemada tam sayı olan alanı metin
  yolluyordu; şema denetimi doğru biçimde reddediyor, model aynı çağrıyı yineliyor, iş "takıldı"ya düşüyordu.
  Çekirdek artık yalnız kayıpsız çevrimi yapıyor ([`ARAC-SOZLESMESI.md`](ARAC-SOZLESMESI.md) bölüm 2).
- Ders: sahte model ve yerel zincir bu iki kusuru gösteremezdi. Yeni bir sağlayıcı ya da model bağlanırken gerçek
  zincirde en az bir okuma ve bir yazma işi koşulmadan o model "destekleniyor" sayılmaz (K3 deneme setine eklenecek).

Açık kalanlar: okuma işinin sonucu yetkiliye sabit bir cümleyle dönüyor ("1 kalem işlendi"), istenen bilginin kendisi
(firma listesi) cevapta yok; iş başlığı sınıflandırmadan "banka,berat" diye geldi (istekle ilgisiz); model her işte
dönemi kendiliğinden "2024" seçti. Üçü de çekirdek davranışıdır, merkezle ilgili değildir.

---
## 17. Riskler

- **Muhakeme kalitesi modele bağlı.** Mimari döngüyü ve doğrulamayı garanti eder, doğru hesap seçimini garanti etmez. Bu yüzden deneme seti ve "yorum/öneri → onay" kuralı (kural 7) kodda zorlanır: emsalsiz esaslı yorumla yazma aracı çağrılırsa çekirdek önce onay sorusuna yönlendirir.
- **DENK-Luca'nın masaüstü arayüze bağlılığı.** Ekran ve oturum değişince araç kırılabilir; araç sağlık testi gözetmende düzenli koşar.
- **Model maliyeti.** Uzun görevlerde çağrı sayısı artar. Görev başına tavan ve iş türüne göre makbuz baştan var.
- **İki panelden geçiş.** Aynı ofis iki yerde kayıtlıysa çift iş riski; geçişte ofis başına tek yürütücü kuralı.
- **Denenen kısım dar.** Zincir yalnız sınama defteriyle, tek bir okuma işiyle ve tek bir modelle gerçek ortamda çalıştı (bölüm 20). Yazma işi, gerçek muhasebe programı, WhatsApp yolu ve yük altında davranış denenmedi; denenmeyene "çalışıyor" denmez.
