#Requires -Version 5.1
<#
Import a locally built Bravion .wsl archive. Never downloads code, replaces an
existing distribution, unregisters one, or changes the global WSL defaults.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$Image,
    [ValidatePattern('^[A-Za-z][A-Za-z0-9_-]{0,63}$')][string]$Name = 'BravionOS',
    [string]$InstallLocation = (Join-Path $env:LOCALAPPDATA 'BravionOS')
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($env:OS -ne 'Windows_NT') { throw 'Run this installer in Windows PowerShell.' }
if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) {
    throw 'Install WSL first: run wsl --install --no-distribution in administrator PowerShell, then restart Windows if requested.'
}
$imagePath = (Resolve-Path -LiteralPath $Image).Path
$imageName = Split-Path -Leaf $imagePath
if ($imageName -notmatch '-wsl2-(amd64|arm64)\.wsl$') {
    throw 'Select a generated bravion-os-VERSION-wsl2-amd64.wsl or wsl2-arm64.wsl file.'
}
$imageArchitecture = $Matches[1]
$nativeArchitecture = $env:PROCESSOR_ARCHITEW6432
if (-not $nativeArchitecture) { $nativeArchitecture = $env:PROCESSOR_ARCHITECTURE }
if (-not $nativeArchitecture -or $nativeArchitecture.ToLowerInvariant() -ne $imageArchitecture) {
    throw "The $imageArchitecture image does not match this Windows computer ($nativeArchitecture)."
}
$checksum = (Get-Content -Raw -LiteralPath ($imagePath + '.sha256')).Trim()
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $imagePath).Hash.ToLowerInvariant()
if ($checksum -cne ($hash + '  ' + $imageName)) { throw 'SHA-256 verification failed. Import was not started.' }
$versionText = (& wsl.exe --version 2>&1 | Out-String) -replace "`0", ''
if ($LASTEXITCODE -ne 0 -or $versionText -notmatch '(\d+\.\d+\.\d+)') {
    throw 'A current WSL installation is required. Run wsl --update, then try again.'
}
if ([version]$Matches[1] -lt [version]'2.4.4') { throw 'WSL 2.4.4 or later is required. Run wsl --update.' }
$installed = @(& wsl.exe --list --quiet | ForEach-Object { ($_ -replace "`0", '').Trim() })
if ($LASTEXITCODE -ne 0) { throw 'Could not list WSL distributions. Check wsl --status before importing.' }
if ($installed -contains $Name) { throw "A distribution named $Name already exists. Choose a different -Name and -InstallLocation." }
$destination = [IO.Path]::GetFullPath($InstallLocation)
if (Test-Path -LiteralPath $destination) {
    if (-not (Test-Path -LiteralPath $destination -PathType Container) -or
        @(Get-ChildItem -Force -LiteralPath $destination).Count -gt 0) {
        throw 'Choose an empty installation directory. Existing files will not be replaced.'
    }
} else {
    New-Item -ItemType Directory -Path $destination | Out-Null
}
& wsl.exe --import $Name $destination $imagePath --version 2
if ($LASTEXITCODE -ne 0) { throw 'WSL import failed. Existing data was preserved; inspect wsl --list --verbose before retrying.' }
Write-Host 'Create your Linux account and password in the prompt below.'
& wsl.exe --distribution $Name --user root --exec /usr/sbin/bravion-wsl-setup
if ($LASTEXITCODE -ne 0) {
    throw "The distribution is imported but account setup is unfinished. Resume with: wsl -d $Name -u root --exec /usr/sbin/bravion-wsl-setup"
}
& wsl.exe --terminate $Name
if ($LASTEXITCODE -ne 0) { throw "Account created. Close $Name and restart it before use." }
$uid = (& wsl.exe --distribution $Name --exec /usr/bin/id -u | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $uid -ne '1000') { throw 'Import and account setup completed, but first login failed. Run test.ps1 for diagnostics.' }
Write-Host "Bravion OS imported as $Name using WSL2. Start it with: wsl -d $Name"
Write-Host "Verify it with: .\test.ps1 -Name $Name"
