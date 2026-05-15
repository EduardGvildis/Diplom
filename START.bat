@echo off
chcp 65001 > nul
title Face App
cd /d "%~dp0"

if not exist "venv310\Scripts\python.exe" (
    echo ПОМИЛКА: запустіть install.bat спочатку
    pause
    exit /b 1
)

echo  Face App - запуск...
timeout /t 1 /nobreak > nul
start "" "http://127.0.0.1:5000"
"venv310\Scripts\python.exe" flask_app.py
pause
