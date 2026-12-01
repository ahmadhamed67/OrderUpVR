# Order Up VR test runner: plays a scenario on this PC (no headset: the mod's simulator is the head, the pointer file is
# the controller), checks the logs, and writes ONE short text report. Pictures are saved but only looked at when a check
# fails. Usage:
#   pwsh -File tools\Test.ps1 <scenario>          (tools\scenarios\<scenario>.txt)
# Scenario lines (# comments):
#   boot                      fresh start from the title (calibration done by the 'quick' / 'title' steps)
#   boot <state>              start straight at a saved moment (testinstall\states\<state>.SAVESTAT)
#   title                     calibrate and reach the main menu (fresh boot only)
#   quick <1-6>               Quick Play, restaurant n (1 Burger Face ... 6 Chez Haute)
#   wait <sec>
#   io <GameIO items>         PTR:x,y;BTN:mask;WAIT:ms (2 Move, 4 Cross, 8 Circle, 16 Square, 32 Triangle, 64 Start)
#   look <yaw> <pitch> [x z]  virtual head
#   until <regex> <sec>       CHECK: a mod/emulator log line matching appears within sec
#   expect <regex>            CHECK: a log line matching appeared since boot
#   forbid <regex>            CHECK: no log line matching since boot
#   shot <name>               eye pictures + the mod's state (testinstall\sim\<name>_*)
#   save <state>              stop into a savestate kept as testinstall\states\<state>.SAVESTAT
#   stop
# Always checked at the end: no access violation, no frozen emulation, the game still running (unless stopped/saved).
param([Parameter(Mandatory)][string]$Scenario, [int]$BootTimeout = 240)
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$inst = Join-Path $root 'testinstall'
$sim = Join-Path $PSScriptRoot 'Sim.ps1'
$io = Join-Path $PSScriptRoot 'GameIO.ps1'
$states = Join-Path $inst 'states'
$outDir = Join-Path $inst 'test'
New-Item -ItemType Directory -Force $states, $outDir | Out-Null
$file = if (Test-Path $Scenario) { $Scenario } else { Join-Path $PSScriptRoot "scenarios\$Scenario.txt" }
$name = [IO.Path]::GetFileNameWithoutExtension($file)
$report = Join-Path $outDir "$name.txt"
$logs = @((Join-Path $inst 'log\orderup_vr.log'), (Join-Path $inst 'log\RPCS3.log'))
$res = [System.Collections.Generic.List[string]]::new()
$fails = 0
$t0 = Get-Date
$ended = $false

# (only the last 2 MB of each log: the emulator's own log grows by hundreds of MB of PS Move warnings, and reading it whole every
# second took 2.3 GB of memory and stalled the PC, 2026-12-01)
function Tail-Lines($l) { $fs = [IO.File]::Open($l, 'Open', 'Read', 'ReadWrite'); try { $n = [Math]::Min($fs.Length, 2MB); $null = $fs.Seek(-$n, 'End'); $buf = New-Object byte[] $n; $null = $fs.Read($buf, 0, $n); [Text.Encoding]::UTF8.GetString($buf) -split "`r?`n" } finally { $fs.Dispose() } }
function Lines { $all = @(); foreach ($l in $logs) { if (Test-Path $l) { $all += Tail-Lines $l } }; $all }
function Check($ok, $what) { $script:res.Add(("{0}  {1}" -f ($(if ($ok) { 'PASS' } else { $script:fails++; 'FAIL' }), $what))) }
function Running { [bool](Get-Process rpcs3 -ErrorAction SilentlyContinue) }
function Wait-Game {
    $t = (Get-Date).AddSeconds($BootTimeout)
    while ((Get-Date) -lt $t -and -not (Get-Process rpcs3 -EA SilentlyContinue | Where-Object { $_.MainWindowTitle -like 'FPS:*' })) { Start-Sleep 2 }
}

foreach ($raw in Get-Content $file) {
    $line = $raw.Trim()
    if (-not $line -or $line.StartsWith('#')) { continue }
    $cmd, $rest = $line.Split(' ', 2)
    $sec = [int]((Get-Date) - $t0).TotalSeconds
    switch ($cmd) {
        'boot' {
            foreach ($l in $logs) { Remove-Item $l -ErrorAction SilentlyContinue }
            if ($rest) {
                $st = (Get-ChildItem $states -Filter "$rest.SAVESTAT*" -ErrorAction SilentlyContinue | Select-Object -First 1).FullName
                if (-not $st) { Check $false "boot $rest (no savestate: run the scenario that saves it first)"; break }
                pwsh -NoProfile -File $sim start "SAVESTATE=$st" | Out-Null
            }
            else { pwsh -NoProfile -File $sim start | Out-Null }
            Wait-Game
            Check (Running) "boot $rest (${sec}s)"
        }
        'title' {
            # Square until the game starts its PS Move calibration (it is ready when it is ready), then Move past the title
            $t = (Get-Date).AddSeconds(180); $cal = $false
            while ((Get-Date) -lt $t -and -not $cal) {
                pwsh -NoProfile -File $io -Keys 'PTR:0.5,0.5;WAIT:200;BTN:16;WAIT:700;BTN:0;WAIT:300' | Out-Null
                Start-Sleep 4
                $cal = [bool](Lines | Select-String -Pattern 'PS Move calibration started' -Quiet)
            }
            Start-Sleep 4
            pwsh -NoProfile -File $io -Keys 'BTN:2;WAIT:500;BTN:0;WAIT:4000;BTN:2;WAIT:500;BTN:0;WAIT:5000' | Out-Null
            Check $cal "title (calibration $(if ($cal) { 'done' } else { 'never started' }))"
        }
        'quick' { pwsh -NoProfile -File $sim quick $rest | Out-Null; $res.Add("....  quick $rest") }
        'wait' { Start-Sleep ([int]$rest) }
        'io' { pwsh -NoProfile -File $io -Keys $rest | Out-Null }
        'look' { $a = $rest.Split(' '); pwsh -NoProfile -File $sim look @a | Out-Null }
        'until' {
            $re, $s = $rest.Split(' ', 2) | ForEach-Object { $_ }
            if ($rest -match '^(.*)\s+(\d+)$') { $re = $Matches[1]; $s = [int]$Matches[2] } else { $re = $rest; $s = 60 }
            $t = (Get-Date).AddSeconds($s); $hit = $null
            while ((Get-Date) -lt $t -and -not $hit) { $hit = Lines | Select-String -Pattern $re | Select-Object -Last 1; if (-not $hit) { Start-Sleep 1 } }
            Check ([bool]$hit) ("until /$re/" + $(if ($hit) { ": " + $hit.Line.Trim().Substring(0, [Math]::Min(160, $hit.Line.Trim().Length)) } else { " (not within ${s}s)" }))
        }
        'expect' { $hit = Lines | Select-String -Pattern $rest | Select-Object -Last 1; Check ([bool]$hit) ("expect /$rest/" + $(if ($hit) { ": " + $hit.Line.Trim().Substring(0, [Math]::Min(160, $hit.Line.Trim().Length)) } else { '' })) }
        'forbid' { $hit = Lines | Select-String -Pattern $rest | Select-Object -First 1; Check (-not $hit) ("forbid /$rest/" + $(if ($hit) { ": " + $hit.Line.Trim() } else { '' })) }
        'shot' { $st = pwsh -NoProfile -File $sim shot $rest; $res.Add("....  shot $rest -> testinstall\sim\$($rest)_eye0.png"); if ($st) { $res.Add("      " + (($st | Select-Object -First 3) -join ' | ')) } }
        'save' {
            $before = Get-Date
            Set-Content (Join-Path $inst 'sim\save') '1' -NoNewline
            $t = (Get-Date).AddSeconds(120)
            while ((Get-Date) -lt $t -and (Running)) { Start-Sleep 2 }
            $new = Get-ChildItem (Join-Path $inst 'savestates') -Recurse -Filter *.SAVESTAT* -ErrorAction SilentlyContinue | Where-Object { $_.LastWriteTime -gt $before -and $_.DirectoryName -ne $states } | Sort-Object LastWriteTime | Select-Object -Last 1
            if ($new) { Copy-Item $new.FullName (Join-Path $states ("$rest" + $new.Name.Substring($new.Name.IndexOf('.SAVESTAT')))) -Force }
            Check ([bool]$new) "save $rest" ; $ended = $true
        }
        'stop' { pwsh -NoProfile -File $sim stop | Out-Null; $ended = $true }
        default { $res.Add("????  unknown step: $line") }
    }
}

# The checks every run makes
$all = Lines
$crash = $all | Select-String -Pattern 'Access violation|Emulation has been frozen|Function aborted|F \{|\bfatal\b' | Select-Object -First 5
Check (-not $crash) ("no crash" + $(if ($crash) { ": " + (($crash | ForEach-Object { $_.Line.Trim() }) -join ' || ') } else { '' }))
if (-not $ended) { Check (Running) "game still running at the end"; pwsh -NoProfile -File $sim stop | Out-Null }

$key = $all | Select-String -Pattern '^.{0,40}(Fix:|Mods:|Recentred:|Stand:|Height|Chef:|Grab:|Interior:|Headset view:)' | Select-Object -Last 14 | ForEach-Object { $_.Line.Trim().Substring(0, [Math]::Min(170, $_.Line.Trim().Length)) }
$errs = $all | Select-String -Pattern '^E |\{E\}|·E ' | Select-Object -Last 5 | ForEach-Object { $_.Line.Trim().Substring(0, [Math]::Min(170, $_.Line.Trim().Length)) }
$head = "{0}: {1} - {2} checks failed, {3:N0} s" -f $name, $(if ($fails) { 'FAILED' } else { 'PASSED' }), $fails, ((Get-Date) - $t0).TotalSeconds
@($head, '') + $res + @('', 'mod (newest):') + ($key | ForEach-Object { "  $_" }) + @('', 'emulator errors (newest):') + ($errs | ForEach-Object { "  $_" }) | Set-Content $report
Get-Content $report
