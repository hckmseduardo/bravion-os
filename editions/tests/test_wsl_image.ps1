#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$ArtifactDirectory,
    [Parameter(Mandatory = $true)][string]$ReportPath,
    [ValidateSet("amd64","arm64")][string]$Architecture="amd64"
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'Run only on a disposable GitHub-hosted Windows worker. This test creates a disposable Linux account.'
}
$report = [ordered]@{
    scope = "Real Bravion $Architecture image import and terminal acceptance on Windows"
    source_sha = $env:EDITION_SOURCE_SHA
    target = "wsl2-$Architecture"
    windows_import_tested = $false
    windows_first_boot_tested = $false
    interactive_account_setup_tested = $false
    sudo_and_developer_tools_tested = $false
    wslg_app_launch_tested = $false
    hardware_acceleration_tested = $false
    passed = $false
}
$name = 'BravionCI' + [guid]::NewGuid().ToString('N')
$imported = $false
try {
    $images = @(Get-ChildItem -LiteralPath $ArtifactDirectory -Filter "*-wsl2-$Architecture.wsl" -File)
    if ($images.Count -ne 1) { throw 'Expected exactly one verified AMD64 WSL artifact.' }
    $image = $images[0]
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $image.FullName).Hash.ToLowerInvariant()
    $checksum = (Get-Content -Raw -LiteralPath ($image.FullName + '.sha256')).Trim()
    if ($checksum -cne ($hash + '  ' + $image.Name)) { throw 'SHA-256 mismatch before Windows import.' }
    $report['image_sha256'] = $hash
    $versionText = (& wsl.exe --version 2>&1 | Out-String) -replace "`0", ''
    if ($LASTEXITCODE -ne 0 -or $versionText -notmatch '(\d+\.\d+\.\d+)' -or [version]$Matches[1] -lt [version]'2.4.4') {
        throw 'The disposable worker needs working WSL 2.4.4 or newer.'
    }
    $report['wsl_version'] = $Matches[1]
    $installed = @(& wsl.exe --list --quiet | ForEach-Object { ($_ -replace "`0", '').Trim() })
    if ($LASTEXITCODE -ne 0 -or $installed -contains $name) { throw 'Could not establish a unique test distribution.' }
    $destination = Join-Path $env:RUNNER_TEMP $name
    if (Test-Path -LiteralPath $destination) { throw 'Refusing an existing import directory.' }
    New-Item -ItemType Directory -Path $destination | Out-Null
    & wsl.exe --import $name $destination $image.FullName --version 2
    if ($LASTEXITCODE -ne 0) { throw 'Real Bravion Windows import failed.' }
    $imported = $true
    $report.windows_import_tested = $true
    $guest = Join-Path $PSScriptRoot 'wsl_guest_acceptance.py'
    Get-Content -Raw -Encoding UTF8 -LiteralPath $guest | & wsl.exe --distribution $name --user root --exec /usr/bin/python3 - setup
    if ($LASTEXITCODE -ne 0) { throw 'Real Bravion interactive account creation failed.' }
    $report.interactive_account_setup_tested = $true
    & wsl.exe --terminate $name
    if ($LASTEXITCODE -ne 0) { throw 'Could not restart the new test distribution.' }
    $uid = (& wsl.exe --distribution $name --exec /usr/bin/id -u | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $uid -ne '1000') { throw 'Real Windows default-user login failed.' }
    $report.windows_first_boot_tested = $true
    Get-Content -Raw -Encoding UTF8 -LiteralPath $guest | & wsl.exe --distribution $name --user root --exec /usr/bin/python3 - smoke
    if ($LASTEXITCODE -ne 0) { throw 'Real WSL2 systemd, sudo or developer tools check failed.' }
    $report.sudo_and_developer_tools_tested = $true
    $report.passed = $true
    Write-Host 'PASS: real Bravion WSL2 import, interactive account setup, default-user login and terminal smoke checks. GUI and GPU remain untested.'
} finally {
    if ($imported) { & wsl.exe --terminate $name | Out-Null }
    $report | ConvertTo-Json | Set-Content -Encoding UTF8 -LiteralPath $ReportPath
    # The entire hosted VM expires after this job; no existing distro is removed.
}
