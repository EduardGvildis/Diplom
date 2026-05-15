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
echo  Будь ласка зачекайте 5 секунд...
echo.

rem Спочатку запускаємо сервер у фоні
start /b "" "venv310\Scripts\python.exe" flask_app.py

rem Чекаємо поки сервер стартує
timeout /t 5 /nobreak > nul

echo  Сервер запущено!
echo  Відкриваємо браузер...
start "" "http://127.0.0.1:5000"

echo.
echo  Face App працює на http://127.0.0.1:5000
echo  Не закривайте це вікно!
echo  Натисніть будь-яку клавішу щоб ЗУПИНИТИ сервер.
echo.
pause > nul

taskkill /f /fi "WINDOWTITLE eq Face App" /im python.exe > /dev/null 2>&1
echo  Сервер зупинено.
timeout /t 2 /nobreak > nul
