# From the extracted source tree. Install only on an explicit -Install.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ipaddress]$Board,
    [string]$Python = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe",
    [switch]$Install,
    [switch]$Shutdown
)
$ErrorActionPreference = 'Stop'
if ($Install -and $Shutdown) { throw 'Choose either -Install or -Shutdown.' }
if ($Board.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
    throw 'Supply the current S31 IPv4 address.'
}
Push-Location -LiteralPath (Join-Path $PSScriptRoot 's31-control')
try {
    $options = @($Board.IPAddressToString)
    if ($Install) {
        wsl.exe -d Debian -- bash ./build.sh
        if ($LASTEXITCODE -ne 0) { throw 'WSL build failed. Nothing was uploaded.' }
        $options += '--install'
    }
    if ($Shutdown) { $options += '--shutdown' }
    & $Python .\control.py @options
    if ($LASTEXITCODE -ne 0) { throw 'Control Center failed. Review the launcher output.' }
} finally {
    Pop-Location
}
