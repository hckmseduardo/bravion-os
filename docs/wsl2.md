# Bravion OS inside Windows with WSL2

Bravion has experimental `wsl2-amd64` and `wsl2-arm64` build targets. They package
the same source-built LFS system, developer tools, COSMIC applications and Bravion
Store into a compressed `.wsl` root filesystem. Windows supplies the WSL2 kernel,
networking, Windows drive integration and WSLg display/audio servers.

**Status:** the build targets, archive checks, account setup and Windows scripts
are implemented. A complete source build and a real Windows import, first login
and application launch still need validation. There is no published WSL binary
download yet. Passing source tests does not establish Windows compatibility.

## Build

Use a native Linux Docker worker, or an existing WSL2 Linux distribution with
Docker integration enabled. On Windows, run the following in that Linux shell,
not PowerShell. Store build data in its Linux filesystem for performance.
See [building.md](building.md) for the shared Docker, disk and memory requirements.
The full source build needs at least 80 GiB free and preferably 8–16 GiB RAM.

```sh
# Intel or AMD Windows PC
./bravion build --target wsl2-amd64 --storage "$HOME/bravion-build-wsl-amd64" --jobs 1

# Windows on ARM; use an ARM64 builder
./bravion build --target wsl2-arm64 --storage "$HOME/bravion-build-wsl-arm64" --jobs 1
```

The pipeline skips kernel compilation and disk partitioning. It builds the base,
libraries, runtimes and applications, applies WSL configuration, packages a tar,
compresses it with gzip and verifies the exported files, ELF architecture,
permissions, credential hygiene and SHA-256 checksum. It preserves checkpoints
and the same source-change protections as the other targets. Use a separate
storage directory for each target.

Outputs include:

- `bravion-os-VERSION-wsl2-amd64.wsl` or `bravion-os-VERSION-wsl2-arm64.wsl`;
- the adjacent `.wsl.sha256` checksum;
- `install.ps1` and `test.ps1`;
- `wsl2-ARCH-validation.json`, which explicitly records Windows checks as untested;
- an intermediate uncompressed `.tar`, which is not needed for installation.

The manual **Generate image** GitHub workflow also accepts both WSL targets. It
requires a trusted, registered Docker worker labeled `bravion-wsl2-amd64` for
AMD64 or `bravion-arm64` for ARM64. The optional `checkpoint_name` reuses a named
directory under `storage_root`, with the normal target/source protections.
Selecting a target does not publish a release automatically.

After archive verification, the workflow retains the WSL image, checksum,
scripts and archive report as a GitHub Actions artifact for seven days. For
AMD64 it then imports those exact bytes on a disposable Windows Server 2025
worker, exercises interactive username/password setup through a real terminal,
restarts the distribution, checks the default UID, and runs the systemd, sudo
and developer tools smoke checks. Its independent Windows report includes the
image SHA-256 and source revision. The test password is random, temporary and
never shipped in a release or printed. Existing distributions are not removed.

This job does not validate GUI rendering or hardware acceleration. Those fields
remain false in its report. ARM64 still needs an ARM64 build worker and native
Windows on ARM validation; an AMD64 Windows result cannot validate ARM64.

## Install on Windows

Use Windows 11, or Windows 10 build 19044 or later, with virtualization enabled
and WSL **2.4.4 or later**. This minimum provides the modern `.wsl` installation
format as well as systemd. Choose AMD64 for Intel/AMD PCs and ARM64 for Windows on
ARM; WSL does not translate between these two Linux architectures.

If WSL is not installed, run this in **administrator PowerShell** and restart
Windows if requested:

```powershell
wsl --install --no-distribution
```

For an existing WSL installation:

```powershell
wsl --update
wsl --version
```

Copy the generated `.wsl`, its `.wsl.sha256`, `install.ps1` and `test.ps1` into a
Windows folder. Open ordinary PowerShell in that folder and run:

```powershell
.\install.ps1 -Image .\bravion-os-VERSION-wsl2-amd64.wsl
```

The installer checks the checksum, CPU architecture, WSL version, distribution
name and destination directory before importing with `--version 2`. It asks you
to create a Linux username and password, then restarts only this distribution.
It preserves existing distributions and the global WSL default. It does not
download anything or change PowerShell execution policy. Follow your Windows
policy for running a reviewed local script.

For a second instance or a different drive, use a unique name and empty folder:

```powershell
.\install.ps1 -Image .\bravion-os-VERSION-wsl2-amd64.wsl -Name BravionDev -InstallLocation D:\WSL\BravionDev
```

Launch and validate:

```powershell
wsl -d BravionOS
.\test.ps1
.\test.ps1 -RequireWSLg
```

The smoke check verifies WSL2, the non-root account, systemd, DNS, the Windows C
drive, sudo, developer tool versions and a compiled C program. The optional
WSLg check tests the GUI environment and sockets. Then open an actual app and
confirm that it renders and accepts input:

```powershell
wsl -d BravionOS --exec pi-ai-tools
```

Use `-Name BravionDev` in the test script if you chose a different instance name.
Source CI tests the installer with a fake WSL command; it does not import a real
distribution. Keep Windows smoke results separate from build archive reports.

## Modern installation and manual import

After verifying the checksum, WSL 2.4.4+ can also open the `.wsl` file directly or
install it with:

```powershell
wsl --install --from-file .\bravion-os-VERSION-wsl2-amd64.wsl
```

Its first-run command creates UID 1000 and sets the default account. Bravion also
includes a Windows Terminal profile using its navy, silver, cyan and violet
palette. No Microsoft Store listing or `wsl --install BravionOS` catalog entry is
claimed.

For a manual import, explicitly select WSL2 and run account setup as root:

```powershell
wsl --import BravionOS D:\WSL\BravionOS .\bravion-os-VERSION-wsl2-amd64.wsl --version 2
wsl -d BravionOS -u root --exec /usr/sbin/bravion-wsl-setup
wsl --terminate BravionOS
wsl -d BravionOS
```

If password setup is interrupted, run the setup command again. It resumes the
same pending account; it never assigns a shared password. Restart this instance
after successful setup so the default user takes effect. The script reports a
failed import or login and leaves the imported instance available for diagnosis.

## Differences from a bootable Bravion image

- WSLg displays individual Linux application windows within Windows. The COSMIC
  greeter and full desktop session do not start automatically.
- This initial profile uses Mesa software rendering. GPU acceleration, Vulkan,
  Flatpak app behavior, audio and full COSMIC sessions need independent Windows
  testing; installed packages do not imply those integrations work.
- WSL creates DNS and host files and manages networking. NetworkManager,
  systemd-networkd, resolved, Pi setup/growth services and the SSH server are
  masked. WSLg supplies audio; the guest PipeWire daemons are masked as well.
- No kernel, initramfs, boot partition, physical-device setup or personal home
  directory is exported. SSH host keys and machine identity are generated on
  the destination if needed.
- Build and install inside the Linux filesystem, such as `/home/yourname`, for
  normal Linux permissions and performance. Windows files remain under `/mnt/c`.
- Bravion is built from LFS. It does not provide Ubuntu's `apt` package manager.

Microsoft references: [custom distribution packaging](https://learn.microsoft.com/en-us/windows/wsl/build-custom-distro),
[manual import](https://learn.microsoft.com/en-us/windows/wsl/use-custom-distro),
[WSL configuration](https://learn.microsoft.com/en-us/windows/wsl/wsl-config), and
[WSLg applications and limitations](https://learn.microsoft.com/en-us/windows/wsl/tutorials/gui-apps).
