# Shared setup for every deskmate call.
#
# Python sends one script on stdin: this prelude, every module in this folder,
# the call arguments as JSON, and one call wrapped in Invoke-Deskmate. The
# result comes back as a single marked JSON line on stdout.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8

$DeskmateMarker = '@@DESKMATE@@'

# Runs one action and prints {"ok": true, "result": ...} or {"ok": false, "error": "..."}.
function Invoke-Deskmate([scriptblock]$Action) {
    try {
        $result = & $Action
        $envelope = @{ ok = $true; result = $result }
    }
    catch {
        $envelope = @{ ok = $false; error = $_.Exception.Message }
    }
    $DeskmateMarker + (ConvertTo-Json -InputObject $envelope -Compress -Depth 8)
}

# Compiles C# source once and caches the DLL in %LOCALAPPDATA%\deskmate.
# Compiling takes about half a second; loading the cached DLL is almost free.
function Import-Native([string]$Source) {
    $sha = [Security.Cryptography.SHA256]::Create()
    $bytes = $sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($Source))
    $hash = -join ($bytes[0..7] | ForEach-Object { $_.ToString('x2') })
    $dir = Join-Path $env:LOCALAPPDATA 'deskmate'
    $dll = Join-Path $dir "native-$hash.dll"
    if (-not (Test-Path $dll)) {
        # Build in a private folder and move into place, so two calls that
        # compile at the same moment never load a half-written file.
        $build = Join-Path $dir "build-$PID"
        New-Item -ItemType Directory -Force -Path $build | Out-Null
        $tmp = Join-Path $build "native-$hash.dll"
        Add-Type -TypeDefinition $Source -OutputAssembly $tmp -OutputType Library
        try { Move-Item -Force $tmp $dll } catch { }
        if (Test-Path $dll) { Remove-Item -Recurse -Force $build -ErrorAction SilentlyContinue }
        else { $dll = $tmp }
    }
    Add-Type -Path $dll
}

function Limit-Percent([int]$Value) {
    [Math]::Max(0, [Math]::Min(100, $Value))
}

# Runs a status query and turns a failure into {"error": "..."} so that one
# broken part does not hide the rest of the status.
function Get-Part([scriptblock]$Query) {
    try { & $Query } catch { @{ error = $_.Exception.Message } }
}
