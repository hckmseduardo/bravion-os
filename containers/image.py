#!/usr/bin/env python3
"""Build, smoke-test and save the native Bravion runtime image on the Docker host."""
from pathlib import Path
import argparse
import fcntl
import gzip
import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile

REPO = Path(__file__).resolve().parents[1]


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def metadata(context, target):
    archive = context / 'rootfs.tar.gz'
    expected, name = Path(str(archive) + '.sha256').read_text().strip().split()
    if name != archive.name or digest(archive) != expected:
        raise ValueError('Container rootfs checksum mismatch')
    with tarfile.open(archive) as stream:
        data = json.load(stream.extractfile('./usr/share/bravion/container.json'))
    if data['target'] != target or data['version'] != (REPO / 'VERSION').read_text().strip():
        raise ValueError('Container rootfs target/version mismatch')
    return data, expected


def inspect(image):
    return json.loads(subprocess.check_output(['docker', 'image', 'inspect', image], text=True))[0]


def verify(image, platform):
    result = inspect(image)
    if result['Architecture'] != platform.split('/')[1] or result['Config']['User'] != '1000:1000':
        raise ValueError('Runtime image architecture/user mismatch')
    try:
        output = subprocess.run(['docker', 'run', '--rm', '--init', '--network', 'none', '--platform', platform,
                                 image, '/bin/bash', '/usr/share/bravion/container-smoke.sh'],
                                check=True, capture_output=True, text=True, timeout=180)
    except subprocess.CalledProcessError as error:
        raise RuntimeError('Container smoke failed:\n' + (error.stdout + error.stderr)[-6000:]) from error
    if 'BRAVION_CONTAINER_OK' not in output.stdout.splitlines():
        raise ValueError('Container smoke test did not complete')


def save(image, tag, output):
    part = output.with_name(output.name + '.part')
    if inspect(tag)['Id'] != image:
        raise ValueError('Image tag changed before export')
    with part.open('wb') as stream:
        with gzip.GzipFile(fileobj=stream, mode='wb', mtime=0) as compressed:
            process = subprocess.Popen(['docker', 'image', 'save', tag], stdout=subprocess.PIPE)
            try:
                with process.stdout:
                    shutil.copyfileobj(process.stdout, compressed)
            finally:
                code = process.wait()
            if code:
                raise subprocess.CalledProcessError(code, process.args)
    if inspect(tag)['Id'] != image:
        raise ValueError('Image tag changed during export')
    with tarfile.open(part) as archive:
        manifest = json.load(archive.extractfile('manifest.json'))
        if len(manifest) != 1 or tag not in (manifest[0].get('RepoTags') or []):
            raise ValueError('Exported image tag mismatch')
    part.replace(output)
    Path(str(output) + '.sha256').write_text(digest(output) + '  ' + output.name + '\n')


def finalize(storage, target):
    context = storage / 'outputs/container-context'
    arch = target.removeprefix('docker-')
    platform = 'linux/' + arch
    status = storage / 'status/status.json'
    report_path = storage / 'outputs' / (target + '-validation.json')
    # A previous successful report must not survive a failed re-verification.
    report_path.unlink(missing_ok=True)
    state = dict(target=target, stage='container-image', state='running')

    def record():
        status.parent.mkdir(parents=True, exist_ok=True)
        temporary = status.with_suffix('.tmp')
        temporary.write_text(json.dumps(state, indent=2) + '\n')
        temporary.replace(status)

    record()
    try:
        data, rootfs_hash = metadata(context, target)
        state['source'] = data['source']
        tag = f"bravion-os:{data['version']}-{arch}"
        with tempfile.TemporaryDirectory(prefix='bravion-image-') as temporary:
            iid = Path(temporary) / 'image-id'
            subprocess.run(['docker', 'build', '--platform', platform, '--iidfile', str(iid), '-t', tag,
                            '--build-arg', 'BRAVION_VERSION=' + data['version'],
                            '--build-arg', 'BRAVION_SOURCE=' + data['source'],
                            '-f', str(REPO / 'containers/Dockerfile'), str(context)], check=True)
            image = iid.read_text().strip()
        verify(image, platform)
        output = storage / 'outputs' / f"bravion-os-{data['version']}-{target}.tar.gz"
        save(image, tag, output)
        report = dict(version=data['version'], target=target, image=tag, image_id=image,
                      source=data['source'], rootfs_sha256=rootfs_hash, artifact=output.name,
                      sha256=digest(output), runtime_smoke=True, non_root=True,
                      c_and_rust_compilation=True, desktop_included=False, network_access_tested=False)
        report_path.write_text(json.dumps(report, indent=2) + '\n')
        state.update(state='complete', image=tag, image_id=image)
        record()
    except Exception:
        state['state'] = 'failed'
        record()
        raise
    print('CONTAINER_COMPLETE', tag)
    print('Run: docker run --rm -it --init ' + tag)
    print('Portable image: ' + str(output))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=['docker-amd64', 'docker-arm64'])
    parser.add_argument('--storage', type=Path, required=True)
    args = parser.parse_args()
    storage = args.storage.expanduser().resolve()
    with (storage / 'container-image.lock').open('w') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error('This storage directory is already exporting a container')
        finalize(storage, args.target)


if __name__ == '__main__':
    main()
