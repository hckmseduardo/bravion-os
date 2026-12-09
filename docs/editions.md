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

Derived packaging requires at least **18 GiB free** and a completed matching
native base. A fresh native source build requires **80 GiB free**. Retaining
older native build disks can leave insufficient capacity for the next base
revision; expand storage or arrange an explicit archival plan before that build.

Parallels and WSL overlays restore the same checksum-pinned Rust toolchain,
verify installed compiler/LLVM bytes against the upstream payloads, and compile
and execute Rust before export. This avoids the legacy Debian 12 host `strip`
corruption of LLVM 23 load segments. The independent Windows test compiles Rust
again after import. Native build disks are not modified by this repair.

Temporary edition exports are reclaimed after their verified Actions artifact
transfer. Older exports can be reclaimed only when exact source/payload receipts
and a public release provide a verified recovery copy. Small audit receipts are
retained. Native `nightly-*` build disks, the shared source cache, unknown/busy
directories and tagged/referenced runtime images are preserved.

An always-running final step also stops the exact run/attempt's builder and
removes its local transfer directory, partial exports and abandoned `work-*`
overlays after success, failure or cancellation. Intermediate Docker rootfs
contexts, raw Parallels disks and uncompressed WSL tar files are also disposable;
the native base can regenerate them on retry. Cleanup requires the edition lock;
busy storage, symlinks and mounted scratch trees are refused. A completed export
is kept until upload succeeds. Cleanup failures are reported as job failures.

BuildKit can retain layer caches after an untagged runtime image is removed.
The manual audited-cache recovery workflow handles only the explicitly proved
retired ADD/WORKDIR records, with public-image receipts, successful native-job
timestamps, exact dependency selectors and unchanged native-disk checks.
Other caches and native build disks remain outside that recovery plan.

Run **Daily image releases → all** for the complete release check. The separate
**Release Parallels, Docker and WSL editions** workflow retries editions against
completed matching native storage. Publication runs only from trusted `main`.
Every release is a development prerelease with `SHA256SUMS`, exact build source,
upstream source archives, inventory, notices, provenance and validation reports.
Assets over GitHub's per-file limit are split; follow `REASSEMBLE.txt` before use.

## Validated development downloads

| Edition | Package |
| --- | --- |
| [Parallels ARM64 UEFI](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-parallels-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | PVM ZIP; follow REASSEMBLE.txt for split parts |
| [Docker AMD64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | Portable docker load archive |
| [Docker ARM64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | Portable native ARM64 docker load archive |
| [WSL2 AMD64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-wsl2-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | Importable .wsl package; independently accepted on Windows |

Each release records its own exact Git source in `release-manifest.json`.
Documentation and maintenance-only commits do not change image inputs.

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
