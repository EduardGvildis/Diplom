#Requires -Version 5.1
<#
.SYNOPSIS
    Інсталятор системи контролю доступу з розпізнаванням облич.
.DESCRIPTION
    Встановлює всі залежності, створює конфігурацію та ярлик на робочому столі.
#>

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# ── Кольори та утиліти ────────────────────────────────────────────────────────

function Write-Header {
    Clear-Host
    Write-Host ""
    Write-Host "  ╔══════════════════════════════════════════════════════╗" -ForegroundColor Cyan
    Write-Host "  ║      Face Recognition Access Control — Installer     ║" -ForegroundColor Cyan
    Write-Host "  ║                     v1.0.0                           ║" -ForegroundColor Cyan
    Write-Host "  ╚══════════════════════════════════════════════════════╝" -ForegroundColor Cyan
    Write-Host ""
}

function Write-Step {
    param([int]$Num, [string]$Text)
    Write-Host "  [$Num/6] $Text" -ForegroundColor Yellow
}

function Write-OK   { param([string]$Text); Write-Host "         ✓ $Text" -ForegroundColor Green }
function Write-Fail { param([string]$Text); Write-Host "         ✗ $Text" -ForegroundColor Red }
function Write-Info { param([string]$Text); Write-Host "         → $Text" -ForegroundColor Gray }

function Pause-OnError {
    param([string]$Message)
    Write-Host ""
    Write-Fail $Message
    Write-Host ""
    Write-Host "  Натисніть Enter для виходу..." -ForegroundColor DarkGray
    Read-Host | Out-Null
    exit 1
}

# ── Шлях до проєкту ──────────────────────────────────────────────────────────

$PROJECT_DIR = $PSScriptRoot
$VENV_DIR    = Join-Path $PROJECT_DIR "venv310"
$PYTHON_EXE  = Join-Path $VENV_DIR "Scripts\python.exe"
$PIP_EXE     = Join-Path $VENV_DIR "Scripts\pip.exe"
$REQ_FILE    = Join-Path $PROJECT_DIR "requirements.txt"
$CONFIG_FILE = Join-Path $PROJECT_DIR "config.yaml"

Write-Header

# ── Крок 1: Перевірка Python ──────────────────────────────────────────────────

Write-Step 1 "Перевірка Python 3.10+..."

$pythonCmd = $null
foreach ($cmd in @('python', 'python3', 'py')) {
    try {
        $ver = & $cmd --version 2>&1
        if ($ver -match 'Python (\d+)\.(\d+)') {
            $major = [int]$Matches[1]
            $minor = [int]$Matches[2]
            if ($major -eq 3 -and $minor -ge 10) {
                $pythonCmd = $cmd
                Write-OK "Знайдено $ver"
                break
            }
        }
    } catch { }
}

if (-not $pythonCmd) {
    Write-Fail "Python 3.10+ не знайдено!"
    Write-Host ""
    Write-Host "  Завантажте Python 3.10 або новіший з:" -ForegroundColor White
    Write-Host "  https://www.python.org/downloads/" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Важливо: при встановленні поставте галочку" -ForegroundColor White
    Write-Host "  'Add Python to PATH'" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "  Натисніть Enter для виходу..." -ForegroundColor DarkGray
    Read-Host | Out-Null
    exit 1
}

# ── Крок 2: Створення віртуального середовища ─────────────────────────────────

Write-Step 2 "Створення віртуального середовища..."

if (Test-Path $VENV_DIR) {
    Write-Info "Venv вже існує, пропускаємо створення"
} else {
    try {
        & $pythonCmd -m venv $VENV_DIR | Out-Null
        Write-OK "Venv створено: $VENV_DIR"
    } catch {
        Pause-OnError "Не вдалося створити venv: $_"
    }
}

# ── Крок 3: Оновлення pip та встановлення залежностей ────────────────────────

Write-Step 3 "Встановлення залежностей (може зайняти 5-15 хвилин)..."
Write-Info "Встановлюються: Flask, YOLOv8, DeepFace, OpenCV, Cloudinary..."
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
        Write-Host "         [$i/$total] Встановлення $name..." -ForegroundColor DarkCyan -NoNewline
        & $PIP_EXE install $pkg --quiet 2>&1 | Out-Null
        Write-Host " ✓" -ForegroundColor Green
    }

    Write-OK "Всі залежності встановлено"
} catch {
    Pause-OnError "Помилка встановлення: $_"
}

# ── Крок 4: Створення config.yaml ─────────────────────────────────────────────

Write-Step 4 "Налаштування конфігурації..."

if (Test-Path $CONFIG_FILE) {
    Write-Info "config.yaml вже існує, пропускаємо"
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
    Write-OK "config.yaml створено"
}

# Створюємо папку faces якщо немає
$facesDir = Join-Path $PROJECT_DIR "faces"
if (-not (Test-Path $facesDir)) {
    New-Item -ItemType Directory -Path $facesDir | Out-Null
    Write-OK "Папку faces/ створено"
}

# Створюємо папку static/stream якщо немає
$streamDir = Join-Path $PROJECT_DIR "static\stream"
if (-not (Test-Path $streamDir)) {
    New-Item -ItemType Directory -Path $streamDir -Force | Out-Null
}

# ── Крок 5: Створення файлу запуску ──────────────────────────────────────────

Write-Step 5 "Створення файлу запуску..."

$launcherPath = Join-Path $PROJECT_DIR "START.bat"
$launcherContent = @"
@echo off
chcp 65001 > nul
title Face Recognition — Access Control System
cd /d "%~dp0"
echo.
echo  ╔══════════════════════════════════════════╗
echo  ║   Face Recognition Access Control        ║
echo  ╚══════════════════════════════════════════╝
echo.
echo  Запуск сервера...
call venv310\Scripts\activate
start /b python flask_app.py
echo  Сервер запущено!
echo.
timeout /t 3 /nobreak > nul
start http://127.0.0.1:5000
echo  Браузер відкрито: http://127.0.0.1:5000
echo.
echo  Натисніть Ctrl+C щоб зупинити сервер.
echo.
pause
"@
$launcherContent | Out-File -FilePath $launcherPath -Encoding ASCII
Write-OK "START.bat створено"

# ── Крок 6: Ярлик на робочому столі ──────────────────────────────────────────

Write-Step 6 "Створення ярлика на робочому столі..."

try {
    $desktopPath = [Environment]::GetFolderPath('Desktop')
    $shortcutPath = Join-Path $desktopPath "Face Recognition.lnk"
    $iconPath = Join-Path $PROJECT_DIR "static\img\face_icon.png"

    $wsh = New-Object -ComObject WScript.Shell
    $shortcut = $wsh.CreateShortcut($shortcutPath)
    $shortcut.TargetPath  = $launcherPath
    $shortcut.WorkingDirectory = $PROJECT_DIR
    $shortcut.Description = "Face Recognition Access Control System"
    $shortcut.WindowStyle = 1
    if (Test-Path $iconPath) {
        $shortcut.IconLocation = Join-Path $PROJECT_DIR "assets\img\video_logo.ico"
    }
    $shortcut.Save()
    Write-OK "Ярлик створено на робочому столі"
} catch {
    Write-Info "Не вдалося створити ярлик (не критично): $_"
}

# ── Фінал ─────────────────────────────────────────────────────────────────────

Write-Host ""
Write-Host "  ╔══════════════════════════════════════════════════════╗" -ForegroundColor Green
Write-Host "  ║           Встановлення завершено успішно!            ║" -ForegroundColor Green
Write-Host "  ╚══════════════════════════════════════════════════════╝" -ForegroundColor Green
Write-Host ""
Write-Host "  Як запустити систему:" -ForegroundColor White
Write-Host "  • Двічі клікніть 'Face Recognition' на робочому столі" -ForegroundColor Cyan
Write-Host "  • Або запустіть START.bat у папці проєкту" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Після запуску відкрийте браузер:" -ForegroundColor White
Write-Host "  http://127.0.0.1:5000" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Логін: admin   Пароль: встановіть при першому вході" -ForegroundColor DarkGray
Write-Host ""

$openNow = Read-Host "  Запустити систему зараз? (y/n)"
if ($openNow -eq 'y' -or $openNow -eq 'Y' -or $openNow -eq 'т' -or $openNow -eq 'Т') {
    Start-Process $launcherPath
}
