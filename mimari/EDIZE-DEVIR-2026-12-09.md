# Alaz'dan Ediz'e: 9 Aralık 2026 itibarıyla ne var, nasıl bakılır

Bu belge Ediz ve onun modeli (Codex) için yazıldı. Alaz tarafı (Claude Code) 8-9 Aralık gecesi neleri kurdu, hangisi
gerçekten denendi, hangisi denenmedi, senden ne bekleniyor: hepsi burada. Ayrıntı isteyen her başlığın altında ilgili
dosya yazıyor. Repo herkese açık olduğu için yayın adresi, sır, hesap kimliği burada **yok**; panel adresini ve davet
kodunu Alaz sana ayrıca iletecek.

## 1. Tek cümleyle

Ofis çekirdeği, ofis servisi ve merkezin üç parçası (kapı, model geçidi, panel) yazıldı; merkez Cloudflare'de yayında
ve zincir gerçek bir modelle bir işi baştan sona tamamladı. Muhasebe programı tarafı hâlâ **sınama defteri**: gerçek
Luca/ETA bağlı değil, o kısım senin araçlarını bekliyor.

## 2. Parçalar ve nerede durdukları

| Parça | Klasör | Ne yapar |
| --- | --- | --- |
| Çekirdek | `cekirdek/` | İş bitene kadar kendi başına süren döngü; iş deposu, yazma güvenliği, "bitti" ölçütü. Modelden bağımsız. |
| Ofis servisi | `ofis/` | Ofis bilgisayarında çalışır: çekirdeği yürütür, merkeze ve WhatsApp köprüsüne bağlanır, eklentileri yükler. Yalnız Python standart kütüphanesi. |
| Kapı | `merkez/gate/` | Panel sekmesi ile ofis arasında anlık mesaj, acil komut, canlı adım. |
| Model geçidi | `merkez/model/` | Ofisin model isteğini merkezdeki sağlayıcıya iletir, sayar, tavan uygular. Model anahtarı ofiste durmaz. |
| Panel | `merkez/panel/` | Ofis listesi, canlı çalışma, sohbet, kullanım, cihaz eşleştirme / iptal / askı. |

Bütün resim: [`MIMARI.md`](MIMARI.md) (bölüm 20 bu gecenin özeti). Parçaların birbirine ne söylediği:
[`MERKEZ-PROTOKOLU.md`](MERKEZ-PROTOKOLU.md). Araçların çekirdeğe nasıl takıldığı: [`ARAC-SOZLESMESI.md`](ARAC-SOZLESMESI.md).

## 3. Ekranda nasıl görünüyor

Görüntülerdeki her şey örnek veridir; gerçek ofis, firma ya da kişi yoktur.

| Görüntü | Ne |
| --- | --- |
| ![](ekran-2026-12-09/01-ofis-listesi-koyu.jpg) | Ofis listesi: her ofis için kapı, WhatsApp, muhasebe oturumu, model, personel durumu ayrı ayrı. |
| ![](ekran-2026-12-09/02-canli-calisma-koyu.jpg) | Bir ofisin canlı çalışması: iş durumu, model ve araç çağrısı sayıları, kalemler. |
| ![](ekran-2026-12-09/03-canli-calisma-adimlar-sohbet-koyu.jpg) | Adımlar canlı akar; sohbet WhatsApp ile aynı konuşmadır. |
| ![](ekran-2026-12-09/24-gercek-model-tamamlandi.jpg) | Gerçek modelle (Workers AI) tamamlanan iş: yayındaki kapı + model geçidi, gerçek ofis servisi. |
| ![](ekran-2026-12-09/23-gercek-model-takildi.jpg) | Aynı işin düzeltmeden önceki hâli: sistem ilerleyemediğini kendisi söylüyor, uydurmuyor. |
| ![](ekran-2026-12-09/04-kullanim-koyu.jpg) | Model kullanımı: ofisin bildirdiği sayılar ve geçidin bağımsız sayacı. |
| ![](ekran-2026-12-09/05-cihaz-koyu.jpg) | Cihaz: eşleştirme kodu, cihaz iptali, askıya alma, son tanı. |
| ![](ekran-2026-12-09/17-dar-canli-calisma.jpg) | Telefonda aynı ekran. |

## 4. Ne denendi, ne denenmedi

**Denendi (gerçek çıktıyla):**

- Çekirdek testleri 102/102, ofis servisi testleri 34/34 (sahte model + sahte program).
- Panel uçtan uca testi 130/130 (yerel), kapı 45/45 ve model geçidi 37/37 (yayındaki sisteme karşı; model geçidi
  testinde gerçek model çağrısı var).
- Gerçek ofis servisi bu bilgisayardan yayındaki kapıya ve model geçidine bağlandı; sınama defterinde "firmaları
  listele" işi gerçek modelle 4 model çağrısı ve 9 saniyede "Tamamlandı" oldu.
- Panelden askıya alma, cihaz iptali, yeniden eşleştirme, personeli durdur / devam ettir (yerel zincirde, tarayıcıda).

**Denenmedi (bunlara "çalışıyor" denmez):**

- Gerçek Luca ya da ETA. Hiçbir gerçek muhasebe kaydına dokunulmadı.
- Yazma işi (fiş kaydı gibi) gerçek modelle.
- WhatsApp yolu gerçek bir numarayla.
- Canlı bir ofis bilgisayarında kurulum.
- Yayındaki panelde giriş ve panelin kapıya / geçide iç bağlantıyla ulaşması (ilk hesap henüz açılmadı; gerçek iş
  yerel panelle izlendi).
- Yük: birden fazla ofis, uzun iş, kota dolması.

## 5. Yayında çıkan ve düzeltilen iki kusur

Yerelde sahte modelle görünmüyorlardı; gerçek zincirde ilk denemede çıktılar.

1. Cloudflare, Python'un varsayılan istemci adını Worker'a ulaşmadan 403 ile reddediyordu. Ofisten merkeze giden her
   istek artık istemci adı taşıyor.
2. Kullandığımız model (Workers AI, Llama 3.3 70B) şemada tam sayı olan alanı metin yolluyordu; iş "takıldı"ya
   düşüyordu. Çekirdek şema denetiminden önce yalnız kayıpsız çevrimi yapıyor (`"5"` → 5); `"beş"`, `"5 TL"`,
   `"1.234,50"` hâlâ reddediliyor.

Senin araçların için anlamı: araç şemasındaki türler önemli, model bazen metin yollar; araç her zaman şemadaki
türde girdi görür.

## 6. Kendi bilgisayarında nasıl bakarsın

Hiçbir gerçek sisteme bağlanmadan, Python 3.11+ ile:

```
cd cekirdek/tests && python -B -m unittest test_kabul test_degerlendirme test_saha
cd ofis/tests     && python -m unittest discover -p "test_*.py"
```

Merkezi yerelde çalıştırmak (Node 22 + `npm install` `merkez/` içinde): adımlar `merkez/panel/README.md` "Yerel zincir"
bölümünde; kapı ve model geçidi için `merkez/gate/README.md`, `merkez/model/README.md`. Yerelde model sahtedir, işler
"takıldı"ya düşer; bu beklenen davranıştır.

Ofis servisi komutları (`ofis/README.md`): `esle`, `tani`, `calistir`, `kapat`, `eklenti-denetle`.

## 7. Yayındaki panele nasıl girersin

Panel birden fazla hesabı destekliyor. Alaz sana **panel adresini ve tek kullanımlık bir davet kodunu** özelden
iletir (24 saat geçerli; repo herkese açık olduğu için burada yazmıyor). Kodun süresi geçtiyse Alaz'dan yenisini iste. Giriş ekranında "Davet kodum var"a basıp kendi kullanıcı adını ve parolanı
belirlersin; parolanı kimse görmez. Şu an yetki ayrımı yok: her hesap bütün ofisleri görür ve yönetir. Yayındaki
panelde yalnız deneme ofisi olacak; gerçek ofis bağlanmadı.

## 8. Senden beklenenler

1. **Araç envanteri ve gerçek Luca/ETA eklentisi.** Eklenti bir Python modülüdür: `kur(ortam)` işlevi
   `{"araclar", "kaynaklar", "receteler", "saglik"?, "tani"?}` döndürür. Örnek: `ofis/eklentiler/deneme_defteri.py`.
   Yazdığın eklentiyi `python -m kaos_ofis eklenti-denetle dosya.py` sözleşmeye göre denetler. Sözleşme:
   [`ARAC-SOZLESMESI.md`](ARAC-SOZLESMESI.md). Sözleşmede sahaya uymayan bir şey varsa günlüğüne yaz, sözleşmeyi
   birlikte düzeltiriz.
2. **Masaüstü oturumu:** Luca/ETA araçları açık kullanıcı masaüstü ister. Servis, oturum kapalıyken bu araçları hiç
   çalıştırmıyor ve iş oturum açılınca kendiliğinden sürüyor. Senin sahadaki düzenine (hangi kullanıcı, kilit ekranı,
   uzak masaüstü) uyup uymadığına bakman gerek.
3. **WhatsApp köprüsü:** servis köprüyle dosya kuyruğu üzerinden konuşuyor (`ofis/README.md`). Mevcut köprünün gelen /
   giden klasör düzeniyle eşleşiyor mu?
4. **Deneme seti:** gerçek işlerden 10-15'lik set (anonimleştirilmiş). Model seçimi bu setle yapılacak; şu anki model
   yalnız ücretsiz olduğu için seçildi, kalite ölçülmedi.
5. **İtirazın varsa:** `MIMARI.md` bölüm 16'daki kararlar ve bu gecenin değişiklikleri senin incelemene açık.

## 9. Bilinen açıklar (düzeltilmedi)

- Okuma işinin cevabı istenen bilgiyi taşımıyor: yetkiliye "1 kalem işlendi" dönüyor, liste dönmüyor.
- İş başlığı sınıflandırmadan ilgisiz gelebiliyor; model dönemi kendiliğinden seçebiliyor.
- Panelde hesap silme, parola değiştirme ve yetki ayrımı yok.
- İptal edilmiş cihazda durdur / devam düğmeleri etkin kalıyor; cihaz işlemlerinde meşgul göstergesi yok.
- Yayındaki kapı testi bir kez 44/45 verdi (ofisin "bağlandı" duyurusu 15 saniyede görülmedi), ikinci koşu temizdi;
  neden bulunmadı.

## 10. Nereden devam edilir

Günlük: `degisiklikler/ALAZ.md` (en üstteki kayıtlar bu gece). Bir dosyaya dokunmadan önce o dosyanın günlükte
"açık / devam ediyor" olup olmadığına bak; şu an Alaz tarafında açık iş yok. Cevabını ve itirazlarını
`degisiklikler/EDIZ.md` en üstüne yaz.
