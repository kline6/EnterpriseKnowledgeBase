# Compatibility entry point. See Get-Help .\scripts\start_kline.ps1 -Full.
[CmdletBinding()]
param(
    [ValidateRange(1, 65535)]
    [int]$Port = 18080,
    [System.Net.IPAddress]$BindAddress = [System.Net.IPAddress]::Loopback,
    [switch]$Prepare
)

$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'start_kline.ps1') -Service Web -Port $Port -BindAddress $BindAddress -Prepare:$Prepare
