@echo off
setlocal
title DENK K.A.O.S. Dijital Personel - Kurulum
chcp 65001 >nul
rem Kurulumu baslatir. Yonetici olarak calistirmayin: gereken yerde Windows kendisi onay ister.
rem Betik dosya olarak degil metin olarak calistirilir; boylece "betik calistirma ilkesi" (ExecutionPolicy) engel olmaz.
if not exist "%~dp0kurulum.ps1" goto :eksik
if not exist "%~dp0surum.json" goto :eksik
if not exist "%~dp0dosyalar\" goto :eksik
set "KAOS_PAKET=%~dp0"
rem PowerShell 7 penceresinden baslatilirsa devralinan modul yolu Windows PowerShell'i bozar; temiz baslat.
set "PSModulePath="
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create([IO.File]::ReadAllText((Join-Path $env:KAOS_PAKET 'kurulum.ps1'), [Text.Encoding]::UTF8))) %*"
set "SONUC=%ERRORLEVEL%"
if "%SONUC%"=="0" exit /b 0
if "%SONUC%"=="1" exit /b 1
if "%SONUC%"=="2" exit /b 2
echo.
echo   Kurulum beklenmedik biçimde kapandı (kod %SONUC%).
echo   Bu pencerenin fotoğrafını çekip hizmet sağlayıcınıza gönderin.
echo.
pause
exit /b %SONUC%

:eksik
echo.
echo   Kurulum dosyaları eksik.
echo.
echo   Bu dosyayı zip'in içinden açtıysanız: önce zip dosyasına sağ tıklayıp
echo   "Tümünü ayıkla" deyin, sonra açılan klasördeki KUR dosyasına çift tıklayın.
echo.
pause
exit /b 2
