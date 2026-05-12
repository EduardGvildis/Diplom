@echo off
REM Wrapper to run the PowerShell launcher with execution bypass (hidden)
cd /d "%~dp0"
powershell -WindowStyle Hidden -ExecutionPolicy Bypass -File "%~dp0scripts\start_server_and_open.ps1"
