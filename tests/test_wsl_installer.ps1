# Test the real installer with a fake WSL command. No distributions are imported.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$repo = Split-Path -Parent $PSScriptRoot
$temp = Join-Path ([IO.Path]::GetTempPath()) ('bravion-wsl-tests-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $temp | Out-Null
$originalOS = $env:OS
$originalArch = $env:PROCESSOR_ARCHITECTURE
$originalArch64 = $env:PROCESSOR_ARCHITEW6432
$env:OS = 'Windows_NT'
$env:PROCESSOR_ARCHITECTURE = 'AMD64'
$env:PROCESSOR_ARCHITEW6432 = ''
$global:Calls = @()
$global:FakeVersion = '2.4.4'
$global:FakeInstalled = @()
$global:FakeImportExit = 0
$global:FakeSetupExit = 0
$global:FakeUid = '1000'
function global:wsl.exe {
    $global:Calls += ,@($args)
    $global:LASTEXITCODE = 0
    switch ($args[0]) {
        '--version' { "WSL version: $global:FakeVersion"; return }
        '--list' { $global:FakeInstalled; return }
        '--import' { $global:LASTEXITCODE = $global:FakeImportExit; return }
        '--distribution' {
            if ($args -contains '/usr/sbin/bravion-wsl-setup') { $global:LASTEXITCODE = $global:FakeSetupExit }
            if ($args -contains '/usr/bin/id') { $global:FakeUid }
            return
        }
        '--terminate' { return }
        default { throw "Unexpected WSL command: $args" }
    }
}
function Assert($Condition, [string]$Message) {
    if (-not $Condition) { throw "FAIL: $Message" }
}
function MustFail([scriptblock]$Action, [string]$Pattern) {
    $failure = $null
    try { & $Action } catch { $failure = $_.Exception.Message }
    Assert ($null -ne $failure -and $failure -match $Pattern) "Expected '$Pattern', got '$failure'"
}
try {
    foreach ($script in @('wsl/install.ps1', 'wsl/test.ps1', 'tests/test_wsl_installer.ps1', 'tests/test_wsl_host.ps1', 'tests/test_wsl_image.ps1')) {
        $tokens = $null
        $errors = $null
        [void][System.Management.Automation.Language.Parser]::ParseFile((Join-Path $repo $script), [ref]$tokens, [ref]$errors)
        Assert ($errors.Count -eq 0) "PowerShell parser rejected $script"
    }
    $image = Join-Path $temp 'bravion-os-test-wsl2-amd64.wsl'
    [IO.File]::WriteAllText($image, 'Synthetic archive for installer argument tests only')
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $image).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText(($image + '.sha256'), ($hash + '  ' + (Split-Path -Leaf $image) + "`n"))
    $destination = Join-Path $temp 'install directory with spaces'
    $installer = Join-Path $repo 'wsl/install.ps1'
    & $installer -Image $image -Name BravionTest -InstallLocation $destination
    $imports = @($global:Calls | Where-Object { $_[0] -eq '--import' })
    Assert ($imports.Count -eq 1) 'Import once'
    Assert ($imports[0][2] -eq $destination) 'Preserve spaces in destination'
    Assert ($imports[0][-2] -eq '--version' -and $imports[0][-1] -eq '2') 'Always select WSL2'
    Assert (@($global:Calls | Where-Object { $_[0] -eq '--terminate' -and $_[1] -eq 'BravionTest' }).Count -eq 1) 'Restart only the new distribution'

    $global:Calls = @()
    [IO.File]::AppendAllText($image, 'tampered')
    MustFail { & $installer -Image $image -InstallLocation $destination } 'SHA-256'
    Assert ($global:Calls.Count -eq 0) 'Reject corrupt images before WSL operations'
    [IO.File]::WriteAllText($image, 'Synthetic archive for installer argument tests only')

    $env:PROCESSOR_ARCHITECTURE = 'ARM64'
    MustFail { & $installer -Image $image -InstallLocation $destination } 'does not match'
    $env:PROCESSOR_ARCHITECTURE = 'AMD64'
    $global:FakeVersion = '2.3.0'
    MustFail { & $installer -Image $image -InstallLocation $destination } '2.4.4'
    $global:FakeVersion = '2.4.4'
    $global:FakeInstalled = @('BravionOS')
    MustFail { & $installer -Image $image -InstallLocation $destination } 'already exists'
    $global:FakeInstalled = @()
    [IO.File]::WriteAllText((Join-Path $destination 'existing.txt'), 'preserve me')
    MustFail { & $installer -Image $image -InstallLocation $destination } 'empty installation'
    Assert ((Get-Content -Raw (Join-Path $destination 'existing.txt')) -eq 'preserve me') 'Preserve existing files'

    $global:Calls = @()
    $global:FakeImportExit = 1
    MustFail { & $installer -Image $image -InstallLocation (Join-Path $temp 'failed-import') } 'import failed'
    Assert (@($global:Calls | Where-Object { $_ -contains '/usr/sbin/bravion-wsl-setup' }).Count -eq 0) 'Do not set up after failed import'
    $global:FakeImportExit = 0
    $global:FakeSetupExit = 1
    $global:Calls = @()
    MustFail { & $installer -Image $image -InstallLocation (Join-Path $temp 'failed-setup') } 'setup is unfinished'
    Assert (@($global:Calls | Where-Object { $_[0] -eq '--terminate' }).Count -eq 0) 'Preserve unfinished setup for recovery'
    $global:FakeSetupExit = 0
    $global:FakeUid = '0'
    MustFail { & $installer -Image $image -InstallLocation (Join-Path $temp 'wrong-uid') } 'first login failed'
    Assert (@($global:Calls | Where-Object { $_[0] -eq '--unregister' -or $_[0] -eq '--shutdown' -or $_[0] -eq '--set-default' }).Count -eq 0) 'Never delete distributions or change global WSL defaults'
    Write-Host 'PASS: PowerShell parsing, WSL2 import, checksum, architecture, existing data, failure recovery and default user checks'
} finally {
    Remove-Item Function:\wsl.exe
    $env:OS = $originalOS
    $env:PROCESSOR_ARCHITECTURE = $originalArch
    $env:PROCESSOR_ARCHITEW6432 = $originalArch64
    Remove-Item -Recurse -Force -LiteralPath $temp
}
