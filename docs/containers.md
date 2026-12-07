# Bravion OS in Docker

The **terminal edition** packages Bravion's native Linux From Scratch 13.0 userspace into a `FROM scratch` Docker image. It includes Bash, GCC/G++, Make, Python, Git, curl, Rust/Cargo, Node.js/npm and just. It uses the same pinned LFS recipes and runtime downloads as the other Bravion targets.

Docker supplies the kernel, networking and process isolation. This edition starts a shell or your chosen command; it does not start systemd or hardware services. COSMIC, Bravion Store, Flatpak, graphical applications and boot firmware are not included. Use the VM/hardware editions for the desktop. There is no apt or distribution package repository; install project dependencies with the included language tools or build native software from source.

**Daily native AMD64 and ARM64 editions.** The daily pipeline derives each terminal edition from its verified native source-built LFS base in a disposable writable overlay, leaving native image checkpoints read-only. Both architectures must pass the real developer-tool smoke, C/Rust compilation, Python SSL/sqlite, HTTPS/Git, user npm CLI, persistence, signal and archive-loading checks before publication. The separate fresh Docker CLI source build remains available below.

## Use a daily release

Download the matching [AMD64 development release](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-amd64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883) or [ARM64 development release](https://github.com/hckmseduardo/bravion-os/releases/tag/nightly-docker-arm64-28908823c24362bd5cae5c1e51cacac07d948b5b72c2cacb3806763483c77883), its portable archive and `.sha256` sidecar, plus its notices. These daily builds supersede the manual 3 December preview for new downloads. No source build is required. For AMD64:

```sh
sha256sum -c bravion-os-0.12.0-dev-docker-amd64.tar.gz.sha256
docker load --input bravion-os-0.12.0-dev-docker-amd64.tar.gz
```

Then use the persistent workspace commands below. For ARM64, use the `docker-arm64` archive and `0.12.0-dev-arm64` image tag. Releases include upstream archives, exact build source, notices, checksums and acceptance provenance. The repository provides the Compose file. No registry image is published. The commands shown use a Linux/WSL shell and require native support for the selected Linux architecture.

## Build from source

Install Docker and Python 3. Use a dedicated storage directory with at least 80 GiB free and preferably 8–16 GiB RAM. A native architecture worker is recommended; Docker Desktop provides a Linux VM on macOS/Windows. On Windows, run the CLI from WSL2 with Docker integration enabled. Source compilation is a substantial build even though no desktop is built.

```sh
# Intel / AMD Linux, or Docker Desktop with Linux AMD64 support
./bravion build --target docker-amd64 --storage /absolute/path/bravion-docker-amd64 --jobs 1

# Apple Silicon, ARM64 Linux, or Docker with Linux ARM64 support
./bravion build --target docker-arm64 --storage /absolute/path/bravion-docker-arm64 --jobs 1
```

The builder requires privileged Linux containers to mount its own regular build disk. The generated runtime container runs as **bravion, UID/GID 1000**, without privileged mode, host device mounts or a Docker socket. It has no login password, sudo setup or SSH server. For administrative image customization, explicitly choose `--user 0:0` or use `USER root` in a derived Dockerfile.

The existing source checkpoints protect started/completed stages and permit safe resume. Repeat the build command after a failure. A storage directory belongs to one target; do not reuse Pi, VM or AMD64 disk-image storage. Inspect progress with `./bravion status --storage /absolute/path/bravion-docker-amd64`.

The source stages finish at `ROOTFS_COMPLETE`. The host then builds the runtime, verifies its architecture and non-root account, runs the tools, compiles/runs C and Rust programs, checks Python's certificate store, and saves a portable Docker archive with a SHA-256 sidecar. Only then does it print `CONTAINER_COMPLETE` and the image tag.

The certificate bundle comes from the isolated Debian builder, with its exact checksum recorded in `/usr/share/bravion/container.json`. Debian is a build dependency; the final libc, shell and toolchain come from LFS. Updated builder packages may change the certificate bundle. This is not a bit-for-bit reproducibility claim.

## Run your workspace

The build prints the versioned image tag. For version 0.12.0-dev on AMD64:

```sh
docker run --rm -it --init \
  --mount type=volume,src=bravion-home,dst=/home/bravion \
  --mount type=volume,src=bravion-projects,dst=/workspace \
  bravion-os:0.12.0-dev-amd64

# Run a single command
docker run --rm --init bravion-os:0.12.0-dev-amd64 python3 --version
```

Use `0.12.0-dev-arm64` for the ARM64 build. Named volumes retain your home and projects after `--rm` removes the container. Without a volume, changes disappear with the container. Keep the volumes when updating the image; Docker does not replace an existing home volume with the new image's defaults.

An equivalent Compose configuration is included:

```sh
export BRAVION_IMAGE=bravion-os:0.12.0-dev-amd64
docker compose -f containers/compose.yaml run --rm shell
```

You can replace the project volume with `--mount "type=bind,src=$PWD,dst=/workspace"`. On Linux the directory must be writable by UID/GID 1000; alternatively select `--user "$(id -u):$(id -g)"` and supply a writable `HOME`. An arbitrary UID does not automatically gain a passwd entry or access to the image's home directory. Docker Desktop translates bind-mount permissions differently. Named volumes use the image's prepared ownership and are the default example.

Clients such as Codex and Claude Code can be installed separately with their publisher's instructions. npm global installs default to `~/.local`; `~/.local/bin` and `~/.cargo/bin` are already on `PATH`, so user-installed CLI tools work without sudo. Their accounts, subscriptions and API credentials are not bundled. Do not bake private credentials into an image; keep authenticated client data in your private home volume.

## Transfer a generated image

Outputs are in `<storage>/outputs`:

- `bravion-os-<version>-docker-<arch>.tar.gz`: a `docker save` archive, including the versioned tag.
- The archive's `.sha256` sidecar.
- `docker-<arch>-validation.json`: the image ID, source input digest, checksums and runtime checks.
- `container-context/rootfs.tar.gz` and its checksum: the intermediate LFS root filesystem, **not** a `docker load` archive.

Copy the Docker archive and its sidecar to the destination, then run from their directory:

```sh
sha256sum -c bravion-os-0.12.0-dev-docker-amd64.tar.gz.sha256
docker load --input bravion-os-0.12.0-dev-docker-amd64.tar.gz
docker run --rm -it --init bravion-os:0.12.0-dev-amd64
```

The destination must support that Linux architecture. No registry publishing happens during a build. The base smoke uses an isolated network; daily release acceptance additionally verifies actual HTTPS/Git connectivity, SSL/sqlite, user npm installation, persistence, signal forwarding and loading the archive. AI authentication, graphical sessions and hardware access are not certified.

Container behavior follows Docker's [base-image documentation](https://docs.docker.com/build/building/base-images/) and [container run reference](https://docs.docker.com/engine/containers/run/).
