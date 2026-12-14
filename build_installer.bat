@echo off
rem Costruisce l'installer Windows: dist\Feuerbach-Setup-<versione>.exe
rem La versione si legge dal file VERSION: aggiornarlo prima di ogni nuova release.
setlocal
cd /d "%~dp0"

set /p VERSION=<VERSION
if "%VERSION%"=="" (
    echo File VERSION mancante o vuoto.
    exit /b 1
)
echo Versione: %VERSION%

if exist "venv\Scripts\python.exe" (
    set PYTHON=venv\Scripts\python.exe
) else (
    set PYTHON=py
)

%PYTHON% -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller non trovato. Installarlo con:  %PYTHON% -m pip install pyinstaller
    exit /b 1
)

rem Le dipendenze devono esserci tutte, altrimenti l'eseguibile nascerebbe senza (es. l'esportazione PDF).
%PYTHON% -c "import fastapi, uvicorn, sqlalchemy, jinja2, python_multipart, itsdangerous, fpdf, cryptography" >nul 2>&1
if errorlevel 1 (
    echo Mancano alcune librerie. Installarle con:  %PYTHON% -m pip install -r requirements.txt
    exit /b 1
)

set ISCC=
if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe
if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe
if "%ISCC%"=="" (
    echo Inno Setup 6 non trovato. Installarlo con:  winget install JRSoftware.InnoSetup
    exit /b 1
)

echo [1/3] Creazione dell'eseguibile con PyInstaller...
%PYTHON% -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\Feuerbach.spec
if errorlevel 1 exit /b 1

echo [2/3] Licenze dei componenti inclusi (LICENZE-TERZE-PARTI.txt)...
%PYTHON% packaging\licenze.py
if errorlevel 1 exit /b 1

echo [3/3] Creazione dell'installer con Inno Setup...
"%ISCC%" /Q /DAppVersion=%VERSION% packaging\Feuerbach.iss
if errorlevel 1 exit /b 1

echo.
echo Installer pronto: dist\Feuerbach-Setup-%VERSION%.exe
