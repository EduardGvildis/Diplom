#Requires -Version 5.1
<#
.SYNOPSIS
    Р†РЅСЃС‚Р°Р»СЏС‚РѕСЂ СЃРёСЃС‚РµРјРё РєРѕРЅС‚СЂРѕР»СЋ РґРѕСЃС‚СѓРїСѓ Р· СЂРѕР·РїС–Р·РЅР°РІР°РЅРЅСЏРј РѕР±Р»РёС‡.
.DESCRIPTION
    Р’СЃС‚Р°РЅРѕРІР»СЋС” РІСЃС– Р·Р°Р»РµР¶РЅРѕСЃС‚С–, СЃС‚РІРѕСЂСЋС” РєРѕРЅС„С–РіСѓСЂР°С†С–СЋ С‚Р° СЏСЂР»РёРє РЅР° СЂРѕР±РѕС‡РѕРјСѓ СЃС‚РѕР»С–.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# в”Ђв”Ђ РљРѕР»СЊРѕСЂРё С‚Р° СѓС‚РёР»С–С‚Рё в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

function Write-Header {
    Clear-Host
    Write-Host ""
    Write-Host "  в•”в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•—" -ForegroundColor Cyan
    Write-Host "  в•‘              Face App вЂ” Installer                    в•‘" -ForegroundColor Cyan
    Write-Host "  в•‘                     v1.0.0                           в•‘" -ForegroundColor Cyan
    Write-Host "  в•љв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ќ" -ForegroundColor Cyan
    Write-Host ""
}

function Write-Step {
    param([int]$Num, [string]$Text)
    Write-Host "  [$Num/6] $Text" -ForegroundColor Yellow
}

function Write-OK   { param([string]$Text); Write-Host "         вњ“ $Text" -ForegroundColor Green }
function Write-Fail { param([string]$Text); Write-Host "         вњ— $Text" -ForegroundColor Red }
function Write-Info { param([string]$Text); Write-Host "         в†’ $Text" -ForegroundColor Gray }

function Pause-OnError {
    param([string]$Message)
    Write-Host ""
    Write-Fail $Message
    Write-Host ""
    Write-Host "  РќР°С‚РёСЃРЅС–С‚СЊ Enter РґР»СЏ РІРёС…РѕРґСѓ..." -ForegroundColor DarkGray
    Read-Host | Out-Null
    exit 1
}

# в”Ђв”Ђ РЁР»СЏС… РґРѕ РїСЂРѕС”РєС‚Сѓ в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

$PROJECT_DIR = $PSScriptRoot
$VENV_DIR    = Join-Path $PROJECT_DIR "venv310"
$PYTHON_EXE  = Join-Path $VENV_DIR "Scripts\python.exe"
$PIP_EXE     = Join-Path $VENV_DIR "Scripts\pip.exe"
$REQ_FILE    = Join-Path $PROJECT_DIR "requirements.txt"
$CONFIG_FILE = Join-Path $PROJECT_DIR "config.yaml"

Write-Header

# в”Ђв”Ђ РљСЂРѕРє 1: РџРµСЂРµРІС–СЂРєР° Python в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Step 1 "РџРµСЂРµРІС–СЂРєР° Python 3.10+..."

$pythonCmd = $null
foreach ($cmd in @('python', 'python3', 'py')) {
    try {
        $ver = & $cmd --version 2>&1
        if ($ver -match 'Python (\d+)\.(\d+)') {
            $major = [int]$Matches[1]
            $minor = [int]$Matches[2]
            if ($major -eq 3 -and $minor -ge 10) {
                $pythonCmd = $cmd
                Write-OK "Р—РЅР°Р№РґРµРЅРѕ $ver"
                break
            }
        }
    } catch { }
}

if (-not $pythonCmd) {
    Write-Fail "Python 3.10+ РЅРµ Р·РЅР°Р№РґРµРЅРѕ!"
    Write-Host ""
    Write-Host "  Р—Р°РІР°РЅС‚Р°Р¶С‚Рµ Python 3.10 Р°Р±Рѕ РЅРѕРІС–С€РёР№ Р·:" -ForegroundColor White
    Write-Host "  https://www.python.org/downloads/" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Р’Р°Р¶Р»РёРІРѕ: РїСЂРё РІСЃС‚Р°РЅРѕРІР»РµРЅРЅС– РїРѕСЃС‚Р°РІС‚Рµ РіР°Р»РѕС‡РєСѓ" -ForegroundColor White
    Write-Host "  'Add Python to PATH'" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  РќР°С‚РёСЃРЅС–С‚СЊ Enter РґР»СЏ РІРёС…РѕРґСѓ..." -ForegroundColor DarkGray
    Read-Host | Out-Null
    exit 1
}

# в”Ђв”Ђ РљСЂРѕРє 2: РЎС‚РІРѕСЂРµРЅРЅСЏ РІС–СЂС‚СѓР°Р»СЊРЅРѕРіРѕ СЃРµСЂРµРґРѕРІРёС‰Р° в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Step 2 "РЎС‚РІРѕСЂРµРЅРЅСЏ РІС–СЂС‚СѓР°Р»СЊРЅРѕРіРѕ СЃРµСЂРµРґРѕРІРёС‰Р°..."

if (Test-Path $VENV_DIR) {
    Write-Info "Venv РІР¶Рµ С–СЃРЅСѓС”, РїСЂРѕРїСѓСЃРєР°С”РјРѕ СЃС‚РІРѕСЂРµРЅРЅСЏ"
} else {
    try {
        & $pythonCmd -m venv $VENV_DIR | Out-Null
        Write-OK "Venv СЃС‚РІРѕСЂРµРЅРѕ: $VENV_DIR"
    } catch {
        Pause-OnError "РќРµ РІРґР°Р»РѕСЃСЏ СЃС‚РІРѕСЂРёС‚Рё venv: $_"
    }
}

# в”Ђв”Ђ РљСЂРѕРє 3: РћРЅРѕРІР»РµРЅРЅСЏ pip С‚Р° РІСЃС‚Р°РЅРѕРІР»РµРЅРЅСЏ Р·Р°Р»РµР¶РЅРѕСЃС‚РµР№ в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Step 3 "Р’СЃС‚Р°РЅРѕРІР»РµРЅРЅСЏ Р·Р°Р»РµР¶РЅРѕСЃС‚РµР№ (РјРѕР¶Рµ Р·Р°Р№РЅСЏС‚Рё 5-15 С…РІРёР»РёРЅ)..."
Write-Info "Р’СЃС‚Р°РЅРѕРІР»СЋСЋС‚СЊСЃСЏ: Flask, YOLOv8, DeepFace, OpenCV, Cloudinary..."
Write-Host ""

try {
    # Upgrade pip silently
    & $PYTHON_EXE -m pip install --upgrade pip --quiet

    # Install requirements with progress
    $packages = Get-Content $REQ_FILE | Where-Object { $_ -notmatch '^\s*#' -and $_.Trim() -ne '' }
    $total = $packages.Count
    $i = 0

    foreach ($pkg in $packages) {
        $i++
        $name = ($pkg -split '[=<>!]')[0].Trim()
        Write-Host "         [$i/$total] Р’СЃС‚Р°РЅРѕРІР»РµРЅРЅСЏ $name..." -ForegroundColor DarkCyan -NoNewline
        & $PIP_EXE install $pkg --quiet 2>&1 | Out-Null
        Write-Host " вњ“" -ForegroundColor Green
    }

    Write-OK "Р’СЃС– Р·Р°Р»РµР¶РЅРѕСЃС‚С– РІСЃС‚Р°РЅРѕРІР»РµРЅРѕ"
} catch {
    Pause-OnError "РџРѕРјРёР»РєР° РІСЃС‚Р°РЅРѕРІР»РµРЅРЅСЏ: $_"
}

# в”Ђв”Ђ РљСЂРѕРє 4: РЎС‚РІРѕСЂРµРЅРЅСЏ config.yaml в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Step 4 "РќР°Р»Р°С€С‚СѓРІР°РЅРЅСЏ РєРѕРЅС„С–РіСѓСЂР°С†С–С—..."

if (Test-Path $CONFIG_FILE) {
    Write-Info "config.yaml РІР¶Рµ С–СЃРЅСѓС”, РїСЂРѕРїСѓСЃРєР°С”РјРѕ"
} else {
    $configContent = @"
flask:
  secret_key: ""

auth:
  username: admin
  password_hash: ""

camera:
  index: 0
  width: 640
  height: 360
  fps: 30
  codec: AUTO
  warm_frames: 10

recognition:
  similarity_threshold: 0.45
  stabilize_frames: 6

embedding:
  model_name: ArcFace
  detector_backend: opencv

paths:
  faces_dir: faces
  log_file: log.txt
  embeddings_file: embeddings.npz
  yolo_model: yolov8n.pt

notifications:
  webhook_url: ""

security:
  blacklist: []

cloudinary:
  cloud_name: ""
  api_key: ""
  api_secret: ""
"@
    $configContent | Out-File -FilePath $CONFIG_FILE -Encoding UTF8
    Write-OK "config.yaml СЃС‚РІРѕСЂРµРЅРѕ"
}

# РЎС‚РІРѕСЂСЋС”РјРѕ РїР°РїРєСѓ faces СЏРєС‰Рѕ РЅРµРјР°С”
$facesDir = Join-Path $PROJECT_DIR "faces"
if (-not (Test-Path $facesDir)) {
    New-Item -ItemType Directory -Path $facesDir | Out-Null
    Write-OK "РџР°РїРєСѓ faces/ СЃС‚РІРѕСЂРµРЅРѕ"
}

# РЎС‚РІРѕСЂСЋС”РјРѕ РїР°РїРєСѓ static/stream СЏРєС‰Рѕ РЅРµРјР°С”
$streamDir = Join-Path $PROJECT_DIR "static\stream"
if (-not (Test-Path $streamDir)) {
    New-Item -ItemType Directory -Path $streamDir -Force | Out-Null
}

# в”Ђв”Ђ РљСЂРѕРє 5: РЎС‚РІРѕСЂРµРЅРЅСЏ С„Р°Р№Р»Сѓ Р·Р°РїСѓСЃРєСѓ в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Step 5 "РЎС‚РІРѕСЂРµРЅРЅСЏ С„Р°Р№Р»Сѓ Р·Р°РїСѓСЃРєСѓ..."

$launcherPath = Join-Path $PROJECT_DIR "START.bat"
$launcherContent = @"
@echo off
chcp 65001 > nul
title Face App
cd /d "%~dp0"
echo.
echo  в•”в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•—
echo  в•‘              Face App                    в•‘
echo  в•љв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ќ
echo.
echo  Р—Р°РїСѓСЃРє СЃРµСЂРІРµСЂР°...
call venv310\Scripts\activate
start /b python flask_app.py
echo  РЎРµСЂРІРµСЂ Р·Р°РїСѓС‰РµРЅРѕ!
echo.
timeout /t 3 /nobreak > nul
start http://127.0.0.1:5000
echo  Р‘СЂР°СѓР·РµСЂ РІС–РґРєСЂРёС‚Рѕ: http://127.0.0.1:5000
echo.
echo  РќР°С‚РёСЃРЅС–С‚СЊ Ctrl+C С‰РѕР± Р·СѓРїРёРЅРёС‚Рё СЃРµСЂРІРµСЂ.
echo.
pause
"@
$launcherContent | Out-File -FilePath $launcherPath -Encoding ASCII
Write-OK "START.bat СЃС‚РІРѕСЂРµРЅРѕ"

# в”Ђв”Ђ РљСЂРѕРє 6: РЇСЂР»РёРє РЅР° СЂРѕР±РѕС‡РѕРјСѓ СЃС‚РѕР»С– в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Step 6 "РЎС‚РІРѕСЂРµРЅРЅСЏ СЏСЂР»РёРєР° РЅР° СЂРѕР±РѕС‡РѕРјСѓ СЃС‚РѕР»С–..."

try {
    $desktopPath = [Environment]::GetFolderPath('Desktop')
    $shortcutPath = Join-Path $desktopPath "Face App.lnk"
    $iconPath = Join-Path $PROJECT_DIR "static\img\face_icon.png"

    $wsh = New-Object -ComObject WScript.Shell
    $shortcut = $wsh.CreateShortcut($shortcutPath)
    $shortcut.TargetPath  = $launcherPath
    $shortcut.WorkingDirectory = $PROJECT_DIR
    $shortcut.Description = "Face App"
    $shortcut.WindowStyle = 1
    if (Test-Path $iconPath) {
        $shortcut.IconLocation = Join-Path $PROJECT_DIR "assets\img\video_logo.ico"
    }
    $shortcut.Save()
    Write-OK "РЇСЂР»РёРє СЃС‚РІРѕСЂРµРЅРѕ РЅР° СЂРѕР±РѕС‡РѕРјСѓ СЃС‚РѕР»С–"
} catch {
    Write-Info "РќРµ РІРґР°Р»РѕСЃСЏ СЃС‚РІРѕСЂРёС‚Рё СЏСЂР»РёРє (РЅРµ РєСЂРёС‚РёС‡РЅРѕ): $_"
}

# в”Ђв”Ђ Р¤С–РЅР°Р» в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ

Write-Host ""
Write-Host "  в•”в•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•—" -ForegroundColor Green
Write-Host "  в•‘           Р’СЃС‚Р°РЅРѕРІР»РµРЅРЅСЏ Р·Р°РІРµСЂС€РµРЅРѕ СѓСЃРїС–С€РЅРѕ!            в•‘" -ForegroundColor Green
Write-Host "  в•љв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ђв•ќ" -ForegroundColor Green
Write-Host ""
Write-Host "  РЇРє Р·Р°РїСѓСЃС‚РёС‚Рё СЃРёСЃС‚РµРјСѓ:" -ForegroundColor White
Write-Host "  вЂў Р”РІС–С‡С– РєР»С–РєРЅС–С‚СЊ 'Face App' РЅР° СЂРѕР±РѕС‡РѕРјСѓ СЃС‚РѕР»С–" -ForegroundColor Cyan
Write-Host "  вЂў РђР±Рѕ Р·Р°РїСѓСЃС‚С–С‚СЊ START.bat Сѓ РїР°РїС†С– РїСЂРѕС”РєС‚Сѓ" -ForegroundColor Cyan
Write-Host ""
Write-Host "  РџС–СЃР»СЏ Р·Р°РїСѓСЃРєСѓ РІС–РґРєСЂРёР№С‚Рµ Р±СЂР°СѓР·РµСЂ:" -ForegroundColor White
Write-Host "  http://127.0.0.1:5000" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Р›РѕРіС–РЅ: admin   РџР°СЂРѕР»СЊ: РІСЃС‚Р°РЅРѕРІС–С‚СЊ РїСЂРё РїРµСЂС€РѕРјСѓ РІС…РѕРґС–" -ForegroundColor DarkGray
Write-Host ""

$openNow = Read-Host "  Р—Р°РїСѓСЃС‚РёС‚Рё СЃРёСЃС‚РµРјСѓ Р·Р°СЂР°Р·? (y/n)"
if ($openNow -eq 'y' -or $openNow -eq 'Y' -or $openNow -eq 'С‚' -or $openNow -eq 'Рў') {
    Start-Process $launcherPath
}
