# KAOS geliştirici / teknisyen bilgisayarı hazırlığı. MÜŞTERİ BİLGİSAYARINDA ÇALIŞTIRILMAZ.
# Bu repoda çalışmak ve merkezi (panel, kapı, model geçidi) yayınlamak için gereken araçları denetler, istenirse kurar.
#   GELISTIRICI-KUR.cmd            yalnız denetler ve eksikleri söyler, hiçbir şey kurmaz
#   GELISTIRICI-KUR.cmd -Kur       eksik araçları winget ile kurar, repo kancalarını ve merkez paketlerini hazırlar
# Kimlik isteyen adımlar (GitHub ve Cloudflare girişi, git kullanıcı adı) bilerek elle bırakılmıştır; sonunda listelenir.
param([switch]$Kur)

$ErrorActionPreference = 'Stop'
$REPO = (Resolve-Path (Join-Path (Split-Path -Parent $env:KAOS_BETIK) '..\..')).Path
function Yol-Yenile { $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') }
function Surum([string]$komut, [string[]]$arg) {
  $c = Get-Command $komut -ErrorAction SilentlyContinue
  if (-not $c -or $c.Source -like '*WindowsApps*') { return $null }
  try { return ((& $c.Source @arg 2>$null | Select-Object -First 1) -as [string]).Trim() } catch { return $null }
}
function Yaz($hal, $m) { Write-Host ('  [ ' + $hal + ' ] ' + $m) -ForegroundColor $(switch ($hal) { 'tamam' { 'Gray' } 'eksik' { 'Yellow' } 'kuruldu' { 'Green' } default { 'Red' } }) }

$ARACLAR = @(
  @{ ad = 'Git';        komut = 'git';    arg = @('--version'); winget = 'Git.Git';              neden = 'repo' },
  @{ ad = 'GitHub CLI'; komut = 'gh';     arg = @('--version'); winget = 'GitHub.cli';           neden = 'GitHub girişi ve çekme/gönderme kimliği' },
  @{ ad = 'Python';     komut = 'python'; arg = @('--version'); winget = 'Python.Python.3.12';   neden = 'çekirdek, ofis servisi, testler, araclar/ (3.11 ve üstü)' },
  @{ ad = 'Node.js';    komut = 'node';   arg = @('--version'); winget = 'OpenJS.NodeJS.LTS';    neden = 'merkez (wrangler, TypeScript) ve panel testleri' }
)

Write-Host ''
Write-Host '  KAOS geliştirici bilgisayarı' -ForegroundColor Cyan
Write-Host ('  Repo: ' + $REPO)
Write-Host ''
Yol-Yenile
$eksik = 0
foreach ($a in $ARACLAR) {
  $s = Surum $a.komut $a.arg
  if ($s) { Yaz 'tamam' ($a.ad + ': ' + $s); continue }
  if (-not $Kur) { Yaz 'eksik' ($a.ad + ' yok (' + $a.neden + '). Kurmak için: winget install -e --id ' + $a.winget); $eksik++; continue }
  if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { Yaz 'HATA' ($a.ad + ': winget yok; Microsoft Store''dan "Uygulama Yükleyicisi"ni kurun.'); $eksik++; continue }
  & winget install -e --id $a.winget --accept-source-agreements --accept-package-agreements --silent | Out-Null
  Yol-Yenile
  $s = Surum $a.komut $a.arg
  if ($s) { Yaz 'kuruldu' ($a.ad + ': ' + $s) } else { Yaz 'HATA' ($a.ad + ' kurulamadı; elle kurun: winget install -e --id ' + $a.winget); $eksik++ }
}

# repo kancaları (commit öneki denetimi) ve merkez paketleri
$kanca = (& git -C $REPO config core.hooksPath 2>$null)
if ($kanca -eq '.githooks') { Yaz 'tamam' 'commit öneki kancası açık' }
elseif ($Kur -and (Surum 'python' @('--version'))) { & python (Join-Path $REPO 'araclar\kur.py') | Out-Null; Yaz 'kuruldu' 'commit öneki kancası açıldı (araclar/kur.py)' }
else { Yaz 'eksik' 'commit öneki kancası kapalı. Açmak için: python araclar/kur.py'; $eksik++ }

$modul = Join-Path $REPO 'merkez\node_modules\wrangler'
if (Test-Path -LiteralPath $modul) { Yaz 'tamam' 'merkez paketleri kurulu (wrangler, TypeScript)' }
elseif ($Kur -and (Get-Command npm -ErrorAction SilentlyContinue)) {
  Push-Location (Join-Path $REPO 'merkez'); try { & npm ci --no-audit --no-fund | Out-Null } finally { Pop-Location }
  if (Test-Path -LiteralPath $modul) { Yaz 'kuruldu' 'merkez paketleri (npm ci)' } else { Yaz 'HATA' 'npm ci başarısız; merkez/ klasöründe elle çalıştırın.'; $eksik++ }
} else { Yaz 'eksik' 'merkez paketleri kurulu değil. Kurmak için: merkez/ klasöründe npm ci'; $eksik++ }

# kimlik isteyen adımlar: yalnız durum gösterilir
Write-Host ''
Write-Host '  Elle yapılacaklar (kimlik ister, bu betik yapmaz):' -ForegroundColor Cyan
$ad = (& git -C $REPO config user.name 2>$null)
Write-Host ('   - git kullanıcı adı: ' + $(if ($ad) { $ad + ' (commit öneki bununla tutmalı: [Alaz] ya da [Ediz])' } else { 'YOK  ->  git config user.name "Alaz"   (ya da "Ediz")' }))
$gh = $false
if (Get-Command gh -ErrorAction SilentlyContinue) { $oncekiTercih = $ErrorActionPreference; $ErrorActionPreference = 'SilentlyContinue'; & gh auth status 2>&1 | Out-Null; $gh = ($LASTEXITCODE -eq 0); $ErrorActionPreference = $oncekiTercih }
Write-Host ('   - GitHub girişi: ' + $(if ($gh) { 'var' } else { 'YOK  ->  gh auth login --hostname github.com --git-protocol https --web' }))
Write-Host '   - Cloudflare girişi (yalnız merkezi yayınlayacak kişi): merkez/ klasöründe  npx wrangler login'
Write-Host '   - Panel sırrı ve canlı anahtarlar repoda YOKTUR; sahibinden güvenli yolla alınır, repoya yazılmaz.'
Write-Host ''
if ($eksik) { Write-Host ('  ' + $eksik + ' eksik var.' + $(if (-not $Kur) { ' Kurmak için: GELISTIRICI-KUR.cmd -Kur' } else { '' })) -ForegroundColor Yellow; exit 1 }
Write-Host '  Araçlar hazır. Sınamalar: cekirdek/tests ve ofis/tests altında  python -m unittest discover -p "test_*.py"' -ForegroundColor Green
exit 0
