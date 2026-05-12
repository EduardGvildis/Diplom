$WScriptShell = New-Object -ComObject WScript.Shell
$target = Join-Path $PSScriptRoot 'run_flask.bat'
$desktop = [Environment]::GetFolderPath('Desktop')
$link = Join-Path $desktop 'Face App.lnk'

# Attempt to generate icon (PNG + ICO) first
$gen = Join-Path $PSScriptRoot 'scripts\generate_icon.ps1'
if (Test-Path $gen) {
	try { & $gen } catch { Write-Warning "generate_icon.ps1 failed: $_" }
}

$ico = Join-Path $PSScriptRoot 'assets\face_app.ico'
$shortcut = $WScriptShell.CreateShortcut($link)
$shortcut.TargetPath = $target
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.WindowStyle = 1
if (Test-Path $ico) {
	$shortcut.IconLocation = $ico
} else {
	$shortcut.IconLocation = "$PSScriptRoot\venv310\Scripts\python.exe,0"
}
$shortcut.Save()
Write-Host "Shortcut created on Desktop: $link"
