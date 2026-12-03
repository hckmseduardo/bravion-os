#!/usr/bin/env python3
"""Exercise runtime packaging with a small ELF fixture, not a compiled LFS image.

Requires root (for fixture file ownership) and a native Linux Docker host. No ports, privileged containers or public
images are created. Every Docker object has a unique test-only name.
"""
from pathlib import Path
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('container_build', REPO / 'containers/build.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)
spec = importlib.util.spec_from_file_location('container_image', REPO / 'containers/image.py')
image = importlib.util.module_from_spec(spec)
spec.loader.exec_module(image)


def run(*args, **kwargs):
    try:
        return subprocess.run(list(map(str, args)), check=True, text=True, capture_output=True, timeout=180, **kwargs).stdout.strip()
    except subprocess.CalledProcessError as error:
        raise RuntimeError('Fixture command failed:\n' + error.stderr[-6000:]) from error


def copy_binary(root, binary):
    paths = {binary}
    output = run('ldd', binary)
    paths.update(re.findall(r'(/[^\s()]+)', output))
    for filename in paths:
        source = Path(filename)
        destination = root / source.relative_to('/')
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination, follow_symlinks=True)


def main():
    if os.geteuid() != 0:
        raise SystemExit('Run with sudo to prepare UID 1000 ownership in the test fixture')
    suffix = uuid.uuid4().hex
    tag = 'bravion-container-fixture:' + suffix
    volume = 'bravion-container-fixture-' + suffix
    container = 'bravion-container-fixture-' + suffix
    arch = {'x86_64': 'amd64', 'aarch64': 'arm64'}[os.uname().machine]
    try:
        with tempfile.TemporaryDirectory(prefix='bravion-runtime-fixture-') as directory:
            parent = Path(directory)
            root = parent / 'root'
            (root / 'build-done').mkdir(parents=True)
            (root / 'build-done/chapter08-e2fsprogs.sh').touch()
            build.configure(root, 'test-fixture', 'docker-' + arch, {'source': 'runtime-test-fixture'})
            for binary in ['bash', 'id', 'cat', 'sleep', 'touch', 'env', 'uname']:
                source = shutil.which(binary)
                if not source:
                    raise RuntimeError('Fixture requires ' + binary)
                copy_binary(root, source)
            (root / 'bin').mkdir(exist_ok=True)
            if not (root / 'bin/bash').exists():
                (root / 'bin/bash').symlink_to('/usr/bin/bash')
            context = parent / 'context'
            build.package(root, context / 'rootfs.tar.gz')
            run('docker', 'build', '--platform', 'linux/' + arch, '-t', tag,
                '--build-arg', 'BRAVION_VERSION=test-fixture', '--build-arg', 'BRAVION_SOURCE=runtime-test-fixture',
                '-f', REPO / 'containers/Dockerfile', context)
            config = image.inspect(tag)
            assert config['Config']['User'] == '1000:1000'
            assert config['Config']['WorkingDir'] == '/workspace'
            assert config['Config']['Cmd'] == ['/bin/bash', '-l']
            assert config['Architecture'] == arch
            assert not config['Config'].get('ExposedPorts')
            result = run('docker', 'run', '--rm', '--init', '--network', 'none', tag, '/bin/bash', '-lc',
                         '[[ $(id -u) == 1000 && $(id -g) == 1000 && $HOME == /home/bravion && $PWD == /workspace ]] && '
                         '[[ $PATH == *$HOME/.cargo/bin* && $NPM_CONFIG_PREFIX == "$HOME/.local" ]] && '
                         '[[ -w $HOME && -w /workspace && -s /etc/resolv.conf ]] && '
                         '[[ -z $(cat /etc/machine-id) ]] && '
                         '[[ ! -e /build-done && ! -e /sources ]] && echo FIXTURE_RUNTIME_OK')
            assert result == 'FIXTURE_RUNTIME_OK', result
            run('docker', 'volume', 'create', volume)
            mount = 'type=volume,src=' + volume + ',dst=/workspace'
            run('docker', 'run', '--rm', '--init', '--mount', mount, tag, '/bin/bash', '-c', 'echo persisted > /workspace/project')
            assert run('docker', 'run', '--rm', '--init', '--mount', mount, tag, 'cat', '/workspace/project') == 'persisted'
            # --init plus exec preserves termination and the application's status.
            run('docker', 'run', '-d', '--init', '--name', container, tag, '/bin/bash', '-c', 'exec sleep 300')
            run('docker', 'stop', '--time', '3', container)
            state = json.loads(run('docker', 'inspect', container))[0]['State']
            assert not state['Running'] and state['ExitCode'] == 143, state
            run('docker', 'container', 'rm', container)
            # The full developer smoke must reject this deliberately minimal fixture.
            try:
                image.verify(config['Id'], 'linux/' + arch)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Missing developer tools were accepted')
            archive = parent / 'fixture-image.tar.gz'
            image.save(config['Id'], tag, archive)
            run('docker', 'image', 'rm', tag)
            run('docker', 'image', 'load', '--input', archive)
            assert image.inspect(tag)['Id'] == config['Id']
            assert run('docker', 'run', '--rm', '--init', tag, 'id', '-u') == '1000'
        print('PASS: native Docker fixture packaging, non-root shell, DNS injection, persistent volume, signals, missing-tool rejection and save/load')
        print('NOTE: this fixture does not validate a full Bravion LFS source build.')
    finally:
        for args in [('container', 'rm', '-f', container), ('volume', 'rm', volume), ('image', 'rm', '-f', tag)]:
            subprocess.run(['docker', *args], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == '__main__':
    main()
