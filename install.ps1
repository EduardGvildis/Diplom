#Requires -Version 5.1
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$PROJECT_DIR = $PSScriptRoot
$VENV_DIR    = Join-Path $PROJECT_DIR "venv310"
$PYTHON_EXE  = Join-Path $VENV_DIR "Scripts\python.exe"
$PIP_EXE     = Join-Path $VENV_DIR "Scripts\pip.exe"
$REQ_FILE    = Join-Path $PROJECT_DIR "requirements.txt"
$CONFIG_FILE = Join-Path $PROJECT_DIR "config.yaml"

function Write-Header {
    Clear-Host
    Write-Host ""
    Write-Host "  +--------------------------------------------------+" -ForegroundColor Cyan
    Write-Host "  |          Face App -- Installer  v1.0.0           |" -ForegroundColor Cyan
    Write-Host "  +--------------------------------------------------+" -ForegroundColor Cyan
    Write-Host ""
}
function Write-Step { param([int]$N,[string]$T); Write-Host "  [$N/6] $T" -ForegroundColor Yellow }
function Write-OK   { param([string]$T); Write-Host "        OK  $T" -ForegroundColor Green }
function Write-Info { param([string]$T); Write-Host "        --> $T" -ForegroundColor Gray }
function Write-Err  { param([string]$T); Write-Host "        ERR $T" -ForegroundColor Red }
function Stop-WithError { param([string]$M)
    Write-Host ""; Write-Err $M; Write-Host ""
    Write-Host "  Press Enter to exit..." -ForegroundColor DarkGray
    Read-Host | Out-Null; exit 1
}

Write-Header

# Step 1 - Python
Write-Step 1 "Checking Python 3.10+..."
$pyCmd = $null
foreach ($c in @('python','python3','py')) {
    try {
        $v = & $c --version 2>&1
        if ($v -match 'Python (\d+)\.(\d+)') {
            if ([int]$Matches[1] -eq 3 -and [int]$Matches[2] -ge 10) { $pyCmd=$c; Write-OK "Found: $v"; break }
        }
    } catch {}
}
if (-not $pyCmd) {
    Write-Err "Python 3.10+ not found!"
    Write-Host "  Download: https://www.python.org/downloads/" -ForegroundColor Cyan
    Write-Host "  Check 'Add Python to PATH' during install!" -ForegroundColor Yellow
    Read-Host | Out-Null; exit 1
}

# Step 2 - Venv
Write-Step 2 "Creating virtual environment..."
if (Test-Path $VENV_DIR) { Write-Info "venv exists, skipping" }
else {
    try { & $pyCmd -m venv $VENV_DIR | Out-Null; Write-OK "venv created" }
    catch { Stop-WithError "Failed: $_" }
}

# Step 3 - Packages
Write-Step 3 "Installing packages (5-15 min)..."
Write-Host ""
try {
    & $PYTHON_EXE -m pip install --upgrade pip --quiet
    $pkgs = Get-Content $REQ_FILE | Where-Object { $_ -notmatch '^\s*#' -and $_.Trim() -ne '' }
    $total = $pkgs.Count; $i = 0
    foreach ($pkg in $pkgs) {
        $i++; $name = ($pkg -split '[=<>!]')[0].Trim()
        Write-Host "        [$i/$total] $name..." -ForegroundColor DarkCyan -NoNewline
        & $PIP_EXE install $pkg --quiet 2>&1 | Out-Null
        Write-Host " OK" -ForegroundColor Green
    }
    Write-OK "All packages installed"
} catch { Stop-WithError "Error: $_" }

# Step 4 - Config
Write-Step 4 "Creating config..."
if (Test-Path $CONFIG_FILE) { Write-Info "config.yaml exists, skipping" }
else {
    $nl = [Environment]::NewLine
    $cfg = "flask:${nl}  secret_key: `"`"${nl}${nl}auth:${nl}  username: admin${nl}  password_hash: `"`"${nl}${nl}"
    $cfg += "camera:${nl}  index: 0${nl}  width: 640${nl}  height: 360${nl}  fps: 30${nl}  codec: AUTO${nl}  warm_frames: 10${nl}${nl}"
    $cfg += "recognition:${nl}  similarity_threshold: 0.45${nl}  stabilize_frames: 6${nl}${nl}"
    $cfg += "embedding:${nl}  model_name: ArcFace${nl}  detector_backend: opencv${nl}${nl}"
    $cfg += "paths:${nl}  faces_dir: faces${nl}  log_file: log.txt${nl}  embeddings_file: embeddings.npz${nl}  yolo_model: yolov8n.pt${nl}${nl}"
    $cfg += "notifications:${nl}  webhook_url: `"`"${nl}${nl}security:${nl}  blacklist: []${nl}${nl}"
    $cfg += "cloudinary:${nl}  cloud_name: `"`"${nl}  api_key: `"`"${nl}  api_secret: `"`"${nl}"
    [System.IO.File]::WriteAllText($CONFIG_FILE, $cfg, [System.Text.Encoding]::UTF8)
    Write-OK "config.yaml created"
}
$facesDir = Join-Path $PROJECT_DIR "faces"
if (-not (Test-Path $facesDir)) { New-Item -ItemType Directory -Path $facesDir | Out-Null }
$streamDir = Join-Path $PROJECT_DIR "static\stream"
if (-not (Test-Path $streamDir)) { New-Item -ItemType Directory -Path $streamDir -Force | Out-Null }

# Step 5 - Launcher (VBScript — hidden server + auto browser)
Write-Step 5 "Creating launcher..."
$utf8NoBom = New-Object System.Text.UTF8Encoding $false

$vbsPath = Join-Path $PROJECT_DIR "launcher.vbs"
$vbsLines = [string[]]@(
    "Set oShell = CreateObject(""WScript.Shell"")",
    "Set oFS    = CreateObject(""Scripting.FileSystemObject"")",
    "scriptDir  = oFS.GetParentFolderName(WScript.ScriptFullName)",
    "pythonExe  = scriptDir & ""\venv310\Scripts\python.exe""",
    "appScript  = scriptDir & ""\flask_app.py""",
    "oShell.Run Chr(34) & pythonExe & Chr(34) & "" "" & Chr(34) & appScript & Chr(34), 0, False",
    "WScript.Sleep 3000",
    "Dim url : url = ""http://127.0.0.1:5000""",
    "Dim browsers(3)",
    "browsers(0) = ""chrome.exe""",
    "browsers(1) = ""msedge.exe""",
    "browsers(2) = ""firefox.exe""",
    "browsers(3) = ""iexplore.exe""",
    "Dim i, opened : opened = False",
    "For i = 0 To 3",
    "    On Error Resume Next",
    "    oShell.Run browsers(i) & "" "" & url, 1, False",
    "    If Err.Number = 0 Then opened = True : Exit For",
    "    Err.Clear",
    "Next",
    "On Error GoTo 0",
    "If Not opened Then MsgBox ""Open manually: "" & url, vbInformation, ""Face App"" : End If"
)
[System.IO.File]::WriteAllLines($vbsPath, $vbsLines, $utf8NoBom)
Write-OK "launcher.vbs created"

$stopPath = Join-Path $PROJECT_DIR "STOP.bat"
$stopLines = [string[]]@(
    "@echo off",
    "taskkill /F /IM python.exe >nul 2>&1",
    "echo Server stopped.",
    "timeout /t 2 /nobreak > nul"
)
[System.IO.File]::WriteAllLines($stopPath, $stopLines, $utf8NoBom)
Write-OK "STOP.bat created"

# Step 6 - Shortcut -> launcher.vbs
Write-Step 6 "Creating desktop shortcut..."
try {
    $desktop  = [Environment]::GetFolderPath('Desktop')
    $lnkPath  = Join-Path $desktop "Face App.lnk"
    $iconFile = Join-Path $PROJECT_DIR "assets\img\video_logo.ico"
    $wsh = New-Object -ComObject WScript.Shell
    $lnk = $wsh.CreateShortcut($lnkPath)
    $lnk.TargetPath       = "wscript.exe"
    $lnk.Arguments        = "`"$vbsPath`""
    $lnk.WorkingDirectory = $PROJECT_DIR
    $lnk.Description      = "Face App"
    $lnk.WindowStyle      = 1
    if (Test-Path $iconFile) { $lnk.IconLocation = $iconFile }
    $lnk.Save()
    Write-OK "Shortcut 'Face App' created on Desktop"
} catch { Write-Info "Shortcut skipped: $_" }

# Done
Write-Host ""
Write-Host "  +--------------------------------------------------+" -ForegroundColor Green
Write-Host "  |      Installation completed successfully!        |" -ForegroundColor Green
Write-Host "  +--------------------------------------------------+" -ForegroundColor Green
Write-Host ""
Write-Host "  Double-click 'Face App' on Desktop to start" -ForegroundColor Cyan
Write-Host "  Then open: http://127.0.0.1:5000" -ForegroundColor Cyan
Write-Host ""
$ans = Read-Host "  Launch now? (y/n)"
if ($ans -match '^[yY]') { Start-Process $startBat }
