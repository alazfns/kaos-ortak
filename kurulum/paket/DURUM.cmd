@echo off
setlocal
title DENK K.A.O.S. Dijital Personel - Durum
chcp 65001 >nul
rem Hicbir seyi degistirmez: kurulum tanisini ve is ozetini gosterir.
set "PY=%ProgramData%\KAOS\python\python.exe"
if not exist "%PY%" ( echo. & echo   Program bu bilgisayarda kurulu değil. & echo. & pause & exit /b 2 )
"%PY%" -X utf8 -m kaos_ofis tani
echo.
"%PY%" -X utf8 -m kaos_ofis durum
echo.
pause
