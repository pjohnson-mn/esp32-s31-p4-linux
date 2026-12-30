# Use the standalone read-only SSH probe. The JSON stays in the current folder.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ipaddress]$Board,
    [string]$Python = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe"
)
$ErrorActionPreference = 'Stop'
if ($Board.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
    throw 'Supply the current S31 IPv4 address.'
}
& $Python (Join-Path $PSScriptRoot 's31-control\discovery.py') $Board.IPAddressToString
if ($LASTEXITCODE -ne 0) { throw 'Discovery did not complete. Review the SSH and probe output.' }
