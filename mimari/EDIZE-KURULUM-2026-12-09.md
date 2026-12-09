# Alaz'dan Ediz'e: kurulum paketi, denetçi ve tetikçi (9 Aralık 2026)

Bu belge 9 Aralık gecesi eklenen üç şeyi anlatır: müşteri bilgisayarına tek seferlik **kurulum paketi**, verilen emrin
gerçekten bitip bitmediğine bakan **denetçi** ve denetçinin hükmüne göre personeli yeniden harekete geçiren **tetikçi**.
Ayrıntı için: [`kurulum/README.md`](../kurulum/README.md), [`ofis/README.md`](../ofis/README.md) ("Denetçi ve tetikçi").

## 1. Tek cümleyle

Önce panelde ofis tanımlanır, sonra müşteri bilgisayarında panele girilip "Bu bilgisayara kur" denir: paket çalışma ortamını, programı ve Windows
izinlerini kendisi kurar, ofise eşleştirme koduyla bağlanır; kurulan sürümde denetçi işleri denetler, tetikçi yarım kalanı sürdürür.

## 2. Ne kuruldu

| Parça | Nerede | Ne yapar |
| --- | --- | --- |
| Kurulum paketi | `kurulum/paket/`, `kurulum/paketle.py` | `KUR.cmd` çift tıkla: 8 adımda kurar (denetim, Windows izinleri, gömülü Python, program, yerel sınama, ofise bağlama, otomatik başlatma, doğrulama). Kişiye özel değil; içinde kod, anahtar, müşteri verisi yok. `KALDIR.cmd` her şeyi geri alır. |
| Panelden kurulum | `merkez/panel/src/kurulum-dosyasi.ts`, `merkez/panel/public/durum.js` | Kurulum yapılacak bilgisayarda panel açılır, ofisin Cihaz bölümünde **"Bu bilgisayara kur"** denir. İnen küçük dosya paketi panelden kendisi indirir, özetini denetler, kurulumu kod gömülü başlatır; bitince panel o ofisin sayfasında açılır. Paket taşınmaz, kod yazılmaz. Elle kurulum yedek yoldur. |
| Denetçi | `cekirdek/kaos_cekirdek/denetci.py` | Her işi ofisteki kayıttan bağımsız yeniden denetler: bitti, şüpheli, eksik, takıldı, gecikiyor, iptal. Salt okur. Her hüküm değişikliği `audit_log`'a yazılır. |
| Tetikçi | `cekirdek/kaos_cekirdek/tetikci.py` | Zincir: kurallar → denetçi + tetikçi → işi yapan personel. Ayrı Worker ya da servis değil, ofis servisinin turunda çalışır. Takılan işi sürdürür, kanıtı eksik kalemi programdan geri okutarak doğrulatır (ikinci kez yazılmaz), cevap bekleyen işte yetkiliye hatırlatır. Hak bitince işi insana bırakır. |
| Panelde Denetim sekmesi | `merkez/panel/public/ofis.js` | Hüküm sayımı, işlerin son hükmü, denetim kaydı; Tetikçi bölümü (aç/kapat, sayım, son tetiklemeler, "Şimdi tetikle"). |
| Temiz Windows denemesi | `kurulum/deneme/uctan_uca.py`, `.github/workflows/kurulum-denemesi.yml` | Paketi sıfırdan açılan Windows makinelerinde kurup denetleyen otomatik deneme. |

Merkeze yine yalnız kod ve sayı gider: denetçinin ve tetikçinin olaylarında firma adı, belge, tutar yoktur.

## 3. Ekranda nasıl görünüyor

Kurulum penceresi görüntüleri önizlemedir (örnek değerlerle üretildi); panel görüntüleri yerelde örnek veriyle alındı.

| Görüntü | Ne |
| --- | --- |
| ![](ekran-2026-12-09/30-kurulum-penceresi-baslangic.png) | Kurulum penceresi: eşleştirme kodu ve iki seçenek (uyku, Defender istisnası). |
| ![](ekran-2026-12-09/31-kurulum-penceresi-tamam.png) | Kurulum bitince: 8 adımın sonucu ve rapor bağlantısı. |
| ![](ekran-2026-12-09/32-panel-tetikci.jpg) | Panel, Denetim sekmesi: Tetikçi bölümü ve son tetiklemeler. |
| ![](ekran-2026-12-09/33-panel-kurulum-paketi.jpg) | Panel, Cihaz sekmesi: "Kurulum paketi" kutusu (9 Aralık akşamı; artık "Kurulum" kutusu ve "Bu bilgisayara kur" düğmesi). |
| ![](ekran-2026-12-09/34-bu-bilgisayara-kur.jpg) | Yeni akış: ofis açılınca ya da Cihaz bölümünden gelen "Ofisi kur" penceresi. Tek düğme: "Bu bilgisayara kur". |

## 4. Ne denendi

- **Temiz Windows'ta, sıfırdan (GitHub Actions koşusu 48384499624, kaynak `82b0d4c`):** Windows Server 2022 ve 2025 makinelerinde
  `uctan_uca.py --gercek` 28/28. Paket gerçek konuma (`%ProgramData%\KAOS`) yönetici izinleriyle kuruldu (26 ve 36 sn, 8 adım, 4 izin
  verildi); servis paketin kendi Python'uyla ve kullanıcı oturumunda çalıştı, panele bağlandı, tetikçi durumunu bildirdi; güvenlik
  duvarında yalnız dışarı doğru iki kural, klasör izni, uyku ayarı ve rapor denetlendi; yeniden kurma ve kullanılmış kod denendi;
  kaldırma süreci, görevi, klasörü ve güvenlik duvarı kurallarını sildi. Makinelerde yönetici oturumu hazır olduğu için Windows'un
  onay penceresi (UAC) çıkmadı.
- **İlk temiz koşu bir kusur buldu, düzeltildi:** kurulum PowerShell 7 penceresinden başlatılınca 1. adımda duruyordu
  ("Get-FileHash tanınmıyor"; devralınan `PSModulePath`). Özet artık .NET ile hesaplanıyor, başlatıcılar modül yolunu temizliyor.
- **Geliştirme bilgisayarında (Windows 11), yalıtılmış kipte:** `python kurulum/deneme/uctan_uca.py` 23/23. Paket üretimi, yerelde gerçek
  panel kodu, örnek ofis, `KUR.cmd` ile kurulum (22 sn), servisin paketin kendi Python'uyla çalışması, tanı, panele kalp atışı,
  tetikçi durumu, görev ayarları, yeniden kurma (bağlantı korunur), kullanılmış kod (kurulumu bozmaz), kaldırma.
- **Kurulumun hata yolları:** bozuk paket, yanlış biçimli kod, kodsuz ilk kurulum, merkeze ulaşılamama, panelin reddettiği kod,
  eksik klasörden çalıştırma. Hepsi açık mesajla durdu, yarım servis bırakmadı.
- **Testler:** çekirdek 150/150 (13'ü tetikçi), ofis 37/37, panel uçtan uca 179/179, `tsc` temiz, `kaos_ofis deneme` 13/13.

- **İlk saha denemesi (Alaz, 9 Aralık gecesi) tutmadı, akış değişti:** paket WhatsApp bağlantısıyla gönderilmiş, kod elle girilmişti;
  kurulum "kod yanlış" dedi ve ofis bağlanmadı. O bilgisayarın günlüğü görülemedi, kesin sebep bilinmiyor. Bunun üzerine: kurulum
  panelden başlar oldu (kod dosyanın içinde), kod denetimi panelle aynı hoşgörüye getirildi (O/0, I/L/1; Türkçe Windows'ta "I" harfi
  tanınmıyordu), deneme betiği kurulumu panelden inen başlatıcıyla ve gerçek kurulum penceresiyle yapar oldu.

## 5. Ne denenmedi

- Kurulum penceresinden elle tıklayarak kurulum (denemeler `-Sessiz` kipte koştu; pencere yalnız görüntü olarak üretildi).
- Windows'un yönetici onay penceresi (UAC): ne "Evet" ne "Hayır" yolu gerçek pencereyle denendi. Standart (yönetici olmayan) kullanıcı da denenmedi.
- Canlı panelden indirilen paketle gerçek bir ofise bağlanarak kurulum (canlıda yalnız indirme ve dosya özeti doğrulandı).
- Windows 10 ve Windows 11 masaüstü sürümlerinde temiz kurulum (temiz deneme Windows Server 2022 ve 2025'te koştu).
- İmzasız paketin müşteride SmartScreen ve üçüncü parti antivirüs karşısındaki davranışı.
- Defender istisnası seçeneği.
- Gerçek müşteri bilgisayarı, gerçek WhatsApp köprüsü ve Luca/ETA ile birlikte kurulum.
- Tetikçi gerçek modelle ve gerçek ofiste: yalnız test düzeneğinde (sahte model, örnek defter) çalıştı.
- Mevcut ofis bilgisayarları eski sürümde: uzaktan güncelleme yok, paketi o bilgisayarda yeniden çalıştırmak gerekir.

## 6. Senden beklenenler

**Önce şunu bil (Alaz'ın kararı, 9 Aralık):** şu an deneme yapıyoruz ve denenen makineler kendi makinelerimiz. Windows onaylarına
(yönetici onayı, SmartScreen, güvenlik duvarı sorusu) takılma, onayla; ölçü kurulumun çalışması. İzinlerin daraltılması ve
sıkılaştırma, kurulum çalıştıktan sonra ayrı iş. Ayrıntı ve kapsam: `kurulum/README.md` başındaki "Deneme dönemi kararı".
Kurulum artık panelden başlar: kurulacak bilgisayarda panele gir, ofisin Cihaz bölümünde **"Bu bilgisayara kur"** de,
**"Kurulum komutunu kopyala"** → Windows + R → Ctrl + V → Enter. Dosya indirme: Windows 11'de Akıllı Uygulama Denetimi açıksa internetten
inen `.cmd` (ve zip'ten çıkan `KUR`) onay sorulmadan engelleniyor; 10 Aralık'ta Alaz'ın bilgisayarında görüldü, komut yolu bunun çaresi.
Aynı gün o bilgisayara canlı panelden kuruldu: ofis çevrimiçi, sohbetten giden deneme mesajı gerçek modelle yanıtlandı.

1. **Paketi kendi düzeninde bir kez kur.** Sahadaki gerçek bir ofis bilgisayarına benzeyen makinede (Windows 10/11, WhatsApp köprüsü ve
   muhasebe programı kurulu) panelden "Bu bilgisayara kur" ile kur; rapor ve `DURUM.cmd` çıktısında sahaya uymayan ne varsa günlüğüne yaz.
   Paket mevcut WhatsApp oturumuna ve köprüye dokunmaz; yine de yan yana çalıştıklarını senin görmen gerek.
2. **Windows izinleri senin sahana uyuyor mu?** Tablo `kurulum/README.md` içinde. Özellikle: servis Windows hizmeti değil, oturum
   açılınca başlayan görev (Oturum 0 masaüstünü çalıştırmadığı için); prizdeyken uyku kapatılıyor; Defender istisnası varsayılan kapalı.
3. **Tetikçinin varsayılan kuralları:** takılan iş 10 dk sonra en fazla 2 kez sürdürülür, kanıtı eksik kalem 1 kez doğrulatılır,
   cevap bekleyen işte günde bir, en fazla 2 kez hatırlatılır. Sahadaki işlere göre fazla mı, az mı? Kurallar `ofis.json` ile ofis
   başına değişir.
4. **Kod imzalama:** paket imzasız, SmartScreen uyarır. Sertifika alınacaksa karar ve bütçe sizde.
5. **`marka/` klasörün:** logoları `origin/codex/veri-girisi-pilot` dalından aldım (`kurulum/paket/marka/`). Güncel sürümleri farklıysa haber ver.

## 7. Kendi bilgisayarında nasıl bakarsın

```
python kurulum/deneme/uctan_uca.py          # yalıtılmış deneme: geçici klasöre kurar, sonunda kaldırır
python kurulum/paketle.py                   # paketi üretir: kurulum/dist/DENK-KAOS-Kurulum-<sürüm>.zip
python -m kaos_ofis denetim                 # kurulu ofiste: denetçi kaydı ve tetikçi özeti
```

Gerekenler: Python 3.11+, git, Node.js; `merkez/` altında `npm ci`. Araçların denetimi: `kurulum/gelistirici/GELISTIRICI-KUR.cmd`.
