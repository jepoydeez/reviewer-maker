# Installs the app the way a person's computer does, starts it, updates it over itself while it is open, and removes it.
$ErrorActionPreference = "Stop"
$setup = (Get-ChildItem dist\ReviewerMakerSetup-*.exe)[0].FullName
$exe = "$env:LOCALAPPDATA\Programs\Reviewer Maker\Reviewer Maker.exe"
$data = "$env:LOCALAPPDATA\ReviewerMaker"
function Say($t) { Write-Host "== $t" }

Say "install"
Start-Process $setup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait
if (!(Test-Path $exe)) { throw "The app was not installed." }
if (!(Test-Path "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Reviewer Maker.lnk")) { throw "There is no Start menu entry." }

Say "open"
Start-Process $exe
Start-Sleep 25
$p = @(Get-Process "Reviewer Maker" -ErrorAction SilentlyContinue)
"Processes: $($p.Count). Window: '$($p | Where-Object MainWindowTitle | Select-Object -First 1 -ExpandProperty MainWindowTitle)'"
if (Test-Path "$data\startup-error.txt") { Get-Content "$data\startup-error.txt"; throw "It did not start." }
if (!$p.Count -or !(Test-Path "$data\reviewer.db")) { throw "It did not start." }

Say "a second start must not open a second copy"
Start-Process $exe
Start-Sleep 8
$n = @(Get-Process "Reviewer Maker" -ErrorAction SilentlyContinue).Count
if ($n -ne $p.Count) { throw "Two copies are open." }

Say "update while it is open: waits, replaces it, opens it again"
$old = $p.Id
$u = Start-Process $setup -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/REOPEN=1" -PassThru
Start-Sleep 5
if ($u.HasExited) { throw "The update did not wait for the app to close." }
$p | ForEach-Object { if ($_.MainWindowTitle) { [void]$_.CloseMainWindow() } }
if (!$u.WaitForExit(120000)) { throw "The update did not finish." }
Start-Sleep 20
$q = @(Get-Process "Reviewer Maker" -ErrorAction SilentlyContinue)
"Before: $old. After: $($q.Id)"
if (!$q.Count -or ($q.Id | Where-Object { $old -contains $_ })) { throw "It was not opened again." }
Get-Process "Reviewer Maker" | Stop-Process -Force
Start-Sleep 3

Say "remove"
Start-Process "$env:LOCALAPPDATA\Programs\Reviewer Maker\unins000.exe" -ArgumentList "/VERYSILENT" -Wait
Start-Sleep 3
if (Test-Path $exe) { throw "The app is still there." }
if (!(Test-Path "$data\reviewer.db")) { throw "Removing the app deleted the decks." }
Say "all good"
