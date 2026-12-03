#Requires -Version 5.1
# Probe the disposable GitHub Windows VM. This is not a Bravion image test.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or $env:RUNNER_OS -ne 'Windows') {
    throw 'This probe installs Debian and changes the WSL default version. Run only on a disposable GitHub-hosted Windows worker.'
}
$versionText = (& wsl.exe --version 2>&1 | Out-String) -replace "`0", ''
if ($LASTEXITCODE -ne 0 -or $versionText -notmatch '(\d+\.\d+\.\d+)') {
    throw 'The Windows worker does not provide a working modern WSL installation.'
}
$version = $Matches[1]
if ([version]$version -lt [version]'2.4.4') { throw 'The Windows worker needs WSL 2.4.4 or newer.' }
Write-Host $versionText
& wsl.exe --set-default-version 2
if ($LASTEXITCODE -ne 0) { throw 'Could not enable WSL2 on the disposable worker.' }
& wsl.exe --install --distribution Debian --web-download --no-launch
if ($LASTEXITCODE -ne 0) { throw 'Debian host probe could not install. A working WSL2 host is still required.' }
$probe = (& wsl.exe --distribution Debian --user root --exec sh -c 'uname -r; uname -m; test -d /mnt/c && getent hosts github.com >/dev/null' | Out-String).Trim()
if ($LASTEXITCODE -ne 0 -or $probe -notmatch '(?i)microsoft.*wsl2' -or $probe -notmatch 'x86_64') {
    throw "The worker did not start a usable AMD64 WSL2 VM: $probe"
}
$result = [ordered]@{
    scope = 'WSL2 host prerequisites only; Debian probe, not a Bravion root filesystem'
    wsl_version = $version
    kernel_and_architecture = $probe
    windows_drive_and_dns = $true
    bravion_windows_import_tested = $false
    bravion_first_login_tested = $false
    bravion_gui_tested = $false
}
$result | ConvertTo-Json | Write-Host
if ($env:GITHUB_STEP_SUMMARY) {
    Add-Content -LiteralPath $env:GITHUB_STEP_SUMMARY -Value 'Real AMD64 WSL2 host probe passed using Debian, including Windows drive access and DNS. Bravion image import, first login and GUI remain untested.'
}
