Param(
    [string]$VenvPython = "d:/Diplom/venv310/Scripts/python.exe",
    [string]$App = "d:/Diplom/flask_app.py",
    [string]$Url = "http://127.0.0.1:5000",
    [int]$Port = 5000,
    [int]$TimeoutSec = 30,
    [switch]$Hidden = $true
)

$cwd = Split-Path -Parent $MyInvocation.MyCommand.Path | Split-Path -Parent
if (-not (Test-Path $VenvPython)) {
    Write-Host "Virtualenv python not found: $VenvPython" -ForegroundColor Yellow
}

$style = if ($Hidden) { 'Hidden' } else { 'Normal' }
Write-Host "Starting server with: $VenvPython $App (WindowStyle: $style)"

# Start the Python app in a new process; WindowStyle Hidden runs it without a visible console window
Start-Process -FilePath $VenvPython -ArgumentList $App -WorkingDirectory $cwd -WindowStyle $style

Write-Host "Waiting for server to become available on port $Port..."
$elapsed = 0
while ($elapsed -lt $TimeoutSec) {
    try {
        $ok = Test-NetConnection -ComputerName '127.0.0.1' -Port $Port -InformationLevel Quiet
    } catch {
        $ok = $false
    }
    if ($ok) {
        Write-Host "Server is up; opening browser at $Url"
        Start-Process $Url
        exit 0
    }
    Start-Sleep -Seconds 1
    $elapsed += 1
}

Write-Host "Timeout reached; opening browser anyway. If the page is blank, wait a few seconds and refresh."
Start-Process $Url
