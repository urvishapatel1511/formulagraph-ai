$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$film = Join-Path $here "film"
New-Item -ItemType Directory -Force (Join-Path $film "compositions"), (Join-Path $film "assets\sfx") | Out-Null
Copy-Item (Join-Path $here "_tpl\hyperframes.json") $film -Force
$sfx = Join-Path $env:USERPROFILE ".kiro\skills\media-use\audio\assets\sfx"
foreach ($n in "click", "click-soft", "whoosh", "whoosh-short", "whoosh-cinematic", "pop", "impact-bass-1", "riser", "sparkle", "key-press") {
  Copy-Item (Join-Path $sfx "$n.mp3") (Join-Path $film "assets\sfx") -Force
}
"ok" | Set-Content (Join-Path $here "setup_log.txt")
