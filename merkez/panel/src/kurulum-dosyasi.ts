// Çift tıklanan kurulum dosyası (KAOS-Kurulum.cmd). Panel /kur/<KOD> adresinden, eşleştirme kodu ve panel adresi gömülü verir.
// Dosya bir .cmd + PowerShell karmasıdır: cmd yalnız ilk satırları çalıştırır, PowerShell dosyayı okuyup #PS-BASLA sonrasını yürütür.
// Yaptığı: Python 3.11+ yoksa kullanıcıya kurar (winget, yoksa python.org) → kodu GitHub'dan indirir → eşler →
// Başlangıç klasörüne kısayol koyar (açılışta kendiliğinden başlar) → servisi şimdi başlatır. Yönetici yetkisi gerekmez.
// Not: bu dizgede PowerShell'in ters tırnağı ve dolar-süslü parantez kullanılmaz (JS şablonuyla karışır).

const CMD_BAS = [
  '@echo off',
  'chcp 65001 >nul',
  'title KAOS Dijital Personel kurulumu',
  'powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText(\'%~f0\',[Text.Encoding]::UTF8); $i=$s.IndexOf(\'#PS-\'+\'BASLA\'); Invoke-Expression $s.Substring($i)"',
  'echo.',
  'pause',
  'exit /b',
];

const PS = String.raw`#PS-BASLA
$ErrorActionPreference = 'Stop'
$PANEL = '__PANEL__'
$KOD = '__KOD__'
$ZIP_URL = 'https://github.com/alazfns/kaos-ortak/archive/refs/heads/main.zip'
$PY_URL = 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'
function Adim($m) { Write-Host ''; Write-Host ('  > ' + $m) -ForegroundColor Cyan }
function PyBul {
  $aday = @()
  if (Get-Command py -ErrorAction SilentlyContinue) { try { $aday += (& py -3 -c "import sys;print(sys.executable)" 2>$null) } catch {} }
  foreach ($n in 'python', 'python3') {
    $c = Get-Command $n -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike '*WindowsApps*') { $aday += $c.Source }
  }
  $aday += (Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe'), (Join-Path $env:ProgramFiles 'Python3*\python.exe') -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | ForEach-Object { $_.FullName })
  foreach ($p in $aday) {
    if (-not $p) { continue }
    $p = ([string]$p).Trim()
    if (-not (Test-Path -LiteralPath $p)) { continue }
    try {
      $v = (& $p -c "import sys;print('%d.%d' % sys.version_info[:2])" 2>$null)
      if ($v -and ([version]([string]$v).Trim() -ge [version]'3.11')) { return $p }
    } catch {}
  }
  return $null
}
try {
  Write-Host ''
  Write-Host '  KAOS Dijital Personel kuruluyor. Bu pencereyi kapatmayin.' -ForegroundColor White
  Adim 'Python kontrol ediliyor'
  $py = PyBul
  if (-not $py) {
    Adim 'Python kuruluyor (birkac dakika surebilir)'
    if (Get-Command winget -ErrorAction SilentlyContinue) {
      try { winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements | Out-Null } catch {}
      $py = PyBul
    }
    if (-not $py) {
      $kur = Join-Path $env:TEMP 'kaos-python-kurulum.exe'
      Invoke-WebRequest $PY_URL -OutFile $kur -UseBasicParsing
      Start-Process -FilePath $kur -ArgumentList '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_launcher=1' -Wait
      $py = PyBul
    }
    if (-not $py) { throw 'Python kurulamadi. Internet baglantisini kontrol edip dosyayi yeniden calistirin.' }
  }
  Write-Host ('    Python: ' + $py)

  $kok = Join-Path $env:ProgramData 'KAOS\kod'
  $ofis = Join-Path $kok 'kaos-ortak-main\ofis'
  New-Item -ItemType Directory -Force -Path $kok | Out-Null
  if (Test-Path -LiteralPath $ofis) {
    Adim 'Calisan eski surum durduruluyor'
    Push-Location $ofis
    try { & $py -m kaos_ofis kapat 2>$null | Out-Null } catch {}
    Pop-Location
  }
  Adim 'Program indiriliyor'
  $zip = Join-Path $kok 'kaos.zip'
  Invoke-WebRequest $ZIP_URL -OutFile $zip -UseBasicParsing
  Expand-Archive -LiteralPath $zip -DestinationPath $kok -Force
  Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue

  Adim 'Bu bilgisayar ofise baglaniyor'
  Push-Location $ofis
  & $py -m kaos_ofis esle --panel $PANEL --kod $KOD
  $eslesti = ($LASTEXITCODE -eq 0)
  Pop-Location
  $kimlik = Test-Path -LiteralPath (Join-Path $env:ProgramData 'KAOS\ofis')
  if (-not $eslesti -and -not $kimlik) { throw 'Eslestirme yapilamadi. Kodun suresi dolmus olabilir: panelden yeni kurulum dosyasi alin.' }
  if (-not $eslesti) { Write-Host '    Kod daha once kullanilmis; bilgisayar zaten bagli gorunuyor, devam ediliyor.' -ForegroundColor Yellow }

  Adim 'Acilista kendiliginden baslama ayarlaniyor'
  $bas = Join-Path ([Environment]::GetFolderPath('Startup')) 'KAOS Dijital Personel.cmd'
  [IO.File]::WriteAllLines($bas, [string[]]@('@echo off', 'chcp 65001 >nul', ('cd /d "' + $ofis + '"'), ('start "KAOS Dijital Personel" /min "' + $py + '" -m kaos_ofis calistir')), (New-Object Text.UTF8Encoding($false)))

  Adim 'Servis baslatiliyor'
  Start-Process -FilePath $bas -WindowStyle Minimized
  Start-Sleep -Seconds 3
  Write-Host ''
  Write-Host '  KURULUM TAMAM.' -ForegroundColor Green
  Write-Host '  KAOS arka planda calisiyor (gorev cubugunda kucuk bir pencere). Bilgisayar her acildiginda kendiliginden baslar.'
  Write-Host '  Bu pencereyi kapatabilirsiniz.'
} catch {
  Write-Host ''
  Write-Host ('  KURULUM TAMAMLANAMADI: ' + $_.Exception.Message) -ForegroundColor Red
  Write-Host '  Bu pencerenin ekran goruntusunu hizmet saglayiciniza gonderin.'
}
`;

const KOD_RE = /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/;

/** Kod biçimi geçersizse null. Kodun geçerliliği burada sorulmaz (kod tahmini için kapı olmasın); eşleşme sunucuda denetlenir. */
export function kurulumDosyasi(panelUrl: string, kod: string): string | null {
  const k = kod.toUpperCase();
  if (!KOD_RE.test(k) || /['\r\n]/.test(panelUrl)) return null;
  const ps = PS.replace('__PANEL__', panelUrl).replace('__KOD__', k);
  return [...CMD_BAS, ps].join('\r\n').replace(/\r?\n/g, '\r\n');
}
