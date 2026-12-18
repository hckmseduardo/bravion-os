<div align="center">

<img src="branding/bravion-os.png" width="112" alt="Bravion OS emblem">

# Bravion OS

### A Linux workspace for developers building with AI.

Built from source with **Linux From Scratch**. A **COSMIC + Wayland** desktop, a **Rust app store**, and a foundation for coding, automation, and robotics.

[![Checks](https://github.com/hckmseduardo/bravion-os/actions/workflows/checks.yml/badge.svg)](https://github.com/hckmseduardo/bravion-os/actions/workflows/checks.yml)
![Stage: experimental](https://img.shields.io/badge/stage-experimental-orange)
![Desktop: COSMIC / Wayland](https://img.shields.io/badge/desktop-COSMIC%20%2F%20Wayland-55c5d4)

**[Português](README.pt-BR.md)** · **[Build guide](docs/building.md)** · **[Installation](docs/installation.md)** · **[Contributing](CONTRIBUTING.md)**

</div>

![Original Bravion wallpaper](branding/bravion-wallpaper.png)

## Your system. Your tools. Your automation.

Bravion brings an AI-oriented development workspace to a Linux system built from source. Start with a usable desktop, connect to your network, and choose the tools you need. Keep your projects, terminal, editor, browser, and AI clients in one environment.

The project began on Raspberry Pi 4 and expanded to Apple Silicon virtual machines. An Intel/AMD PC edition is under development. The long-term direction is a practical base for AI-assisted software development, automation, and robotics; **ROS, robot control stacks, and real-time guarantees are not included today**.

> **Development releases:** the daily GitHub Actions pipeline builds changed sources and publishes only images that pass their checks. Native AMD64 and Pi 4 builds and firmware/kernel boot checks have passed. Docker, generic Parallels UEFI and WSL2 editions have separate acceptance gates. These are development prereleases; physical hardware, native Parallels graphical sessions and WSLg/GPU coverage are documented separately.

## What is inside

| Component | Purpose |
| --- | --- |
| Linux From Scratch + systemd | A Linux base compiled from source |
| COSMIC + Wayland | Desktop, workspaces, settings, terminal, files, and editor |
| Bravion Store, written in Rust | Visual app cards, install/retry/open actions, progress, and installation logs |
| Git, Rust, Node.js, and npm | Developer tools available in the ARM64 desktop image |
| Brave | Preinstalled system Flatpak, including its runtime, Wayland and a VM rendering fallback |
| Flatpak | Flathub and the official COSMIC repository configured for COSMIC Store |
| PipeWire + WirePlumber | Audio and microphone session management |
| NetworkManager | Ethernet and Wi-Fi configuration |
| OpenSSH | Remote terminal access using SSH keys |

Current desktop builds include the Brave Flatpak and preconfigured repositories. The historical 0.11.1 images used the native browser.

The store offers Codex, Claude Code, Grok Build, VS Code, and optional desktop clients. Availability and authentication depend on each publisher. **Installing a client does not include a subscription, API credit, or account.** The store selects ARM64 or AMD64 downloads according to the guest architecture; architecture selection has regression tests. Fresh graphical application installation remains a separate desktop test.

New builds also configure the official signed Amazing Chat Flatpak repository for COSMIC Store and offer Amazing Chat in Bravion Store. Both stores use the same application and installation. See [Amazing Chat installation and updates](docs/amazing-chat.md), including instructions for existing images.

## Platform status

| Target | Architecture | Current state |
| --- | --- | --- |
| Raspberry Pi 4, USB boot | ARM64 / AArch64 | Native source build and QEMU kernel boot passed; physical Pi boot remains untested |
| Parallels on Apple Silicon | ARM64 / AArch64 | Generic UEFI PVM edition; firmware boot and converted disk checks passed; native M4 graphical session untested |
| Intel and AMD 64-bit PCs | x86-64 / AMD64 | Experimental bootable development image; source build and QEMU UEFI boot passed; physical PCs untested |
| UTM on Apple Silicon | ARM64 / AArch64 | Historical development target; current revision not validated |
| Docker terminal edition | ARM64 and AMD64 | Native developer-tool, network, persistence, signal and archive acceptance; daily portable releases |
| WSL2 | AMD64 | Importable rootfs; publication requires actual Windows import, account, systemd, sudo and tool acceptance; ARM64 disabled without a validation host |

**AMD64 means x86-64 for both Intel and AMD processors. It does not mean ARM64.** The Raspberry Pi image and the Apple Silicon VM image have different boot requirements and are not interchangeable.

## Try an image

Download from [development releases](https://github.com/hckmseduardo/bravion-os/releases). Each target has an independent release and validation report:

| Target | Package | Intended use |
| --- | --- | --- |
| `pi4-arm64` | `.img.xz` | Flash a USB drive with Raspberry Pi Imager → Use custom |
| `amd64` | `.img.xz` | Experimental UEFI PC disk image |
| [parallels-arm64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-parallels-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | `.pvm.zip` | Reassemble split parts if present, unzip and open the `.pvm` on Apple Silicon |
| [docker-amd64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883), [docker-arm64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | `.tar.gz` | Load the matching native architecture with `docker load` |
| [wsl2-amd64](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-wsl2-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) | `.wsl` | Import with `wsl --import --version 2` after Windows acceptance passes |

Verify `SHA256SUMS` and the whole-file checksum before use. Large downloads are split into ordered parts; follow `REASSEMBLE.txt`. Releases include provenance and validation reports. The [daily edition guide](docs/editions.md) describes acceptance and import details. The old 3 December manual Docker preview remains historical; use daily Docker releases for current sources.

Compressed download size reflects the packaged contents. The Parallels guest has a larger expanding virtual disk for installation and use; that capacity is not the download size.

Read the [installation guide](docs/installation.md) before flashing or importing an image. First boot creates your own account and password. There is no default login password and no preconfigured Wi-Fi password.

## What changed in 0.11.1

- Corrected COSMIC's absolute pointer mapping for the **Parallels Virtual Mouse**, so it addresses the complete extended desktop and selects the correct output for clicks.
- Preserved a tested two-display layout: 1920×1080 per display, positioned side by side.
- Added the VirtIO VSOCK kernel module required by the Parallels Tools daemon.
- Disabled the vendor graphical Tools client whose GNOME/KDE resolution integration did not configure COSMIC reliably. The Tools daemon remains usable.
- Used shared-memory screencopy for Workspaces to avoid the observed VirtIO DMA-BUF protocol failure.
- Included the user's local CLI directory in interactive shell `PATH`.

The pointer change is scoped to the named Parallels virtual device. It does not replace the mapping for physical Raspberry Pi input devices. See [the correction source and tests](patches/cosmic/absolute_pointer.rs).

## Build and inspect

Start by inspecting the source and running the lightweight checks:

```sh
git clone https://github.com/hckmseduardo/bravion-os.git
cd bravion-os
make check
```

`make check` requires Python 3 and Bash. If `rustc` is available, it also runs the standalone pointer regression tests. To test the Rust store, use Linux with the GTK 3 development libraries installed:

```sh
cargo test --locked --manifest-path ai-tools/Cargo.toml
```

### One command, from sources to image

Install Docker, then choose a target and a dedicated storage directory:

```sh
# Raspberry Pi 4, USB boot
./bravion build --target pi4-arm64 --storage /path/to/build-pi4

# Apple Silicon Mac with Parallels installed
./bravion build --target parallels-arm64 --storage /path/to/build-parallels

# Intel / AMD 64-bit PC
./bravion build --target amd64 --storage /path/to/build-amd64
```

The command creates the isolated builder, downloads and verifies sources, builds LFS and the desktop, applies corrections, compiles the Rust store, packages a content-sized disk, compresses it, and runs integrity and boot checks. **No manual package compilation or intermediate image assembly is required.** Outputs appear in `<storage>/outputs`; status is available through:

```sh
./bravion status --storage /path/to/build-pi4
```

Re-run the same build command to resume completed stages. A storage directory belongs to one target. Corrections limited to stages that have never started can resume automatically. An incomplete LFS stage also validates individual package checkpoints; compiled or started recipes remain protected. Changes to verified prior inputs require a new directory. Start with `--jobs 1` on memory-constrained machines. Allow **at least 80 GiB free disk space** and preferably 8–16 GiB of builder RAM. Emulated builds can take substantially longer than native builds.

Docker must support privileged Linux containers and the requested architecture. The direct Parallels CLI variant obtains the official ARM64 Tools ISO from the local Mac installation, or from `--tools-iso /path/to/prl-tools-lin-arm.iso`; this proprietary input is not in the repository. The daily generic UEFI edition does not bundle or require Tools. Flashing/importing and first-boot account setup happen after generation.

See the [build guide](docs/building.md) for prerequisites, checkpoints, logs, and validation scope. Pinned inputs and automated generation do not imply bit-for-bit reproducibility. Brave and its runtime are provisioned from the current signed Flathub refs at configuration time; `/usr/share/bravion/flatpak-build.txt` records the installed commits. Fresh builds can therefore contain different Flatpak versions.

### Run the terminal edition in Docker

Download a [daily Docker development release](https://github.com/hckmseduardo/bravion-os/releases), its archive and checksum sidecar, then load and run it. For AMD64:

```sh
sha256sum -c bravion-os-0.12.0-dev-docker-amd64.tar.gz.sha256
docker load --input bravion-os-0.12.0-dev-docker-amd64.tar.gz
docker run --rm -it --init \
  --mount type=volume,src=bravion-home,dst=/home/bravion \
  --mount type=volume,src=bravion-projects,dst=/workspace \
  bravion-os:0.12.0-dev-amd64
```

Native AMD64 and ARM64 runtime acceptance includes developer tools, C/Rust compilation, Python SSL/sqlite, HTTPS/Git, user npm installs, persistent volumes, signals and archive loading. Use the ARM64 archive and `bravion-os:0.12.0-dev-arm64` tag on ARM64. The runtime runs as an unprivileged developer using Docker's host kernel. COSMIC and the graphical Store belong to the VM/hardware editions. Fresh source builds require privileged Docker and 80 GiB free. See [Docker workspaces and portable archives](docs/containers.md) and [WSL2 import](docs/wsl2.md). No registry image is published.

## Repository map

```text
ai-tools/             Rust source for Bravion Store
branding/             Original Bravion artwork and identity installers
build/                LFS ARM64 bootstrap, source fetching, kernel, firmware
build/scripts/        Generated LFS package installation commands
containers/           LFS terminal edition, runtime Dockerfile and Compose setup
research/             LFS manifests and license references
desktop/              Desktop integration and image packaging
desktop/generated/    Package scripts recovered from the working desktop build
patches/cosmic/        Extended-display pointer fix, tests, and display layout
experimental/amd64/   Separate x86-64 LFS bootstrap; not a release image
scripts/              Repository checks and patch application
docs/                 Installation, build, and release guidance
```

Source archives, build outputs, personal VM bundles, accounts, credentials, and proprietary installers are excluded from version control. Parallels Tools must be obtained from the user's own Parallels installation; they are not redistributed in this source repository.

## Validation and limits

For 0.11.1, the ARM64 compositor compiled, all **five pointer regression tests passed**, both image filesystems passed read-only checks, the converted Parallels disk matched its raw source, and the ZIP/XZ archives passed integrity checks. The user confirmed extended displays and aligned mouse clicks in the existing Parallels VM.

A fresh-account boot of the newly packaged release and a physical Pi boot of 0.11.1 have **not** been re-tested end to end. Hardware support is limited to what has actually been exercised. No secure-boot, general PC compatibility, or complete upstream test-suite claim is made.

## Help shape Bravion

Useful contributions include fresh-install testing, Wi-Fi and audio reports, AMD64 build fixes, architecture-aware application downloads, and clearer build instructions. Start with [CONTRIBUTING.md](CONTRIBUTING.md). When reporting a bug, include the image revision, architecture, hardware or hypervisor, reproduction steps, and relevant logs with personal data removed.

## Credits and licenses

Bravion builds on [Linux From Scratch](https://www.linuxfromscratch.org/lfs/), [Beyond Linux From Scratch](https://www.linuxfromscratch.org/blfs/), [COSMIC](https://github.com/pop-os/cosmic-epoch), Raspberry Pi's kernel/firmware work, and the wider free software community.

Project-authored build tooling is provided under the [MIT license](LICENSE). COSMIC-derived patches retain GPL-3.0-only licensing; LFS-derived commands and other third-party components retain their own notices. See [THIRD_PARTY.md](THIRD_PARTY.md). Application and vendor names identify their respective products and do not imply endorsement. The Bravion artwork is original AI-assisted artwork; no fictional character art is included.
