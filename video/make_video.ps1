# Builds video/out/formulagraph_demo.mp4: natural voiceover -> recorded story + app -> ffmpeg.
# Requires: backend on :8000, frontend on :5173, Chrome, Node, ffmpeg, internet (neural voice).
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$root = Split-Path -Parent $here
$out = Join-Path $here "out"

# Only one build at a time: a second run would delete the first one's files.
$lock = Join-Path $here "build.lock"
if (Test-Path $lock) {
  $other = Get-Content $lock -ErrorAction SilentlyContinue
  if ($other -and (Get-Process -Id $other -ErrorAction SilentlyContinue)) {
    throw "Another video build is already running (process $other). Wait for it to finish."
  }
}
Set-Content $lock $PID

try {
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force $out | Out-Null
Start-Transcript -Path (Join-Path $out "log.txt") | Out-Null

$ffmpeg = (Get-Command ffmpeg -ErrorAction SilentlyContinue).Source
if (-not $ffmpeg) {
  $ffmpeg = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffmpeg.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
}
if (-not $ffmpeg) { throw "ffmpeg not found" }
$ffprobe = Join-Path (Split-Path $ffmpeg) "ffprobe.exe"
"ffmpeg: $ffmpeg"

# 1) Natural voiceover (Microsoft neural voice via edge-tts).
$py = Join-Path $root "backend\.venv\Scripts\python.exe"
& $py -m pip install -q edge-tts
if ($LASTEXITCODE -ne 0) { throw "could not install edge-tts" }
$voice = if ($env:FG_VOICE) { $env:FG_VOICE } else { "en-US-AndrewNeural" }
& $py (Join-Path $here "tts.py") (Join-Path $here "scenes.json") $out $voice
if ($LASTEXITCODE -ne 0) { throw "voiceover failed (needs internet)" }

$scenes = Get-Content (Join-Path $here "scenes.json") -Raw | ConvertFrom-Json
for ($i = 0; $i -lt $scenes.Count; $i++) {
  $mp3 = Join-Path $out "a$i.mp3"
  if (-not (Test-Path $mp3) -or (Get-Item $mp3).Length -lt 2000) { throw "voice file a$i.mp3 is missing" }
  # Decode to WAV and measure exactly; the WAV is also what goes into the final mix.
  $wav = Join-Path $out "a$i.wav"
  & $ffmpeg -y -hide_banner -loglevel error -i $mp3 -ar 44100 -ac 1 -c:a pcm_s16le $wav
  if ($LASTEXITCODE -ne 0) { throw "could not decode a$i.mp3" }
  $secs = [double](& $ffprobe -v error -show_entries format=duration -of csv=p=0 $wav)
  if ($secs -lt 0.5) { throw "voice file a$i is empty" }
  # App scenes need a little extra time for clicks and the graph animation to finish.
  $pad = if ($scenes[$i].page -like "story:*") { 0.9 } else { 1.4 }
  $scenes[$i] | Add-Member -NotePropertyName dur -NotePropertyValue ([Math]::Round([Math]::Max($secs + $pad, 6), 2)) -Force
  "scene $($scenes[$i].id): voice $([Math]::Round($secs,1))s -> $($scenes[$i].dur)s"
}
$timed = Join-Path $out "scenes_timed.json"
$scenes | ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 $timed
$total = ($scenes | Measure-Object dur -Sum).Sum
"total: $([Math]::Round($total,1))s"

# 2) Record the story pages and the live app.
node (Join-Path $here "record.mjs") $timed $out
if ($LASTEXITCODE -ne 0) { throw "recorder failed" }

# 3) Video track with fade in / fade out.
Push-Location $out
$fadeOut = [Math]::Round($total - 1.0, 2)
& $ffmpeg -y -hide_banner -loglevel error -f concat -safe 0 -i frames.txt -vf "fps=30,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,fade=t=in:st=0:d=0.6,fade=t=out:st=${fadeOut}:d=1,format=yuv420p" -c:v libx264 -preset medium -crf 19 video.mp4
if ($LASTEXITCODE -ne 0) { throw "video encode failed" }

# 4) Voice track: each scene's voice padded to its scene length.
$inputs = @(); $filters = @(); $labels = ""
for ($k = 0; $k -lt $scenes.Count; $k++) {
  $inputs += @("-i", "a$k.wav")
  $filters += "[$($k):a]aresample=44100,adelay=250|250,apad,atrim=0:$($scenes[$k].dur)[s$k]"
  $labels += "[s$k]"
}
$graph = ($filters -join ";") + ";${labels}concat=n=$($scenes.Count):v=0:a=1,loudnorm=I=-16:TP=-1.5[a]"
& $ffmpeg -y -hide_banner -loglevel error @inputs -filter_complex $graph -map "[a]" -ac 2 voice.wav
if ($LASTEXITCODE -ne 0) { throw "audio build failed" }

# 5) Mux.
& $ffmpeg -y -hide_banner -loglevel error -i video.mp4 -i voice.wav -c:v copy -c:a aac -b:a 192k -shortest formulagraph_demo.mp4
if ($LASTEXITCODE -ne 0) { throw "mux failed" }
Pop-Location
$len = [double](& $ffprobe -v error -show_entries format=duration -of csv=p=0 (Join-Path $out "formulagraph_demo.mp4"))
"DONE $(Join-Path $out 'formulagraph_demo.mp4')  length: $([Math]::Round($len,1))s"
Stop-Transcript | Out-Null
} finally {
  Remove-Item $lock -ErrorAction SilentlyContinue
}
