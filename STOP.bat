@echo off
chcp 65001 > nul
taskkill /F /IM python.exe >nul 2>&1
echo Сервер зупинено.
timeout /t 2 /nobreak > nul
