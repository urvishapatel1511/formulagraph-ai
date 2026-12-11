# Runs the HyperFrames CLI in video/film and writes output to video/hf_out.txt
# Usage: powershell -File hf.ps1 <args...>
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$proj = Join-Path $here "film"
if (-not (Test-Path $proj)) { $proj = $here }
$cli = Join-Path $env:USERPROFILE ".kiro\skills\hyperframes\scripts\plugin-cli.mjs"
$ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
if ($ff) { $env:PATH = (Split-Path $ff) + ";" + $env:PATH }
Push-Location $proj
& node $cli @args *> (Join-Path $here "hf_out.txt")
"EXIT $LASTEXITCODE" | Add-Content (Join-Path $here "hf_out.txt")
Pop-Location
