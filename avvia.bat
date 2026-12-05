@echo off
title Feuerbach — Server
cd /d "%~dp0"

echo ============================================
echo  Feuerbach -- Server
echo ============================================
echo.

rem Usa il venv locale se esiste, altrimenti il Python di sistema
if exist "venv\Scripts\python.exe" (
    echo Ambiente virtuale rilevato.
    echo.
    set PYTHON=venv\Scripts\python.exe
) else (
    set PYTHON=py
)

echo Questo computer:     http://localhost:8000
echo Altri dispositivi:   https://IP-DEL-COMPUTER:8443  (avviso del certificato da accettare)
echo Premi CTRL+C per fermare.
echo.

%PYTHON% -m gdm.server

echo.
echo Server arrestato.
pause
