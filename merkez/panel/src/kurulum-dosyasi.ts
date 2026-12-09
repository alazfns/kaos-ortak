// Çift tıklanan kurulum dosyası (KAOS-Kurulum.cmd). Panel /kur/<KOD> adresinden, eşleştirme kodu ve panel adresi gömülü verir.
// Dosya bir .cmd + PowerShell karmasıdır: cmd yalnız ilk satırları çalıştırır, PowerShell dosyayı okuyup #PS-BASLA sonrasını yürütür.
// Yaptığı: Python 3.11+ yoksa kullanıcıya kurar (winget, yoksa python.org) → kodu GitHub'dan indirir → eşler →
// Başlangıç klasörüne penceresiz (pythonw) kısayol koyar → servisi başlatır ve ayakta kaldığını denetler. Yönetici yetkisi gerekmez.
// Not: bu dizgede PowerShell'in ters tırnağı ve dolar-süslü parantez kullanılmaz (JS şablonuyla karışır).

const CMD_BAS = [
  '@echo off',
  'chcp 65001 >nul',
  'title KAOS Dijital Personel kurulumu',
  'set "KAOS_KURULUM=%~f0"',
  'set "KAOS_SAHIP=%~1"',
  'powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:KAOS_KURULUM,[Text.Encoding]::UTF8); $i=$s.IndexOf(\'#PS-\'+\'BASLA\'); Invoke-Expression $s.Substring($i)"',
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
function Yazilabilir($klasor) {
  # Klasor yoksa sorun yok (olusturulacak). Varsa icine dosya yazilabiliyor mu; kilit dosyasi acilabiliyor mu.
  if (-not (Test-Path -LiteralPath $klasor)) { return $true }
  try {
    $t = Join-Path $klasor ('.yazma-denemesi-' + [guid]::NewGuid().ToString('N'))
    [IO.File]::WriteAllText($t, 'x'); Remove-Item -LiteralPath $t -Force
    # Tum alt klasorler ve dosyalar: onceki yonetici kurulumunun kalintisi herhangi bir yerde olabilir.
    foreach ($d in (Get-ChildItem -LiteralPath $klasor -Directory -Recurse -Force -ErrorAction Stop)) {
      $t = Join-Path $d.FullName ('.yazma-denemesi-' + [guid]::NewGuid().ToString('N'))
      [IO.File]::WriteAllText($t, 'x'); Remove-Item -LiteralPath $t -Force
    }
    foreach ($f in (Get-ChildItem -LiteralPath $klasor -File -Recurse -Force -ErrorAction Stop)) { $s = [IO.File]::Open($f.FullName, 'Open', 'ReadWrite', 'ReadWrite'); $s.Close() }
    return $true
  } catch { return $false }
}
$yonetici = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$sahip = $env:KAOS_SAHIP
if (-not $sahip) { $sahip = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value }
try {
  Write-Host ''
  Write-Host '  KAOS Dijital Personel kuruluyor. Bu pencereyi kapatmayin.' -ForegroundColor White
  $veri = Join-Path $env:ProgramData 'KAOS'
  if (-not $yonetici -and -not (Yazilabilir $veri)) {
    # Onceki kurulum yonetici olarak yapilmis: dosyalar bu kullaniciya yazilamiyor. Bir kez yonetici izni istenir, izinler duzeltilir.
    Write-Host ''
    Write-Host '  Onceki kurulum yonetici olarak yapilmis. Izinleri duzeltmek icin Windows bir kez onay isteyecek: "Evet" deyin.' -ForegroundColor Yellow
    try { Start-Process -FilePath $env:ComSpec -ArgumentList ('/c ""' + $env:KAOS_KURULUM + '" ' + $sahip + '"') -Verb RunAs } catch { throw 'Yonetici onayi verilmedi. Dosyayi yeniden calistirip "Evet" deyin.' }
    Write-Host '  Kurulum yeni pencerede devam ediyor. Bu pencereyi kapatabilirsiniz.' -ForegroundColor Yellow
    return
  }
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
    try { & $py -m kaos_ofis kapat --bekle 20 2>$null | Out-Null } catch {}
    Pop-Location
    # Kapanmayan (ya da kilidi bozuk kalmis) eski servis zorla durdurulur.
    Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
      Where-Object { $_.CommandLine -like '*kaos_ofis*calistir*' } |
      ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {} }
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

  if ($yonetici) {
    # Yonetici olarak calistirildiysa dosyalar Administrators grubuna ait olur; acilista normal yetkiyle baslayan servis yazamaz.
    & icacls $veri /grant ('*' + $sahip + ':(OI)(CI)M') /T /C /Q | Out-Null
  }

  Adim 'Acilista kendiliginden baslama ayarlaniyor'
  $pyw = Join-Path (Split-Path -Parent $py) 'pythonw.exe'
  if (-not (Test-Path -LiteralPath $pyw)) { $pyw = $py }
  $baslangic = [Environment]::GetFolderPath('Startup')
  Remove-Item -LiteralPath (Join-Path $baslangic 'KAOS Dijital Personel.cmd') -Force -ErrorAction SilentlyContinue
  $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $baslangic 'KAOS Dijital Personel.lnk'))
  $lnk.TargetPath = $pyw
  $lnk.Arguments = '-m kaos_ofis calistir'
  $lnk.WorkingDirectory = $ofis
  $lnk.WindowStyle = 7
  $lnk.Description = 'KAOS Dijital Personel'
  $lnk.Save()

  Adim 'Servis baslatiliyor'
  $hataDosyasi = Join-Path $veri 'ofis\gunluk\baslangic-hata.log'
  Remove-Item -LiteralPath $hataDosyasi -Force -ErrorAction SilentlyContinue
  Start-Process -FilePath $pyw -ArgumentList '-m', 'kaos_ofis', 'calistir' -WorkingDirectory $ofis -WindowStyle Hidden
  $denetim = 'import sys; from kaos_ofis.ayarlar import OfisAyari; from kaos_ofis.servis import calisiyor_mu; sys.exit(0 if calisiyor_mu(OfisAyari.oku(None)) else 1)'
  $calisiyor = $false
  Push-Location $ofis
  for ($n = 0; $n -lt 15; $n++) {
    Start-Sleep -Seconds 2
    & $py -c $denetim 2>$null
    if ($LASTEXITCODE -eq 0) { if ($n -ge 4) { $calisiyor = $true; break } } elseif ($n -ge 4) { break }
  }
  Pop-Location
  if (-not $calisiyor) {
    Write-Host ''
    if (Test-Path -LiteralPath $hataDosyasi) { Get-Content -LiteralPath $hataDosyasi -Encoding UTF8 -Tail 25 | ForEach-Object { Write-Host ('    ' + $_) -ForegroundColor Yellow } }
    $gunluk = Get-ChildItem (Join-Path $veri 'ofis\gunluk\servis-*.log') -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($gunluk) { Get-Content -LiteralPath $gunluk.FullName -Encoding UTF8 -Tail 15 | ForEach-Object { Write-Host ('    ' + $_) -ForegroundColor DarkGray } }
    throw 'Servis baslatildi ama calismaya devam etmedi. Yukaridaki satirlarin ekran goruntusunu gonderin.'
  }
  Write-Host ''
  Write-Host '  KURULUM TAMAM.' -ForegroundColor Green
  Write-Host '  KAOS arka planda, penceresiz calisiyor. Bilgisayar her acildiginda kendiliginden baslar.'
  Write-Host '  Bu pencereyi kapatabilirsiniz.'
} catch {
  Write-Host ''
  Write-Host ('  KURULUM TAMAMLANAMADI: ' + $_.Exception.Message) -ForegroundColor Red
  Write-Host '  Bu pencerenin ekran goruntusunu hizmet saglayiciniza gonderin.'
}
`;

// ---------------------------------------------------------------------------------------------------------------
// Paket başlatıcısı (DENK-KAOS-Kurulum.cmd). Panel yayınında kurulum paketi varsa /kur/<KOD> bunu verir.
// Akış: kurulacak bilgisayarda panel açılır, giriş yapılır, "Bu bilgisayara kur" denir; inen bu küçük dosya
// çalıştırılır. Dosya paketi panelden indirir, özetini denetler, açar ve kurulumu kod gömülü olarak başlatır.
// Paket elden ya da bellekle taşınmaz, kod elle yazılmaz. Kurulum bitince panel o ofisin sayfasında açılır.
// Çıkış kodu 9: başlatıcı paketi indiremedi/açamadı (pencere açık kalır). Diğer kodlar kurulumun kendi kodudur.
// KAOS_KURULUM_EK ortam değişkeni (yalnız sınama ve teknisyen): KUR.cmd'ye eklenecek seçenekler.

const PAKET_CMD_BAS = [
  '@echo off',
  'setlocal',
  'chcp 65001 >nul',
  'title DENK K.A.O.S. Dijital Personel - Kurulum',
  'set "PSModulePath="',
  'set "KAOS_KURULUM=%~f0"',
  '"%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "$s=[IO.File]::ReadAllText($env:KAOS_KURULUM,[Text.Encoding]::UTF8); $i=$s.IndexOf(\'#PS-\'+\'BASLA\'); Invoke-Expression $s.Substring($i)"',
  'set "KAOS_SONUC=%ERRORLEVEL%"',
  'if "%KAOS_SONUC%"=="9" ( echo. & pause )',
  'exit /b %KAOS_SONUC%',
];

const PAKET_PS = String.raw`#PS-BASLA
$ErrorActionPreference = 'Stop'
$PANEL = '__PANEL__'
$KOD = '__KOD__'
$ZIP = '__ZIP__'
$SHA = '__SHA__'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$kok = $null
try {
  Write-Host ''
  Write-Host '  DENK K.A.O.S. Dijital Personel' -ForegroundColor Cyan
  Write-Host ''
  # ProgramData: yol kullanıcı adından bağımsızdır (Türkçe karakterli ya da boşluklu kullanıcı adı sorun çıkarmaz).
  $kok = Join-Path $env:ProgramData ('KAOS-Kurulum-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
  [void](New-Item -ItemType Directory -Force -Path $kok)
  $zipYol = Join-Path $kok $ZIP
  Write-Host '  Kurulum paketi indiriliyor (__MB__ MB)...'
  $wc = New-Object Net.WebClient
  try { $wc.DownloadFile($PANEL + '/indir/' + $ZIP, $zipYol) }
  catch { throw ('Kurulum paketi indirilemedi. İnternet bağlantısını denetleyip dosyayı yeniden çalıştırın. (' + $_.Exception.InnerException.Message + ')') }
  finally { $wc.Dispose() }
  # Değişken adı $SHA ile aynı olmamalı: PowerShell büyük/küçük harf ayırmaz.
  $ozetci = [Security.Cryptography.SHA256]::Create()
  $akis = [IO.File]::OpenRead($zipYol)
  try { $ozet = ([BitConverter]::ToString($ozetci.ComputeHash($akis))).Replace('-', '') } finally { $akis.Dispose(); $ozetci.Dispose() }
  if ($ozet -ne $SHA) { throw 'İndirilen paket eksik ya da bozuk. Dosyayı yeniden çalıştırın; sürerse hizmet sağlayıcınıza haber verin.' }
  Write-Host '  Paket açılıyor...'
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [IO.Compression.ZipFile]::ExtractToDirectory($zipYol, $kok)
  $kur = Get-ChildItem -LiteralPath $kok -Recurse -Filter 'KUR.cmd' | Select-Object -First 1
  if (-not $kur) { throw 'Paketin içinde KUR.cmd bulunamadı.' }
  Write-Host '  Kurulum başlatılıyor...'
  $satir = '"' + $kur.FullName + '" -Kod ' + $KOD + ' -Panel ' + $PANEL + ' -Baslat'
  if ($env:KAOS_KURULUM_EK) { $satir += ' ' + $env:KAOS_KURULUM_EK }
  # -Wait kullanılmaz: o, kurulumun açtığı tarayıcı dahil bütün alt süreçleri bekler (tarayıcı kapanana kadar bitmez).
  $p = Start-Process -FilePath $env:ComSpec -ArgumentList ('/c "' + $satir + '"') -NoNewWindow -PassThru
  $null = $p.Handle
  $p.WaitForExit()
  $sonuc = $p.ExitCode
  try { Remove-Item -LiteralPath $kok -Recurse -Force -ErrorAction SilentlyContinue } catch {}
  exit $sonuc
} catch {
  Write-Host ''
  Write-Host ('  KURULUM BAŞLATILAMADI: ' + $_.Exception.Message) -ForegroundColor Red
  Write-Host '  Bu pencerenin fotoğrafını çekip hizmet sağlayıcınıza gönderin.'
  if ($kok) { try { Remove-Item -LiteralPath $kok -Recurse -Force -ErrorAction SilentlyContinue } catch {} }
  __BEKLE__
  exit 9
}
`;

export type PaketBilgisi = {dosya: string; sha256: string; boyut: number};

/** paket.json içeriğini doğrular; başlatıcıya gömülecek her değer sabit biçimdedir (tırnak, boşluk, satır sonu taşıyamaz). */
export function paketBilgisi(j: unknown): PaketBilgisi | null {
  if (!j || typeof j !== 'object') return null;
  const {dosya, sha256, boyut} = j as Record<string, unknown>;
  if (typeof dosya !== 'string' || !/^[A-Za-z0-9._-]{1,80}\.zip$/.test(dosya)) return null;
  if (typeof sha256 !== 'string' || !/^[0-9A-Fa-f]{64}$/.test(sha256)) return null;
  if (typeof boyut !== 'number' || !Number.isFinite(boyut) || boyut <= 0) return null;
  return {dosya, sha256: sha256.toUpperCase(), boyut};
}

/** Paketi panelden indirip kurulumu kod gömülü başlatan dosya. Kod ya da panel adresi biçimsizse null. */
export function paketKurulumDosyasi(panelUrl: string, kod: string, paket: PaketBilgisi): string | null {
  const k = kod.toUpperCase();
  if (!KOD_RE.test(k) || !PANEL_RE.test(panelUrl)) return null;
  // Hata halinde pencereyi cmd tarafı açık tutar (pause).
  return [...PAKET_CMD_BAS, paketPs(panelUrl, k, paket, '')].join('\r\n').replace(/\r?\n/g, '\r\n');
}

/**
 * Aynı kurulumun dosyasız hali: panelden kopyalanan tek satırlık komut bu metni indirip çalıştırır (irm | iex).
 * Diske dosya inmediği için tarayıcının "zararlı olabilir" uyarısı, SmartScreen ve Windows 11'in Akıllı Uygulama
 * Denetimi (internetten inen .cmd dosyasını onay sormadan engeller) devreye girmez.
 */
export function paketKurulumBetigi(panelUrl: string, kod: string, paket: PaketBilgisi): string | null {
  const k = kod.toUpperCase();
  if (!KOD_RE.test(k) || !PANEL_RE.test(panelUrl)) return null;
  // Pencere PowerShell'in kendisidir: hata halinde kapanmadan önce okunabilsin diye bekler.
  return paketPs(panelUrl, k, paket, "[void](Read-Host '  Kapatmak için Enter tuşuna basın')").replace(/\r?\n/g, '\r\n');
}

const PANEL_RE = /^https?:\/\/[A-Za-z0-9.:-]+$/;

function paketPs(panelUrl: string, k: string, paket: PaketBilgisi, bekle: string): string {
  const mb = (paket.boyut / 1048576).toFixed(1).replace('.', ',');
  return PAKET_PS.replace('__PANEL__', panelUrl).replace('__KOD__', k).replace('__ZIP__', paket.dosya)
    .replace('__SHA__', paket.sha256).replace('__MB__', mb).replace('__BEKLE__', bekle);
}

const KOD_RE = /^[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}-[0-9A-HJKMNP-TV-Z]{4}$/;

/** Kod biçimi geçersizse null. Kodun geçerliliği burada sorulmaz (kod tahmini için kapı olmasın); eşleşme sunucuda denetlenir. */
export function kurulumDosyasi(panelUrl: string, kod: string): string | null {
  const k = kod.toUpperCase();
  if (!KOD_RE.test(k) || /['\r\n]/.test(panelUrl)) return null;
  const ps = PS.replace('__PANEL__', panelUrl).replace('__KOD__', k);
  return [...CMD_BAS, ps].join('\r\n').replace(/\r?\n/g, '\r\n');
}
