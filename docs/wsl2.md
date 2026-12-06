# Bravion OS in WSL2

Download the daily `wsl2-amd64` prerelease. It contains a `.wsl` root filesystem,
checksums, import helpers, sources and two independent validation reports.
Windows 11 with current WSL2 is recommended. In PowerShell, after verifying
`SHA256SUMS` and reassembling split parts if present:

```powershell
wsl --import BravionOS C:\WSL\BravionOS .\bravion-os-0.12.0-dev-wsl2-amd64.wsl --version 2
wsl -d BravionOS -u root --exec /usr/sbin/bravion-wsl-setup
wsl --terminate BravionOS
wsl -d BravionOS
```

The interactive setup asks for a username and password and configures UID 1000,
sudo and your default login. There is no default password. An interrupted setup
can be resumed with the same root setup command. The release's `install.ps1`
checks the checksum, native architecture and WSL version before importing, and
does not replace an existing distribution. `test.ps1` runs terminal acceptance.

WSL supplies its kernel, generated DNS configuration and Windows drives. The
rootfs starts systemd in multi-user mode, masks physical boot/network services,
and keeps Windows interoperability paths. COSMIC/desktop applications are
included from the verified desktop base, but a full COSMIC login session is not
started by WSL. WSLg is the mechanism for individual graphical applications.

Publication requires real Windows import, first account/password setup, default
login, systemd, sudo, `/mnt/c`, DNS and native development tools. The independent
`windows-validation.json` identifies the exact source and artifact SHA-256.
Rendered WSLg windows and GPU acceleration remain untested. ARM64 publication
is deferred until native Windows ARM64 WSL2 acceptance can run.

The package follows Microsoft's [custom distribution import guide](https://learn.microsoft.com/windows/wsl/use-custom-distro),
[custom distro format](https://learn.microsoft.com/windows/wsl/build-custom-distro)
and [per-distribution configuration](https://learn.microsoft.com/windows/wsl/wsl-config).
