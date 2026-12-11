# Installs the HyperFrames core skills for Kiro (user level: ~/.kiro/skills).
# Fetches only the repo's skills/ folder, so it is quick.
# Run:  powershell -ExecutionPolicy Bypass -File "video\install_hyperframes.ps1"
$ErrorActionPreference = "Stop"
$src = Join-Path $env:TEMP "hyperframes-src"
if (Test-Path $src) { Remove-Item -Recurse -Force $src }
Write-Host "Downloading HyperFrames skills..."
git clone --depth 1 --filter=blob:none --sparse https://github.com/heygen-com/hyperframes.git $src
if ($LASTEXITCODE -ne 0) { throw "git clone failed" }
git -C $src sparse-checkout set skills
if ($LASTEXITCODE -ne 0) { throw "sparse checkout failed" }

$dest = Join-Path $env:USERPROFILE ".kiro\skills"
New-Item -ItemType Directory -Force $dest | Out-Null
foreach ($name in "hyperframes", "hyperframes-cli", "hyperframes-registry", "media-use") {
  $from = Join-Path $src "skills\$name"
  if (Test-Path (Join-Path $from "SKILL.md")) {
    $to = Join-Path $dest $name
    if (Test-Path $to) { Remove-Item -Recurse -Force $to }
    Copy-Item -Recurse $from $to
    Write-Host "installed $name"
  } else {
    Write-Host "not found in repo: $name"
  }
}
Write-Host "Done. Skills folder: $dest"
Get-ChildItem $dest -Directory | ForEach-Object { Write-Host "  $($_.Name)" }
Write-Host "Open a NEW Kiro chat to use /hyperframes."
