# Replays a tester's recorded headset session (ouvr_rec.bin, or the .z the live stream sends) through the mod's real VR
# code on this PC. Needs an OpenXR runtime that runs without a headset (Meta XR Simulator) as the active runtime, and
# the game started at the same restaurant (tools\Test.ps1 savestates).
#   pwsh -File tools\Replay.ps1 <recording> [savestate-name]
param([Parameter(Mandatory)][string]$Recording, [string]$State = '')
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$inst = Join-Path $root 'testinstall'
$rec = $Recording
if ($rec.EndsWith('.z')) {
    # the live stream sends it zlib-compressed
    $out = [IO.Path]::ChangeExtension($rec, $null).TrimEnd('.')
    $in = [IO.File]::ReadAllBytes($rec)
    $ms = [IO.MemoryStream]::new($in, 2, $in.Length - 2)   # (skip the zlib header: Deflate data follows)
    $ds = [IO.Compression.DeflateStream]::new($ms, [IO.Compression.CompressionMode]::Decompress)
    $fs = [IO.File]::Create($out); $ds.CopyTo($fs); $fs.Close(); $ds.Close()
    $rec = $out
}
Get-Process rpcs3 -ErrorAction SilentlyContinue | Stop-Process -Force
# The headset: Meta XR Simulator (unpacked in C:\ClaudeProject\xrsim and set as this PC's OpenXR runtime; the runtime
# needs its app running). Previous runtime: C:\ClaudeProject\xrsim\previous_openxr_runtime.txt
$xrsim = 'C:\ClaudeProject\xrsim\PFiles\MetaXRSimulator\v207.1'
if (-not (Get-Process MetaXRSimulator -ErrorAction SilentlyContinue)) { Start-Process "$xrsim\MetaXRSimulator.exe" -WorkingDirectory $xrsim; Start-Sleep 10 }
Copy-Item (Join-Path $root 'rpcs3-src\bin\rpcs3.exe') $inst -Force
$env:ORDERUP_VR_REPLAY = (Resolve-Path $rec).Path
$env:ORDERUP_VR_CHANNEL = 'beta'
$args = @('--no-gui')
if ($State) {
    $st = (Get-ChildItem (Join-Path $inst 'states') -Filter "$State.SAVESTAT*" | Select-Object -First 1).FullName
    $args += @('--savestate', ('"' + $st + '"'))
}
else { $args += '"C:\Emulator\Games\Order Up!! (Europe) (En,Fr,De,Es,It)\PS3_GAME\USRDIR\EBOOT.BIN"' }
Start-Process (Join-Path $inst 'rpcs3.exe') -ArgumentList $args -WorkingDirectory $inst
'replaying ' + $rec
