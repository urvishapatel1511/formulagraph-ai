# Check, snapshot the changed seam, render, verify. Logs to rebuild_log.txt.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$log = Join-Path $here "rebuild_log.txt"
"start $(Get-Date -Format HH:mm:ss)" | Set-Content $log
Push-Location $here
# Remove scratch files from the first pass (all created by the agent).
$scratch = "tmp_ls.ps1", "ls_out.txt", "prog.txt", "prog2.txt", "tail.txt", "durs.txt", "durs.ps1", "fix.mjs", "fix_log.txt",
  "gen_log.txt", "cells_log.txt", "init_log.txt", "setup_log.txt", "voice_log.txt", "capture_log.txt"
foreach ($f in $scratch) { if (Test-Path $f) { Remove-Item $f -Force } }
if (Test-Path "_tpl") { Remove-Item "_tpl" -Recurse -Force }
if (Test-Path "..\.out2.txt") { Remove-Item "..\.out2.txt" -Force }
"cleaned" | Add-Content $log

& powershell -NoProfile -ExecutionPolicy Bypass -File hf.ps1 check --json
node summ.mjs
"check: $((Get-Content summ.txt -TotalCount 2) -join ' | ')" | Add-Content $log
& powershell -NoProfile -ExecutionPolicy Bypass -File hf.ps1 snapshot --at 30.45,30.7,31.0,31.5
Get-Content hf_out.txt | Select-String "contact-sheet|snapshots saved" | ForEach-Object { $_.Line } | Add-Content $log
& powershell -NoProfile -ExecutionPolicy Bypass -File hf.ps1 render -o renders/formulagraph_demo.mp4 -q delivery -w 2 --skill=hyperframes
Get-Content hf_out.txt | Select-String "rendered in|Render complete|error|Error" | Select-Object -Last 5 | ForEach-Object { $_.Line } | Add-Content $log
& powershell -NoProfile -ExecutionPolicy Bypass -File verify.ps1
"done $(Get-Date -Format HH:mm:ss)" | Add-Content $log
Pop-Location
