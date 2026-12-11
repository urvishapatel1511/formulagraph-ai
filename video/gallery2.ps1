# "How it works" gallery image: the full-width diagram, padded (not cropped) to 3:2.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
$mp4 = Join-Path $here "film\renders\formulagraph_demo.mp4"
$out = Join-Path $here "..\docs\gallery"
& $ff -y -hide_banner -loglevel error -ss 95.6 -i $mp4 -frames:v 1 -vf "crop=1920:900:0:60,scale=1800:844:flags=lanczos,pad=1800:1200:0:178:color=0x020617" -q:v 2 (Join-Path $out "08_how_it_works.jpg")
"exit $LASTEXITCODE" | Set-Content (Join-Path $out "log2.txt")
