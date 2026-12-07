# Validation record — automatic image pipeline

Validation is recorded separately for each target. The Docker terminal result covers userspace on Docker's host kernel. Disk-image, desktop and hardware checks are recorded below.

## Daily development images, December 2026

- Native AMD64 and Pi 4 ARM64 source-to-image builds completed with protected
  checkpoint resumes, packaging/filesystem checks, SHA-256, compression checks
  and kernel/systemd/first-boot boot probes. The final original validation run
  was [47708899418](https://github.com/hckmseduardo/bravion-os/actions/runs/47708899418).
  An unchanged-source run confirmed that already published inputs skip compilation.
- Daily Docker AMD64 and ARM64 editions passed actual image load/identity,
  UID/GID 1000, developer tools, C/Rust compilation, Python SSL/sqlite,
  HTTPS/Git, user npm CLI, volume persistence and PID1 signal forwarding checks.
  Each architecture has its own portable archive and acceptance report.
- The generic Parallels ARM64 edition passed raw/Parallels disk equality,
  archive integrity and actual QEMU UEFI firmware disk boot through kernel,
  systemd and the first-boot account service. This check does not inject a kernel
  with `-kernel`. The PVM excludes proprietary Tools. Download split parts and
  follow `REASSEMBLE.txt` before unzipping the PVM.
- WSL2 AMD64 passed strict native archive/account/ELF checks and an independent
  [Windows acceptance job](https://github.com/hckmseduardo/bravion-os/actions/runs/47729623525/job/146348737110)
  importing the exact artifact, creating a user/password on a real PTY,
  restarting with UID 1000, and testing systemd, sudo, Windows drives, DNS,
  developer tools and actual C/Rust compilation. The host used WSL 3.0.5.
  `windows-validation.json` identifies the source and whole-artifact checksum.
  Linux packaging alone cannot publish a WSL release.
- Parallels and WSL additionally require original pinned Rust compiler/LLVM
  payload hashes and actual native Rust compilation. A real Windows test exposed
  legacy Debian 12 `strip` 2.40 corrupting LLVM 23 ELF load segments despite a
  successful exit status. The same pinned payload reproduces exit 139 after that
  strip and works unmodified. The edition overlay restores those exact upstream
  components; the original native checkpoint disks remain read-only.
- The release boundary verifies all transferred files and remote asset
  size/digest/state before publishing a draft. Independent anonymous downloads
  verify complete public archives, split reassembly and every asset checksum.

The [development release receipts](https://github.com/hckmseduardo/bravion-os/releases)
and [edition guide](editions.md) record the current per-target scope. Physical
PC/Pi boot, fresh native Parallels graphical login on the M4, WSLg rendered
applications and GPU acceleration remain separate tests. WSL ARM64 publication
is disabled until a working Windows ARM64 WSL2 acceptance host is available.

**Known primary desktop limitation:** the earlier AMD64 PC snapshot retains
the Rust compiler damaged by the legacy host strip step. A read-only native
probe reproduced its segmentation fault; firmware boot checks did not exercise
that compiler. Docker installs intact pinned components, and the new Parallels
and WSL overlays restore and test them. Correcting the original completed base
stage requires a fresh native build and its own validation. The original
native build disks were preserved; fresh base revisions still require at least
80 GiB free storage per worker.

The sections below preserve the earlier validation history.

## Docker terminal edition checks on 2026-12-03

- Source checks pass: 57 Python regression tests, two Brave launcher tests, the growth checks and eight standalone Rust tests. Eleven container regressions cover target plans, architecture-specific LFS inputs, CLI commands, locked accounts, DNS configuration, archive contents/checksums, runtime architecture and failure reporting.
- A native AMD64 Docker test passed using a minimal ELF **test fixture**: runtime image packaging, UID/GID 1000, writable home/workspace, Docker DNS injection, persistent project volume, signal forwarding, rejection of missing developer tools and a checksummed Docker save/load round trip. The fixture is not a Bravion distribution build.
- GitHub workflow syntax and Compose configuration checks pass. A manual native-worker container workflow is included; no registry upload is performed by it.
- The first native source-build attempt exposed timeouts on the GNU Savannah download host. The official download mirror responds; source fetching now uses it with the original mandatory MD5/SHA-256 checks. A retry uses fresh storage, preserving checkpoint protections.

- The full native AMD64 source build completed from initially empty storage with checkpointed resumes: 22 bootstrap recipes and 88 chroot recipes. Its final compiler target is `x86_64-pc-linux-gnu`.
- The first run exposed an inherited AMD64 source mismatch: the OpenSSL recipe requires 3.5.9 while the common list contains 3.6.1. A separate checksum-pinned `target-sources` stage now fetches the required archive before LFS. A regression failed before the fix and passed afterwards. Normal Runner auditing accepted only unstarted stage changes; completed compiler fingerprints and every started recipe remained unchanged.
- The actual `bravion-os:0.12.0-dev-amd64` image passed non-root tool execution, C/Rust compilation, certificate checks, interactive terminal login, Python modules, external DNS/HTTPS/Git, offline user npm/Cargo CLI installation, C++, persistent home/project volumes, clean termination and a checksum-verified Docker save/load round trip. This is independent of the minimal fixture above.
- `CONTAINER_COMPLETE` succeeded. The portable image, source bundle, checksums and independent validation/acceptance receipts are provided with the [AMD64 development preview](https://github.com/hckmseduardo/bravion-os/releases/tag/v0.12.0-dev-docker-amd64.1). The build's isolated smoke report leaves network testing false; the separate acceptance report records successful external network tests.

ARM64 runtime execution was untested at that historical snapshot; the later daily native ARM64 acceptance is recorded above. See [containers.md](containers.md) for current commands and scope.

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

- Fresh-account graphical and physical hardware tests of newly generated images.
- Native M4 graphical login and WSLg/GPU validation, beyond automated firmware
  boot and terminal acceptance.

A build only reports `IMAGE_COMPLETE` after every stage, compression, checksum verification, and boot probe succeeds. Per-target artifact reports explicitly record graphical and physical tests as false until independently performed.

14. The desktop and base source caches can share archive inodes. The WPA D-Bus recipe now skips its redundant copy when source and destination are the same file. A regression reproduces the failure using hard links; the corrected recipe passed and the clean Pi build advanced to COSMIC compilation. Existing build-state input migration was limited to this verified failure boundary and recorded outside the public repository.
15. The next image configuration installs `com.brave.Browser` as a system Flatpak, with its Freedesktop runtime and related extensions, and bundles the signed official Flathub and COSMIC remote descriptors. In the native ARM64 LFS test root the installation completed and the browser executable and runtime were verified. A build receipt records installed refs and commits. Graphical browser launch in the new images is still pending. Per-user remote initialization supports COSMIC applet discovery; the system installation supplies Brave to every account.

16. Launcher regression tests were unintentionally treated as shared image inputs. The evaluator now excludes `desktop/tests` from payload fingerprints; a regression proves that changing a test does not invalidate compiled foundations. Existing build-state normalization was verified against the original immutable source and evaluator, with no recipe changes, before resuming. Unknown non-test build inputs still invalidate all affected stages.
