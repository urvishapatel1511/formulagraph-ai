# Makes 3:2 Devpost gallery images (1800x1200 JPG) from the app screenshots and film frames.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
$ui = Join-Path $here "film\assets\ui"
$snap = Get-ChildItem (Join-Path $here "film\.hyperframes\artifacts\snapshots") -Recurse -Force -Filter "frame-*.png" | Sort-Object LastWriteTime -Descending
$out = Join-Path $here "..\docs\gallery"
New-Item -ItemType Directory -Force $out | Out-Null
$log = Join-Path $out "log.txt"
"" | Set-Content $log
function Crop($src, $x, $name) {
  # Source is 3840x2160 (app, 2x) or 1920x1080 (film). Crop a 3:2 window starting at x (in 1920-wide units).
  $w = (& $ff -hide_banner -i $src 2>&1 | Select-String -Pattern ", (\d{3,4})x(\d{3,4})" | Select-Object -First 1).Matches[0].Groups[1].Value
  $k = [int]$w / 1920
  $vf = "crop=$([int](1620*$k)):$([int](1080*$k)):$([int]($x*$k)):0,scale=1800:1200:flags=lanczos"
  & $ff -y -hide_banner -loglevel error -i $src -vf $vf -q:v 2 (Join-Path $out "$name.jpg")
  "$name <- $src" | Add-Content $log
}
function Snap($t) { ($snap | Where-Object { $_.Name -like "*-at-$t*" } | Select-Object -First 1).FullName }
Crop (Join-Path $ui "landing.png") 150 "01_formulagraph_ai"
Crop (Snap "14.6s") 150 "02_the_hidden_bug"
Crop (Join-Path $ui "loaded.png") 0 "03_model_map_and_health"
Crop (Join-Path $ui "drift.png") 300 "04_formula_drift_found"
Crop (Join-Path $ui "why.png") 300 "05_why_is_valuation_12m"
Crop (Join-Path $ui "whatif.png") 300 "06_what_if_growth_drops"
Crop (Join-Path $ui "console.png") 300 "07_cypher_console"
Crop (Snap "95.5s") 150 "08_how_it_works"
"done" | Add-Content $log
