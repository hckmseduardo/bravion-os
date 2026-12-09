# Build Bravion automatically

The build entry point is `./bravion build`. Do not run individual package recipes manually.

## Prerequisites

- Docker with privileged Linux containers and support for the target architecture.
- Python 3 on the host to run the CLI.
- A dedicated writable storage directory outside the checkout, with at least 80 GiB free space. An SSD is recommended. Do not disconnect an external build disk while a build runs.
- Preferably 8–16 GiB RAM available to Docker. Start with `--jobs 1` on smaller machines.
- Internet access to upstream archives, Git repositories, and Rust dependencies.

Native ARM64 and AMD64 workers avoid emulation overhead. Docker Desktop or another compatible Linux VM is required on macOS. The image builder is privileged because it mounts its own regular disk-image files. It never chooses or formats a physical drive.

## Generate an image

```sh
git clone https://github.com/hckmseduardo/bravion-os.git
cd bravion-os
./bravion check
./bravion build --target pi4-arm64 --storage /absolute/path/bravion-pi4 --jobs 1
```

Targets:

| Target | Container architecture | Output |
| --- | --- | --- |
| `pi4-arm64` | `linux/arm64` | Pi 4 USB `.img.xz` |
| `parallels-arm64` | `linux/arm64` | Apple Silicon `.pvm.zip` |
| `amd64` | `linux/amd64` | Intel/AMD 64-bit EFI `.img.xz` |
| `docker-amd64` | `linux/amd64` | Terminal edition Docker image + portable `.tar.gz` |
| `docker-arm64` | `linux/arm64` | Terminal edition Docker image + portable `.tar.gz` |

Docker targets use a shorter pipeline: LFS, developer tools, container configuration and rootfs packaging, followed by a real runtime test and `docker save` on the host. They skip kernels, firmware, desktop and disk packaging. Their completion marker is `CONTAINER_COMPLETE`. See the [container guide](containers.md) for running, persistent volumes, transferring images and validation limits.

The Parallels build requires the official ARM64 Tools ISO. On a Mac with Parallels installed, the CLI discovers it automatically. Otherwise pass `--tools-iso /absolute/path/prl-tools-lin-arm.iso`. Obtain it through your own licensed installation. The source repository does not contain it.

## Automatic stages

The CLI builds a Docker image containing a fixed copy of the source, then runs the complete pipeline:

1. Download and verify pinned sources.
2. Build the LFS toolchain and base system.
3. Build networking, SSH, kernel, drivers, and firmware.
4. Build desktop libraries, Rust/Node runtimes, COSMIC, and the Rust Store.
5. Apply branding, first-boot configuration, and display corrections.
6. Package a disk sized from installed contents; check both filesystems.
7. Compress or convert to a Parallels VM bundle.
8. Verify checksums and archive integrity; boot a disposable VM snapshot until the first-boot service starts.

No intermediate hand-built root filesystem, personal VM, or manually installed desktop is required by the pipeline. Native AMD64 and Pi 4 source-to-image builds have completed with verified checkpoints. Current validation scope is recorded in [validation.md](validation.md); the derived editions have additional independent [runtime gates](editions.md).

## Follow progress and resume

```sh
./bravion status --storage /absolute/path/bravion-pi4
```

The CLI streams stage changes. Detailed package logs live inside `build.ext4`; the target state is mirrored to `<storage>/status/status.json`. Final images, checksums, validation JSON, and boot logs are placed in `<storage>/outputs`.

Source transfers stream their archive name, exact requested URL, attempt and
failure reason to Actions and retain them in `pipeline-state/sources.log`.
Downloads use a 20-second connection timeout, a 20-minute transfer limit and
abort transfers below 1 KiB/s for 60 seconds. Three rounds use exponential
backoff (5, then 10 seconds), trying alternate mirrors within each round.
GNU archives try the canonical GNU server, the GNU mirror redirector and the
kernel.org mirror. Each attempt starts a separate temporary file; only a
matching pinned SHA-256 replaces the destination.

To reuse verified sources across builds with different input fingerprints, add
`--source-cache /absolute/path/bravion-source-cache` to the build command. The
daily workflow uses `<storage parent>/source-cache`. Cache entries are keyed by
SHA-256, rechecked before reuse and protected by a per-digest writer lock.
This cache shares archives only; build filesystems and checkpoints remain
isolated. A valid source already present in a build is reused without network
access and can populate the cache. Corrupt or partial files are downloaded again.

To diagnose an existing download failure, dispatch **Build worker preflight**
with `inspect_build` and `inspect_sources_only=true`. To test all source
downloads before compiling, use `test_source_downloads=true`; with
`inspect_build` set, it imports only checksum-verified archives from that old
volume into the shared cache. The old filesystem is mounted read-only with
`ro,noload` under a shared storage lock. No old checkpoints are changed.

AMD64 Mesa builds its shader prerequisites before configuring the enabled Intel,
AMD and software Vulkan drivers: LLVM/Clang 21.1.8, matching SPIR-V LLVM
Translator 21.1.0, libclc SPIR-V targets, SPIRV-Tools and glslangValidator.
Additional archives and SHA-256 pins are in `desktop/amd64-shader-tools.json`;
the SPIRV-Headers revision matches SPIRV-Tools' upstream `DEPS`. Dependencies
build with the selected job limit, without fetching unpinned CMake subprojects.
COSMIC uses an isolated Clang 14 in `/opt/buildtools`; its ELF SONAME alias is
installed and a linked executable is tested before compiling COSMIC. Build
tools under `/opt/buildtools` are excluded from the packaged image.

On a desktop package failure, the package log's tail is included in the Actions
log. To inspect older retained nightly builds, manually dispatch **Build worker
preflight** from `release` or `main` with `inspect_build` set to the 64-character
input fingerprint. It reads the build filesystem with `ro,noload` under a shared
storage lock. Its Clang link/load regression runs in a disposable overlay;
retained files and checkpoint records are never modified. A change to a failed
stage still requires a new full-build storage directory.

Repeat the same build command after a failure. Successful stages have checkpoints. An architecture change or a source change affecting a stage already started requires a new storage directory. Corrections limited to future, unstarted stages can resume automatically: stage input fingerprints verify that all previous inputs are identical, and the transition is recorded. Within an incomplete LFS stage, a pending package can also be added or corrected only when the completed ordered prefix, every started recipe, and the builder/executor inputs remain unchanged. Completed LFS stages cannot be reopened this way. Download mirror URLs are transport metadata: a mirror-only change can resume when the mandatory archive SHA-256 and every material package input stay identical. Do not edit state files to bypass these checks.

Compilation is a long-running task; an ARM Mac emulating AMD64 can take substantially longer. There is no promise that a full desktop build fits a free hosted CI runner's disk, RAM, or job duration.

## What completion means

`IMAGE_COMPLETE` is printed only after the final artifact checks pass. A boot probe proves kernel/systemd startup and initiation of the setup service, not a complete graphical login or physical-device compatibility. Artifact reports keep those independent tests explicitly separate. See [installation.md](installation.md) for testing the result.

## GitHub Actions

`Source checks` runs on pushes and pull requests using a hosted Ubuntu worker.

### Daily public images

`Daily image releases` (`.github/workflows/nightly-images.yml`) checks `main` every
day at **03:17 UTC**. GitHub can delay scheduled jobs. After this workflow is merged
into the default branch, it can also be started from Actions → Daily image releases
→ Run workflow, selecting all targets or a single target.

- Primary targets are Raspberry Pi 4 ARM64 and **experimental AMD64**. They finish
  before the derived generic Parallels ARM64, Docker AMD64/ARM64 and WSL2 AMD64
  editions. Each edition has independent acceptance/publication gates; see
  [daily editions](editions.md). WSL ARM64 stays disabled without a real Windows
  ARM64 WSL2 validation host.
- The planner fingerprints tracked image inputs: source contents, paths, executable
  modes, symlinks, `VERSION`, and release tooling. Documentation-only and test-only
  commits do not trigger recompilation. Untracked build output is ignored.
- A target is skipped only when those inputs already have a complete published
  release. A first run, missing release or failed build is retried. There is no
  timestamp cutoff that could lose changes during a failed or delayed run.
- Changed material OS stage inputs use new storage. Controller or release-tooling
  changes can reuse an existing directory only when a trusted main source
  proves that all other tracked system inputs, the complete stage plan and every
  stage input fingerprint are identical. Either target's immutable tag or a
  verified revision in the most recent 128 main-history commits can establish
  the input revision. A reused directory keeps its original name; later attempts
  also verify its updated controller digest against these trusted revisions.
  Historical controllers are parsed as metadata and never imported or executed;
  only supported literal plans and matching input-reader definitions are used.
  Conflicting source tags block reuse. The normal compiler guards independently validate all started
  stages; no checkpoint is reset. Retrying identical inputs resumes their
  checkpoints. Before branding strips debug sections, the controller stops only
  leftover processes executing inside the two build guest roots, using stable
  process handles and a bounded graceful shutdown. Builds run for at most 23 hours per attempt; a later daily run or
  manual retry can resume a longer build. Never bypass checkpoint validation.
- The existing `./bravion build` must pass compilation, packaging, SHA-256, archive
  integrity and the kernel/first-boot service boot probe. Release staging verifies
  the compressed image against its validation report and checksum again.
- Compressed images, validation reports, optional boot logs, source provenance and
  `SHA256SUMS` are transferred to a hosted publisher. Raw images and build storage
  stay on the native worker. Files over 1,900 MiB are split into ordered parts,
  with `REASSEMBLE.txt` instructions and a checksum of the reconstructed image.
- Assets are uploaded to a **draft** and only published as a development
  **prerelease** after every remote asset's name, size, SHA-256 and upload state
  match. Authenticated listing recovers drafts hidden by the tag endpoint, and
  matching uploaded files are reused. Failed uploads leave a draft
  for retry. Existing public assets are never overwritten. Releases use tags of
  the form `nightly-<target>-<input fingerprint>`, pointing at the exact build
  commit. These builds do not imply verified graphical login or physical hardware
  compatibility, and do not replace stable releases.

`Resume one verified image` can resume a failed target independently while the
other architecture is still building. Supply the original source commit and
fingerprint; main ancestry, registry connectivity and all existing build and
publication checks remain mandatory. Recovery requires independently verified
existing storage and fails instead of allocating a fresh filesystem when no
compatible checkpoint can be proved. The daily workflow's manual `existing_only`
option applies the same protection to a recovery test of both targets.
`Publish verified image assets` retries
publication without recompiling: supply a completed daily/resume workflow run
with a successful build/upload, plus its original target, commit and fingerprint.
The current publisher verifies the original checkout and transferred receipts;
it does not change the build's source identity or overwrite an existing public release.

### Worker setup

Register trusted native **Linux** workers in this repository with the custom label
`bravion-arm64` (AArch64) or `bravion-amd64` (x86-64). Each needs Python 3.11+, Bash,
Git, XZ, access to privileged Docker, at least 80 GiB free for a fresh build and
preferably 8–16 GiB RAM. Register workers before starting image jobs.

`Build worker preflight` checks both registered workers when its workflow changes
on `release` or `main`, and can also be dispatched manually after promotion. It
reports native architecture, Python, CPU, RAM, free storage and write access;
tests Docker using the builder's pinned Debian base and a temporary 64 MiB ext4
file mounted through a privileged container; and runs the repository source
checks. The probe does not compile Bravion or publish an image. A passing probe
verifies worker prerequisites, not completion of a full operating-system build.

Make `/var/lib/bravion-builds` writable by the worker account, or set the repository
Actions variable `BRAVION_STORAGE_ROOT` to another dedicated storage parent.
New daily storage is `<parent>/nightly-<target>-<input fingerprint>`; the workflow
prints the selected path when an identical system payload reuses older storage.
Retain failed
storage when resuming; after successful publication, old build directories can
be archived or removed by the operator to recover space. The workflow does not
automatically delete build state. Filesystem-free blocks are returned to sparse
backing files when builds exit; live files and checkpoints are retained.
After success, failure or cancellation, build jobs stop only their own labelled
builder and remove their local Actions transfer directory, partial `.part`/`.tmp`
exports and abandoned WSL packaging directories. Cleanup takes the build lock
and refuses symlinked paths or mounted scratch trees. Completed outputs, logs,
checkpoints, native disks and the shared source cache are retained for recovery;
no global Docker prune runs. Cleanup errors fail the job visibly. The uploaded
Actions artifacts expire after seven days; published GitHub Release assets remain
available.

The planner and native compiler have read-only repository permissions. Only the
hosted publication job receives `contents: write` and artifact read access, using the built-in
`GITHUB_TOKEN`; no personal token is needed. Image jobs only accept `main` and
never run untrusted pull requests. Native builds share the existing per-target
concurrency lock with manual builds.

### Manual and Parallels images

`Generate image` keeps its existing workflow-dispatch entry point for all three
targets and retains outputs on the worker. Parallels requires the official local
Tools ISO at the automatic Mac discovery path. This Tools-including CLI variant
remains a manual, local-output build. The daily generic Parallels UEFI edition
uses no proprietary Tools input and publishes an importable PVM after actual
firmware disk boot, archive and disk conversion checks pass. A hosted worker is
not promised to have enough disk, RAM or time for full operating-system compilation.
