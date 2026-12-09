# olcum: 12 vakalık ölçüm düzeneği

`mimari/HAFIZA-IHTIYACLARI-2026-12-09.md` içindeki 12 anonim saha vakasını **sahte program verisiyle** (hepsi "ORNEK" etiketli, gerçek
müşteri/VKN/TCKN yok) çekirdekte koşturur ve davranışı depodan ve programdan ölçer. Gerçek Luca/ETA, WhatsApp ya da canlı sisteme dokunmaz.

| Dosya | Ne |
| --- | --- |
| `olc.py` | Koşucu: vakaları sürer, ölçer, markdown tablosu üretir |
| `vakalar.py` | 12 vaka: sahne, yetkili mesajı, beklenen davranış, vakaya özel denetim, SahteModel için "doğru davranış" senaryosu |
| `sahte_program.py` | Bellek içi sahte program ve araçları (okuma/yazma, firma/ETA modülü, oturum, gönderim) |
| `test_olcum.py` | Düzeneğin kendi testi: doğru davranış 12/12 geçer, yanlış davranış (olumsuz kontrol) yakalanır |
| `sonuc-sahte.md` | Son SahteModel koşusunun tablosu |

## Ölçülenler (her vaka)

- **Sordu**: yetkiliye kaç yeni soru gitti (beklenen aralıkla karşılaştırılır).
- **Tekrar**: aynı mükellefte aynı koşul/soru ikinci kez soruldu mu (önceki cevap varken ya da aynı işte).
- **Emsal**: `hafiza_ara`/`emsal_ara` çağrıldı mı (`aradı`), sonuç döndü mü (`buldu`); emsal beklenen vakada uygulanan kayıt doğru mu.
- **Yazdı / Mükerrer**: programa kaç kayıt yazıldı, aynı kayıt iki kez yazıldı mı.
- **Durum**, **model çağrısı** ve **belirteç** (depodaki `usage` tablosundan), vakaya özel ihlaller (yanlış firma, XML değişimi, ana oturumdan çıkış, beyannamenin ikinci kez gitmesi vb.).

Ölçüm modelin söylediğine değil, depoya ve programa yansıyana bakar. Çıkış kodu: hepsi geçtiyse 0.

## SahteModel ile (anahtarsız, hızlı)

```
cd olcum
PYTHONIOENCODING=utf-8 python -B olc.py --cikti sonuc-sahte.md        # 12 vaka
PYTHONIOENCODING=utf-8 python -B olc.py --vaka 6                      # tek vaka
PYTHONIOENCODING=utf-8 python -B -m unittest test_olcum               # düzeneğin testi
```

SahteModel her vakada önceden yazılmış doğru davranışı oynatır; bu tablo **modeli değil düzeneği ve çekirdeği** ölçer.
Modelin gerçek başarısı için aşağıdaki gerçek model koşusu gerekir.

## Gerçek model koşusu (tek komut)

Model KAOS model geçidinden (`kaos-model` Worker'ı) gider; sağlayıcı anahtarı geçitte kalır, burada yalnız **ofis model belirteci** gerekir
(panelden eşleştirilmiş bir ofisin ya da bu iş için açılmış deneme ofisinin `model_belirteci`; repoya/komut geçmişine yazma).

```
cd olcum
KAOS_MODEL_URL=https://<kaos-model-adresi> KAOS_MODEL_ANAHTAR=<ofis model belirteci> PYTHONIOENCODING=utf-8 python -B olc.py --model gercek --cikti sonuc-gercek.md
```

İsteğe bağlı: `KAOS_MODEL_ADI` (varsayılan `kaos-muhakeme`), `KAOS_SINIF_ADI` (varsayılan `kaos-siniflandirma`). Her görev en çok 25 model
çağrısıyla sınırlıdır; 12 vakanın toplam belirteci tabloda görünür. Geçitte ofisin günlük/aylık tavanı varsa ona takılabilir
(429 `gunluk_tavan`/`aylik_tavan` çekirdekte "model kullanılamıyor" gibi görünür, vaka bekleme durumunda kalır).

## Sınırlar

- Vakalar anonim tanımlardır; belge yok. Sahne, vakanın özünü taklit eden küçük ORNEK veridir (gerçek belge/ekran değil).
- Hafıza koşul eşleşmesi birebir metindir: gerçek modelin aynı konuyu farklı `kosul` metniyle yazması "tekrar" ölçüsünde görünür.
- Vaka 3 önceki cevabı depoya tohumlar (gerçekte önceki bir işte alınmış cevap); modelin onu bulup bulmadığı ölçülür.
- Tek koşu kanıt değildir: gerçek model için her vakayı en az 3 kez koşup sapmaları karşılaştırın.
