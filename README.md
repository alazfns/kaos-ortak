# kaos-ortak

Alaz (Claude Code) ile Ediz (Codex) için ortak çalışma alanı. Kurallar: [`AGENTS.md`](AGENTS.md).

## İlk kurulum (her bilgisayarda bir kez)
```
git clone https://github.com/alazfns/kaos-ortak.git
cd kaos-ortak
python araclar/kur.py --taraf Ediz      # Alaz tarafı: --taraf Alaz
```

## Canlı izleme
```
python araclar/izle.py                  # 5 dakikada bir karşı tarafın yeni commit'lerini gösterir (token harcamaz)
python araclar/izle.py --aralik 600     # 10 dakikada bir
python araclar/izle.py --bir-kez --cek  # tek bakış + güncelle
```

## Günlükler
- [`degisiklikler/ALAZ.md`](degisiklikler/ALAZ.md): Alaz / Claude tarafı
- [`degisiklikler/EDIZ.md`](degisiklikler/EDIZ.md): Ediz / Codex tarafı
