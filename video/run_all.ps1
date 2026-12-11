# One command: builds the app, starts it, installs ffmpeg if needed, records and builds the demo video.
# Run:  powershell -ExecutionPolicy Bypass -File "video\run_all.ps1"
$ErrorActionPreference = "Stop"
$video = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $video

function Up($url) { try { (Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 $url).StatusCode -eq 200 } catch { $false } }

# 1) Production build of the UI. FastAPI serves it at :8000, so the recording doesn't depend on the dev server.
Write-Host "Building the UI..."
Push-Location (Join-Path $root "frontend")
cmd /c "npm.cmd run build"
if ($LASTEXITCODE -ne 0) { Pop-Location; throw "UI build failed" }
Pop-Location

# 2) Backend in its own window. Stop stale backend Pythons first (they lock the Relate file).
if (-not (Up "http://127.0.0.1:8000/api/health")) {
  Get-Process python -ErrorAction SilentlyContinue | Where-Object { $_.Path -like "*RelateAI\backend\.venv*" } | Stop-Process -Force
  Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000"
}
Write-Host "Waiting for the app..."
$deadline = (Get-Date).AddSeconds(120)
while (-not ((Up "http://127.0.0.1:8000/api/health") -and (Up "http://127.0.0.1:8000/"))) {
  if ((Get-Date) -gt $deadline) { throw "The app did not start. Check the backend window for errors." }
  Start-Sleep -Seconds 2
}
Write-Host "App is running."

# 3) ffmpeg.
$ff = (Get-Command ffmpeg -ErrorAction SilentlyContinue) -or (Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1)
if (-not $ff) {
  Write-Host "Installing ffmpeg (about 100 MB)..."
  winget install --id Gyan.FFmpeg -e --scope user --silent --accept-package-agreements --accept-source-agreements
}

# 4) Record and build (about 6-8 minutes; a hidden Chrome drives the app, nothing to click).
Write-Host "Recording the demo. This takes about 6-8 minutes..."
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $video "make_video.ps1")
$mp4 = Join-Path $video "out\formulagraph_demo.mp4"
if (Test-Path $mp4) {
  Write-Host "Video ready: $mp4"
  Start-Process $mp4
} else {
  Write-Host "Video was not created. See $video\out\log.txt"
}
