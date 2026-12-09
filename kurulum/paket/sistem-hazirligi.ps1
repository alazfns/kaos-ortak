# DENK K.A.O.S. Dijital Personel - yonetici yetkisi isteyen sistem hazirligi.
# kurulum.ps1 bu betigi Windows onayiyla (UAC) yukseltilmis olarak calistirir; elle calistirilmaz.
# Yaptiklari (hepsi yalniz KAOS klasoru ve bu programin kendi Python'u icin):
#   1. Klasor izinleri: kurulumu yapan kullaniciya KAOS klasorunde degistirme izni (onceki yonetici kurulumunun kalintisi dahil)
#   2. Guvenlik duvari: programin Python'una DISARI dogru baglanti izni (iceri dogru port acilmaz)
#   3. Otomatik baslatma (-GorevAdi): kullanicinin oturumu acilinca calisan zamanlanmis gorev (Session 0 degil, masaustu oturumu)
#   4. Uyku (-UykuyuKapat): prizdeyken uykuya ve hazirda bekletmeye gecmez; ekran kapanma suresine dokunulmaz
#   5. Windows Guvenligi istisnasi (-DefenderIstisnasi): KAOS klasoru taramadan haric tutulur
# Her adimin sonucu -SonucDosyasi'na JSON olarak yazilir; bir adimin basarisizligi digerlerini durdurmaz.
param(
  [Parameter(Mandatory = $true)][string]$Kok,
  [Parameter(Mandatory = $true)][string]$Sahip,
  [Parameter(Mandatory = $true)][string]$SonucDosyasi,
  [string]$GorevAdi = '',
  [string]$GorevProgrami = '',
  [string]$GorevArgumani = '',
  [string]$GorevDizini = '',
  [switch]$UykuyuKapat,
  [switch]$DefenderIstisnasi
)

$ErrorActionPreference = 'Stop'
$KURAL = 'DENK KAOS Dijital Personel'
$sonuc = New-Object Collections.Generic.List[object]
function Kayit($ad, $hal, $aciklama) { $sonuc.Add([pscustomobject]@{ ad = $ad; hal = $hal; aciklama = $aciklama }) }

if ($Sahip -notmatch '^S-1-[0-9-]+$') { Kayit 'Klasör izinleri' 'yapilamadi' 'kullanıcı kimliği geçersiz' }
else {
  try {
    New-Item -ItemType Directory -Force -Path $Kok | Out-Null
    & icacls $Kok /grant ('*' + $Sahip + ':(OI)(CI)M') /T /C /Q | Out-Null
    if ($LASTEXITCODE -ne 0) { throw ('icacls çıkış kodu ' + $LASTEXITCODE) }
    Kayit 'Klasör izinleri' 'tamam' ($Kok + ' klasöründe kurulumu yapan kullanıcıya değiştirme izni verildi')
  } catch { Kayit 'Klasör izinleri' 'yapilamadi' $_.Exception.Message }
}

try {
  Get-NetFirewallRule -DisplayName ($KURAL + '*') -ErrorAction SilentlyContinue | Where-Object { $_.Description -like ('*' + $Kok + '*') } | Remove-NetFirewallRule
  foreach ($exe in 'python.exe', 'pythonw.exe') {
    New-NetFirewallRule -DisplayName ($KURAL + ' (' + $exe + ')') -Description ('Dijital personelin merkeze dışarı doğru bağlantısı. Kurulum: ' + $Kok) `
      -Direction Outbound -Action Allow -Program (Join-Path $Kok ('python\' + $exe)) -Profile Any | Out-Null
  }
  Kayit 'Güvenlik duvarı' 'tamam' 'programın dışarı doğru bağlantısına izin verildi; içeri doğru port açılmadı'
} catch { Kayit 'Güvenlik duvarı' 'yapilamadi' $_.Exception.Message }

if ($GorevAdi -and $GorevProgrami) {
  try {
    $kim = (New-Object Security.Principal.SecurityIdentifier $Sahip).Translate([Security.Principal.NTAccount]).Value
    $eylem = New-ScheduledTaskAction -Execute $GorevProgrami -Argument $GorevArgumani -WorkingDirectory $GorevDizini
    $tetik = New-ScheduledTaskTrigger -AtLogOn -User $kim
    $kisi = New-ScheduledTaskPrincipal -UserId $kim -LogonType Interactive -RunLevel Limited
    $ayar = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -MultipleInstances IgnoreNew
    Register-ScheduledTask -TaskName $GorevAdi -Action $eylem -Trigger $tetik -Principal $kisi -Settings $ayar -Description 'DENK K.A.O.S. Dijital Personel: oturum açılınca arka planda başlar.' -Force -ErrorAction Stop | Out-Null
    Kayit 'Otomatik başlatma' 'tamam' ($kim + ' oturum açınca kullanıcının kendi masaüstü oturumunda başlar; yönetici yetkisiyle çalışmaz')
  } catch { Kayit 'Otomatik başlatma' 'yapilamadi' $_.Exception.Message }
}

if ($UykuyuKapat) {
  try {
    # Onceki degerler bir kez saklanir (kaldirma geri yukler). powercfg ciktisi dile gore degisir; son iki 0x degeri AC ve DC'dir.
    $kayit = Join-Path $Kok 'kurulum\onceki-ayar.json'
    if (-not (Test-Path -LiteralPath $kayit)) {
      $oku = { param($ayar) $m = [regex]::Matches(((& powercfg /query SCHEME_CURRENT SUB_SLEEP $ayar) -join "`n"), '0x[0-9a-fA-F]{8}'); if ($m.Count -ge 2) { [int]([Convert]::ToInt64($m[$m.Count - 2].Value, 16) / 60) } else { $null } }
      New-Item -ItemType Directory -Force -Path (Split-Path $kayit) | Out-Null
      [IO.File]::WriteAllText($kayit, (ConvertTo-Json @{ uyku_dk = (& $oku 'STANDBYIDLE'); hazirda_dk = (& $oku 'HIBERNATEIDLE') }))
    }
    & powercfg /change standby-timeout-ac 0 | Out-Null
    & powercfg /change hibernate-timeout-ac 0 | Out-Null
    Kayit 'Uyku ayarı' 'tamam' 'prizdeyken uykuya ve hazırda bekletmeye geçmez; ekran ve pil ayarlarına dokunulmadı'
  } catch { Kayit 'Uyku ayarı' 'yapilamadi' $_.Exception.Message }
} else { Kayit 'Uyku ayarı' 'istenmedi' 'bilgisayar uyursa personel de durur' }

if ($DefenderIstisnasi) {
  try {
    Add-MpPreference -ExclusionPath $Kok -ErrorAction Stop
    Kayit 'Windows Güvenliği istisnası' 'tamam' ($Kok + ' taramadan hariç tutuldu')
  } catch { Kayit 'Windows Güvenliği istisnası' 'yapilamadi' $_.Exception.Message }
} else { Kayit 'Windows Güvenliği istisnası' 'istenmedi' 'tarama ayarlarına dokunulmadı' }

[IO.File]::WriteAllText($SonucDosyasi, (ConvertTo-Json -InputObject @($sonuc.ToArray()) -Depth 3), (New-Object Text.UTF8Encoding $false))
