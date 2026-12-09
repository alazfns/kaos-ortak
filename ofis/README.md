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
| `denetim [--simdi] [--json]` | Denetçi kaydı: verilen işler gerçekten bitti mi (bitti, şüpheli, eksik, takıldı, gecikiyor, iptal) ve dikkat isteyen işlerin hangi kalemde neyinin eksik olduğu. Servis denetimi dakikada bir kendisi yapar; `--simdi` beklemeden bir tur çalıştırır. Şüpheli iş varsa çıkış kodu 1. |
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
| `kurallar.json` \| `.md` \| `.txt` | Ofis kuralları. Dosya yoksa kural yoktur, uydurulmaz. |

`ofis.json` içinde sık kullanılan alanlar: `yetkililer` (varsayılan `["panel"]`), `eklentiler`
(`{"sistem": {}, "eta": {…}}`), `whatsapp` (`{"acik": true, "dizin": "…", "yetkililer": ["+90…"]}`),
`masaustu` (`{"kip": "ayni_oturum"}` ya da `"yurutucu"`), `model` (takma adlar), `canli_ayrinti`, `kalp_sn`,
`cekirdek` (çekirdek `Ayar` alanlarını geçersiz kılar).

**İlk hafta "yalnız izle"** (`"yalniz_izle": true`, varsayılan kapalı; `cekirdek` bölümü bunu kapatamaz): bot muhasebe programına
yazmaz (yazma araçlarının tek geçidi çekirdekte `dongu.py` `_calistir_ic`: araç hiç çalıştırılmaz, programı yalnız okur ve
`side_effects` tablosuna `yapardim` kaydı yazar; kalem 4. sınıfa, "yetkilinin üstlendiği", alınır, iş "tamamlandı" sayılmaz).
Yetkili olmayan alıcıya giden mesaj kuyruğunda `yalniz_izle_tutuldu` olarak bekler, gönderilmez (`cekirdek.py` `outbox_gonder`).
Yetkiliye (ofis personeli, panel) giden durum/soru/rapor mesajları gider; kapanış raporu "yazsaydım şunları yapardım" listesini içerir.
Ofise özel kod yok: hafta bitince bayrak `false` yapılıp servis yeniden başlatılır.

## Denetçi ve tetikçi

Zincir: **kurallar → denetçi + tetikçi → işi yapan personel**. İkisi de ayrı bir servis değildir; ofis servisinin
turunda dakikada bir, önce denetçi sonra tetikçi çalışır. Model çağırmazlar, programa dokunmazlar.

- **Denetçi** (`cekirdek/kaos_cekirdek/denetci.py`) işi salt okur ve hüküm verir: bitti, şüpheli, eksik, takıldı, gecikiyor, iptal.
- **Tetikçi** (`cekirdek/kaos_cekirdek/tetikci.py`) hükme göre personeli yeniden harekete geçirir:

| Hüküm | Varsayılan kural | Ne yapar |
| --- | --- | --- |
| takıldı | 10 dk sonra, en fazla 2 kez | İşi kaldığı yerden sürdürür (`surdur`). |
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

`"acik": false` tetikçiyi tümden kapatır. Panelden "Tetikçiyi kapat" ya da yerelde `tetikci-kapat` aynı işi kalıcı yapar.


## Merkeze ne gider, ne gitmez

Giden olaylar yalnız üst veridir: görev durumu, sayılar, araç adı ve sonuç hâli, token sayıları. Belge içeriği,
firma adı, araç girdisi ve çıktısı, çekirdeğin serbest metinli notu gitmez; not yerine sabit bir sebep sınıfı gider.
Panel sohbetinde yazılan mesajlar panelde saklanır. WhatsApp sohbet metni merkeze gitmez.

## Masaüstü oturumu

Luca/ETA gibi araçlar kullanıcının açık masaüstüne ihtiyaç duyar. Oturum kapalı ya da kilitliyken bu araçlar hiç
çalıştırılmaz. İş "takıldı"ya düşmez ve model çağrısı harcamaz: oturum açılana kadar bekler, açılınca kimse "devam"
demeden kaldığı yerden sürer. Bekleme bir dakikayı geçerse yetkiliye bir kez haber verilir.

## Eklenti

`kur(ortam)` işlevi olan bir Python modülü; `{"araclar", "kaynaklar", "receteler", "saglik"?, "tani"?}` döndürür.
Sözleşme: `../mimari/ARAC-SOZLESMESI.md`. Sözleşmeye uymayan eklenti yüklenmez (yarım tanımlı bir yazma aracıyla
çalışmaktansa o araç olmadan çalışmak güvenlidir); hata tanıda ve günlükte görünür.

- `eklentiler/sistem.py`: her ofiste bulunan salt okur sistem araçları.
- `eklentiler/deneme_defteri.py`: örnek firmalarla (`ORNEK-A`, `ORNEK-B`) çalışan sınama defteri. Gerçek bir
  muhasebe programı değildir; kurulumun uçtan uca sınanması içindir.

## Testler

```
cd ofis/tests
python -m unittest discover -p "test_*.py"
```

Sahte panel gerçek panelle aynı imza kuralını uygular, kapı ağsız bir taklittir, model bir senaryodur. Hiçbir test
gerçek bir sisteme bağlanmaz; telefon numaraları ve firmalar örnektir.

## Bilinen sınırlar

- Gerçek Luca/ETA eklentisi burada yok (Ediz tarafı, K7).
- WhatsApp bağlayıcısı köprünün klasör arayüzüne göre yazıldı; gerçek köprüyle denenmedi.
- Servisin Windows hizmeti olarak (oturum 0) yürütücüyle birlikte çalışması gerçek bir makinede denenmedi; testler
  aynı süreçte iki uçla yapılıyor.
- Alıntılı WhatsApp cevabının soruya bağlanması (`yanit_id`) henüz eşlenmiyor.
