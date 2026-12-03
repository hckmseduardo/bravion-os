#!/usr/bin/env python3
"""Create a container userspace from the project's completed, native LFS base."""
from pathlib import Path, PurePosixPath
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tarfile

REPO = Path(__file__).resolve().parents[1]
VIRTUAL = {'dev', 'proc', 'sys', 'run', 'tmp', 'mnt', 'media'}
OMIT = VIRTUAL | {'sources', 'tools', 'boot', 'build-scripts', 'build-logs', 'build-done'}


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def tools(root):
    sys.path.insert(0, str(REPO / 'build'))
    import stages
    stages.run('python3', REPO / 'build/cleanup-target.py')
    for package in json.loads((REPO / 'containers/packages.json').read_text()):
        archive = stages.fetch(package['url'], root / 'sources' / package['url'].rsplit('/', 1)[-1], package['sha256'])
        stages.extract(archive, root / 'sources')
        directory = '/sources/' + package['folder']
        if package['name'] == 'curl':
            stages.guest(root, 'bash', '-c', f'cd {directory} && ./configure --prefix=/usr '
                         '--with-openssl --disable-static --with-ca-bundle=/etc/ssl/certs/ca-certificates.crt '
                         '--without-libpsl --without-libidn2 --without-brotli --without-zstd '
                         '--disable-ldap --disable-ldaps && make && make install')
        else:
            stages.guest(root, 'bash', '-c', f'cd {directory} && make prefix=/usr NO_TCLTK=YesPlease all && make prefix=/usr NO_TCLTK=YesPlease install')
        license_dir = root / 'usr/share/licenses/bravion'
        license_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / directory.lstrip('/') / 'COPYING', license_dir / (package['name'] + '-COPYING'))
        stages.guest(root, 'ldconfig')
    metadata = json.loads((REPO / 'build/runtimes.json').read_text())[os.uname().machine]
    for package in metadata['rust']:
        name = package['url'].rsplit('/', 1)[-1]
        archive = stages.fetch(package['url'], root / 'sources' / name, package['sha256'])
        stages.extract(archive, root / 'sources')
        stages.guest(root, 'bash', '/sources/' + name.removesuffix('.tar.xz') + '/install.sh', '--prefix=/usr', '--disable-ldconfig')
    package = metadata['node']
    archive = stages.fetch(package['url'], root / 'sources' / package['url'].rsplit('/', 1)[-1], package['sha256'])
    (root / 'opt/node').mkdir(parents=True, exist_ok=True)
    stages.run('tar', '--extract', '--no-same-owner', '--strip-components=1', '--file', archive, '--directory', root / 'opt/node')
    for name in ['node', 'npm', 'npx']:
        link = root / 'usr/bin' / name
        link.unlink(missing_ok=True)
        link.symlink_to('/opt/node/bin/' + name)
    package = metadata['just']
    archive = stages.fetch(package['url'], root / 'sources' / package['url'].rsplit('/', 1)[-1], package['sha256'])
    stages.extract(archive, root / 'sources/just-container')
    shutil.copy2(root / 'sources/just-container/just', root / 'usr/bin/just')
    (root / 'usr/bin/just').chmod(0o755)
    shutil.copy2(root / 'sources/just-container/LICENSE', license_dir / 'just-LICENSE')
    stages.guest(root, 'ldconfig')


def configure(root, version, target, identity, ca_bundle=Path('/etc/ssl/certs/ca-certificates.crt')):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', version):
        raise ValueError('Unsafe version')
    if not (root / 'build-done/chapter08-e2fsprogs.sh').is_file():
        raise ValueError('Container requires a completed LFS base')
    for name in ['etc/ssl/certs', 'usr/share/bravion', 'usr/share/licenses/bravion', 'home/bravion', 'workspace', 'var/tmp', *VIRTUAL]:
        (root / name).mkdir(parents=True, exist_ok=True)
    (root / 'etc/os-release').write_text(
        f'NAME="Bravion OS"\nPRETTY_NAME="Bravion OS {version} (Container)"\nID=bravion\n'
        f'ID_LIKE=lfs\nVERSION_ID="{version}"\nVARIANT="Container"\nVARIANT_ID=container\n')
    (root / 'etc/lfs-release').write_text('13.0\n')
    (root / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/bash\nbravion:x:1000:1000:Bravion developer:/home/bravion:/bin/bash\nnobody:x:65534:65534:nobody:/:/usr/bin/false\n')
    (root / 'etc/group').write_text('root:x:0:\nbravion:x:1000:\nnogroup:x:65534:\n')
    (root / 'etc/gshadow').write_text('root:!::\nbravion:!::\nnogroup:!::\n')
    (root / 'etc/gshadow').chmod(0o600)
    shadow = root / 'etc/shadow'
    shadow.write_text('root:!:0:0:99999:7:::\nbravion:!:0:0:99999:7:::\nnobody:!:0:0:99999:7:::\n')
    shadow.chmod(0o600)
    # The container runtime supplies these three files. No systemd resolver link.
    for name in ['resolv.conf', 'hosts', 'hostname']:
        path = root / 'etc' / name
        path.unlink(missing_ok=True)
        path.touch()
    (root / 'etc/machine-id').write_text('')
    (root / 'etc/fstab').write_text('')
    (root / 'etc/nsswitch.conf').write_text('passwd: files\ngroup: files\nshadow: files\nhosts: files dns\nnetworks: files\n')
    (root / 'etc/profile').write_text('export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"\nexport NPM_CONFIG_PREFIX="$HOME/.local"\nexport LANG=C.UTF-8\numask 022\n')
    (root / 'home/bravion/.bashrc').write_text("PS1='[bravion \\w]\\$ '\n")
    (root / 'home/bravion/.bash_profile').write_text('[ ! -f ~/.bashrc ] || . ~/.bashrc\n')
    for path in [root / 'home/bravion', *(root / 'home/bravion').iterdir(), root / 'workspace']:
        os.chown(path, 1000, 1000)
    for name in ['tmp', 'var/tmp']:
        (root / name).chmod(0o1777)
    destination = root / 'etc/ssl/certs/ca-certificates.crt'
    shutil.copyfile(ca_bundle, destination)
    license_dir = root / 'usr/share/licenses/bravion'
    for name in ['LICENSE', 'THIRD_PARTY.md']:
        shutil.copy2(REPO / name, license_dir / name)
    shutil.copytree(REPO / 'licenses', license_dir / 'third-party', dirs_exist_ok=True)
    shutil.copy2(REPO / 'research/LFS-MIT-license.html', license_dir / 'LFS-MIT-license.html')
    shutil.copy2(REPO / 'branding/bravion-os.png', root / 'usr/share/bravion/bravion-os.png')
    shutil.copy2(REPO / 'containers/smoke.sh', root / 'usr/share/bravion/container-smoke.sh')
    shutil.copy2(REPO / 'build/runtimes.json', root / 'usr/share/bravion/runtimes.json')
    ca_license = Path('/usr/share/doc/ca-certificates/copyright')
    if ca_license.is_file():
        shutil.copy2(ca_license, license_dir / 'ca-certificates-copyright')
    (root / 'usr/share/bravion/container.json').write_text(json.dumps({
        'version': version, 'target': target, 'source': identity['source'],
        'base': 'Linux From Scratch 13.0', 'edition': 'terminal',
        'ca_bundle_sha256': digest(destination), 'ca_bundle_origin': 'isolated Debian builder',
    }, indent=2) + '\n')


def archive_filter(member):
    path = PurePosixPath(member.name)
    parts = path.parts
    if not parts:
        return member
    if parts[0] in OMIT or parts[:2] == ('usr', 'src'):
        return None
    if parts[:3] in {('usr', 'lib', 'modules'), ('usr', 'lib', 'firmware'), ('var', 'cache', 'ldconfig')}:
        return None
    if parts[0] == 'root' and len(parts) > 1:
        return None
    if parts[:2] in {('var', 'log'), ('var', 'tmp')} and len(parts) > 2:
        return None
    if member.name.endswith(('.key', '.pem', '.bash_history')) or path.name.startswith('ssh_host_'):
        return None
    if not (member.isfile() or member.isdir() or member.issym() or member.islnk()):
        return None
    member.uname = member.gname = ''
    member.mode &= ~0o6000
    return member


def package(root, output):
    output.parent.mkdir(parents=True, exist_ok=True)
    part = output.with_name(output.name + '.part')
    with tarfile.open(part, 'w:gz', dereference=False) as archive:
        archive.add(root, arcname='.', filter=archive_filter)
        for name in sorted(VIRTUAL):
            member = tarfile.TarInfo(name)
            member.type = tarfile.DIRTYPE
            member.mode = 0o1777 if name == 'tmp' else 0o755
            archive.addfile(member)
    part.replace(output)
    Path(str(output) + '.sha256').write_text(digest(output) + '  ' + output.name + '\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stage', choices=['tools', 'configure', 'package'])
    parser.add_argument('target', choices=['docker-arm64', 'docker-amd64'])
    args = parser.parse_args()
    expected = 'x86_64' if args.target == 'docker-amd64' else 'aarch64'
    if os.geteuid() != 0 or os.uname().machine != expected or not Path('/storage').is_dir():
        parser.error('Use ./bravion build in the isolated target builder')
    root = Path('/build/lfs')
    if args.stage == 'tools':
        tools(root)
    elif args.stage == 'configure':
        configure(root, os.environ['BRAVION_VERSION'], args.target,
                  json.loads(Path('/build/pipeline-state/identity.json').read_text()))
    else:
        package(root, Path('/outputs/container-context/rootfs.tar.gz'))


if __name__ == '__main__':
    main()
