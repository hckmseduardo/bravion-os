# Daily Parallels, Docker and WSL releases

The daily image workflow checks at **03:17 UTC**. It builds the established
AMD64 and Pi 4 images first, then creates the editions below from independently
verified native build storage. Unchanged published inputs are skipped. Each
edition publishes independently after its own checks succeed. A failed download,
build, import, smoke test or incomplete upload cannot advance its release marker.

The privileged Linux workers remain `bravion-amd64-01` and `bravion-arm64-01`.
They run one job at a time. Edition builders use one compiler job, at most three
CPUs and 5 GiB RAM. Existing build disks are mounted **read-only**; writable
overlays and temporary export files have their own directories. Completed LFS
and desktop inputs, the target plan, exact Git source and protected stage
receipts must agree before a base can be reused. Changed system inputs require
the regular primary build, not an old published rootfs.

Run **Daily image releases → all** for the complete release check. The separate
**Release Parallels, Docker and WSL editions** workflow retries editions against
completed matching native storage. Publication runs only from trusted `main`.
Every release is a development prerelease with `SHA256SUMS`, exact build source,
upstream source archives, inventory, notices, provenance and validation reports.
Assets over GitHub's per-file limit are split; follow `REASSEMBLE.txt` before use.

## Parallels on Apple Silicon

The ARM64 edition provides a `.pvm.zip` containing an importable VM and Parallels
disk. Verify the checksums, unzip and open the `.pvm` in Parallels Desktop on the
Mac mini M4. Choose **I Copied It** if asked. Keep UEFI and the supplied NVMe disk.
The first-boot console creates your administrator account; no password is bundled.
Prefer 4 CPUs and 8 GiB or more VM memory when available.

The generic kernel supports ACPI, EFI, NVMe and VirtIO. Its fallback EFI loader
boots from the disk through QEMU's ARM64 UEFI firmware, without direct kernel
injection. The test requires systemd and the first-boot account service. Export
also requires a byte-equal raw/Parallels disk conversion and ZIP integrity check.

Proprietary Parallels Tools are optional and are **not** bundled. They can be
installed later from your licensed Parallels installation. Automated UEFI boot
does not certify a native Parallels graphical session, display resizing or M4
hardware graphics. Those remain destination-machine tests.

## Docker AMD64 and ARM64

Both native architectures package the current source-built LFS base, pinned
developer tools and runtime configuration. Download the release's `.tar.gz`,
verify its checksum and run `docker load --input <archive>`. `README.txt` includes
the exact tag and persistent home/project volume commands. No registry is used.
These daily editions supersede the old 3 December AMD64 preview for new downloads;
the historical release remains available.

Acceptance runs the real image as UID/GID 1000, C and Rust compilation, Python
SSL/sqlite, HTTPS and Git connectivity, user npm installation, persistence across
containers, signal forwarding and save/load image identity. Docker supplies the
host kernel. This is the terminal/developer edition; COSMIC is in the VM editions.

## WSL2 AMD64

See [WSL2 import and validation](wsl2.md). Publication requires an independent
GitHub-hosted Windows job to import the actual checksummed artifact with
`wsl --import --version 2`, create a user/password interactively, restart with
UID 1000, and verify systemd, sudo, Windows drives, DNS and developer tools.
A Linux archive check alone does not qualify for a WSL release.

The ARM64 rootfs packager has archive/ELF tests but is not enabled for daily
publication until an actual ARM64 Windows WSL2 validation host is available.
The Linux ARM64 worker cannot replace that runtime test. WSLg rendered windows
and GPU acceleration are not certified by the terminal acceptance tests.
