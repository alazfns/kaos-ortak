# ofis: ofis bilgisayarında çalışan servis

Çekirdeği (`../cekirdek`) çalıştırır ve dış dünyaya bağlar: panel, kapı, model geçidi (`../merkez`), WhatsApp köprüsü ve
muhasebe programı eklentileri. Yalnız Python standart kütüphanesi; kurulacak paket yok.

Bütün bağlantılar ofisten dışarı açılır, bu bilgisayarda dışarıya port açılmaz. Merkezin hiçbir parçası yokken de
yerel iş sürer: görev deposu, karar ve durdurma burada. Protokol: `../mimari/MERKEZ-PROTOKOLU.md`.

## Komutlar

Hepsi `ofis/` klasöründen `python -m kaos_ofis <komut>` ile çalışır. Veri klasörü `--dizin` ile ya da
`KAOS_OFIS_DIZIN` ortam değişkeniyle seçilir (varsayılan `%PROGRAMDATA%\KAOS\ofis`).

| Komut | Ne yapar |
| --- | --- |
| `esle --panel https://… [--kod …]` | Bilgisayarı panelde açılan ofise bağlar. Kod tek kullanımlıktır. Anahtarlar ekrana ve `ofis.json`'a yazılmaz. |
| `tani [--json]` | Kurulum denetimi. Hiçbir şeyi değiştirmez. Sorun varsa çıkış kodu 1. |
| `calistir` | Servisi ön planda çalıştırır. |
| `kapat [--bekle 90]` | Çalışan servisi düzgünce kapatır; süren araç çağrısının bitmesini bekler. |
| `durum` | Görev ve kuyruk özeti. Servise dokunmaz (salt okur). |
| `denetim [--simdi] [--json]` | Denetçi kaydı: verilen işler gerçekten bitti mi (bitti, şüpheli, eksik, takıldı, gecikiyor, iptal) ve dikkat isteyen işlerin hangi kalemde neyinin eksik olduğu. Servis, durma bildirimi gelince o işi hemen, ayrıca dakikada bir bütün işleri denetler; `--simdi` beklemeden bir tur çalıştırır. Şüpheli iş varsa çıkış kodu 1. |
| `ofis-durdur` / `ofis-devam` | Acil durdurma ve geri alma. Merkez olmadan da çalışır. |
| `tetikci-kapat` / `tetikci-ac` | Tetikçiyi kapatır/açar. Kapalıyken denetim sürer, personel kendiliğinden yeniden tetiklenmez. |
| `yurutucu` | Masaüstü yürütücüsü; servis ayrı oturumdaysa kullanıcının oturumunda çalışır. |
| `eklenti-denetle dosya.py` | Bir araç eklentisini sözleşmeye göre denetler. |
| `deneme` | Yerel zinciri ağ ve program olmadan sınar (13 denetim). |

## Veri klasörü

| Dosya | İçerik |
| --- | --- |
| `ofis.json` | Ofisin ayarı. Sır içermez. Tanınmayan alanlar korunur. |
| `kimlik.bin` | Panel, kapı ve model anahtarları. Windows'ta kullanıcı korumasıyla (DPAPI) şifrelidir. |
| `is.db` | Çekirdeğin iş deposu: görevler, adımlar, yazma niyetleri, giden kutusu. İşin tek doğru kaydı. |
| `servis.db` | Merkeze gidecek olay ve sohbet kuyruğu, imleçler. Kaybı zararsızdır, `is.db`'den yeniden üretilir. |
| `gunluk/` | Günlük dosyaları, 30 gün saklanır. Ofis bilgisayarından çıkmaz. |
| `eklentiler/` | Ofise özel eklentiler (kurulumla gelenlerden önce aranır). |
| `kurallar.json` \| `.md` \| `.txt` | Ofis kuralları. Dosya yoksa kural yoktur, uydurulmaz (deneme ofisinde kurulumla gelen `kurallar/ortak.json` yüklenir). |
| `deneme/` | Yalnız deneme ofisinde: Not Defteri aracının kendi dosyaları (`KAOS-deneme-<rastgele>.txt`) ve `durum.json`. |

`ofis.json` içinde sık kullanılan alanlar: `yetkililer` (varsayılan `["panel"]`), `eklentiler`
(`{"sistem": {}, "eta": {…}}`), `whatsapp` (`{"acik": true, "dizin": "…", "yetkililer": ["+90…"]}`),
`masaustu` (`{"kip": "ayni_oturum"}` ya da `"yurutucu"`), `model` (takma adlar), `canli_ayrinti`, `kalp_sn`,
`cekirdek` (çekirdek `Ayar` alanlarını geçersiz kılar).

**Masaüstü selamı** (`kaos_ofis/selam.py`): servis açıldıktan sonra panele ilk kez bağlandığında kullanıcının masaüstüne
`KAOS-Merhaba.txt` bırakır ("bot bu bilgisayarda çalışıyor ve panele bağlı" işareti). Her açılışta bir kez yazılır;
bağlantı kopup gelince tekrar yazılmaz. Yalnız o tek dosyaya dokunur; aynı adlı ama bizim olmayan bir dosya varsa üstüne
yazmaz. Oturum 0'da (Windows hizmeti) çalışmaz. Ayar `"masaustu_selam": true | false`; yazılmamışsa deneme ofisinde
açık, gerçek ofiste kapalı.

**İlk hafta "yalnız izle"** (`"yalniz_izle": true`, varsayılan kapalı; `cekirdek` bölümü bunu kapatamaz): bot muhasebe programına
yazmaz (yazma araçlarının tek geçidi çekirdekte `dongu.py` `_calistir_ic`: araç hiç çalıştırılmaz, programı yalnız okur ve
`side_effects` tablosuna `yapardim` kaydı yazar; kalem 4. sınıfa, "yetkilinin üstlendiği", alınır, iş "tamamlandı" sayılmaz).
Yetkili olmayan alıcıya giden mesaj kuyruğunda `yalniz_izle_tutuldu` olarak bekler, gönderilmez (`cekirdek.py` `outbox_gonder`).
Yetkiliye (ofis personeli, panel) giden durum/soru/rapor mesajları gider; kapanış raporu "yazsaydım şunları yapardım" listesini içerir.
Ofise özel kod yok: hafta bitince bayrak `false` yapılıp servis yeniden başlatılır.

## Denetçi ve tetikçi

Zincir: **kurallar → denetçi + tetikçi → işi yapan personel**. İkisi de ayrı bir servis değildir ve model çağırmaz,
programa dokunmaz. İki yoldan çalışırlar:

- **Durma bildirimi (anında):** personel bir işi bitirmeden durunca döngü `stops` tablosuna kalıcı bir kayıt yazar:
  görev, son adım, kaldığı kalem, sabit sebep kodu, durumun parmak izi, zaman. İşçi iş parçacığı işi bıraktığı anda bu
  kaydı işler: denetçi o işi hemen denetler, hükmü tetikçi alır (`tetikci.bildirim_isle`). Kalem, adım ve modelin açıklaması
  ofiste kalır; merkeze yalnız sebep kodu denetim bulgusu olarak gider (`durma_<kod>`). Modelin "durursan bildir" kuralı
  `kurallar/ortak.json` madde 21'dir (DENK §5 "Teknik engel", §10); bildirimin denetçiye anında gitmesi ve yarım kalan işin
  beklemeden sürdürülmesi Alaz'ın kararıdır (11 Aralık 2026), DENK'te ayrıca yazmaz.
- **Dakikalık tur (yedek):** servis turunda dakikada bir önce denetçi sonra tetikçi bütün işlere bakar; bildirim kaçarsa ya
  da beklemeli bir deneme gerekiyorsa bu tur yakalar.

Durma sebepleri ve hangi yoldan yazıldıkları (`cekirdek/kaos_cekirdek/depo.py` `DURMA_SEBEPLERI`):

| Kod | Ne zaman | Beklemeden sürdürülür mü |
| --- | --- | --- |
| `model_durdu` | Model üst üste turlarda araç çağırmadı, boş/yalnız metin cevap verdi, sonuçsuz tekrar ya da reddedilen bitirme: ilerleme yok. Ya da model `durum_bildir` ile "yarım kaldı" dedi | **Evet** (ilk sefer) |
| `arac_hatasi` | İlerleme yok ve son turdaki program araçlarının hepsi hata verdi | Hayır |
| `model_hatasi` | Modelden geçici olmayan hata | Hayır |
| `cagri_tavani` / `sure_tavani` | Görevin model çağrısı ya da süre tavanı doldu | Hayır (tavan: tetiklenmez) |
| `islem_bitmedi` | Süren uzun işlem aracın süre tavanında bitmedi | Hayır |
| `kota` | Model geçici olarak yanıt vermiyor (kota, geçici hata); iş dış beklemede | Hayır |
| `yedek_model` | Ana model yok, yedek model programa yazamaz | Hayır |
| `masaustu_yok` | Masaüstü oturumuna ulaşılamıyor | Hayır |
| `bilgi_bekleniyor` | Yetkiliye soru gitti, cevap bekleniyor | Hayır |
| `dis_bekleme` / `teknik_engel` | Model `durum_bildir` ile bunu bildirdi | Hayır |

Olağan beklemeler (modelin `bekle` aracı, süren işlemin yoklaması, kaynak meşgul) durma sayılmaz. Bekleme sebepli kayıt,
aynı sebep aynı durumla yinelenirse bir kez yazılır. Yetkilinin bekletmesi/iptali ve ofisin durdurulması durma kaydı
üretmez. Modelin bildirimi güvenilmez girdidir: yalnız kayıt ve sebep sınıfıdır, çekirdeğin sınıfını yükseltemez (araç
hatasında "yarım kaldı" dese de anında sürdürme olmaz), izin, karar ya da kalem sınıfı değiştirmez.

- **Denetçi** (`cekirdek/kaos_cekirdek/denetci.py`) işi salt okur ve hüküm verir: bitti, şüpheli, eksik, takıldı, gecikiyor, iptal.
- **Tetikçi** (`cekirdek/kaos_cekirdek/tetikci.py`) hükme göre personeli yeniden harekete geçirir:

| Hüküm | Varsayılan kural | Ne yapar |
| --- | --- | --- |
| takıldı | 10 dk sonra, en fazla 2 kez; sebep `model_durdu` ise ilki hemen | İşi kaldığı yerden sürdürür (`surdur`). Aynı yerde, değişmemiş durumla yeniden durursa ikinci deneme 10 dk bekler; hak bitince yetkiliye bir kez haber gider. |
| şüpheli | 5 dk sonra, 1 kez | Kanıtı eksik kalemleri yeniden açar; personel programdan geri okuyarak doğrular (`dogrulat`). Programa ikinci kez yazılmaz, yetkiliye ikinci "bitti" mesajı gitmez. |
| gecikiyor | günde bir, en fazla 2 kez | İş yetkilinin cevabını bekliyorsa soruyu hatırlatır (`hatirlat`). |
| eksik | işlem yok | Kısmi sonuç yetkiliye zaten bildirilmiştir. |

Deneme hakkı bitince iş insana bırakılır ve yetkiliye bir kez haber verilir. Model çağrısı ya da süre tavanına dayanan iş
tetiklenmez. Ofis durdurulmuşsa, iş iptal edilmişse ya da yetkili bekletmişse dokunulmaz. Bir turda en fazla 5 iş tetiklenir.
Her karar `triggers` tablosuna yazılır (silinmez) ve panelde Denetim sekmesinde görünür.

Kurallar `ofis.json` içinde değişir; verilmeyen alan varsayılanda kalır:

```json
{"cekirdek": {"tetikci": {"takildi": {"en_fazla": 1, "bekle_sn": 1800}, "supheli": {"eylem": "yok"}, "tur_basina": 3}}}
```

`"acik": false` tetikçiyi tümden kapatır; `"anlik": false` yalnız beklemeden sürdürmeyi kapatır (bildirimle denetim sürer).
Tetikçinin kararı işlemin içinde yeniden okunan satırla verilir ve durum koşullu yazılır: aynı anda yetkili işi bekletir
ya da iptal ederse yetkilinin kararı geçerli kalır. Panelden "Tetikçiyi kapat" ya da yerelde `tetikci-kapat` aynı işi kalıcı yapar.


## Merkeze ne gider, ne gitmez

Giden olaylar yalnız üst veridir: görev durumu, sayılar, araç adı ve sonuç hâli, token sayıları. Belge içeriği,
firma adı, araç girdisi ve çıktısı, çekirdeğin serbest metinli notu gitmez; not yerine sabit bir sebep sınıfı gider.
Panel sohbetinde yazılan mesajlar panelde saklanır. WhatsApp sohbet metni merkeze gitmez.

## Masaüstü oturumu

Luca/ETA gibi araçlar kullanıcının açık masaüstüne ihtiyaç duyar. Oturum kapalı ya da kilitliyken bu araçlar hiç
çalıştırılmaz. İş "takıldı"ya düşmez ve model çağrısı harcamaz: oturum açılana kadar bekler, açılınca kimse "devam"
demeden kaldığı yerden sürer. Bekleme bir dakikayı geçerse yetkiliye bir kez haber verilir.

## Ekran izleme (uzaktan görüntü, kontrol yok)

Panel, açık masaüstünü görüntü olarak izleyebilir; fare ve klavye kontrolü yoktur. Varsayılan KAPALI: kalıcı bir ofis
işaretiyle (`office_state.ekran_izni`) açılır. İşaret panel komutlarıyla değişir: `ekran_izin_ac` / `ekran_izin_kapat`
(sonuç kısa Türkçe metin, servis yeniden başlasa da sürer). Kalp atışındaki `durum.ekran_izni` değeri paneli bilgilendirir.
Kapıdan `{"t":"ekran","ac":true}` gelince ofis, son `ac:true`dan sonra en çok 30 sn, yaklaşık 1,5 sn'de bir
`{"t":"kare","b64","w","h","n"}` yollar (JPEG, en çok 1280 px, kalite ~50, JSON çerçevesi 400 000 karakteri geçmez; ekran
değişmediyse en geç 6 sn'de bir). `ac:false`, süre dolması, izin kapatma ya da kapı kopması akışı durdurur. İzin kapalıyken
`{"t":"kare","hata":"izin_kapali"}`, masaüstü yoksa (oturum 0, kilitli ekran, yakalama hatası) `{"t":"kare","hata":"masaustu_yok"}`
döner. İzin her gönderimden hemen önce yeniden sorulur; kareler arası en az 1,5 sn her koşulda korunur.
Akış açıkken ofis ekranında görünür işaret durur: bildirim alanında uyarı simgesi ve akış başlarken bir kez
"KAOS: ekran panelden izleniyor" balonu; akış durunca simge kalkar (`kaos_ofis/ekran_gosterge.py`, Shell_NotifyIconW, kendi
mesaj döngüsüyle ayrı iş parçacığı; hataları günlüğe yazılır). İşaret kurulamazsa ya da düşerse kare yollanmaz:
`{"t":"kare","hata":"gosterge_yok"}`. Kod: `kaos_ofis/ekran.py` (GDI + GDI+, yalnız ctypes; birincil ekran). Servis `yurutucu` kipinde (oturum 0)
çalışıyorsa kullanıcı masaüstüne erişemez: bu kipte akış `masaustu_yok` verir (yürütücü üzerinden yakalama henüz yok).

## Eklenti

`kur(ortam)` işlevi olan bir Python modülü; `{"araclar", "kaynaklar", "receteler", "saglik"?, "tani"?}` döndürür.
Sözleşme: `../mimari/ARAC-SOZLESMESI.md`. Sözleşmeye uymayan eklenti yüklenmez (yarım tanımlı bir yazma aracıyla
çalışmaktansa o araç olmadan çalışmak güvenlidir); hata tanıda ve günlükte görünür.

- `eklentiler/sistem.py`: her ofiste bulunan salt okur sistem araçları.
- `eklentiler/not_defteri.py`: Windows Not Defteri'ni süren deneme eklentisi (`not_defteri_yaz` / `_oku` / `_kapat`);
  zincirin gerçek bir masaüstü programını sürdüğünü muhasebe programı olmadan gösterir. Pencere içeriğine hiç dokunmaz:
  metni kendi dosyasına (`deneme/KAOS-deneme-<rastgele>.txt`) yazar, dosyayı `notepad.exe <yol>` ile açar, pencereyi
  başlıktaki bu dosya adından doğrular; `oku` diskteki kendi dosyasından okur; `kapat` yalnız aracın başlattığı, hâlâ kendi
  dosyasını gösteren, değiştirilmemiş, tek belgeli pencereyi kapatır (sekmeli Windows 11 Not Defteri'nde kapatmaz).
  Doğrulama tutmazsa hiçbir pencereye dokunmadan hata verir. Metin en çok 2000 karakter. Varsayılan YÜKLENMEZ; deneme
  ofisinde kendiliğinden yüklenir (aşağıda), elle açmak için `ofis.json` `eklentiler`e `"not_defteri": {}` eklenir.
- `eklentiler/deneme_defteri.py`: örnek firmalarla (`ORNEK-A`, `ORNEK-B`) çalışan sınama defteri. Gerçek bir
  muhasebe programı değildir; kurulumun uçtan uca sınanması içindir.

## Deneme ofisi

Deneme bilgisayarında kurulumdan sonra elle dosya düzenlemeden ajanın çalışması için. İşareti yalnız panelin yöneticisi
verir: `POST /api/ofisler/{id}/deneme {"acik":true}` (ya da `python araclar/merkez.py deneme <ofis> ac`). İşaret
eşleşme cevabıyla (`deneme: true`) ofise iner ve `ofis.json` içine `"deneme_ofisi": true` olarak yazılır; her eşleşmede
panelin o anki değeriyle yeniden yazılır (işaret sonradan değişirse yeni kurulum bağlantısı gerekir). Açtıkları sabittir:

- Yalnız `not_defteri` eklentisi yüklenir (ofis.json'da `{"kapali": true}` ise yüklenmez). Başka eklenti açılmaz.
- Ofise özel kural dosyası yoksa `kurallar/ortak.json` yüklenir (her madde kaynağıyla; adımlarda sürüm `ortak:…`).
- Sınıflandırıcıya "Not Defteri isteği de iştir" eki gider (çekirdek `Ayar.ek_is_tanimi`).
- Panel sohbeti: iş olarak sınıflanmayan panel mesajı (soru, durum sorusu) modelin kısa, araçsız, tek turluk cevabını
  alır ve sohbete döner. Normal ofiste bu mesaja eskisi gibi sabit "iş olarak değerlendirilmedi" cevabı gider.

`yetkililer`, `ofis_durdur`, `yalniz_izle` ve "merkeze ne gider" kuralları deneme aracına da aynen uygulanır
(`tests/test_not_defteri.py`). Servis açılışta günlüğe ve `tani` çıktısına "deneme ofisi" satırı yazar.

## Testler

```
cd ofis/tests
python -m unittest discover -p "test_*.py"
```

Not Defteri testleri sahte masaüstüyle çalışır; testler gerçek Not Defteri'ni açmaz, gerçek pencereye dokunmaz.

Sahte panel gerçek panelle aynı imza kuralını uygular, kapı ağsız bir taklittir, model bir senaryodur. Hiçbir test
gerçek bir sisteme bağlanmaz; telefon numaraları ve firmalar örnektir.

## Bilinen sınırlar

- Gerçek Luca/ETA eklentisi burada yok (Ediz tarafı, K7).
- WhatsApp bağlayıcısı köprünün klasör arayüzüne göre yazıldı; gerçek köprüyle denenmedi.
- Servisin Windows hizmeti olarak (oturum 0) yürütücüyle birlikte çalışması gerçek bir makinede denenmedi; testler
  aynı süreçte iki uçla yapılıyor.
- Alıntılı WhatsApp cevabının soruya bağlanması (`yanit_id`) henüz eşlenmiyor.
