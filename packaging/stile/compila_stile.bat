@echo off
rem Compila lo stile delle pagine in gdm\static\css\tailwind.css (solo sviluppo: serve Node.js).
rem La prima volta scarica Tailwind 3.4.17 in packaging\stile\node_modules (esclusa da git).
cd /d "%~dp0"
if not exist node_modules\tailwindcss (
    call npm install --no-audit --no-fund || exit /b 1
)
call npm run --silent compila || exit /b 1
echo Stile compilato in gdm\static\css\tailwind.css
