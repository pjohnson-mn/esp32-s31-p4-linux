# Read the original port 8080 dashboard from its authorized PC.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ipaddress]$Board,
    [ValidateRange(10,3600)][int]$Seconds = 60
)
$ErrorActionPreference = 'Stop'
if ($Board.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
    throw 'Supply the current S31 IPv4 address.'
}
$url = "http://$($Board.IPAddressToString):8080/api/status"
$a = Invoke-RestMethod -Uri $url -TimeoutSec 10
Start-Sleep -Seconds $Seconds
$b = Invoke-RestMethod -Uri $url -TimeoutSec 10
foreach ($sample in @($a, $b)) {
    if ($null -eq $sample.sample_ms -or $null -eq $sample.server_cpu_ms) {
        throw 'Missing timing counters. Check the original dashboard API.'
    }
}
$elapsed = [double]$b.sample_ms - [double]$a.sample_ms
$cpu = [double]$b.server_cpu_ms - [double]$a.server_cpu_ms
if ($elapsed -le 0 -or $cpu -lt 0) {
    throw 'Counters reset or unavailable. Keep the same server running for the entire check.'
}
'Dashboard CPU: {0:N2}%' -f (100 * $cpu / (2 * $elapsed))
