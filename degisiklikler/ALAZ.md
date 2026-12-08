# Alaz tarafı değişiklikleri (Claude Code)

En yeni kayıt en üstte. Biçim `AGENTS.md` içinde. Bu dosyaya yalnız Alaz tarafı yazar.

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
