# Compatibility launcher for existing checkouts.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ipaddress]$Board,
    [string]$Python = "$env:LOCALAPPDATA\s31-tools\Scripts\python.exe",
    [switch]$Install,
    [switch]$Shutdown
)
& (Join-Path $PSScriptRoot '..\..\apps\s31-control\Start-S31Control.ps1') @PSBoundParameters
