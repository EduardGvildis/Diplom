$target = Resolve-Path (Join-Path $PSScriptRoot '..\start_server_and_open.bat')
$desktop = [Environment]::GetFolderPath('Desktop')
$WshShell = New-Object -ComObject WScript.Shell
$shortcutPath = Join-Path $desktop 'Face App.lnk'
$shortcut = $WshShell.CreateShortcut($shortcutPath)
$shortcut.TargetPath = $target.Path
$shortcut.WorkingDirectory = (Split-Path $target.Path)
$shortcut.WindowStyle = 1

# Prefer video_logo.ico from assets/img, fallback to static face_icon.png
$preferredIcon = Resolve-Path (Join-Path $PSScriptRoot '..\assets\img\video_logo.ico') -ErrorAction SilentlyContinue
if ($preferredIcon) {
	$iconPath = $preferredIcon.Path
} else {
	$iconPath = (Resolve-Path (Join-Path $PSScriptRoot '..\static\img\face_icon.png')).Path
}
$shortcut.IconLocation = "$iconPath,0"
$shortcut.Save()
Write-Host "Created shortcut:`n$shortcutPath (icon: $iconPath)"