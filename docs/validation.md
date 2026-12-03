# Validation record — automatic image pipeline

The automatic pipeline is under clean-build validation. This document separates verified components from an uncompleted full build.

## Checks executed on 2026-11-18

- Repository checks: 44 Python tests, two Brave launcher tests, source/recipe syntax and manifest checks passed.
- Rust Store: 16 tests passed inside the native ARM64 LFS environment.
- COSMIC pointer helper: five Rust regression tests passed.
- Builder Dockerfile: built successfully for ARM64.
- Image packaging: the current generic packager rebuilt a clean 0.11.1 Raspberry Pi root; FAT and ext4 checks passed, and exported bytes matched their checksum.
- Compression and artifact verification: the newly repackaged test image passed XZ integrity, SHA-256, and a disposable QEMU boot probe through kernel, systemd, and the first-boot service. Its compressed size was 1,029,647,064 bytes; this is a validation artifact, not a new release.

The packaging test reused a prepared root. It does **not** prove the new source compilation stages. Boot probing starts the first-boot service; it does **not** verify graphical login, physical Raspberry Pi hardware, or application installation.

- Parallels packaging: generated a fresh sanitized PVM ZIP from the existing clean ARM64 release. Raw/HDS comparison, ZIP CRC, SHA-256, and the disposable direct-kernel boot probe passed. Compressed size: 1,634,195,588 bytes. Importing this newly assembled bundle in Parallels remains a separate check.

## Faults found and corrected

1. Container restarts discarded virtual filesystem mounts needed by guest build tools. Guest execution now restores them; a regression test failed before the correction and passed afterwards.
2. The inherited source list included five unused SysV-era archives absent from the systemd checksum manifest. One URL failed and aborted downloads. The list now matches the 92 verified systemd sources exactly, covered by a regression test.

3. Build DNS setup now preserves the runtime systemd-resolved symlink, using the private `/run` mount for build-only DNS. A regression test failed before the correction and passed afterwards.
4. Builder images now contain a source snapshot instead of mounting the editable checkout, preventing host edits from silently changing inputs during a build.

5. The empty ARM64 build reached chapter 8, then Expect failed because its 2003 GNU configuration scripts do not recognize AArch64. Expect now uses `config.guess` and `config.sub` from the pinned Binutils archive. The corrected package compiled and installed successfully in that LFS root; a new clean pipeline run was started with the correction.
6. The older AMD64 controller failed to resolve `chroot` through its process PATH. It now invokes `/usr/sbin/chroot`; base-system compilation resumed.

7. Auditing the prepared root revealed nine Python build dependencies absent from the LFS base. Their exact source versions and SHA-256 digests are now pinned, and all nine compiled/installed from source successfully in the base LFS environment, with import checks.
8. The AMD64 libdrm recipe now enables Intel/AMD libraries and builds libpciaccess first. Regression tests verify the flags and dependency order; actual PC GPU operation is not yet tested.
9. Checkpoint input fingerprints allow corrections to unstarted stages while rejecting changes to started/completed stages. Tests cover both cases and shared-helper invalidation. Existing validation state was initialized only after verifying that its original source snapshot matched its recorded hash; the accepted changes affect future runtimes (and, on the older ARM snapshot, future desktop package recipes).

10. Review found missing launcher/builder fingerprint coverage and a mode-change bypass. New regressions failed before the fixes; fingerprints now include the launcher, builder and unclassified inputs, and are checked even when the content digest is unchanged.
11. Review also found that a package failure left a blocking partial image. An injected mkfs failure reproduced this with the old script. Unique attempt staging and ownership receipts now allow retry and recovery of a missing checksum; the same fault test passed with the correction. The reproducible fixture is `tests/integration/package-retry.sh`, intended only for a disposable privileged container.

12. The ARM LFS order omitted libpipeline, causing man-db configuration to fail. Its recipe and verified source already existed. Added it immediately before the failed man-db, preserving the completed prefix. Granular LFS input plans now reject changes to compiled/started recipes and builder controls, while allowing this pending dependency. Six resume tests and real recipe fingerprint tests passed; the resumed pipeline compiled libpipeline and man-db, then completed the LFS stage. Old-plan metadata was derived only from the verified original source snapshot.

13. The completed package chapters do not create the final LFS release identity file. Added guarded finalization before COSMIC compilation; tests verify that it writes `13.0` only after the base completion checkpoint exists. The Parallels validation reuses an independent, filesystem-checked copy of the same verified ARM64 LFS/BLFS cache; target kernel/desktop checkpoints are discarded and rebuilt.

14. A GNU redirect selected an unavailable mirror while fetching libunistring. The official GNU server and an independent mirror supplied byte-identical archives matching the pin. GNU redirect URLs now use the official server. Desktop fingerprints exclude only the transport URL; hashes, names, recipes, paths, order and modes remain checked. Mirror-only and hash-change regressions passed. Existing validation metadata was normalized only after the old evaluator matched its immutable source and the normalized old/new material inputs matched exactly.

## Still pending

- A complete successful run from empty storage through the final artifact check.
- Full AMD64 system compilation and boot.
- Fresh-account graphical and physical hardware tests of newly generated images.

Bootable-image builds only report `IMAGE_COMPLETE` after every stage, compression,
checksum verification, and boot probe succeeds. Their artifact reports explicitly
record graphical and physical tests as false until independently performed.
WSL2 archive validation has a separate scope, described below.

14. The desktop and base source caches can share archive inodes. The WPA D-Bus recipe now skips its redundant copy when source and destination are the same file. A regression reproduces the failure using hard links; the corrected recipe passed and the clean Pi build advanced to COSMIC compilation. Existing build-state input migration was limited to this verified failure boundary and recorded outside the public repository.
15. The next image configuration installs `com.brave.Browser` as a system Flatpak, with its Freedesktop runtime and related extensions, and bundles the signed official Flathub and COSMIC remote descriptors. In the native ARM64 LFS test root the installation completed and the browser executable and runtime were verified. A build receipt records installed refs and commits. Graphical browser launch in the new images is still pending. Per-user remote initialization supports COSMIC applet discovery; the system installation supplies Brave to every account.

16. Launcher regression tests were unintentionally treated as shared image inputs. The evaluator now excludes `desktop/tests` from payload fingerprints; a regression proves that changing a test does not invalidate compiled foundations. Existing build-state normalization was verified against the original immutable source and evaluator, with no recipe changes, before resuming. Unknown non-test build inputs still invalidate all affected stages.

## Experimental WSL2 targets — 2026-12-03

Implemented `wsl2-amd64` and `wsl2-arm64` source-build targets, gzip `.wsl`
packaging, modern WSL configuration, first-run account creation, a PowerShell
importer and a separate Windows smoke script. WSL2 builds skip the guest kernel
and disk partitions. They include the source-built developer tools and apps;
systemd starts a terminal environment with WSL-managed networking and WSLg audio.

Local verification passed:

- `./bravion check`: 59 Python tests, two launcher tests, growth checks, eight
  standalone Rust tests and source/recipe/manifest checks.
- Fifteen WSL-specific Python tests cover target routing, both architecture
  archive roundtrips, credentials and runtime-data exclusion, setuid permissions,
  checksum corruption, overwrite refusal, build fingerprints and account recovery.
- PowerShell 7.7 executed the real installer with a fake `wsl.exe`, covering
  parsing, WSL2 arguments, paths with spaces, version/architecture/checksum
  rejection, existing data, failed import/setup and default-user verification.
- Actionlint and whitespace checks passed. The Windows PowerShell 5.1 installer
  job passed on Windows Server 2025 in source CI run
  [47144946665](https://github.com/hckmseduardo/bravion-os/actions/runs/47144946665).

Follow-up validation on the same day:

- The first native WSL AMD64 build failed during Savannah downloads, before
  compilation. The redirector and direct server timed out. The listed
  NetCologne mirror served all four archives with unchanged pins. A fresh
  storage directory completed source checks and entered the LFS build stage;
  the failed attempt was preserved. No build-state protection was bypassed.
- Source CI run [47146033338](https://github.com/hckmseduardo/bravion-os/actions/runs/47146033338)
  passed the full Rust Store tests, source checks, Windows installer harness and
  a real WSL2 host probe. The probe imported Debian on a disposable Windows
  Server 2025 worker, started the AMD64 WSL2 kernel, and checked Windows drive
  access and DNS. This establishes host availability, not Bravion compatibility.
- The image workflow now transfers verified AMD64 WSL artifacts to a disposable
  Windows worker for real import, interactive account creation, default-user
  login, systemd, sudo and developer tools acceptance. Its report identifies the
  exact image checksum and source commit. GUI/GPU flags remain false. This
  Bravion image job has not completed yet.
- Local checks now include three real PTY harness regressions, covering actual
  interactive password prompts, diagnostic redaction, child failure, missing
  prompts and timeout cleanup. These test the acceptance driver, not Windows.

Archive roundtrips use tiny synthetic filesystem fixtures. They are not Linux
images or downloadable operating systems. No full WSL source compilation,
real Windows import, first login, sudo session or GUI app launch was performed.
Those remain required before calling this a validated Windows release. Build
reports retain `windows_import_tested`, `windows_first_boot_tested`,
`wslg_app_launch_tested` and `hardware_acceleration_tested` as false. See
[wsl2.md](wsl2.md) for the actual Windows validation procedure.
