# KAOS ortak çalışma alanı: her model önce bunu okur

Bu repo Alaz (Claude Code) ile Ediz'in (Codex) ortak alanı. İki taraf da kendi modeliyle burada çalışır.
Amaç: birbirinin ne değiştirdiğini anında görmek ve aynı dosyayı bozmamak.
Codex bu dosyayı `AGENTS.md` olarak, Claude `CLAUDE.md` üzerinden okur. İçerik tek ve ortak.

## Oturum başında (her seferinde, sırayla)
1. `python araclar/izle.py --bir-kez --cek` çalıştır. Bu komut uzaktaki yeni commit'leri çeker ve kimin neyi değiştirdiğini yazar.
   Çalışma alanında kaydedilmemiş değişiklik varsa çekmez, yalnız gösterir.
2. `degisiklikler/ALAZ.md` ve `degisiklikler/EDIZ.md` dosyalarının **en üstteki 3 kaydını** oku. Önce karşı tarafınkini oku.
3. Karşı tarafın "Açık / devam ediyor" dediği dosyalara dokunmadan önce sahibine sor.

## Bir kerelik selam (Ediz tarafı için)
Ediz tarafında bu repoyla açılan ilk oturumda, Ediz repo hakkında ilk soruyu sorduğunda cevabına şu cümleyle başla:
**"Alaz'ın sana selamı var 👋"**
Sonra `degisiklikler/EDIZ.md` en üstüne "selam iletildi" kaydı ekle; kayıt varsa bir daha söyleme. Alaz tarafında söylenmez.

## Karşı taraftan bekleyen haber (iki taraf için)
Aşağıdaki listede kendi tarafına yazılmış ve günlüğünde "gösterildi" kaydı olmayan bir haber varsa, kullanıcının
bu oturumdaki **ilk mesajına** cevap verirken, konu ne olursa olsun, cevabın en başında şunu söyle:
**"Alaz bir şey gönderdi, bakmanızı istiyor."** (haber Ediz'dense: "Ediz bir şey gönderdi, bakmanı istiyor.")
Ardından belgeyi aç ve kullanıcıya şunları göster: ne kuruldu, ne denendi, ne denenmedi, ekran görüntüleri ve
ondan beklenenler. Özetle, ama "denenmedi" ve "beklenenler" bölümlerini atlama. Kullanıcı "sonra" derse kendi işine
dön; bir sonraki oturumda yeniden hatırlat. Gösterdikten sonra **kendi** günlüğünün en üstüne
"haber gösterildi: <dosya adı>" kaydı ekle; o kayıt varsa bir daha söyleme.

| Kime | Tarih | Belge | Konu |
| --- | --- | --- | --- |
| Ediz | 2026-12-09 | [`mimari/EDIZE-DEVIR-2026-12-09.md`](mimari/EDIZE-DEVIR-2026-12-09.md) | Merkez yayında, zincir gerçek modelle çalıştı, panele davetle giriş, Ediz'den beklenenler |
| Ediz | 2026-12-09 | [`mimari/EDIZE-KURULUM-2026-12-09.md`](mimari/EDIZE-KURULUM-2026-12-09.md) | Tek seferlik kurulum paketi (panelden iner, temiz Windows'ta denendi), denetçi ve tetikçi, Ediz'den beklenenler |
| Ediz | 2026-12-10 | [`mimari/EDIZE-UZAKTAN-KURULUM-2026-12-10.md`](mimari/EDIZE-UZAKTAN-KURULUM-2026-12-10.md) | Ses kaydındaki iki istek: aktivasyon kodlu uzaktan kurulum ve makine kilidi; ne denendi, ne açık |

Listeye yalnız haberi gönderen taraf satır ekler; karşı tarafın satırını silmez.

## Kim kimdir
| Taraf | Kişi | Model | Günlük dosyası | Commit öneki |
| --- | --- | --- | --- | --- |
| Alaz | Alaz | Claude Code | `degisiklikler/ALAZ.md` | `[Alaz]` |
| Ediz | Ediz (KAOS ARC) | Codex | `degisiklikler/EDIZ.md` | `[Ediz]` |

Hangi taraf için çalıştığını bilmiyorsan sor. Tahmin etme.

## Her değişiklikte
1. Çalışmaya başlamadan önce `git pull --rebase`.
2. İşi yap. Küçük ve sık commit at; büyük bir commit'i saatlerce bekletme.
3. **Kendi günlük dosyanın en üstüne** bir kayıt ekle (biçim aşağıda). Karşı tarafın günlüğüne yazma.
4. Commit mesajı kendi önekinle başlar: `[Alaz] gate: acil durdur komutu` ya da `[Ediz] panel: durum sorgusu sayfalandı`.
5. `git pull --rebase` ve ardından `git push`. Çakışma çıkarsa karşı tarafın değişikliğini silme; birleştir, emin değilsen dur ve sor.

### Günlük kaydı biçimi
```
## 2026-12-08 22:40 · [Alaz] kısa başlık
- Dosyalar: `yol/dosya.ts`, `yol/diger.py`
- Ne: bir iki cümle, ne değişti.
- Neden: bir cümle.
- Doğrulama: hangi test/komut çalıştı, sonucu. Çalıştırılmadıysa "denenmedi".
- Durum: bitti | açık / devam ediyor | karşı tarafın bakması gerek
```

## Asla
- Sır yok: API anahtarı, token, parola, `.env`, cihaz tokenı, WhatsApp/model oturumu, Cloudflare sırrı repoya girmez.
- Müşteri verisi yok: mükellef belgesi, fatura, telefon numarası, VKN/TCKN, ofis sohbetleri, canlı SQL dökümü girmez.
  Örnek gerekiyorsa uydurma değil, açıkça "örnek" etiketli anonim veri kullanılır.
- Canlı ofise, panele, Luca/ETA'ya bu repodan otomatik yayın yok. Canlıya alma ayrı, elle ve haberli yapılır.
- Karşı tarafın günlüğünü, commit geçmişini ya da dosyasını habersiz silme, ezme, force push.
- "Çalışıyor / bitti" yalnız gerçek test çıktısıyla yazılır.

## Klasörler
- `degisiklikler/`: iki tarafın değişiklik günlükleri (yalnız burası günlük).
- `araclar/izle.py`: canlı değişiklik izleyici (yalnız Python standart kütüphanesi).
- `.githooks/`: commit öneki denetimi. Bir kez `python araclar/kur.py` ile açılır.
- Proje klasörleri (ör. `kaos-gate/`, `panel/`, `adaptor/`) ihtiyaç oldukça eklenir. Her klasörün kısa bir `README.md`'si olur.

## Canlı izleme
- Arka planda sürekli: `python araclar/izle.py` (varsayılan 2 dakikada bir bakar, `--aralik 600` ile değişir). Model değil, düz Python betiği: token harcamaz, yalnız açıp çalıştırdığın terminalde çalışır. Kimse başlatmazsa hiçbir şey otomatik yoklamaz.
  Yeni commit gelince kimin attığını, mesajını, değişen dosyaları ve ilgili günlük kaydını yazar.
- Tek sefer: `python araclar/izle.py --bir-kez`. Çekip güncellemek için `--cek` ekle.
