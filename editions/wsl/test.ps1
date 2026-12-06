#Requires -Version 5.1
[CmdletBinding()]
param(
    [ValidatePattern('^[A-Za-z][A-Za-z0-9_-]{0,63}$')][string]$Name = 'BravionOS',
    [switch]$RequireWSLg
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Run this check in Windows PowerShell.' }
$arguments = @('--distribution', $Name, '--exec', '/usr/libexec/bravion/wsl-smoke')
if ($RequireWSLg) { $arguments += '--require-wslg' }
& wsl.exe @arguments
if ($LASTEXITCODE -ne 0) { throw "Bravion WSL2 validation failed in $Name. Review the failed check above." }
if ($RequireWSLg) {
    Write-Host "WSLg sockets checked. Also run wsl -d $Name --exec pi-ai-tools and confirm the Store window opens."
}
