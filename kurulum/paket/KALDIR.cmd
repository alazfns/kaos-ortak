@echo off
setlocal
title DENK K.A.O.S. Dijital Personel - Kaldırma
chcp 65001 >nul
set "KAOS_PAKET=%~dp0"
rem PowerShell 7 penceresinden baslatilirsa devralinan modul yolu Windows PowerShell'i bozar; temiz baslat.
set "PSModulePath="
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create([IO.File]::ReadAllText((Join-Path $env:KAOS_PAKET 'kaldir.ps1'), [Text.Encoding]::UTF8))) %*" & pause & exit /b
