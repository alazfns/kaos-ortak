@echo off
setlocal
title KAOS - gelistirici bilgisayari hazirligi
chcp 65001 >nul
set "KAOS_BETIK=%~dp0gelistirici-kurulum.ps1"
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -Command "& ([scriptblock]::Create([IO.File]::ReadAllText($env:KAOS_BETIK, [Text.Encoding]::UTF8))) %*"
echo.
pause
