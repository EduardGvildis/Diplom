@echo off
chcp 65001 > nul
echo Зупинка сервера...
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":5000"') do (
    taskkill /F /PID %%a >nul 2>&1
)
echo Сервер зупинено.
timeout /t 2 /nobreak > nul