@echo off
chcp 65001 > nul
title Face App
cd /d "%~dp0"

if not exist "venv310\Scripts\python.exe" (
    echo ПОМИЛКА: запустіть install.bat спочатку
    pause
    exit /b 1
)

echo  Face App запускається...
echo  Зачекайте 5 секунд...
echo.

start /b "" "venv310\Scripts\python.exe" flask_app.py

timeout /t 5 /nobreak > nul

echo  Відкриваємо браузер...
powershell -Command "Start-Process 'http://127.0.0.1:5000'"

echo.
echo  Face App працює: http://127.0.0.1:5000
echo  Не закривайте це вікно!
echo  Натисніть будь-яку клавішу щоб зупинити...
echo.
pause > nul
taskkill /f /im python.exe > /dev/null 2>&1
