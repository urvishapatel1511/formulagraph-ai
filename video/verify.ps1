# Pulls frames from the rendered film and measures its audio.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$mp4 = Join-Path $here "film\renders\formulagraph_demo.mp4"
$ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
$dir = Join-Path $here "inspect\final"
New-Item -ItemType Directory -Force $dir | Out-Null
& $ff -y -hide_banner -loglevel error -i $mp4 -vf "fps=1/6,scale=480:-1,tile=6x3" -frames:v 1 (Join-Path $dir "sheet.jpg")
foreach ($t in 90, 92, 1, 40, 60, 78) { & $ff -y -hide_banner -loglevel error -ss $t -i $mp4 -frames:v 1 -vf scale=960:-1 (Join-Path $dir "t$t.jpg") }
& $ff -hide_banner -i $mp4 -af "ebur128=peak=true" -f null - 2>&1 | Select-Object -Last 14 | Set-Content (Join-Path $dir "loud.txt")
"done" | Add-Content (Join-Path $dir "loud.txt")
