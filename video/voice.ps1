# Generates the voiceover lines + word timings into film/assets/voice, then measures each line.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $here "voice_log.txt"
$py = Join-Path $here "..\backend\.venv\Scripts\python.exe"
$out = Join-Path $here "film\assets\voice"
& $py -m pip install -q edge-tts *> $log
& $py (Join-Path $here "tts_words.py") (Join-Path $here "narration.json") $out "en-US-AndrewNeural" *>> $log
$ff = Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet" -Recurse -Filter ffprobe.exe -ErrorAction SilentlyContinue | Select-Object -First 1 -ExpandProperty FullName
Get-ChildItem $out -Filter *.mp3 | ForEach-Object {
  $d = & $ff -v error -show_entries format=duration -of csv=p=0 $_.FullName
  "$($_.BaseName) $d" | Add-Content $log
}
"FINISHED" | Add-Content $log
