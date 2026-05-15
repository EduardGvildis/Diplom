@echo off
chcp 65001 > /dev/null
title Face App
cd /d "%~dp0"

echo.
echo  +------------------------------------+
echo  ^|           Face App                 ^|
echo  +------------------------------------+
echo.

:: Перевіряємо чи існує venv
if not exist "venv310\Scripts\python.exe" (
    echo  ПОМИЛКА: venv не знайдено!
    echo  Запустіть install.bat спочатку.
    echo.
    pause
    exit /b 1
)

:: Зупиняємо старий процес якщо є
taskkill /f /im python.exe >/dev/null 2>&1

echo  Запуск сервера...
start "" /b "venv310\Scripts\python.exe" flask_app.py

echo  Очікування запуску...
timeout /t 4 /nobreak > /dev/null

echo  Відкриття браузера...
start "" "http://127.0.0.1:5000"

echo.
echo  Сервер працює: http://127.0.0.1:5000
echo  Закрийте це вікно щоб ЗУПИНИТИ сервер.
echo.
pause

:: Зупиняємо сервер при закритті вікна
taskkill /f /im python.exe >/dev/null 2>&1
