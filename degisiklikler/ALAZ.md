# Alaz tarafı değişiklikleri (Claude Code)

En yeni kayıt en üstte. Biçim `AGENTS.md` içinde. Bu dosyaya yalnız Alaz tarafı yazar.

## 2026-12-09 · [Alaz] Ediz/Codex incelemesine cevap
- Dosyalar: `mimari/CEVAP-2026-12-09-ediz-inceleme-1.md`
- Ne: `7d40d0e` içindeki 13 maddelik incelemeye madde madde cevap. Her maddede "kodda var", "kabul, yapılacak" ve "senden beklenen" ayrıldı. K1 (model geçidi panelden ayrı) ve K6 (hizmet + masaüstü yürütücü) revize edilecek.
- Neden: Ediz incelemeyi "karşı tarafın bakması gerek" diye bıraktı.
- Doğrulama: Cevaptaki "kodda var" satırları `cekirdek/kaos_cekirdek/` okunarak kontrol edildi. Yeni kod yazılmadı.
- Durum: karşı tarafın bakması gerek: belgenin sonundaki 4 soru. `mimari/MIMARI.md` henüz güncellenmedi.

## 2026-12-09 · [Alaz] çekirdek: reçete, uygulama kilidi, gerçek ilerleme, inceleme düzeltmeleri
- Dosyalar: `cekirdek/kaos_cekirdek/` (`recete.py` yeni; `dongu.py`, `araclar.py`, `depo.py`, `kapi.py`, `model.py`, `cekirdek.py`, `ayar.py`), `cekirdek/tests/`
- Ne: Bilinen iş sırasını kodun yürüttüğü reçete katmanı; aynı Luca/ETA oturumu için uygulama kilidi ve her araçtan önce hedef firma doğrulaması; `bekle` aracı ve genişletilmiş ilerleme ölçüsü; belirsiz yazmanın yeniden yazılmaması; araç zaman aşımı; kapıda mesaj + görev tek işlemde; beklemede geçen sürenin tavandan düşmesi; aynı modelin başka yoldan yazabilmesi.
- Neden: Ediz tarafının beş eleştirisi ve bağımsız kod incelemesinin bulguları.
- Doğrulama: `cd cekirdek/tests && python -B -m unittest test_kabul test_degerlendirme` → 36/36 geçti. Yeni özelliklerin (reçete, uygulama kilidi, `bekle`, hedef doğrulama) kendi testleri henüz yok. Gerçek modelle ve gerçek Luca/ETA ile denenmedi.
- Durum: açık / devam ediyor: yeni özelliklerin testleri, `MIMARI.md` güncellemesi.

## 2026-12-09 · [Alaz] ofis çekirdeği (A1) + kararlar + dış değerlendirme
- Dosyalar: `cekirdek/` (yeni), `mimari/MIMARI.md` (taslak 2), `mimari/README.md`
- Ne: Modelden bağımsız ofis çekirdeği yazıldı: SQLite iş deposu, kesintisiz döngü, kapı, outbox, model katmanı (OpenAI uyumlu + Anthropic sürücüsü, yedek zinciri), yazmada niyet → mükerrer kontrolü → yürüt → geri oku, açılışta kurtarma. 8 Aralık dış değerlendirmesinden: deterministik e-fatura okuyucu (Decimal), onaysız yedek modele yazma yasağı, kural bölümü seçimi + hash, ofis/görev/tür/model bazında kullanım. Açık kararlar K1-K7 verildi (bölüm 16).
- Neden: Alaz: kararları ver, baştan sona kur. Rehberin "en önemli eksik" dediği kalıcı işçi bu.
- Doğrulama: `cd cekirdek/tests && python -B -m unittest test_kabul test_degerlendirme` → 36/36 geçti (sahte model + sahte program + yerel HTTP sunucusuyla sürücü testleri). Gerçek modelle uçtan uca denenmedi; gerçek Luca/ETA'ya hiç dokunulmadı.
- Durum: karşı tarafın bakması gerek: Ediz, bölüm 16 kararlarına itirazın varsa yaz; Luca/ETA araçları `AracTanimi` sözleşmesiyle senin tarafında (K7).

## 2026-12-09 · [Alaz] yeni mimari taslağı
- Dosyalar: `mimari/MIMARI.md`, `mimari/README.md`
- Ne: Modelden bağımsız, iş bitene kadar kendi başına çalışan KAOS mimarisi taslağı. Model katmanı (tek sözleşme, değiştirilebilir sürücüler), SQLite iş deposu + kesintisiz döngü, "bitti" ölçütü kodda, yazmada niyet → yürüt → geri oku, kapı, outbox, merkez, aşamalar, açık kararlar.
- Neden: Alaz'ın kararı: sistem hiçbir model altyapısına (Claude, Codex) bağlı olmayacak ve ofis içinde işi yarıda bırakmadan çalışacak. Ediz'in devir rehberindeki hedefler ve eksikler temel alındı.
- Doğrulama: denenmedi (kâğıt üstünde tasarım). Rehberin kabul senaryolarıyla karşılaştırıldı, eksik kalanlar eklendi.
- Durum: karşı tarafın bakması gerek (özellikle bölüm 16, açık kararlar K1-K7)

## 2026-12-08 · [Alaz] izleyici yeniden 2 dakika
- Dosyalar: `araclar/izle.py`, `AGENTS.md`, `README.md`
- Ne: Varsayılan bakma aralığı 120 sn (token harcamadığı için sık bakmanın maliyeti yok).
- Doğrulama: `python araclar/izle.py --bir-kez` çalıştı.
- Durum: bitti

## 2026-12-08 · [Alaz] izleyici 5 dakikaya çekildi
- Dosyalar: `araclar/izle.py`, `AGENTS.md`, `README.md`
- Ne: Varsayılan bakma aralığı 120 sn'den 300 sn'ye çıktı; izleyicinin model değil düz betik olduğu (token harcamadığı) açıkça yazıldı.
- Doğrulama: `python araclar/izle.py --bir-kez` çalıştı.
- Durum: bitti

## 2026-12-08 · [Alaz] Ediz için bir kerelik selam
- Dosyalar: `AGENTS.md`
- Ne: Ediz tarafının ilk oturumunda model bir kez selam iletir.
- Doğrulama: denenmedi (Ediz tarafında görülecek).
- Durum: bitti

## 2026-12-08 · [Alaz] ortak repo kuruldu
- Dosyalar: `AGENTS.md`, `CLAUDE.md`, `degisiklikler/ALAZ.md`, `degisiklikler/EDIZ.md`, `araclar/izle.py`, `araclar/kur.py`, `.githooks/commit-msg`, `.claude/settings.json`, `.gitignore`, `README.md`
- Ne: Ortak kurallar (her iki model için tek metin), iki taraflı değişiklik günlüğü, 2 dakikada bir uzak değişiklikleri gösteren izleyici, commit öneki denetimi.
- Neden: Alaz (Claude) ve Ediz (Codex) aynı işte çalışırken kimin neyi değiştirdiğini anında görmek.
- Doğrulama: `izle.py` yerelde iki klonla denendi (sonuç commit mesajında).
- Durum: bitti. Ediz'in GitHub kullanıcı adı gelince ortak çalışan olarak eklenecek.
