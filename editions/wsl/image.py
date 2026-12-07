#!/usr/bin/env python3
"""Configure and package an LFS root for WSL2; never import on the build host."""
from pathlib import Path, PurePosixPath
import argparse
import configparser
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile

REPO = Path(__file__).resolve().parents[2]
TARGETS = {'wsl2-amd64': 62, 'wsl2-arm64': 183}  # ELF e_machine
MASKS = (
    'systemd-resolved.service', 'systemd-networkd.service',
    'systemd-networkd.socket', 'systemd-networkd-wait-online.service',
    'systemd-networkd-varlink.socket', 'systemd-networkd-resolve-hook.socket',
    'NetworkManager.service', 'NetworkManager-wait-online.service',
    'systemd-tmpfiles-setup.service', 'systemd-tmpfiles-clean.service',
    'systemd-tmpfiles-clean.timer', 'systemd-tmpfiles-setup-dev-early.service',
    'systemd-tmpfiles-setup-dev.service', 'tmp.mount',
    'pi-firstboot.service', 'pi-grow-root.service', 'pi-wifi-country.service',
    'bravion-detect-vm.service', 'cosmic-greeter.service',
    'cosmic-greeter-daemon.service', 'greetd.service', 'display-manager.service',
    'sshd.service', 'systemd-timesyncd.service',
)
USER_MASKS = ('pipewire.service', 'pipewire.socket', 'pipewire-pulse.service',
              'pipewire-pulse.socket', 'wireplumber.service',
              'systemd-tmpfiles-setup.service', 'systemd-tmpfiles-clean.service',
              'systemd-tmpfiles-clean.timer')
EXCLUDE_TREES = ('sources', 'tools', 'build-scripts', 'build-logs', 'build-done',
                 'desktop-scripts', 'desktop-logs', 'desktop-done',
                 'opt/buildtools', 'usr/lib/modules', 'lib/modules')
EMPTY_TREES = ('dev', 'proc', 'sys', 'run', 'tmp', 'mnt', 'media', 'boot',
               'home', 'root', 'var/cache', 'var/tmp', 'var/log')


def version():
    value = os.environ.get('BRAVION_VERSION', (REPO / 'VERSION').read_text().strip())
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', value):
        raise ValueError('Invalid version')
    return value


def basename(target):
    if target not in TARGETS:
        raise ValueError('Unknown WSL target')
    return f'bravion-os-{version()}-{target}'


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def write(path, content, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink():
        path.unlink()
    path.write_text(content)
    path.chmod(mode)


def link(path, target):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_symlink() or path.exists():
        path.unlink()
    path.symlink_to(target)


def validate_accounts(passwd, shadow, allow_lfs_placeholders=False):
    accounts = [line.split(':') for line in passwd.splitlines() if line]
    if not any(row[0] == 'root' and row[2] == '0' for row in accounts):
        raise ValueError('Root account missing')
    if any(1000 <= int(row[2]) < 65534 for row in accounts):
        raise ValueError('Personal account in release root')
    allowed = {'!', '!!', '*', '!*'}
    if allow_lfs_placeholders:
        # LFS creates passwd entries with x; pwconv preserves that impossible
        # password placeholder, and locking root changes it to !x. These are
        # not password hashes. Never accept arbitrary locked or unlocked hashes.
        allowed |= {'x', '!x'}
    for line in shadow.splitlines():
        if line and line.split(':')[1] not in allowed:
            raise ValueError('Password or unlocked account in release root')


def check_root(root, allow_lfs_placeholders=False):
    root = Path(root).resolve()
    if root == Path('/') or not (root / 'etc/lfs-release').is_file():
        raise ValueError('Expected a dedicated, completed LFS root')
    if not (root / 'home').is_dir() or any((root / 'home').iterdir()):
        raise ValueError('Release root contains home directories')
    if (root / 'var/lib/pi-lfs/setup-complete').exists():
        raise ValueError('Release root has already completed personal setup')
    validate_accounts((root / 'etc/passwd').read_text(), (root / 'etc/shadow').read_text(), allow_lfs_placeholders)
    return root


def configure(root, target):
    basename(target)
    root = check_root(root, allow_lfs_placeholders=True)
    rows = []
    for line in (root / 'etc/shadow').read_text().splitlines():
        row = line.split(':')
        if len(row) > 1 and row[1] in {'x', '!x'}:
            row[1] = '!'
        rows.append(':'.join(row))
    write(root / 'etc/shadow', '\n'.join(rows) + '\n', 0o600)
    check_root(root)  # Export keeps the stricter, no-placeholder/no-password contract.
    for name in ('wsl.conf', 'wsl-distribution.conf'):
        write(root / 'etc' / name, (REPO / 'editions/wsl' / name).read_text())
    for source, dest, mode in (
        ('setup.py', 'usr/sbin/bravion-wsl-setup', 0o755),
        ('smoke.sh', 'usr/libexec/bravion/wsl-smoke', 0o755),
        ('terminal-profile.json', 'usr/share/bravion/wsl/terminal-profile.json', 0o644),
    ):
        write(root / dest, (REPO / 'editions/wsl' / source).read_text(), mode)
    write(root / 'etc/fstab', '# WSL manages the root filesystem and Windows drives.\n')
    # Keep the build resolver until all chroot work is done. WSL generates this
    # file on import; a resolved symlink would otherwise break first-boot DNS.
    (root / 'etc/resolv.conf').unlink(missing_ok=True)
    for unit in MASKS:
        link(root / 'etc/systemd/system' / unit, '/dev/null')
    for unit in USER_MASKS:
        link(root / 'etc/systemd/user' / unit, '/dev/null')
    link(root / 'etc/systemd/system/default.target', '/usr/lib/systemd/system/multi-user.target')
    write(root / 'etc/profile', '''# Preserve WSL's Windows interoperability paths and GUI environment.
export PATH="$HOME/.local/bin:/usr/local/bin:/usr/bin:/usr/sbin${PATH:+:$PATH}"
export LANG=C.UTF-8
umask 022
case $- in
    *i*) PS1='[\\u@\\h \\W]\\$ ' ;;
esac
''')
    write(root / 'etc/skel/.bash_profile', '. /etc/profile\n[ ! -f ~/.bashrc ] || . ~/.bashrc\n')
    write(root / 'etc/skel/.bashrc', 'export PATH="$HOME/.local/bin:$PATH"\n')
    identity = root / 'etc/os-release'
    text = re.sub(r'^VARIANT(?:_ID)?=.*\n?', '', identity.read_text(), flags=re.MULTILINE)
    write(identity, text.replace('(COSMIC)', '(WSL2)') + 'VARIANT="WSL2"\nVARIANT_ID=wsl2\n')
    write(root / 'etc/motd', 'Bravion OS for WSL2 — Linux development inside Windows.\n'
          'Run pi-ai-tools to open Bravion Store when WSLg is available.\n')
    write(root / 'etc/machine-id', '')
    for pattern in ('etc/ssh/ssh_host_*', 'var/lib/systemd/random-seed'):
        for path in root.glob(pattern):
            path.unlink()


def publish(part, destination):
    """Atomic publication with no overwrite of an unrelated existing output."""
    try:
        os.link(part, destination)
    except FileExistsError:
        if destination.is_symlink() or not destination.is_file() or digest(part) != digest(destination):
            raise ValueError('Refusing different existing output: ' + str(destination))


def package(root, target, outputs):
    root = check_root(root)
    for name in ('dev', 'proc', 'sys', 'run'):
        if (root / name).is_mount():
            raise ValueError('Unmount build-only virtual filesystems before WSL export: ' + name)
    if not (root / 'etc/wsl.conf').is_file() or (root / 'etc/resolv.conf').is_symlink() or (root / 'etc/resolv.conf').exists():
        raise ValueError('WSL configuration stage has not completed')
    outputs.mkdir(parents=True, exist_ok=True)
    destination = outputs / (basename(target) + '.tar')
    excludes = ['--exclude=./' + name for name in EXCLUDE_TREES]
    excludes += ['--exclude=./' + name + '/*' for name in EMPTY_TREES]
    with tempfile.TemporaryDirectory(prefix='.wsl-package-', dir=outputs) as tmp:
        part = Path(tmp) / 'rootfs.tar'
        subprocess.run(['tar', '--create', '--numeric-owner', '--sort=name',
                        '--one-file-system', '--xattrs', '--acls', '--sparse',
                        '--file', str(part), *excludes, '--directory', str(root), '.'], check=True)
        inspect_archive(part, target)
        publish(part, destination)
    for name in ('install.ps1', 'test.ps1'):
        destination = outputs / name
        with tempfile.TemporaryDirectory(prefix='.wsl-script-', dir=outputs) as tmp:
            part = Path(tmp) / name
            shutil.copyfile(REPO / 'editions/wsl' / name, part)
            publish(part, destination)


def compress(target, outputs):
    raw = outputs / (basename(target) + '.tar')
    if raw.is_symlink() or not raw.is_file():
        raise ValueError('Expected generated tar file')
    destination = outputs / (basename(target) + '.wsl')
    with tempfile.TemporaryDirectory(prefix='.wsl-compress-', dir=outputs) as tmp:
        part = Path(tmp) / 'rootfs.wsl'
        with raw.open('rb') as source, part.open('wb') as stream:
            with gzip.GzipFile(filename='', mode='wb', compresslevel=3, fileobj=stream, mtime=0) as zipped:
                shutil.copyfileobj(source, zipped, 1024 * 1024)
        inspect_archive(part, target)
        publish(part, destination)
        sidecar = Path(tmp) / 'checksum'
        sidecar.write_text(digest(destination) + '  ' + destination.name + '\n')
        publish(sidecar, Path(str(destination) + '.sha256'))


def inspect_archive(path, target):
    """Check the actual exported inventory and ELF, without extracting links."""
    expected_machine = TARGETS[target]
    required = {'etc/passwd', 'etc/shadow', 'etc/wsl.conf', 'etc/wsl-distribution.conf',
                'etc/fstab', 'etc/machine-id', 'etc/os-release', 'etc/profile',
                'usr/bin/bash', 'usr/bin/python3', 'usr/bin/sudo', 'usr/bin/passwd',
                'usr/lib/systemd/systemd', 'usr/sbin/bravion-wsl-setup',
                'usr/libexec/bravion/wsl-smoke', 'usr/share/bravion/wsl/terminal-profile.json'}
    contents, entries = {}, {}
    with tarfile.open(path, 'r|*') as archive:
        for entry in archive:
            name = PurePosixPath(entry.name)
            if name.is_absolute() or '..' in name.parts:
                raise ValueError('Unsafe archive path: ' + entry.name)
            name = name.as_posix()
            if name in entries:
                raise ValueError('Duplicate archive member: ' + name)
            entries[name] = entry
            if not (entry.isfile() or entry.isdir() or entry.issym() or entry.islnk()):
                raise ValueError('Runtime device/socket in archive: ' + name)
            if any(name == p or name.startswith(p + '/') for p in EXCLUDE_TREES):
                raise ValueError('Build tree in archive: ' + name)
            if any(name.startswith(p + '/') for p in EMPTY_TREES):
                raise ValueError('Runtime/personal data in archive: ' + name)
            if name == 'etc/resolv.conf' or name.startswith('etc/ssh/ssh_host_'):
                raise ValueError('Machine-specific file in archive: ' + name)
            if entry.islnk() and (PurePosixPath(entry.linkname).is_absolute() or '..' in PurePosixPath(entry.linkname).parts):
                raise ValueError('Unsafe hardlink in archive')
            if name in required and entry.isfile():
                # Only the ELF header is needed from the shell binary.
                stream = archive.extractfile(entry)
                if name == 'usr/bin/bash':
                    contents[name] = stream.read(20)
                elif entry.size < 1024 * 1024 and not name.startswith('usr/bin/') and name != 'usr/lib/systemd/systemd':
                    contents[name] = stream.read()
    if not required <= entries.keys():
        raise ValueError('Missing rootfs files: ' + ', '.join(sorted(required - entries.keys())))
    header = contents.get('usr/bin/bash', b'')
    if header[:6] != b'\x7fELF\x02\x01' or int.from_bytes(header[18:20], 'little') != expected_machine:
        raise ValueError('Shell ELF architecture does not match WSL target')
    validate_accounts(contents['etc/passwd'].decode(), contents['etc/shadow'].decode())
    if contents['etc/machine-id'].strip() or b'PARTUUID=' in contents['etc/fstab']:
        raise ValueError('Machine identity or physical boot mount in WSL archive')
    conf = configparser.ConfigParser()
    conf.read_string(contents['etc/wsl.conf'].decode())
    if not conf.getboolean('boot', 'systemd') or not conf.getboolean('network', 'generateResolvConf'):
        raise ValueError('WSL boot/network configuration missing')
    for name in ('etc/wsl.conf', 'etc/wsl-distribution.conf'):
        entry = entries[name]
        if not entry.isfile() or (entry.uid, entry.gid, entry.mode) != (0, 0, 0o644):
            raise ValueError('Incorrect WSL configuration ownership/mode')
    for unit in MASKS:
        entry = entries.get('etc/systemd/system/' + unit)
        if entry is None or not entry.issym() or entry.linkname != '/dev/null':
            raise ValueError('Missing WSL unit mask: ' + unit)
    for unit in USER_MASKS:
        entry = entries.get('etc/systemd/user/' + unit)
        if entry is None or not entry.issym() or entry.linkname != '/dev/null':
            raise ValueError('Missing WSLg audio unit mask: ' + unit)
    default = entries.get('etc/systemd/system/default.target')
    if default is None or not default.issym() or default.linkname != '/usr/lib/systemd/system/multi-user.target':
        raise ValueError('WSL must start in multi-user.target')
    for name in ('usr/sbin/bravion-wsl-setup', 'usr/libexec/bravion/wsl-smoke'):
        if entries[name].mode & 0o111 != 0o111:
            raise ValueError('WSL entry point is not executable: ' + name)
    if entries['usr/bin/sudo'].mode & 0o4000 == 0 or entries['usr/bin/passwd'].mode & 0o4000 == 0:
        raise ValueError('Account tools have lost setuid permissions')
    return len(entries)


def verify(target, outputs):
    artifact = outputs / (basename(target) + '.wsl')
    if artifact.is_symlink() or not artifact.is_file():
        raise ValueError('Expected generated WSL archive')
    expected = Path(str(artifact) + '.sha256').read_text().strip()
    actual = digest(artifact)
    if expected != actual + '  ' + artifact.name:
        raise ValueError('WSL checksum mismatch')
    entries = inspect_archive(artifact, target)
    # Read to EOF as well: tar parsing can stop before the gzip CRC trailer.
    with gzip.open(artifact, 'rb') as stream:
        while stream.read(1024 * 1024):
            pass
    report = dict(version=version(), target=target, artifact=artifact.name,
                  bytes=artifact.stat().st_size, sha256=actual, entries=entries,
                  archive_integrity=True, rootfs_configuration_checked=True,
                  windows_import_tested=False, windows_first_boot_tested=False,
                  wslg_app_launch_tested=False, hardware_acceleration_tested=False)
    write(outputs / (target + '-validation.json'), json.dumps(report, indent=2) + '\n')
    print(json.dumps(report), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['configure', 'package', 'compress', 'verify'])
    parser.add_argument('target', choices=TARGETS)
    parser.add_argument('--root', type=Path, default=Path('/build/desktop-lfs'))
    parser.add_argument('--outputs', type=Path, default=Path('/outputs'))
    args = parser.parse_args()
    if args.action == 'configure':
        configure(args.root, args.target)
    elif args.action == 'package':
        package(args.root, args.target, args.outputs)
    else:
        {'compress': compress, 'verify': verify}[args.action](args.target, args.outputs)


if __name__ == '__main__':
    main()
