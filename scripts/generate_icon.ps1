$pngBase64 = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR4nGNgYAAAAAMAAWgmWQ0AAAAASUVORK5CYII="
$outPng = Join-Path $PSScriptRoot "..\static\img\face_icon.png"
$outIco = Join-Path $PSScriptRoot "..\assets\face_app.ico"

if (-not (Test-Path (Split-Path $outPng))) { New-Item -ItemType Directory -Path (Split-Path $outPng) -Force | Out-Null }
if (-not (Test-Path (Split-Path $outIco))) { New-Item -ItemType Directory -Path (Split-Path $outIco) -Force | Out-Null }

[IO.File]::WriteAllBytes($outPng, [Convert]::FromBase64String($pngBase64))
Write-Host "Wrote PNG: $outPng"

try {
    Add-Type -AssemblyName System.Drawing
    $bmp = [System.Drawing.Bitmap]::FromFile($outPng)
    $icon = [System.Drawing.Icon]::FromHandle($bmp.GetHicon())
    $fs = [System.IO.File]::Open($outIco, 'Create')
    $icon.Save($fs)
    $fs.Close()
    [System.Runtime.InteropServices.Marshal]::Release($icon.Handle)
    Write-Host "Wrote ICO: $outIco"
} catch {
    Write-Warning "Failed to create ICO automatically: $_" 
}
