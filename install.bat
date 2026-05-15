@echo off
chcp 65001 > nul
title Face Recognition — Installer

echo.
echo  Запуск інсталятора...
echo.

:: Перевіряємо чи є права адміністратора (потрібно для деяких pip пакетів)
net session > nul 2>&1
if %errorlevel% neq 0 (
    echo  Запуск від імені адміністратора...
    powershell -Command "Start-Process '%~f0' -Verb RunAs"
    exit /b
)

:: Запускаємо PowerShell скрипт
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"

if %errorlevel% neq 0 (
    echo.
    echo  Помилка під час встановлення!
    pause
)
