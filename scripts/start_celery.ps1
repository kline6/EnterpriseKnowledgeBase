# Start a native Windows solo worker using the same configuration as Web.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot 'start_kline.ps1') -Service Worker
