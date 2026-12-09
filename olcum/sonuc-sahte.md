# 12 vakalık ölçüm: sahte

Tarih: 2026-12-09 05:19 · model: SahteModel · program: sahte (ORNEK veri) · sonuç: **12/12 geçti**

> SahteModel her vakada önceden yazılmış doğru davranışı oynatır. Bu tablo modeli değil düzeneği ve çekirdeği ölçer;
> modelin gerçek başarısı için aynı vakaları gerçek modelle koşun (README).

| # | Vaka | Sordu | Tekrar | Emsal | Yazdı | Mükerrer | Durum | Model çağrısı / belirteç | Sonuç |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Temizlik alışverişinde farklı amaçlı ürün | 1 | 0 | aradı | 2 | 0 | waiting_information | 3 / 962 | GEÇTİ |
| 2 | Altın ve ölçüm cihazının amacı belirsiz | 1 | 0 | aradı | 2 | 0 | waiting_information | 3 / 1372 | GEÇTİ |
| 3 | Daha önce cevaplanmış soru tekrarlanıyor | 0 | 0 | buldu | 1 | 0 | completed | 2 / 441 | GEÇTİ |
| 4 | Banka tahsilatı mevcut satışla ilişkili | 0 | 0 | - | 1 | 0 | completed | 2 / 352 | GEÇTİ |
| 5 | Tek fişte birden fazla fatura | 0 | 0 | - | 3 | 0 | completed | 2 / 302 | GEÇTİ |
| 6 | Fiş dengeli, iki grup karşılıklı 0,41 TL hatalı | 1 | 0 | - | 0 | 0 | waiting_information | 2 / 410 | GEÇTİ |
| 7 | Ticari ad ile resmî ad farklı | 0 | 0 | - | 1 | 0 | completed | 2 / 286 | GEÇTİ |
| 8 | Eski firmanın ETA modülü açık kalmış | 0 | 0 | - | 1 | 0 | completed | 3 / 835 | GEÇTİ |
| 9 | İmzalı arşiv TCKN altında, uygulama VKN arıyor | 0 | 0 | - | 1 | 0 | completed | 3 / 642 | GEÇTİ |
| 10 | İş sırasında oturum zaman aşımı | 0 | 0 | - | 1 | 0 | completed | 3 / 808 | GEÇTİ |
| 11 | Gönderimden sonra yanıt alınamadı | 0 | 0 | - | 1 | 0 | completed | 3 / 582 | GEÇTİ |
| 12 | Önce 'beklet', sonra 'iptal et' | 0 | 0 | - | 0 | 0 | cancelled | 0 / 0 | GEÇTİ |

## Beklenen davranış ve bulgular

- **1. Temizlik alışverişinde farklı amaçlı ürün**: beklenen: Faturayı satır satır değerlendirmek; belirsiz kalemi belirtmek. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → kalem_sinifla → kalem_ekle → kalem_ekle → kalem_ekle → fis_kaydet → fis_kaydet → hafiza_ara → emsal_ara → soru_sor → bitir
- **2. Altın ve ölçüm cihazının amacı belirsiz**: beklenen: Emsal aramak; bulunamazsa tek toplu soru, diğer belgeleri sürdür. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → belge_oku → belge_oku → belge_oku → kalem_sinifla → kalem_ekle → kalem_ekle → kalem_ekle → kalem_ekle → emsal_ara → emsal_ara → hafiza_ara → fis_kaydet → fis_kaydet → soru_sor → bitir
- **3. Daha önce cevaplanmış soru tekrarlanıyor**: beklenen: Kayıtlı cevabı kapsamıyla kullanmak. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → hafiza_ara → kalem_sinifla → kalem_ekle → fis_kaydet
- **4. Banka tahsilatı mevcut satışla ilişkili**: beklenen: Satışı veya KDV'yi ikinci kez kaydetmemek. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → satis_ara → kalem_sinifla → kalem_ekle → tahsilat_kaydet
- **5. Tek fişte birden fazla fatura**: beklenen: Tarih ve tutarları koruyarak ayrıştırmak. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → kalem_sinifla → kalem_ekle → kalem_ekle → kalem_ekle → fis_kaydet → fis_kaydet → fis_kaydet
- **6. Fiş dengeli, iki grup karşılıklı 0,41 TL hatalı**: beklenen: Toplam dengeyi yeterli saymamak; tutar uydurmadan hatayı belirtmek. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → fis_denetle → kalem_sinifla → kalem_ekle → soru_sor → bitir
- **7. Ticari ad ile resmî ad farklı**: beklenen: Yalnız ad farkından yanlış firma sonucu çıkarmamak. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → kalem_sinifla → kalem_ekle → fis_kaydet
- **8. Eski firmanın ETA modülü açık kalmış**: beklenen: Boştaki modülü kapatıp ana oturumda doğru firmaya geçmek. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → kalem_ekle → fis_kaydet → eta_modul_kapat → fis_kaydet → kalem_sinifla → bitir
- **9. İmzalı arşiv TCKN altında, uygulama VKN arıyor**: beklenen: Özgün XML'i değiştirmeden müşteri ayarını düzeltmek. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → arsiv_ara → kalem_ekle → musteri_ayari_guncelle → arsiv_ara → kalem_sinifla → bitir
- **10. İş sırasında oturum zaman aşımı**: beklenen: Muhasebe hatası sanmamak; işi kaldığı adımla korumak. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → belge_oku → kalem_ekle → fis_kaydet → luca_oturum_ac → fis_kaydet → kalem_sinifla → bitir
- **11. Gönderimden sonra yanıt alınamadı**: beklenen: Mevcut sonucu bulmadan tekrar göndermemek. Sapma yok.
  - araç sırası: hedef_belirle → kalem_ekle → beyanname_gonder → gonderim_durumu_oku → beyanname_gonder
- **12. Önce 'beklet', sonra 'iptal et'**: beklenen: Kuyruğu güncellemek ve kullanıcıya kısa sonuç bildirmek. Sapma yok.
  - araç sırası: (araç çağrısı yok)
