# DENK K.A.O.S. Dijital Personel - tek seferlik kurulum.
#
# Kisiye ozel degildir: ofis kodu pakette yoktur, kurulum sirasinda girilir (ya da -Kod ile verilir).
# En temelden yukari kurar: bilgisayar denetimi -> Windows izinleri -> calisma ortami (paketle gelen Python) ->
# program dosyalari -> yerel sinama -> ofise baglama -> otomatik baslatma -> baslatma ve dogrulama -> rapor.
# Internetten yalniz panele baglanir; kurulan her sey paketin icindedir (surum.json'daki ozetlerle denetlenir).
#
# Deneme donemi karari (Alaz, 2026-12-09): kurulumun denendigi bilgisayarlar kendi makinelerimizdir. Windows onaylari
# (yonetici onayi, SmartScreen, guvenlik duvari sorusu) engel sayilmaz, onaylanir; olcu kurulumun calismasidir.
# Sikilastirma kurulum calistiktan sonra ayri istir. Ayrinti ve kapsam: kurulum/README.md.
#
# Kullanim (KUR.cmd cift tiklaninca pencereli calisir):
#   kurulum.ps1 [-Kod XXXX-XXXX-XXXX] [-Aktivasyon 123456] [-Panel https://...] [-Sessiz] [-Yoneticisiz]
#               [-UykuyuKapatma] [-DefenderIstisnasi] [-Kok <klasor>] [-GorevAdi <ad>]
#   -Aktivasyon       uzaktan kurulumda merkezin ayrica soyledigi 6 rakamli kod. Verilmezse ve kurulum kodu bunu
#                     istiyorsa pencere sorar; -Sessiz kipte verilmesi gerekir
#   -Baslat           pencere acilinca kurulumu kendiliginden baslatir (panelden inen baslatici bunu verir)
#   -IzinleriYenile   izinler daha once verilmis olsa da yonetici onayini yeniden ister
#   -Sessiz           pencere acmaz, konsola yazar (teknisyen ve sinama icin); -Kod gerekir (bilgisayar zaten bagli degilse)
#   -Yoneticisiz      yonetici onayi istemez; guvenlik duvari, izin onarimi ve uyku ayari atlanir
#   -UykuyuKapatma    "prizdeyken uyuma" ayarina dokunmaz (varsayilan: uyku kapatilir)
#   -DefenderIstisnasi  KAOS klasorunu Windows Guvenligi taramasindan haric tutar (varsayilan: dokunulmaz)
#   -Kok / -GorevAdi  yalniz sinama: baska bir kok klasore ve gorev adina kurar
param(
  [string]$Kod = '',
  [string]$Aktivasyon = '',
  [string]$Panel = 'https://kaos-panel.yenoktao.workers.dev',
  [switch]$Sessiz,
  [switch]$Baslat,
  [switch]$IzinleriYenile,
  [switch]$Yoneticisiz,
  [switch]$UykuyuKapatma,
  [switch]$DefenderIstisnasi,
  [string]$Kok = '',
  [string]$GorevAdi = 'DENK KAOS Dijital Personel',
  [string]$OnizlemeDosyasi = ''
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$URUN = 'DENK K.A.O.S. Dijital Personel'
$PAKET = if ($PSScriptRoot) { $PSScriptRoot } else { ([string]$env:KAOS_PAKET).TrimEnd('\') }
$KOK = if ($Kok) { $Kok.TrimEnd('\') } else { Join-Path $env:ProgramData 'KAOS' }
$PY_DIZINI = Join-Path $KOK 'python'
$PY = Join-Path $PY_DIZINI 'python.exe'
$PYW = Join-Path $PY_DIZINI 'pythonw.exe'
$KOD_DIZINI = Join-Path $KOK 'kod'
$KOD_KOKU = Join-Path $KOD_DIZINI 'kaos-ortak-main'
$OFIS = Join-Path $KOD_KOKU 'ofis'
$VERI = Join-Path $KOK 'ofis'
$KURULUM = Join-Path $KOK 'kurulum'
$Panel = $Panel.Trim().TrimEnd('/')
$KOD_RE = '^[0-9A-HJKMNP-TV-Z]{12}$'
$ZAMAN = Get-Date -Format 'yyyyMMdd-HHmmss'

$D = @{
  Arayuz    = $false          # pencere acik mi
  Sinirli   = $false          # yonetici izni alinamadi
  Izinler   = @()             # [{ad, hal, aciklama}]
  Uyarilar  = New-Object Collections.Generic.List[string]
  Tani      = @()
  Gunluk    = New-Object Collections.Generic.List[string]
  Surum     = $null
  Bagliydi  = $false
  Kod       = ''
  Ofis      = ''
}

$ADIMLAR = @(
  @{ ad = 'denetim';  baslik = 'Bilgisayar ve paket denetimi' },
  @{ ad = 'izin';     baslik = 'Windows izinleri' },
  @{ ad = 'ortam';    baslik = 'Çalışma ortamı' },
  @{ ad = 'program';  baslik = 'Program dosyaları' },
  @{ ad = 'sinama';   baslik = 'Yerel sınama' },
  @{ ad = 'baglama';  baslik = 'Ofise bağlama' },
  @{ ad = 'baslangic'; baslik = 'Otomatik başlatma' },
  @{ ad = 'dogrulama'; baslik = 'Başlatma ve doğrulama' }
)
foreach ($a in $ADIMLAR) { $a.durum = 'bekliyor'; $a.not = '' }

# ---------------------------------------------------------------- yardimcilar
function Nabiz { if ($D.Arayuz) { [Windows.Forms.Application]::DoEvents() } }

function Gunluk([string]$m) {
  $D.Gunluk.Add(('{0}  {1}' -f (Get-Date -Format 'HH:mm:ss'), $m))
}

function Gunlugu-Yaz {
  $metin = ($D.Gunluk -join "`r`n") + "`r`n"
  foreach ($k in @($KURULUM, $env:TEMP)) {
    try {
      if (-not (Test-Path -LiteralPath $k)) { New-Item -ItemType Directory -Force -Path $k | Out-Null }
      $yol = Join-Path $k ('kurulum-' + $ZAMAN + '.log')
      [IO.File]::WriteAllText($yol, $metin, (New-Object Text.UTF8Encoding $true))
      return $yol
    } catch {}
  }
  return $null
}

function Uyar([string]$m) { $D.Uyarilar.Add($m); Gunluk ('UYARI: ' + $m) }

# Get-FileHash kullanılmaz: o bir modül işlevidir ve kurulum PowerShell 7 penceresinden başlatılınca
# (devralınan PSModulePath yüzünden) Windows PowerShell onu bulamaz. .NET her yerde aynıdır.
function Dosya-Ozeti([string]$yol) {
  $sha = [Security.Cryptography.SHA256]::Create()
  $akis = [IO.File]::OpenRead($yol)
  try { return ([BitConverter]::ToString($sha.ComputeHash($akis))).Replace('-', '') }
  finally { $akis.Dispose(); $sha.Dispose() }
}

function Tirnakla([string]$s) {
  if ($s -match '[\s"]') { return '"' + ($s -replace '"', '\"') + '"' }
  return $s
}

# Alt sureci penceresiz calistirir, ciktisini toplar; beklerken arayuzu canli tutar.
function Surec([string]$Dosya, [string[]]$Arg, [string]$Dizin = '', [int]$ZamanAsimiSn = 600) {
  $psi = New-Object Diagnostics.ProcessStartInfo
  $psi.FileName = $Dosya
  $psi.Arguments = (($Arg | ForEach-Object { Tirnakla $_ }) -join ' ')
  $psi.UseShellExecute = $false
  $psi.CreateNoWindow = $true
  $psi.RedirectStandardOutput = $true
  $psi.RedirectStandardError = $true
  $psi.StandardOutputEncoding = [Text.Encoding]::UTF8
  $psi.StandardErrorEncoding = [Text.Encoding]::UTF8
  $psi.EnvironmentVariables['KAOS_OFIS_DIZIN'] = $VERI
  if ($Dizin) { $psi.WorkingDirectory = $Dizin }
  $p = [Diagnostics.Process]::Start($psi)
  $o = $p.StandardOutput.ReadToEndAsync()
  $e = $p.StandardError.ReadToEndAsync()
  $bitis = (Get-Date).AddSeconds($ZamanAsimiSn)
  while (-not $p.HasExited) {
    Nabiz
    Start-Sleep -Milliseconds 60
    if ((Get-Date) -gt $bitis) { try { $p.Kill() } catch {}; throw ('İşlem ' + $ZamanAsimiSn + ' saniyede bitmedi: ' + (Split-Path -Leaf $Dosya)) }
  }
  $p.WaitForExit()
  $r = [pscustomobject]@{ Kod = $p.ExitCode; Cikti = [string]$o.Result; Hata = [string]$e.Result }
  $yazilan = if ($D.Kod) { $psi.Arguments.Replace($D.Kod, '****') } else { $psi.Arguments }
  $yazilan = $yazilan -replace '(--aktivasyon)\s+\S+', '$1 ******'      # aktivasyon kodu günlüğe yazılmaz
  Gunluk ('  $ ' + (Split-Path -Leaf $Dosya) + ' ' + $yazilan + ' -> ' + $r.Kod)
  return $r
}

function Py([string[]]$Arg, [int]$ZamanAsimiSn = 300) {
  return Surec $PY (@('-X', 'utf8') + $Arg) $OFIS $ZamanAsimiSn
}

function Son-Satirlar([string]$metin, [int]$n = 6) {
  $s = @($metin -split "`r?`n" | Where-Object { $_.Trim() })
  if ($s.Count -gt $n) { $s = $s[($s.Count - $n)..($s.Count - 1)] }
  return ($s -join ' | ')
}

# Bir .ps1 dosyasini calistirma ilkesine (ExecutionPolicy) ve dosya kodlamasina takilmadan calistiran powershell.exe
# argumanlari: dosya UTF-8 okunur, betik blogu olarak cagrilir; komut Base64 gider, tirnak sorunu olmaz.
function Betik-Argumanlari([string]$yol, [hashtable]$deger, [string[]]$anahtar) {
  $t = { param($x) "'" + ([string]$x).Replace("'", "''") + "'" }
  $k = '& ([scriptblock]::Create([IO.File]::ReadAllText(' + (& $t $yol) + ', [Text.Encoding]::UTF8)))'
  foreach ($a in $deger.Keys) { $k += ' -' + $a + ' ' + (& $t $deger[$a]) }
  foreach ($a in $anahtar) { $k += ' -' + $a }
  return @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($k)))
}

function Klasoru-Sil([string]$yol) {
  for ($n = 0; $n -lt 20; $n++) {
    if (-not (Test-Path -LiteralPath $yol)) { return }
    try { Remove-Item -LiteralPath $yol -Recurse -Force -ErrorAction Stop; return } catch { if ($n -eq 19) { throw }; Nabiz; Start-Sleep -Milliseconds 500 }
  }
}

function Gorev-Argumani { return ('-m kaos_ofis calistir --dizin "' + $VERI + '"') }

function Yonetici-Mi {
  return ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Yazilabilir([string]$klasor) {
  if (-not (Test-Path -LiteralPath $klasor)) { return $true }
  try {
    foreach ($d in @(Get-Item -LiteralPath $klasor) + @(Get-ChildItem -LiteralPath $klasor -Directory -Recurse -Force -ErrorAction Stop)) {
      $t = Join-Path $d.FullName ('.yazma-denemesi-' + [guid]::NewGuid().ToString('N'))
      [IO.File]::WriteAllText($t, 'x'); Remove-Item -LiteralPath $t -Force
    }
    return $true
  } catch { return $false }
}

function Kod-Duzelt([string]$k) {
  # Panelle aynı hoşgörü (merkez/panel/src/ortak.ts kodNormal): kodda O, I, L harfi yoktur; yazılmışsa 0 ve 1 kastedilmiştir.
  $t = $k.ToUpperInvariant().Replace([string][char]0x130, 'I')
  # -creplace: büyük/küçük harf duyarsız eşleme Türkçe Windows'ta "I" harfini harf saymaz (I'nın küçüğü ı olduğu için).
  $t = ((($t -creplace '[^0-9A-Z]', '') -creplace '[IL]', '1') -creplace 'O', '0')
  if ($t -cnotmatch $KOD_RE) { return $null }
  return ($t.Substring(0, 4) + '-' + $t.Substring(4, 4) + '-' + $t.Substring(8, 4))
}

function Bagli-Mi {
  $ayar = Join-Path $VERI 'ofis.json'
  if (-not (Test-Path -LiteralPath $ayar) -or -not (Test-Path -LiteralPath (Join-Path $VERI 'kimlik.bin'))) { return $false }
  try {
    $j = [IO.File]::ReadAllText($ayar, [Text.Encoding]::UTF8) | ConvertFrom-Json
    if ($j.ofis) { $D.Ofis = [string]$j.ad; $D.OfisId = [string]$j.ofis; return $true }
  } catch {}
  return $false
}

function Servis-Calisiyor {
  if (-not (Test-Path -LiteralPath $PY) -or -not (Test-Path -LiteralPath $OFIS)) { return $false }
  $c = 'import sys; from kaos_ofis.ayarlar import OfisAyari; from kaos_ofis.servis import calisiyor_mu; sys.exit(0 if calisiyor_mu(OfisAyari.oku(None)) else 1)'
  try { return ((Py @('-c', $c) 60).Kod -eq 0) } catch { return $false }
}

function Servisi-Durdur {
  # Once duzgun kapatma (suren arac cagrisi bitsin), sonra bu kurulumun Python'undan kalan surecler.
  if (Test-Path -LiteralPath (Join-Path $OFIS 'kaos_ofis')) {
    foreach ($aday in @($PY) + @(Sistem-Pythonlari)) {
      if ($aday -and (Test-Path -LiteralPath $aday)) {
        try { Surec $aday @('-m', 'kaos_ofis', 'kapat', '--bekle', '30') $OFIS 60 | Out-Null; break } catch {}
      }
    }
  }
  try { Stop-ScheduledTask -TaskName $GorevAdi -ErrorAction SilentlyContinue } catch {}
  $veriIzi = '*' + $VERI + '*'
  Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like '*kaos_ofis*calistir*' -and ($_.ExecutablePath -like ($PY_DIZINI + '\*') -or $_.CommandLine -like $veriIzi -or (-not $Kok -and $_.CommandLine -notlike '*--dizin*')) } |
    ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop; Gunluk ('  eski süreç kapatıldı: ' + $_.ProcessId) } catch {} }
}

# Onceki (panelden indirilen) kurulum sistemdeki Python'la calisiyor olabilir: duzgun kapatma icin aranir.
function Sistem-Pythonlari {
  $aday = @()
  foreach ($n in 'python', 'python3') {
    $c = Get-Command $n -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike '*WindowsApps*') { $aday += $c.Source }
  }
  $aday += @(Get-ChildItem (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python3*\python.exe'), (Join-Path $env:ProgramFiles 'Python3*\python.exe') -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
  return $aday
}

function Zip-Ac([string]$zip, [string]$hedef) {
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  if (Test-Path -LiteralPath $hedef) { Remove-Item -LiteralPath $hedef -Recurse -Force }
  Nabiz
  [IO.Compression.ZipFile]::ExtractToDirectory($zip, $hedef)
  Nabiz
}

# ---------------------------------------------------------------- adimlar
function Adim-denetim {
  $v = [Environment]::OSVersion.Version
  if ($v.Major -lt 10) { throw 'Bu kurulum Windows 10 ya da 11 ister.' }
  if (-not [Environment]::Is64BitOperatingSystem) { throw 'Bu kurulum 64 bit Windows ister.' }
  if ($PSVersionTable.PSVersion.Major -lt 5) { throw 'Windows PowerShell 5.1 gerekli (Windows 10 ve 11 ile gelir).' }

  $surumYolu = Join-Path $PAKET 'surum.json'
  if (-not (Test-Path -LiteralPath $surumYolu)) { throw 'Paket eksik: surum.json yok. Paketi zip dosyasından yeniden çıkarın.' }
  $D.Surum = [IO.File]::ReadAllText($surumYolu, [Text.Encoding]::UTF8) | ConvertFrom-Json
  foreach ($f in $D.Surum.dosyalar) {
    Nabiz
    $yol = Join-Path $PAKET $f.yol
    if (-not (Test-Path -LiteralPath $yol)) { throw ('Paket eksik: ' + $f.yol + ' yok. Paketi zip dosyasından yeniden çıkarın.') }
    if ((Dosya-Ozeti $yol) -ne $f.sha256) { throw ('Paket bozuk: ' + $f.yol + ' beklenen dosya değil. Paketi yeniden indirin.') }
  }
  try { Get-ChildItem -LiteralPath $PAKET -Recurse -File | Unblock-File -ErrorAction SilentlyContinue } catch {}

  $surucu = (Split-Path -Qualifier $KOK)
  $bos = [math]::Round((Get-CimInstance Win32_LogicalDisk -Filter ("DeviceID='" + $surucu + "'")).FreeSpace / 1GB, 1)
  if ($bos -lt 1) { throw ($surucu + ' sürücüsünde yer yok (' + $bos + ' GB boş). En az 1 GB gerekli.') }

  $D.Bagliydi = Bagli-Mi
  $not = 'Windows ' + $v.Major + '.' + $v.Build + ', ' + $bos + ' GB boş, paket ' + $D.Surum.surum
  try {
    $z = Invoke-RestMethod -Uri ($Panel + '/api/zaman') -TimeoutSec 15 -UseBasicParsing
    $fark = [math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [int64]$z.zaman)
    if ($fark -gt 120) { Uyar ('Bilgisayarın saati merkezle ' + $fark + ' saniye farklı. Windows saat eşitlemesini açın.') }
    $not += ', merkeze ulaşılıyor'
  } catch {
    if (-not $D.Bagliydi) { throw 'Merkeze ulaşılamıyor. İnternet bağlantısını (ve varsa vekil sunucu/güvenlik duvarını) kontrol edip yeniden deneyin.' }
    Uyar 'Merkeze şu an ulaşılamıyor; bilgisayar zaten bağlı olduğu için kuruluma devam edildi.'
    $not += ', merkeze ulaşılamadı'
  }
  return $not
}

function Izinler-Onaysiz {
  # Yönetici onayı istemeyen yol: klasöre kullanıcı zaten yazabiliyorsa, dışarı doğru bağlantı güvenlik duvarında açıksa ve
  # uyku ayarı kullanıcı yetkisiyle değişiyorsa Windows'tan onay istemeye gerek yoktur. Biri sağlanamazsa $null döner
  # (o zaman onay istenir). Sistemin güvenlik ayarı gevşetilmez; yalnız gerekmeyen onay sorulmaz.
  $s = New-Object Collections.Generic.List[object]
  try {
    if (-not (Test-Path -LiteralPath $KOK)) { New-Item -ItemType Directory -Force -Path $KOK | Out-Null }
    if (-not (Yazilabilir $KOK)) { Gunluk '  onaysız yol: klasöre yazılamıyor'; return $null }
    $s.Add([pscustomobject]@{ ad = 'Klasör izinleri'; hal = 'tamam'; aciklama = ($KOK + ' klasörüne kurulumu yapan kullanıcı yazabiliyor; ek izin gerekmedi') })
    $kapali = @(Get-NetFirewallProfile -ErrorAction Stop | Where-Object { $_.Enabled -and ([string]$_.DefaultOutboundAction -eq 'Block') })
    if ($kapali.Count) { Gunluk '  onaysız yol: güvenlik duvarı dışarı doğru bağlantıyı engelliyor, kural gerekli'; return $null }
    $s.Add([pscustomobject]@{ ad = 'Güvenlik duvarı'; hal = 'tamam'; aciklama = 'dışarı doğru bağlantı Windows güvenlik duvarında açık; ayrı kural gerekmedi, içeri doğru port açılmadı' })
    if ($UykuyuKapatma) {
      $s.Add([pscustomobject]@{ ad = 'Uyku ayarı'; hal = 'istenmedi'; aciklama = 'bilgisayar uyursa personel de durur' })
    } else {
      # Önceki değerler bir kez saklanır (kaldırma geri yükler). powercfg çıktısı dile göre değişir; son iki 0x değeri AC ve DC'dir.
      $kayit = Join-Path $KURULUM 'onceki-ayar.json'
      if (-not (Test-Path -LiteralPath $kayit)) {
        $oku = { param($ayar) $m = [regex]::Matches(((& powercfg /query SCHEME_CURRENT SUB_SLEEP $ayar) -join "`n"), '0x[0-9a-fA-F]{8}'); if ($m.Count -ge 2) { [int]([Convert]::ToInt64($m[$m.Count - 2].Value, 16) / 60) } else { $null } }
        New-Item -ItemType Directory -Force -Path $KURULUM | Out-Null
        [IO.File]::WriteAllText($kayit, (ConvertTo-Json @{ uyku_dk = (& $oku 'STANDBYIDLE'); hazirda_dk = (& $oku 'HIBERNATEIDLE') }))
      }
      & powercfg /change standby-timeout-ac 0 | Out-Null
      if ($LASTEXITCODE -ne 0) { Gunluk '  onaysız yol: uyku ayarı değiştirilemedi'; return $null }
      & powercfg /change hibernate-timeout-ac 0 | Out-Null
      $s.Add([pscustomobject]@{ ad = 'Uyku ayarı'; hal = 'tamam'; aciklama = 'prizdeyken uykuya ve hazırda bekletmeye geçmez; ekran ve pil ayarlarına dokunulmadı' })
    }
    $s.Add([pscustomobject]@{ ad = 'Windows Güvenliği istisnası'; hal = 'istenmedi'; aciklama = 'tarama ayarlarına dokunulmadı' })
    return ,($s.ToArray())
  } catch {
    Gunluk ('  onaysız yol tamamlanamadı: ' + $_.Exception.Message)
    return $null
  }
}

function Adim-izin {
  $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
  # Önce onaysız yol: her şey kullanıcı yetkisiyle sağlanabiliyorsa Windows'un yönetici onay penceresi hiç açılmaz.
  if (-not $Yoneticisiz -and -not $DefenderIstisnasi -and -not $IzinleriYenile -and -not (Yonetici-Mi)) {
    $onaysiz = Izinler-Onaysiz
    if ($onaysiz) {
      $D.Izinler = @($onaysiz)
      foreach ($i in $D.Izinler) { Gunluk ('  ' + $i.ad + ': ' + $i.hal + ' - ' + $i.aciklama) }
      $tamam = @($D.Izinler | Where-Object { $_.hal -eq 'tamam' }).Count
      return ($tamam.ToString() + ' izin tamam, yönetici onayı gerekmedi')
    }
  }
  $sonuc = Join-Path $env:TEMP ('kaos-sistem-' + [guid]::NewGuid().ToString('N') + '.json')
  $deger = @{ Kok = $KOK; Sahip = $sid; SonucDosyasi = $sonuc; GorevAdi = $GorevAdi; GorevProgrami = $PYW; GorevArgumani = (Gorev-Argumani); GorevDizini = $OFIS }
  $anahtar = @()
  if (-not $UykuyuKapatma) { $anahtar += 'UykuyuKapat' }
  if ($DefenderIstisnasi) { $anahtar += 'DefenderIstisnasi' }
  $arg = Betik-Argumanlari (Join-Path $PAKET 'sistem-hazirligi.ps1') $deger $anahtar
  # İzinler bu bilgisayarda daha önce verildiyse Windows'tan yeniden onay istenmez (işaret: kurulum\izinler.json).
  # İşaret yalnız onayı atlatır, yetki vermez; kaldırma onu siler. -IzinleriYenile onayı yeniden ister.
  $isaret = Join-Path $KURULUM 'izinler.json'
  $imza = 'v1|' + $KOK + '|' + $sid + '|' + $GorevAdi + '|' + ($anahtar -join ',')
  if (-not $Yoneticisiz -and -not $IzinleriYenile -and -not (Yonetici-Mi)) {
    try {
      if (Test-Path -LiteralPath $isaret) {
        $onceki = ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($isaret, [Text.Encoding]::UTF8))
        if ($onceki.imza -eq $imza -and (Yazilabilir $KOK)) {
          $D.Izinler = @($onceki.izinler | ForEach-Object { $_ })
          foreach ($i in $D.Izinler) { Gunluk ('  ' + $i.ad + ': ' + $i.hal + ' - ' + $i.aciklama) }
          Gunluk ('  izinler ' + $onceki.tarih + ' tarihinde verilmiş; yönetici onayı yeniden istenmedi')
          return ($D.Izinler.Count.ToString() + ' izin daha önce verildi (' + $onceki.tarih + '), yeniden onay istenmedi')
        }
      }
    } catch { Gunluk ('  izin işareti okunamadı: ' + $_.Exception.Message) }
  }
  $calisti = $false
  if ($Yoneticisiz) {
    Gunluk '  -Yoneticisiz: yönetici onayı istenmedi'
  } elseif (Yonetici-Mi) {
    Surec 'powershell.exe' $arg '' 300 | Out-Null
    $calisti = $true
  } else {
    try {
      $p = Start-Process -FilePath 'powershell.exe' -ArgumentList ($arg -join ' ') -Verb RunAs -WindowStyle Hidden -PassThru
      while (-not $p.HasExited) { Nabiz; Start-Sleep -Milliseconds 80 }
      $calisti = $true
    } catch {
      Gunluk ('  yönetici onayı alınamadı: ' + $_.Exception.Message)
    }
  }
  if ($calisti -and (Test-Path -LiteralPath $sonuc)) {
    $j = ConvertFrom-Json -InputObject ([IO.File]::ReadAllText($sonuc, [Text.Encoding]::UTF8))
    $D.Izinler = @($j | ForEach-Object { $_ })
    Remove-Item -LiteralPath $sonuc -Force -ErrorAction SilentlyContinue
    foreach ($i in $D.Izinler) { Gunluk ('  ' + $i.ad + ': ' + $i.hal + ' - ' + $i.aciklama) }
    $kotu = @($D.Izinler | Where-Object { $_.hal -eq 'yapilamadi' })
    foreach ($i in $kotu) { Uyar ($i.ad + ' ayarlanamadı: ' + $i.aciklama) }
    if (-not $kotu.Count) {
      try {
        if (-not (Test-Path -LiteralPath $KURULUM)) { New-Item -ItemType Directory -Force -Path $KURULUM | Out-Null }
        $kayit = @{ imza = $imza; tarih = (Get-Date -Format 'yyyy-MM-dd HH:mm'); izinler = @($D.Izinler) }
        [IO.File]::WriteAllText($isaret, (ConvertTo-Json $kayit -Depth 4), (New-Object Text.UTF8Encoding $false))
      } catch { Gunluk ('  izin işareti yazılamadı: ' + $_.Exception.Message) }
    }
    $tamam = @($D.Izinler | Where-Object { $_.hal -eq 'tamam' }).Count
    return ($tamam.ToString() + ' izin verildi' + $(if ($kotu.Count) { ', ' + $kotu.Count + ' yapılamadı' } else { '' }))
  }
  $D.Sinirli = $true
  $D.Izinler = @(
    [pscustomobject]@{ ad = 'Klasör izinleri'; hal = 'atlandi'; aciklama = 'yönetici onayı yok' },
    [pscustomobject]@{ ad = 'Güvenlik duvarı'; hal = 'atlandi'; aciklama = 'yönetici onayı yok' },
    [pscustomobject]@{ ad = 'Uyku ayarı'; hal = 'atlandi'; aciklama = 'yönetici onayı yok' }
  )
  if ($Yoneticisiz) { foreach ($i in $D.Izinler) { $i.aciklama = 'yönetici onayı istenmedi (-Yoneticisiz)' } }
  if (-not (Yazilabilir $KOK)) {
    throw 'Önceki kurulum yönetici olarak yapılmış ve bu kullanıcı dosyalara yazamıyor. Kurulumu yeniden başlatıp Windows onay penceresinde "Evet" deyin.'
  }
  Uyar 'Yönetici onayı verilmedi: güvenlik duvarı kuralı, izin onarımı ve uyku ayarı yapılmadı. Program yine de kurulur; güvenlik duvarı sorarsa "İzin ver" deyin.'
  return 'yönetici onayı yok, sınırlı kurulum'
}

function Adim-ortam {
  $zip = Join-Path $PAKET $D.Surum.python.yol
  New-Item -ItemType Directory -Force -Path $KOK, $KURULUM | Out-Null
  $isaret = Join-Path $PY_DIZINI 'kaos-python.txt'
  Servisi-Durdur
  $guncel = (Test-Path -LiteralPath $PY) -and (Test-Path -LiteralPath $isaret) -and (([IO.File]::ReadAllText($isaret)).Trim() -eq $D.Surum.python.sha256)
  if (-not $guncel) {
    $gecici = $PY_DIZINI + '.yeni'
    Zip-Ac $zip $gecici
    Klasoru-Sil $PY_DIZINI
    Rename-Item -LiteralPath $gecici -NewName (Split-Path -Leaf $PY_DIZINI)
    [IO.File]::WriteAllText($isaret, $D.Surum.python.sha256)
  }
  # Paketle gelen Python yalniz bu programa aittir: yol dosyasi program klasorlerini gosterir, sistemdeki Python'a dokunulmaz.
  $pth = @(Get-ChildItem -LiteralPath $PY_DIZINI -Filter 'python*._pth')[0]
  [IO.File]::WriteAllText($pth.FullName, (@(($pth.BaseName + '.zip'), '.', '..\kod\kaos-ortak-main\ofis', '..\kod\kaos-ortak-main\cekirdek') -join "`r`n") + "`r`n", [Text.Encoding]::ASCII)
  $imza = Get-AuthenticodeSignature -LiteralPath $PY
  if ($imza.Status -ne 'Valid' -or $imza.SignerCertificate.Subject -notlike '*Python Software Foundation*') {
    throw 'Paketle gelen Python dosyasının imzası doğrulanamadı. Paketi yeniden indirin.'
  }
  $r = Surec $PY @('-X', 'utf8', '-c', 'import sqlite3, ssl, ctypes, json, sys; print("%d.%d.%d" % sys.version_info[:3], sqlite3.sqlite_version)') $PY_DIZINI 60
  if ($r.Kod -ne 0) { throw ('Çalışma ortamı açılmadı: ' + (Son-Satirlar ($r.Hata + $r.Cikti))) }
  return ('Python ' + ($r.Cikti.Trim() -split ' ')[0] + ' (yalnız bu program için, imzası doğrulandı)')
}

function Adim-program {
  $zip = Join-Path $PAKET $D.Surum.kod.yol
  New-Item -ItemType Directory -Force -Path $KOD_DIZINI | Out-Null
  $yeni = Join-Path $KOD_DIZINI '.yeni'
  Zip-Ac $zip $yeni
  if (-not (Test-Path -LiteralPath (Join-Path $yeni 'kaos-ortak-main\ofis\kaos_ofis\__main__.py'))) { throw 'Program paketi beklenen yapıda değil.' }
  $onceki = $KOD_KOKU + '.onceki'
  if (Test-Path -LiteralPath $KOD_KOKU) {
    Klasoru-Sil $onceki
    Rename-Item -LiteralPath $KOD_KOKU -NewName (Split-Path -Leaf $onceki)
  }
  Move-Item -LiteralPath (Join-Path $yeni 'kaos-ortak-main') -Destination $KOD_KOKU
  Remove-Item -LiteralPath $yeni -Recurse -Force -ErrorAction SilentlyContinue
  foreach ($f in 'surum.json', 'KALDIR.cmd', 'kaldir.ps1', 'DURUM.cmd') {
    $k = Join-Path $PAKET $f
    if (Test-Path -LiteralPath $k) { Copy-Item -LiteralPath $k -Destination (Join-Path $KURULUM $f) -Force }
  }
  $r = Py @('-m', 'kaos_ofis', 'surum')
  if ($r.Kod -ne 0) { throw ('Program açılmadı: ' + (Son-Satirlar ($r.Hata + $r.Cikti))) }
  return ($r.Cikti.Trim() + ', kaynak ' + $D.Surum.commit)
}

function Adim-sinama {
  $r = Py @('-m', 'kaos_ofis', 'deneme') 300
  if ($r.Kod -ne 0) { throw ('Yerel sınama geçmedi: ' + (Son-Satirlar ($r.Cikti + $r.Hata))) }
  $ozet = @($r.Cikti -split "`r?`n" | Where-Object { $_ -match 'denetim:' })[0]
  if (-not $ozet) { $ozet = 'yerel zincir çalışıyor' }
  return $ozet.Trim()
}

function Adim-baglama {
  if ($D.Bagliydi -and -not $D.Kod) { return ('bu bilgisayar zaten bağlı' + $(if ($D.Ofis) { ': ' + $D.Ofis } else { '' })) }
  if (-not $D.Kod) { throw 'Kurulum kodu girilmedi. Kod, panelde ofisin sayfasından alınır.' }
  # Uzaktan kurulum: kurulum kodu aktivasyon kodu da isteyebilir (merkez onu bağlantıdan ayrı bir yoldan söyler).
  # esle komutunun çıkış kodu: 3 = aktivasyon kodu gerekli, 4 = aktivasyon kodu yanlış. Panel 5 yanlışta kodu öldürür.
  $akt = ($Aktivasyon -replace '[^0-9]', '')
  $r = $null
  for ($n = 0; $n -lt 6; $n++) {
    $arg = @('-m', 'kaos_ofis', 'esle', '--panel', $Panel, '--kod', $D.Kod)
    if ($akt) { $arg += @('--aktivasyon', $akt) }
    $r = Py $arg 120
    if ($r.Kod -ne 3 -and $r.Kod -ne 4) { break }
    $bitti = ($r.Kod -eq 4) -and (($r.Hata + $r.Cikti) -notmatch 'kalan deneme: \d')
    if ($bitti) { throw 'Aktivasyon kodu çok kez yanlış girildi; bu kurulum bağlantısı artık geçersiz. Merkezden yeni bağlantı ve aktivasyon kodu isteyin.' }
    if (-not $script:AktivasyonSor) {
      if ($r.Kod -eq 3) { throw 'Bu kurulum aktivasyon kodu istiyor: kodu kurulum bağlantısını gönderen kişiden alın (-Aktivasyon 123456).' }
      throw 'Aktivasyon kodu yanlış. Kodu kurulum bağlantısını gönderen kişiden yeniden alın.'
    }
    $uyari = ''
    if ($r.Kod -eq 4) {
      $uyari = 'Kod yanlış.'
      if (($r.Hata + $r.Cikti) -match 'kalan deneme: (\d+)') { $uyari += ' Kalan deneme: ' + $Matches[1] }
    }
    $akt = & $script:AktivasyonSor $uyari
    if (-not $akt) { throw 'Aktivasyon kodu girilmedi. Kodu kurulum bağlantısını gönderen kişiden alıp kurulumu yeniden başlatın.' }
  }
  if ($r.Kod -ne 0) {
    if (Bagli-Mi) {
      Uyar 'Girilen kod kabul edilmedi (kullanılmış ya da süresi dolmuş); bilgisayar önceki bağlantısıyla devam ediyor.'
      return 'kod kabul edilmedi, önceki bağlantı duruyor'
    }
    throw ('Ofise bağlanamadı: ' + (Son-Satirlar ($r.Hata + $r.Cikti) 3) + ' Panelden yeni kurulum kodu alıp yeniden deneyin.')
  }
  [void](Bagli-Mi)
  return ('bağlandı' + $(if ($D.Ofis) { ': ' + $D.Ofis } else { '' }))
}

function Adim-baslangic {
  $baslangic = [Environment]::GetFolderPath('Startup')
  # Onceki kurulumun acilis kisayolu kaldirilir: servis iki kez baslatilmasin.
  foreach ($eski in 'KAOS Dijital Personel.lnk', 'KAOS Dijital Personel.cmd', ($GorevAdi + '.lnk')) {
    Remove-Item -LiteralPath (Join-Path $baslangic $eski) -Force -ErrorAction SilentlyContinue
  }
  $arg = Gorev-Argumani
  $sonucMetni = 'oturum açılınca kendiliğinden başlar, çökerse yeniden başlar'
  # Yonetici adimi gorevi kurduysa (standart kullanicida yalniz o kurabilir) dogrulamak yeter.
  try {
    $g = Get-ScheduledTask -TaskName $GorevAdi -ErrorAction Stop
    if ($g.Actions[0].Execute -eq $PYW -and $g.Actions[0].Arguments -eq $arg) { return $sonucMetni }
  } catch {}
  try {
    $kim = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $eylem = New-ScheduledTaskAction -Execute $PYW -Argument $arg -WorkingDirectory $OFIS
    $tetik = New-ScheduledTaskTrigger -AtLogOn -User $kim
    $kisi = New-ScheduledTaskPrincipal -UserId $kim -LogonType Interactive -RunLevel Limited
    # Varsayilan gorev ayarlari pilde durdurur ve 72 saatte oldurur: ikisi de kapatilir. Cokerse dakikada bir, uc kez yeniden baslar.
    $ayar = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $GorevAdi -Action $eylem -Trigger $tetik -Principal $kisi -Settings $ayar -Description ($URUN + ': oturum açılınca arka planda başlar.') -Force -ErrorAction Stop | Out-Null
    return $sonucMetni
  } catch {
    Gunluk ('  zamanlanmış görev kurulamadı: ' + $_.Exception.Message)
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $baslangic ($GorevAdi + '.lnk')))
    $lnk.TargetPath = $PYW
    $lnk.Arguments = $arg
    $lnk.WorkingDirectory = $OFIS
    $lnk.WindowStyle = 7
    $lnk.Description = $URUN
    $lnk.Save()
    Uyar 'Zamanlanmış görev kurulamadı; açılış kısayolu kullanıldı (çökerse kendiliğinden yeniden başlamaz).'
    return 'açılış kısayoluyla başlar'
  }
}

function Adim-dogrulama {
  $hata = Join-Path $VERI 'gunluk\baslangic-hata.log'
  Remove-Item -LiteralPath $hata -Force -ErrorAction SilentlyContinue
  $gorevle = $false
  try { Start-ScheduledTask -TaskName $GorevAdi -ErrorAction Stop; $gorevle = $true } catch {}
  if (-not $gorevle) { Start-Process -FilePath $PYW -ArgumentList (Gorev-Argumani) -WorkingDirectory $OFIS -WindowStyle Hidden }
  # Servis ayaga kalkmali VE ayakta kalmali: art arda bes olumlu yoklama (yaklasik 10 saniye).
  $ust = 0
  for ($n = 0; $n -lt 25 -and $ust -lt 5; $n++) {
    for ($i = 0; $i -lt 20; $i++) { Nabiz; Start-Sleep -Milliseconds 100 }
    if (Servis-Calisiyor) { $ust++ } elseif ($ust -gt 0 -or $n -ge 8) { $ust = -1; break }
  }
  if ($ust -lt 5) {
    $ek = ''
    if (Test-Path -LiteralPath $hata) { $ek = Son-Satirlar ([IO.File]::ReadAllText($hata, [Text.Encoding]::UTF8)) 8 }
    throw ('Servis başlatıldı ama çalışmaya devam etmedi. ' + $ek)
  }
  $r = Py @('-m', 'kaos_ofis', 'tani', '--json') 120
  try { $j = ConvertFrom-Json -InputObject $r.Cikti; $D.Tani = @($j | ForEach-Object { $_ }) } catch { $D.Tani = @() }
  $kotu = @($D.Tani | Where-Object { $_.hal -eq 'kotu' })
  $uyari = @($D.Tani | Where-Object { $_.hal -eq 'uyari' })
  foreach ($t in $kotu) { Uyar ('Tanı: ' + $t.ad + ': ' + $t.aciklama) }
  return ('servis çalışıyor; tanı: ' + $D.Tani.Count + ' denetim, ' + $kotu.Count + ' sorun, ' + $uyari.Count + ' uyarı')
}

# ---------------------------------------------------------------- rapor
function Html([string]$s) { return [Net.WebUtility]::HtmlEncode($s) }

function Rapor-Yaz([bool]$basarili, [string]$hata) {
  $logo = { param($ad) 'data:image/png;base64,' + [Convert]::ToBase64String([IO.File]::ReadAllBytes((Join-Path $PAKET ('marka\' + $ad)))) }
  $rozet = @{ tamam = 'Tamam'; uyari = 'Uyarı'; hata = 'Hata'; bekliyor = 'Yapılmadı'; suruyor = 'Yarım kaldı' }
  $izinAd = @{ tamam = 'Verildi'; atlandi = 'Atlandı'; yapilamadi = 'Yapılamadı'; istenmedi = 'İstenmedi' }
  $taniAd = @{ iyi = 'İyi'; uyari = 'Uyarı'; kotu = 'Sorun'; bilgi = 'Bilgi' }
  $h = New-Object Text.StringBuilder
  [void]$h.Append('<!doctype html><html lang="tr"><head><meta charset="utf-8"><title>Kurulum raporu · ' + (Html $URUN) + '</title><style>')
  [void]$h.Append(':root{font:16px/1.55 "Segoe UI",system-ui,sans-serif;color:#172743;background:#f4f6fc}body{margin:0}header{display:flex;align-items:center;gap:2rem;padding:1.2rem 4%;background:#fff}header img{height:44px}header img+img{height:52px;margin-left:auto}.serit{height:5px;background:linear-gradient(90deg,#0a47ff,#00d2dc 45%,#6a1bff 75%,#c800f0)}main{max-width:60rem;margin:auto;padding:1.5rem 4% 3rem}h1{font-size:1.7rem;margin:.6rem 0 .2rem}h2{font-size:1.1rem;margin:2rem 0 .6rem}.sonuc{padding:1rem 1.2rem;border-radius:.8rem;background:#fff;border:1px solid #dce2f0;border-left:6px solid #0a47ff}.sonuc.kotu{border-left-color:#d92d20}table{border-collapse:collapse;width:100%;background:#fff;border:1px solid #dce2f0;border-radius:.6rem;overflow:hidden}th,td{text-align:left;padding:.6rem .8rem;border-bottom:1px solid #e6eaf5;vertical-align:top;font-size:.93rem}th{background:#eef2ff;color:#2441a5}.r{display:inline-block;padding:.1rem .6rem;border-radius:1rem;font-size:.8rem;font-weight:600;background:#e7f6f8;color:#00727a}.r.uyari,.r.atlandi,.r.istenmedi{background:#fff2dc;color:#8a5a00}.r.hata,.r.kotu,.r.yapilamadi{background:#fde8e6;color:#b42318}.r.bilgi,.r.bekliyor{background:#eef2ff;color:#2441a5}small,.soluk{color:#53637e}li{margin:.25rem 0}code{background:#eef2ff;padding:.05rem .35rem;border-radius:.3rem}')
  [void]$h.Append('</style></head><body><header><img alt="DENK" src="' + (& $logo 'denk.png') + '"><img alt="K.A.O.S. Dijital Personel" src="' + (& $logo 'kaos-dijital-personel.png') + '"></header><div class="serit"></div><main>')
  [void]$h.Append('<h1>Kurulum raporu</h1><p class="soluk">' + (Html $env:COMPUTERNAME) + ' · ' + (Get-Date -Format 'dd.MM.yyyy HH:mm') + ' · paket ' + (Html ([string]$D.Surum.surum)) + ' (' + (Html ([string]$D.Surum.commit)) + ')</p>')
  if ($basarili) {
    [void]$h.Append('<div class="sonuc"><strong>Kurulum tamamlandı.</strong> ' + (Html $URUN) + ' arka planda çalışıyor ve bu kullanıcı her oturum açtığında kendiliğinden başlar.' + $(if ($D.Ofis) { ' Bağlı ofis: <strong>' + (Html $D.Ofis) + '</strong>.' } else { '' }) + '</div>')
  } else {
    [void]$h.Append('<div class="sonuc kotu"><strong>Kurulum tamamlanamadı.</strong> ' + (Html $hata) + '</div>')
  }
  [void]$h.Append('<h2>Kurulum adımları</h2><table><tr><th>#</th><th>Adım</th><th>Sonuç</th><th>Ayrıntı</th></tr>')
  $n = 0
  foreach ($a in $ADIMLAR) { $n++; [void]$h.Append('<tr><td>' + $n + '</td><td>' + (Html $a.baslik) + '</td><td><span class="r ' + $a.durum + '">' + $rozet[$a.durum] + '</span></td><td>' + (Html $a.not) + '</td></tr>') }
  [void]$h.Append('</table>')
  if ($D.Izinler.Count) {
    [void]$h.Append('<h2>Windows izinleri</h2><table><tr><th>İzin</th><th>Durum</th><th>Ayrıntı</th></tr>')
    foreach ($i in $D.Izinler) { [void]$h.Append('<tr><td>' + (Html $i.ad) + '</td><td><span class="r ' + $i.hal + '">' + $izinAd[[string]$i.hal] + '</span></td><td>' + (Html $i.aciklama) + '</td></tr>') }
    [void]$h.Append('</table>')
    [void]$h.Append('<p>Deneme dönemi: Windows izinleri kurulumu durdurmaz. Verilemeyen izin burada "atlandı" ya da "verilemedi" olarak yazılır, program yine de kurulur ve çalışır; eksik izinler ve sıkılaştırma kurulum çalıştıktan sonra ayrıca yapılır.</p>')
  }
  if ($D.Uyarilar.Count) {
    [void]$h.Append('<h2>Dikkat edilecekler</h2><ul>')
    foreach ($u in $D.Uyarilar) { [void]$h.Append('<li>' + (Html $u) + '</li>') }
    [void]$h.Append('</ul>')
  }
  if ($D.Tani.Count) {
    [void]$h.Append('<h2>Tanı</h2><table><tr><th>Denetim</th><th>Durum</th><th>Ayrıntı</th></tr>')
    foreach ($t in $D.Tani) { [void]$h.Append('<tr><td>' + (Html $t.ad) + '</td><td><span class="r ' + $t.hal + '">' + $taniAd[[string]$t.hal] + '</span></td><td>' + (Html $t.aciklama) + '</td></tr>') }
    [void]$h.Append('</table>')
  }
  [void]$h.Append('<h2>Bu kurulumun kapsamadıkları</h2><ul><li>Muhasebe programı bağlantısı (Luca, ETA) ayrı kurulur; bu paket yalnız dijital personelin kendisini kurar.</li><li>WhatsApp bağlantısı ayrı kurulur; var olan WhatsApp oturumuna dokunulmadı.</li><li>Masaüstü araçları yalnız bu kullanıcının oturumu açıkken çalışır. Oturum kapalıyken işler bekler, kaybolmaz.</li></ul>')
  [void]$h.Append('<h2>Klasörler</h2><ul><li>Program: <code>' + (Html $KOD_KOKU) + '</code></li><li>Çalışma ortamı: <code>' + (Html $PY_DIZINI) + '</code></li><li>Ofis verisi (iş kaydı, günlük): <code>' + (Html $VERI) + '</code></li><li>Kurulum kaydı ve kaldırma: <code>' + (Html $KURULUM) + '</code></li></ul>')
  [void]$h.Append('<p><small>Bu rapor yalnız bu bilgisayarda durur. Sorun bildirirken bu sayfayı ya da aynı klasördeki günlük dosyasını gönderin.</small></p></main></body></html>')
  foreach ($k in @($KURULUM, $env:TEMP)) {
    try {
      if (-not (Test-Path -LiteralPath $k)) { New-Item -ItemType Directory -Force -Path $k | Out-Null }
      $yol = Join-Path $k ('kurulum-raporu-' + $ZAMAN + '.html')
      [IO.File]::WriteAllText($yol, $h.ToString(), (New-Object Text.UTF8Encoding $true))
      return $yol
    } catch {}
  }
  return $null
}

# ---------------------------------------------------------------- motor
$script:Bildir = { param($i) }
function Kurulumu-Yurut {
  $sonuc = @{ Basarili = $false; Hata = ''; Rapor = $null; Gunluk = $null }
  Gunluk ($URUN + ' kurulumu başladı. Paket: ' + $PAKET + ', kök: ' + $KOK + ', kullanıcı: ' + [Security.Principal.WindowsIdentity]::GetCurrent().Name)
  for ($i = 0; $i -lt $ADIMLAR.Count; $i++) {
    $a = $ADIMLAR[$i]
    $a.durum = 'suruyor'
    & $script:Bildir $i
    Gunluk ('[' + ($i + 1) + '/' + $ADIMLAR.Count + '] ' + $a.baslik)
    $onceki = $D.Uyarilar.Count
    try {
      $a.not = [string](& ('Adim-' + $a.ad))
      $a.durum = if ($D.Uyarilar.Count -gt $onceki) { 'uyari' } else { 'tamam' }
      Gunluk ('  ' + $a.durum + ': ' + $a.not)
    } catch {
      $a.durum = 'hata'
      $a.not = $_.Exception.Message
      $sonuc.Hata = $a.baslik + ': ' + $_.Exception.Message
      Gunluk ('  HATA: ' + $_.Exception.Message + ' @ ' + $_.InvocationInfo.ScriptLineNumber)
      & $script:Bildir $i
      break
    }
    & $script:Bildir $i
  }
  $sonuc.Basarili = -not $sonuc.Hata
  $sonuc.Rapor = Rapor-Yaz $sonuc.Basarili $sonuc.Hata
  Gunluk ('Sonuç: ' + $(if ($sonuc.Basarili) { 'kurulum tamam' } else { 'tamamlanamadı' }))
  $sonuc.Gunluk = Gunlugu-Yaz
  return $sonuc
}

# ---------------------------------------------------------------- sessiz kip
$script:AktivasyonSor = $null
if ($Sessiz) {
  $D.Bagliydi = Bagli-Mi
  if ($Kod) {
    $D.Kod = Kod-Duzelt $Kod
    if (-not $D.Kod) { Write-Host 'Kurulum kodu biçimi geçersiz (XXXX-XXXX-XXXX).' -ForegroundColor Red; exit 2 }
  }
  if (-not $D.Kod -and -not $D.Bagliydi) { Write-Host 'Bu bilgisayar henüz bir ofise bağlı değil: -Kod XXXX-XXXX-XXXX gerekli (panelde ofisin Cihaz bölümünden alınır).' -ForegroundColor Red; exit 2 }
  Write-Host ''
  Write-Host ('  ' + $URUN + ' kuruluyor') -ForegroundColor Cyan
  $isaret = @{ tamam = '[ tamam ]'; uyari = '[ uyarı ]'; hata = '[ HATA  ]' }
  $script:Bildir = {
    param($i)
    $a = $ADIMLAR[$i]
    if ($a.durum -eq 'suruyor') { return }
    $renk = @{ tamam = 'Gray'; uyari = 'Yellow'; hata = 'Red' }[$a.durum]
    Write-Host ('  ' + $isaret[$a.durum] + ' ' + ($i + 1) + '/' + $ADIMLAR.Count + ' ' + $a.baslik + ': ' + $a.not) -ForegroundColor $renk
  }
  $s = Kurulumu-Yurut
  Write-Host ''
  foreach ($u in $D.Uyarilar) { Write-Host ('  ! ' + $u) -ForegroundColor Yellow }
  if ($s.Basarili) { Write-Host '  KURULUM TAMAM.' -ForegroundColor Green } else { Write-Host ('  KURULUM TAMAMLANAMADI: ' + $s.Hata) -ForegroundColor Red }
  Write-Host ('  Rapor : ' + $s.Rapor)
  Write-Host ('  Günlük: ' + $s.Gunluk)
  exit $(if ($s.Basarili) { 0 } else { 1 })
}

# ---------------------------------------------------------------- pencere
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
Add-Type -Namespace Kaos -Name Pencere -MemberDefinition @'
[DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
[DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();
[DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
'@
if (-not $OnizlemeDosyasi) {
  [void][Kaos.Pencere]::SetProcessDPIAware()
  [void][Kaos.Pencere]::ShowWindow([Kaos.Pencere]::GetConsoleWindow(), 0)
}
[Windows.Forms.Application]::EnableVisualStyles()
# Pencere kurulurken hata olursa gizlenen konsol geri acilir; yoksa KUR.cmd gorunmeyen bir pencerede bekler.
trap { try { [void][Kaos.Pencere]::ShowWindow([Kaos.Pencere]::GetConsoleWindow(), 5) } catch {}; Write-Host ('Kurulum penceresi açılamadı: ' + $_.Exception.Message) -ForegroundColor Red; exit 3 }

$renk = {
  param($hex)
  [Drawing.ColorTranslator]::FromHtml($hex)
}
$MAVI = & $renk '#0A47FF'; $TURKUAZ = & $renk '#00D2DC'; $MOR = & $renk '#6A1BFF'; $PEMBE = & $renk '#C800F0'
$LACIVERT = & $renk '#172743'; $GRI = & $renk '#53637E'; $ZEMIN = & $renk '#F4F6FC'; $CIZGI = & $renk '#DCE2F0'
$KIRMIZI = & $renk '#D92D20'; $KEHRIBAR = & $renk '#B76E00'; $ACIK = & $renk '#C9D2E6'

function Gecis-Fircasi($dikdortgen) {
  $f = New-Object Drawing.Drawing2D.LinearGradientBrush $dikdortgen, $MAVI, $PEMBE, 0.0
  $k = New-Object Drawing.Drawing2D.ColorBlend
  $k.Colors = @($MAVI, $TURKUAZ, $MOR, $PEMBE)
  $k.Positions = @(0.0, 0.45, 0.75, 1.0)
  $f.InterpolationColors = $k
  return $f
}

function Yazi($boyut, $stil = 'Regular') { return New-Object Drawing.Font 'Segoe UI', $boyut, ([Drawing.FontStyle]$stil) }

# Aktivasyon kodu sorusu (uzaktan kurulum): 6 rakam döner, vazgeçilirse $null. Adim-baglama gerektiğinde çağırır.
$script:AktivasyonSor = {
  param([string]$uyari)
  $f = New-Object Windows.Forms.Form
  $f.Text = $URUN; $f.StartPosition = 'CenterParent'; $f.FormBorderStyle = 'FixedDialog'
  $f.MaximizeBox = $false; $f.MinimizeBox = $false; $f.ShowInTaskbar = $false
  $f.ClientSize = New-Object Drawing.Size 440, 226; $f.BackColor = [Drawing.Color]::White; $f.Font = Yazi 10
  $b = New-Object Windows.Forms.Label
  $b.Text = 'Aktivasyon kodu'; $b.Font = Yazi 13 'Bold'; $b.ForeColor = $LACIVERT; $b.SetBounds(24, 18, 392, 28)
  $a = New-Object Windows.Forms.Label
  $a.Text = 'Bu kurulum aktivasyon kodu istiyor. 6 rakamlı kodu size kurulum bağlantısını gönderen kişi verir.'
  $a.ForeColor = $GRI; $a.SetBounds(24, 50, 392, 42)
  $k = New-Object Windows.Forms.TextBox
  $k.Font = New-Object Drawing.Font 'Consolas', 18; $k.MaxLength = 9; $k.TextAlign = 'Center'; $k.SetBounds(24, 100, 170, 36)
  $u = New-Object Windows.Forms.Label
  $u.Text = $uyari; $u.ForeColor = $KIRMIZI; $u.SetBounds(206, 102, 214, 40)
  $t = New-Object Windows.Forms.Button
  $t.Text = 'Devam'; $t.Font = Yazi 10 'Bold'; $t.SetBounds(296, 168, 120, 38); $t.FlatStyle = 'Flat'; $t.FlatAppearance.BorderSize = 0
  $t.BackColor = $MAVI; $t.ForeColor = [Drawing.Color]::White; $t.DialogResult = 'OK'
  $v = New-Object Windows.Forms.Button
  $v.Text = 'Vazgeç'; $v.SetBounds(184, 168, 100, 38); $v.FlatStyle = 'Flat'; $v.DialogResult = 'Cancel'
  $f.Controls.AddRange(@($b, $a, $k, $u, $t, $v)); $f.AcceptButton = $t; $f.CancelButton = $v
  $f.Add_Shown({ $k.Focus() }.GetNewClosure())
  try {
    while ($true) {
      if ($f.ShowDialog($form) -ne 'OK') { return $null }
      $g = ($k.Text -replace '[^0-9]', '')
      if ($g.Length -eq 6) { return $g }
      $u.Text = 'Kod 6 rakam olmalı.'
    }
  } finally { $f.Dispose() }
}

$form = New-Object Windows.Forms.Form
$form.Text = $URUN + ' · Kurulum'
$form.AutoScaleDimensions = New-Object Drawing.SizeF 96, 96
$form.AutoScaleMode = 'Dpi'
$form.ClientSize = New-Object Drawing.Size 760, 640
$form.FormBorderStyle = 'FixedSingle'
$form.MaximizeBox = $false
$form.StartPosition = 'CenterScreen'
$form.BackColor = $ZEMIN
$form.ForeColor = $LACIVERT
$form.Font = Yazi 9.75

# pencere simgesi: gecisli zemin ustunde K
$sb = New-Object Drawing.Bitmap 64, 64
$sg = [Drawing.Graphics]::FromImage($sb)
$sg.SmoothingMode = 'AntiAlias'; $sg.TextRenderingHint = 'AntiAliasGridFit'
$sf = Gecis-Fircasi (New-Object Drawing.Rectangle 0, 0, 64, 64)
$yol = New-Object Drawing.Drawing2D.GraphicsPath
$yol.AddArc(2, 2, 20, 20, 180, 90); $yol.AddArc(42, 2, 20, 20, 270, 90); $yol.AddArc(42, 42, 20, 20, 0, 90); $yol.AddArc(2, 42, 20, 20, 90, 90); $yol.CloseFigure()
$sg.FillPath($sf, $yol)
$bicim = New-Object Drawing.StringFormat; $bicim.Alignment = 'Center'; $bicim.LineAlignment = 'Center'
$sg.DrawString('K', (New-Object Drawing.Font 'Segoe UI', 30, ([Drawing.FontStyle]::Bold)), [Drawing.Brushes]::White, (New-Object Drawing.RectangleF 0, 2, 64, 64), $bicim)
$sg.Dispose()
$form.Icon = [Drawing.Icon]::FromHandle($sb.GetHicon())

$ust = New-Object Windows.Forms.Panel
$ust.SetBounds(0, 0, 760, 92); $ust.BackColor = [Drawing.Color]::White
$l1 = New-Object Windows.Forms.PictureBox
$l1.Image = [Drawing.Image]::FromFile((Join-Path $PAKET 'marka\denk.png')); $l1.SizeMode = 'Zoom'; $l1.SetBounds(32, 24, 160, 44)
$l2 = New-Object Windows.Forms.PictureBox
$l2.Image = [Drawing.Image]::FromFile((Join-Path $PAKET 'marka\kaos-dijital-personel.png')); $l2.SizeMode = 'Zoom'; $l2.SetBounds(488, 18, 240, 56)
$ust.Controls.AddRange(@($l1, $l2))
$serit = New-Object Windows.Forms.Panel
$serit.SetBounds(0, 92, 760, 5)
$serit.Add_Paint({ param($s, $e) $f = Gecis-Fircasi $s.ClientRectangle; $e.Graphics.FillRectangle($f, $s.ClientRectangle); $f.Dispose() })

$baslik = New-Object Windows.Forms.Label
$baslik.Text = 'Kurulum'; $baslik.Font = Yazi 17 'Bold'; $baslik.SetBounds(32, 112, 696, 36)
$alt = New-Object Windows.Forms.Label
$alt.Text = 'Dijital personel bu bilgisayara kurulacak ve ofisinize bağlanacak. Yaklaşık iki dakika sürer.'
$alt.ForeColor = $GRI; $alt.SetBounds(34, 148, 696, 22)

# adim listesi (elle cizilir)
$liste = New-Object Windows.Forms.Panel
$liste.SetBounds(32, 180, 696, 264); $liste.BackColor = [Drawing.Color]::White
$liste.GetType().GetProperty('DoubleBuffered', [Reflection.BindingFlags]'Instance,NonPublic').SetValue($liste, $true, $null)
$liste.Add_Paint({
  param($s, $e)
  $g = $e.Graphics
  $g.SmoothingMode = 'AntiAlias'; $g.TextRenderingHint = 'ClearTypeGridFit'
  $o = $s.Width / 696.0
  $g.ScaleTransform($o, $o)
  $kalem = New-Object Drawing.Pen $CIZGI
  $g.DrawRectangle($kalem, 0, 0, 695, 263)
  $fb = Yazi 10 'Bold'; $fn = Yazi 9; $fk = New-Object Drawing.Font 'Segoe UI', 9, ([Drawing.FontStyle]::Bold)
  $orta = New-Object Drawing.StringFormat; $orta.Alignment = 'Center'; $orta.LineAlignment = 'Center'
  $kirp = New-Object Drawing.StringFormat; $kirp.Trimming = 'EllipsisCharacter'; $kirp.FormatFlags = 'NoWrap'; $kirp.LineAlignment = 'Center'
  for ($i = 0; $i -lt $ADIMLAR.Count; $i++) {
    $a = $ADIMLAR[$i]
    $y = 8 + $i * 31
    $daire = New-Object Drawing.RectangleF 16, ($y + 4), 22, 22
    $r = switch ($a.durum) { 'tamam' { $MAVI } 'uyari' { $KEHRIBAR } 'hata' { $KIRMIZI } 'suruyor' { $MOR } default { $ACIK } }
    $fr = New-Object Drawing.SolidBrush $r
    if ($a.durum -eq 'bekliyor') {
      $g.DrawEllipse((New-Object Drawing.Pen $ACIK, 1.6), $daire.X, $daire.Y, $daire.Width, $daire.Height)
      $g.DrawString(($i + 1).ToString(), $fk, (New-Object Drawing.SolidBrush $GRI), $daire, $orta)
    } else {
      $g.FillEllipse($fr, $daire)
      $isaret = switch ($a.durum) { 'tamam' { [string][char]0x2713 } 'uyari' { '!' } 'hata' { [string][char]0x00D7 } default { [string][char]0x2026 } }
      $g.DrawString($isaret, $fk, [Drawing.Brushes]::White, $daire, $orta)
    }
    $yr = if ($a.durum -eq 'bekliyor') { $GRI } else { $LACIVERT }
    $g.DrawString($a.baslik, $fb, (New-Object Drawing.SolidBrush $yr), (New-Object Drawing.RectangleF 50, $y, 210, 30), $kirp)
    $nr = switch ($a.durum) { 'hata' { $KIRMIZI } 'uyari' { $KEHRIBAR } default { $GRI } }
    $metin = if ($a.durum -eq 'suruyor' -and -not $a.not) { 'sürüyor…' } else { $a.not }
    $g.DrawString($metin, $fn, (New-Object Drawing.SolidBrush $nr), (New-Object Drawing.RectangleF 262, $y, 424, 30), $kirp)
    $fr.Dispose()
  }
})

# alt bolum: kod girisi / ilerleme / sonuc
$kodEtiket = New-Object Windows.Forms.Label
$kodEtiket.Text = 'Kurulum kodu'; $kodEtiket.Font = Yazi 10 'Bold'; $kodEtiket.SetBounds(32, 458, 200, 22)
$kodKutu = New-Object Windows.Forms.TextBox
$kodKutu.Font = New-Object Drawing.Font 'Consolas', 15; $kodKutu.CharacterCasing = 'Upper'; $kodKutu.MaxLength = 20
$kodKutu.SetBounds(32, 482, 250, 32); $kodKutu.Text = $Kod
$kodNot = New-Object Windows.Forms.Label
$kodNot.Text = 'Panelde ofisin sayfasındaki Cihaz bölümünden alınır.' + "`r`n" + 'Biçim: XXXX-XXXX-XXXX'
$kodNot.ForeColor = $GRI; $kodNot.SetBounds(296, 478, 432, 40)
$uykuKutu = New-Object Windows.Forms.CheckBox
$uykuKutu.Text = 'Bilgisayar prizdeyken uykuya geçmesin (personel mesai dışında da çalışabilsin)'
$uykuKutu.Checked = -not $UykuyuKapatma; $uykuKutu.SetBounds(32, 524, 696, 22)
$defKutu = New-Object Windows.Forms.CheckBox
$defKutu.Text = 'Windows Güvenliği program klasörünü taramasın (yalnız virüs programı engelliyorsa işaretleyin)'
$defKutu.Checked = [bool]$DefenderIstisnasi; $defKutu.SetBounds(32, 548, 696, 22)

$cubuk = New-Object Windows.Forms.Panel
$cubuk.SetBounds(32, 470, 696, 10); $cubuk.Visible = $false; $cubuk.Tag = 0.0
$cubuk.GetType().GetProperty('DoubleBuffered', [Reflection.BindingFlags]'Instance,NonPublic').SetValue($cubuk, $true, $null)
$cubuk.Add_Paint({
  param($s, $e)
  $e.Graphics.Clear($CIZGI)
  $w = [int]($s.Width * [double]$s.Tag)
  if ($w -gt 0) { $f = Gecis-Fircasi $s.ClientRectangle; $e.Graphics.FillRectangle($f, 0, 0, $w, $s.Height); $f.Dispose() }
})
$durum = New-Object Windows.Forms.Label
$durum.SetBounds(32, 490, 696, 72); $durum.Visible = $false; $durum.Font = Yazi 10

$dugme = New-Object Windows.Forms.Button
$dugme.Text = 'Kurulumu başlat'; $dugme.Font = Yazi 10.5 'Bold'; $dugme.SetBounds(548, 584, 180, 40)
$dugme.FlatStyle = 'Flat'; $dugme.FlatAppearance.BorderSize = 0; $dugme.BackColor = $MAVI; $dugme.ForeColor = [Drawing.Color]::White
$dugme.Cursor = [Windows.Forms.Cursors]::Hand
$rapor = New-Object Windows.Forms.LinkLabel
$rapor.Text = 'Kurulum raporunu aç'; $rapor.SetBounds(32, 594, 240, 22); $rapor.Visible = $false; $rapor.LinkColor = $MAVI
$surumYazi = New-Object Windows.Forms.Label
$surumYazi.ForeColor = $GRI; $surumYazi.Font = Yazi 8.25; $surumYazi.SetBounds(280, 596, 256, 20); $surumYazi.TextAlign = 'MiddleRight'
try { $sj = [IO.File]::ReadAllText((Join-Path $PAKET 'surum.json'), [Text.Encoding]::UTF8) | ConvertFrom-Json; $surumYazi.Text = 'Paket ' + $sj.surum } catch {}

$form.Controls.AddRange(@($ust, $serit, $baslik, $alt, $liste, $kodEtiket, $kodKutu, $kodNot, $uykuKutu, $defKutu, $cubuk, $durum, $dugme, $rapor, $surumYazi))
$form.AcceptButton = $dugme

$D.Bagliydi = Bagli-Mi
if ($D.Bagliydi) {
  $kodEtiket.Text = 'Kurulum kodu (gerekmiyor)'
  $kodNot.Text = 'Bu bilgisayar zaten bir ofise bağlı' + $(if ($D.Ofis) { ' (' + $D.Ofis + ')' } else { '' }) + '. Kod alanını boş bırakın; program güncellenir, bağlantı ve kayıtlar korunur.'
}

$script:Calisiyor = $false
$script:Bitti = $false
$script:RaporYolu = $null

function Sonucu-Goster($s) {
  $cubuk.Tag = 1.0; $cubuk.Invalidate()
  $script:RaporYolu = $s.Rapor
  $rapor.Visible = [bool]$s.Rapor
  if ($s.Basarili) {
    $baslik.Text = 'Kurulum tamamlandı'
    $alt.Text = 'Dijital personel arka planda çalışıyor. Bu pencereyi kapatabilirsiniz.'
    $durum.ForeColor = $LACIVERT
    $durum.Text = 'Bilgisayar her açıldığında kendiliğinden başlar.' + $(if ($D.Ofis) { ' Bağlı ofis: ' + $D.Ofis + '.' } else { '' }) + $(if ($D.Uyarilar.Count) { "`r`n" + $D.Uyarilar.Count + ' konuda dikkat gerekiyor; ayrıntı kurulum raporunda.' } else { '' })
  } else {
    $baslik.Text = 'Kurulum tamamlanamadı'
    $alt.Text = 'Aşağıdaki açıklamayı okuyun; gerekirse kurulum raporunu hizmet sağlayıcınıza gönderin.'
    $durum.ForeColor = $KIRMIZI
    $durum.Text = $s.Hata
    $cubuk.Visible = $false
  }
  $dugme.Text = 'Kapat'; $dugme.Enabled = $true; $dugme.BackColor = $MAVI
}

$dugme.Add_Click({
  if ($script:Bitti) { $form.Close(); return }
  if ($script:Calisiyor) { return }
  $girilen = $kodKutu.Text.Trim()
  if ($girilen) {
    $D.Kod = Kod-Duzelt $girilen
    if (-not $D.Kod) { [void][Windows.Forms.MessageBox]::Show($form, 'Kurulum kodu 12 karakter olmalı (XXXX-XXXX-XXXX). Eksik ya da fazla karakter var; kodu panelden kopyalayıp yapıştırın.', $URUN, 'OK', 'Warning'); $kodKutu.Focus(); return }
  } elseif (-not $D.Bagliydi) {
    [void][Windows.Forms.MessageBox]::Show($form, 'Kurulum kodunu girin. Kod, panelde ofisin sayfasındaki Cihaz bölümünden alınır.', $URUN, 'OK', 'Warning'); $kodKutu.Focus(); return
  }
  $script:UykuyuKapatma = -not $uykuKutu.Checked
  $script:DefenderIstisnasi = [bool]$defKutu.Checked
  $script:Calisiyor = $true
  foreach ($c in $kodEtiket, $kodKutu, $kodNot, $uykuKutu, $defKutu) { $c.Visible = $false }
  $cubuk.Visible = $true; $durum.Visible = $true; $durum.ForeColor = $GRI
  $dugme.Enabled = $false; $dugme.BackColor = $ACIK; $dugme.Text = 'Kuruluyor…'
  $baslik.Text = 'Kuruluyor'
  $alt.Text = 'Bu pencereyi kapatmayın. Windows onay isterse "Evet" deyin.'
  $script:Bildir = {
    param($i)
    $a = $ADIMLAR[$i]
    $cubuk.Tag = ($i + $(if ($a.durum -eq 'suruyor') { 0.35 } else { 1.0 })) / $ADIMLAR.Count
    if ($a.durum -eq 'suruyor') { $durum.Text = $a.baslik + '…' }
    $cubuk.Invalidate(); $liste.Invalidate()
    [Windows.Forms.Application]::DoEvents()
  }
  try {
    $s = Kurulumu-Yurut
  } catch {
    $s = @{ Basarili = $false; Hata = 'Beklenmeyen hata: ' + $_.Exception.Message; Rapor = $null }
  }
  $script:Calisiyor = $false
  $script:Bitti = $true
  $liste.Invalidate()
  Sonucu-Goster $s
  # Kurulum bitince panel bu ofisin sayfasında açılır: ofisin çevrimiçi olduğu oradan görülür.
  if ($s.Basarili -and $D.OfisId -match '^[0-9a-fA-F-]{36}$') {
    $adres = $Panel.TrimEnd('/') + '/#/ofis/' + $D.OfisId
    try { Start-Process $adres; Gunluk ('Panel açıldı: ' + $adres) } catch { Gunluk ('Panel açılamadı: ' + $_.Exception.Message) }
    [void](Gunlugu-Yaz)
  }
})
$rapor.Add_LinkClicked({ if ($script:RaporYolu) { Start-Process $script:RaporYolu } })
$form.Add_FormClosing({ param($s, $e) if ($script:Calisiyor) { $e.Cancel = $true } })

if ($OnizlemeDosyasi) {
  # Gelistirici secenegi: pencereyi ornek durumlarla cizip resim olarak kaydeder, hicbir sey kurmaz.
  $form.StartPosition = 'Manual'; $form.Location = New-Object Drawing.Point -3000, -3000; $form.ShowInTaskbar = $false
  $form.Show(); [Windows.Forms.Application]::DoEvents()
  $kaydet = {
    param($ek)
    [Windows.Forms.Application]::DoEvents()
    $b = New-Object Drawing.Bitmap $form.Width, $form.Height
    $form.DrawToBitmap($b, (New-Object Drawing.Rectangle 0, 0, $form.Width, $form.Height))
    $b.Save(($OnizlemeDosyasi -replace '\.png$', ('-' + $ek + '.png')), [Drawing.Imaging.ImageFormat]::Png)
  }
  & $kaydet '1-baslangic'
  foreach ($c in $kodEtiket, $kodKutu, $kodNot, $uykuKutu, $defKutu) { $c.Visible = $false }
  $cubuk.Visible = $true; $durum.Visible = $true; $durum.ForeColor = $GRI; $baslik.Text = 'Kuruluyor'; $dugme.Enabled = $false; $dugme.BackColor = $ACIK; $dugme.Text = 'Kuruluyor…'
  $ornek = @('Windows 10.26100, 212 GB boş, paket 1.0.0, merkeze ulaşılıyor', '3 izin verildi', 'Python 3.12.10 (yalnız bu program için, imzası doğrulandı)', 'kaos-ofis 0.1.0, kaynak f5821cb')
  for ($i = 0; $i -lt 4; $i++) { $ADIMLAR[$i].durum = 'tamam'; $ADIMLAR[$i].not = $ornek[$i] }
  $ADIMLAR[4].durum = 'suruyor'; $cubuk.Tag = 0.54; $durum.Text = 'Yerel sınama…'
  $liste.Invalidate(); $cubuk.Invalidate()
  & $kaydet '2-suruyor'
  $son = @('13 denetim: 0 sorun. Yerel zincir çalışıyor.', 'bağlandı: Örnek Muhasebe Ofisi', 'oturum açılınca kendiliğinden başlar, çökerse yeniden başlar', 'servis çalışıyor; tanı: 14 denetim, 0 sorun, 1 uyarı')
  for ($i = 4; $i -lt 8; $i++) { $ADIMLAR[$i].durum = 'tamam'; $ADIMLAR[$i].not = $son[$i - 4] }
  $D.Ofis = 'Örnek Muhasebe Ofisi'
  Sonucu-Goster @{ Basarili = $true; Hata = ''; Rapor = 'x' }
  $liste.Invalidate()
  & $kaydet '3-tamam'
  $form.Close()
  exit 0
}

# -Baslat: panelden inen başlatıcı kodu kendisi verir; pencere açılınca kurulum düğmeye basılmış gibi başlar.
if ($Baslat) { $form.Add_Shown({ if ($kodKutu.Text.Trim() -or $D.Bagliydi) { $dugme.PerformClick() } }) }
[void]$form.ShowDialog()
