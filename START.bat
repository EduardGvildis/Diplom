@echo off
chcp 65001 > nul
title Face App
cd /d "%~dp0"
echo.
echo  +------------------------------------+
echo  |           Face App                 |
echo  +------------------------------------+
echo.
echo  Starting server...
call venv310\Scripts\activate
start /b python flask_app.py
echo  Server started!
echo.
timeout /t 3 /nobreak > nul
start http://127.0.0.1:5000
echo  Browser: http://127.0.0.1:5000
echo.
echo  Ctrl+C to stop.
echo.
pause
