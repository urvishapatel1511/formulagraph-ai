# Renders the thumbnails with headless Chrome.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$tmp = Join-Path $env:TEMP "thumb-profile"
foreach ($t in @(@("youtube", "1280,720"), @("devpost", "1500,1000"))) {
  $src = "file:///" + ((Join-Path $here "$($t[0]).html") -replace '\\', '/' -replace ' ', '%20')
  $png = Join-Path $here "$($t[0])_thumbnail.png"
  & $chrome --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=1 "--user-data-dir=$tmp-$($t[0])" "--window-size=$($t[1])" "--screenshot=$png" $src 2>$null
  Start-Sleep 2
}
"done" | Set-Content (Join-Path $here "log.txt")
