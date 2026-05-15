@echo off
chcp 65001 > /dev/null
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

timeout /t 5 /nobreak > /dev/null

echo  Відкриваємо браузер...

:: Пробуємо Chrome
start "" "chrome.exe" "http://127.0.0.1:5000" 2>/dev/null
if not errorlevel 1 goto :running

:: Пробуємо Edge
start "" "msedge.exe" "http://127.0.0.1:5000" 2>/dev/null
if not errorlevel 1 goto :running

:: Пробуємо Firefox
start "" "firefox.exe" "http://127.0.0.1:5000" 2>/dev/null
if not errorlevel 1 goto :running

:: Останній варіант - через explorer
explorer "http://127.0.0.1:5000"

:running
echo.
echo  Face App працює: http://127.0.0.1:5000
echo  Якщо браузер не відкрився - введіть вручну: http://127.0.0.1:5000
echo.
echo  Не закривайте це вікно!
echo  Натисніть будь-яку клавішу щоб ЗУПИНИТИ сервер.
echo.
pause > /dev/null
taskkill /f /im python.exe > /dev/null 2>&1
echo  Сервер зупинено.
