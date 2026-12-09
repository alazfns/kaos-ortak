# DENK K.A.O.S. Dijital Personel - kaldirma.
# Programi, calisma ortamini, otomatik baslatmayi ve kurulumun verdigi Windows izinlerini geri alir.
# Is kayitlari (ofis klasoru) yalniz -VeriyiDeSil ile silinir.
#   kaldir.ps1 [-Sessiz] [-VeriyiDeSil] [-Yoneticisiz] [-Kok <klasor>] [-GorevAdi <ad>]
param(
  [switch]$Sessiz,
  [switch]$VeriyiDeSil,
  [switch]$Yoneticisiz,
  [string]$Kok = '',
  [string]$GorevAdi = 'DENK KAOS Dijital Personel'
)

$ErrorActionPreference = 'Stop'
$URUN = 'DENK K.A.O.S. Dijital Personel'
$KOK = if ($Kok) { $Kok.TrimEnd('\') } else { Join-Path $env:ProgramData 'KAOS' }
$PY = Join-Path $KOK 'python\python.exe'
$OFIS = Join-Path $KOK 'kod\kaos-ortak-main\ofis'
$VERI = Join-Path $KOK 'ofis'
function Yaz($m, $renk = 'Gray') { Write-Host ('  ' + $m) -ForegroundColor $renk }

if (-not $Sessiz) {
  Add-Type -AssemblyName System.Windows.Forms
  $soru = $URUN + ' bu bilgisayardan kaldırılacak.' + "`r`n`r`n" + $(if ($VeriyiDeSil) { 'İŞ KAYITLARI VE OFİS BAĞLANTISI DA SİLİNECEK. Bu geri alınamaz.' } else { 'İş kayıtları ve ofis bağlantısı silinmez; yeniden kurarsanız kaldığı yerden sürer.' }) + "`r`n`r`nDevam edilsin mi?"
  if ([Windows.Forms.MessageBox]::Show($soru, $URUN, 'YesNo', $(if ($VeriyiDeSil) { 'Warning' } else { 'Question' }), 'Button2') -ne 'Yes') { Yaz 'Vazgeçildi; hiçbir şey değişmedi.'; exit 0 }
}

Write-Host ''
Yaz ($URUN + ' kaldırılıyor') 'Cyan'

# 1. servisi duzgunce kapat, kalan sureci sonlandir
if ((Test-Path -LiteralPath $PY) -and (Test-Path -LiteralPath $OFIS)) {
  $env:KAOS_OFIS_DIZIN = $VERI
  try { & $PY -X utf8 -m kaos_ofis kapat --bekle 30 2>$null | Out-Null } catch {}
}
try { Stop-ScheduledTask -TaskName $GorevAdi -ErrorAction SilentlyContinue } catch {}
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" -ErrorAction SilentlyContinue |
  Where-Object { $_.ExecutablePath -like ($KOK + '\python\*') } |
  ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force -ErrorAction Stop } catch {} }
Yaz '[ tamam ] servis durduruldu'

# 2. otomatik baslatma
$gorevKaldi = $false
try {
  if (Get-ScheduledTask -TaskName $GorevAdi -ErrorAction SilentlyContinue) { Unregister-ScheduledTask -TaskName $GorevAdi -Confirm:$false -ErrorAction Stop }
} catch { $gorevKaldi = $true }
$baslangic = [Environment]::GetFolderPath('Startup')
foreach ($k in ($GorevAdi + '.lnk'), 'KAOS Dijital Personel.lnk') { Remove-Item -LiteralPath (Join-Path $baslangic $k) -Force -ErrorAction SilentlyContinue }

# 3. yonetici isteyen geri almalar: guvenlik duvari, Windows Guvenligi istisnasi, uyku ayari, (gerekirse) gorev
$onceki = Join-Path $KOK 'kurulum\onceki-ayar.json'
$t = { param($x) "'" + ([string]$x).Replace("'", "''") + "'" }
$komut = '$ErrorActionPreference = ''SilentlyContinue''; $kok = ' + (& $t $KOK) + '; ' +
  'Get-NetFirewallRule -DisplayName ''DENK KAOS Dijital Personel*'' | Where-Object { $_.Description -like (''*'' + $kok + ''*'') } | Remove-NetFirewallRule; ' +
  'if ((Get-MpPreference).ExclusionPath -contains $kok) { Remove-MpPreference -ExclusionPath $kok }; ' +
  'Unregister-ScheduledTask -TaskName ' + (& $t $GorevAdi) + ' -Confirm:$false; ' +
  '$a = ' + (& $t $onceki) + '; if (Test-Path -LiteralPath $a) { $j = Get-Content -LiteralPath $a -Raw | ConvertFrom-Json; ' +
  'if ($j.uyku_dk -ne $null) { powercfg /change standby-timeout-ac ([int]$j.uyku_dk) }; if ($j.hazirda_dk -ne $null) { powercfg /change hibernate-timeout-ac ([int]$j.hazirda_dk) } }'
$arg = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-EncodedCommand', [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($komut)))
$yonetici = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
$geriAlindi = $false
# Yönetici onayı yalnız gerektiğinde istenir: kurulum onaysız yapıldıysa (güvenlik duvarı kuralı yoksa) geri alınacak her şey
# kullanıcı yetkisiyle yapılır ve Windows'un onay penceresi açılmaz.
$kuralVar = [bool]@(Get-NetFirewallRule -DisplayName 'DENK KAOS Dijital Personel*' -ErrorAction SilentlyContinue | Where-Object { $_.Description -like ('*' + $KOK + '*') }).Count
if (-not $Yoneticisiz) {
  try {
    if ($yonetici -or -not $kuralVar) { & powershell.exe @arg | Out-Null } else { Start-Process -FilePath 'powershell.exe' -ArgumentList ($arg -join ' ') -Verb RunAs -WindowStyle Hidden -Wait }
    $geriAlindi = $true
  } catch {}
}
if ($geriAlindi) { Yaz '[ tamam ] otomatik başlatma, güvenlik duvarı kuralı ve uyku ayarı geri alındı' }
else { Yaz '[ uyarı ] yönetici onayı yok: güvenlik duvarı kuralı ve uyku ayarı geri alınmadı' 'Yellow'; if ($gorevKaldi) { Yaz '[ uyarı ] zamanlanmış görev silinemedi (Görev Zamanlayıcı > DENK KAOS Dijital Personel)' 'Yellow' } }

# 4. program ve calisma ortami
$kalan = @()
foreach ($d in 'python', 'kod') {
  $yol = Join-Path $KOK $d
  for ($n = 0; $n -lt 10 -and (Test-Path -LiteralPath $yol); $n++) { try { Remove-Item -LiteralPath $yol -Recurse -Force -ErrorAction Stop } catch { Start-Sleep -Milliseconds 500 } }
  if (Test-Path -LiteralPath $yol) { $kalan += $yol }
}
if ($kalan.Count) { Yaz ('[ uyarı ] silinemedi (dosya kullanımda): ' + ($kalan -join ', ')) 'Yellow' } else { Yaz '[ tamam ] program ve çalışma ortamı silindi' }

# 5. veri
if ($VeriyiDeSil) {
  try { Remove-Item -LiteralPath $VERI -Recurse -Force -ErrorAction Stop } catch {}
  $yurutucu = Join-Path $env:LOCALAPPDATA 'KAOS'
  if (-not $Kok -and (Test-Path -LiteralPath $yurutucu)) { Remove-Item -LiteralPath $yurutucu -Recurse -Force -ErrorAction SilentlyContinue }
  # Bu betik kurulum klasorunden calisiyor olabilir: kok klasor, betik bittikten sonra silinir.
  Start-Process -FilePath 'cmd.exe' -ArgumentList ('/c ping -n 4 127.0.0.1 >nul & rd /s /q "' + $KOK + '"') -WindowStyle Hidden
  Yaz '[ tamam ] iş kayıtları ve ofis bağlantısı silindi'
  Yaz 'Panelde bu cihazın kimliğini de iptal edin (ofis sayfası > Cihaz).' 'Yellow'
} else {
  Yaz ('İş kayıtları duruyor: ' + $VERI)
}
Write-Host ''
Yaz 'KALDIRMA TAMAM.' 'Green'
exit $(if ($kalan.Count) { 1 } else { 0 })
