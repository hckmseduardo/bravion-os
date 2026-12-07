"""Release contract for editions derived from the verified native system bases."""
import argparse
import gzip
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('base_release', Path(__file__).with_name('image_release.py'))
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
TARGETS = {'parallels-arm64': 'pi4-arm64', 'docker-amd64': 'amd64',
           'docker-arm64': 'pi4-arm64', 'wsl2-amd64': 'amd64'}
INPUTS = {'.github/scripts/edition_release.py', '.github/scripts/edition_build.py',
          '.github/scripts/edition_cache.py', '.github/workflows/release-editions.yml',
          '.github/workflows/release-edition.yml'}


def fingerprint(repo, revision='HEAD'):
    digest = hashlib.sha256(base.fingerprint(repo, revision).encode())
    for record in base.git(repo, 'ls-tree', '-r', '-z', revision).split(b'\0'):
        if record and (record.split(b'\t', 1)[1].decode().startswith('editions/')
                       or record.split(b'\t', 1)[1].decode() in INPUTS):
            digest.update(record + b'\0')
    return digest.hexdigest()


def identity(target, digest):
    if target not in TARGETS or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('Invalid edition identity')
    return f'nightly-{target}-{digest}'


def marker(target, digest):
    return '<!-- bravion-edition:' + identity(target, digest) + ' -->'


def artifact(target, version):
    if target == 'parallels-arm64':
        return f'Bravion-OS-{version}-Parallels-arm64.pvm.zip'
    return f'bravion-os-{version}-{target}' + ('.tar.gz' if target.startswith('docker-') else '.wsl')


def published(release, target, digest):
    names = {a['name'] for a in (release or {}).get('assets', [])}
    suffix = ('-Parallels-arm64.pvm.zip' if target == 'parallels-arm64'
              else '-' + target + ('.tar.gz' if target.startswith('docker-') else '.wsl'))
    return bool(release and not release.get('draft') and marker(target, digest) in (release.get('body') or '')
                and {'SHA256SUMS', 'release-manifest.json', target + '-validation.json'} <= names
                and any(n.endswith(suffix) or suffix + '.part-' in n for n in names)
                and (not target.startswith('wsl2-') or 'windows-validation.json' in names))


def verify_source(repo, digest, source):
    if (base.git(repo, 'rev-parse', 'HEAD').decode().strip() != source
            or fingerprint(repo) != digest
            or base.git(repo, 'status', '--porcelain', '--untracked-files=no').strip()):
        raise ValueError('Edition checkout differs from the planned exact source')


def plan(repo, target, repository):
    digest = fingerprint(repo)
    head = base.git(repo, 'rev-parse', 'HEAD').decode().strip()
    entries = []
    for name in TARGETS if target == 'all' else [target]:
        release = base.release_for(repository, identity(name, digest))
        if published(release, name, digest):
            print(name + ': inputs already released; skipping')
            continue
        if release and not release.get('draft'):
            raise ValueError('Incomplete public edition; restore its assets before retrying')
        reference = base.tag_for(repository, identity(name, digest))
        source = base.tag_commit(reference) if reference else (release['target_commitish'] if release else head)
        if not re.fullmatch('[0-9a-f]{40}', source) or fingerprint(repo, source) != digest:
            raise ValueError('Edition retry source differs from planned inputs')
        entries.append(dict(target=name, fingerprint=digest, source_sha=source))
    return {'include': entries}


def validate_rust_report(target, report):
    if target.startswith('docker-'):
        return
    payloads = report.get('pinned_rust_payloads_verified', {})
    if (report.get('native_rust_compilation') is not True or not isinstance(payloads, dict)
            or 'bin/rustc' not in payloads
            or not any(name.startswith('lib/librustc_driver-') for name in payloads)
            or not any(name.startswith('lib/libLLVM.so.') for name in payloads)
            or not all(isinstance(value, str) and re.fullmatch('[0-9a-f]{64}', value) for value in payloads.values())):
        raise ValueError('Desktop edition Rust payload or native compilation verification incomplete')


def validate_report(target, path, report, windows=None, source=None):
    expected = dict(target=target, artifact=path.name, sha256=base.checksum(path), bytes=path.stat().st_size)
    if any(report.get(k) != v for k, v in expected.items()):
        raise ValueError('Edition report does not match the actual artifact')
    if not report.get('archive_integrity') or not report.get('base_inputs_verified'):
        raise ValueError('Unverified archive or native base')
    validate_rust_report(target, report)
    if target == 'parallels-arm64':
        if not all(report.get(k) for k in ('uefi_firmware_boot', 'kernel_and_first_boot_service_smoke', 'disk_roundtrip_equal')):
            raise ValueError('Parallels image did not pass UEFI and disk checks')
    elif target.startswith('docker-'):
        if not all(report.get(k) for k in ('runtime_smoke', 'non_root', 'c_and_rust_compilation',
                                          'save_load_tested', 'network_access_tested', 'persistence_tested', 'signal_forwarding_tested')):
            raise ValueError('Docker acceptance incomplete')
    elif windows is not None:
        if (windows.get('image_sha256') != expected['sha256'] or windows.get('source_sha') != source
                or windows.get('target') != target
                or not all(windows.get(k) is True for k in ('passed', 'windows_import_tested',
                    'windows_first_boot_tested', 'interactive_account_setup_tested', 'sudo_and_developer_tools_tested'))):
            raise ValueError('Independent Windows WSL2 acceptance failed or belongs to another image')


def checksums(directory):
    files = sorted(p for p in directory.iterdir() if p.name != 'SHA256SUMS')
    (directory / 'SHA256SUMS').write_text(''.join(base.checksum(base.regular(p)) + '  ' + p.name + '\n' for p in files))


def prepare(repo, target, digest, source, outputs, destination, part_bytes=base.PART_BYTES):
    identity(target, digest)
    verify_source(repo, digest, source)
    version = (repo / 'VERSION').read_text().strip()
    if not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._-]*', version):
        raise ValueError('Unsafe version')
    image = base.regular(outputs / artifact(target, version))
    report_path = base.regular(outputs / (target + '-validation.json'))
    report = json.loads(report_path.read_text())
    validate_report(target, image, report)
    if report.get('source_sha') != source or report.get('fingerprint') != digest:
        raise ValueError('Wrong edition source provenance')
    expected = base.checksum(image)
    if base.regular(outputs / (image.name + '.sha256')).read_text().strip() != expected + '  ' + image.name:
        raise ValueError('Edition checksum sidecar differs')
    if target == 'parallels-arm64':
        with zipfile.ZipFile(image) as archive:
            if archive.testzip():
                raise ValueError('Invalid PVM ZIP')
    else:
        # Read the gzip trailer independently of the package receipt.
        with gzip.open(image, 'rb') as stream:
            while stream.read(8 * 1024**2):
                pass
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('Edition staging must be empty')
    names = []
    if image.stat().st_size <= part_bytes:
        shutil.copyfile(image, destination / image.name)
        names.append(image.name)
    else:
        with image.open('rb') as stream:
            while stream.tell() < image.stat().st_size:
                name = image.name + f'.part-{len(names):03d}'
                with (destination / name).open('wb') as output:
                    remaining = part_bytes
                    while remaining and (chunk := stream.read(min(remaining, 8 * 1024**2))):
                        output.write(chunk)
                        remaining -= len(chunk)
                names.append(name)
        (destination / 'REASSEMBLE.txt').write_text(
            f'Place all parts together and verify SHA256SUMS.\nLinux/macOS: cat {image.name}.part-* > {image.name}\n'
            f'Windows cmd.exe: copy /b {image.name}.part-* {image.name}\n'
            f'Whole-file SHA256: {expected}\n')
    for path in outputs.iterdir():
        if path.name in {report_path.name, target + '-boot.log', 'README.txt', 'install.ps1', 'test.ps1',
                          'upstream-sources.tar', 'source-inventory.json', 'THIRD_PARTY.md', 'LICENSE'}:
            shutil.copyfile(base.regular(path), destination / path.name)
    with (destination / 'build-source.tar.gz').open('wb') as output:
        subprocess.run(['git', '-C', str(repo), 'archive', '--format=tar.gz', source], stdout=output, check=True)
    manifest = dict(target=target, fingerprint=digest, source_sha=source, version=version,
                    base_target=TARGETS[target], artifact=image.name, bytes=image.stat().st_size,
                    sha256=expected, parts=names)
    # The portable import helper verifies this whole-file sidecar, including
    # after a split WSL package has been reassembled by the user.
    (destination / (image.name + '.sha256')).write_text(expected + '  ' + image.name + '\n')
    (destination / 'release-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    checksums(destination)


def accept_windows(directory, receipt, target, digest, source):
    manifest = base.verify_transfer(directory, target, digest, source)
    report = json.loads((directory / (target + '-validation.json')).read_text())
    windows = json.loads(receipt.read_text(encoding='utf-8-sig'))
    # The Windows test independently hashes and imports the complete artifact.
    if (windows.get('image_sha256') != manifest['sha256'] or windows.get('source_sha') != source
            or windows.get('target') != target
            or not all(windows.get(k) is True for k in ('passed', 'windows_import_tested',
                'windows_first_boot_tested', 'interactive_account_setup_tested', 'sudo_and_developer_tools_tested'))):
        raise ValueError('Windows receipt does not prove this exact image')
    if not target.startswith('wsl2-') or not report.get('rootfs_configuration_checked'):
        raise ValueError('Not a verified WSL rootfs')
    shutil.copyfile(receipt, directory / 'windows-validation.json')
    checksums(directory)


def publish(repo, target, digest, source, directory, repository):
    tag = identity(target, digest)
    verify_source(repo, digest, source)
    manifest = base.verify_transfer(directory, target, digest, source)
    report = json.loads(base.regular(directory / (target + '-validation.json')).read_text())
    if report.get('source_sha') != source or report.get('fingerprint') != digest or report.get('sha256') != manifest['sha256']:
        raise ValueError('Publication provenance mismatch')
    validate_rust_report(target, report)
    required = ['archive_integrity', 'base_inputs_verified']
    if target == 'parallels-arm64':
        required += ['uefi_firmware_boot', 'kernel_and_first_boot_service_smoke', 'disk_roundtrip_equal']
    elif target.startswith('docker-'):
        required += ['runtime_smoke', 'non_root', 'c_and_rust_compilation', 'save_load_tested',
                     'network_access_tested', 'persistence_tested', 'signal_forwarding_tested']
    else:
        windows = json.loads(base.regular(directory / 'windows-validation.json').read_text(encoding='utf-8-sig'))
        if (windows.get('image_sha256') != manifest['sha256'] or windows.get('source_sha') != source
                or windows.get('target') != target
                or not all(windows.get(k) is True for k in ('passed','windows_import_tested','windows_first_boot_tested',
                    'interactive_account_setup_tested','sudo_and_developer_tools_tested'))):
            raise ValueError('WSL publication requires successful real Windows acceptance')
        required += ['rootfs_configuration_checked']
    if not all(report.get(k) is True for k in required):
        raise ValueError('Edition publication validation incomplete')
    release = base.release_for(repository, tag)
    if published(release, target, digest):
        print('Already published ' + tag)
        return
    if release and not release.get('draft'):
        raise ValueError('Refusing to overwrite a public edition')
    base.ensure_source_tag(repository, tag, source)
    scope = {'parallels-arm64': 'Generic ARM64 UEFI desktop. Automatic QEMU firmware boot and disk roundtrip passed. '
             'Open the extracted PVM on Apple Silicon. Parallels Tools are optional and not bundled; '
             'the Mac mini M4 graphical session still requires validation on the destination.',
             'docker-amd64': 'Native AMD64 terminal/developer edition. docker load archive; no registry push.',
             'docker-arm64': 'Native ARM64 terminal/developer edition. docker load archive; no registry push.',
             'wsl2-amd64': 'Importable AMD64 WSL2 desktop userspace. Real Windows import, account, systemd, sudo '
             'and developer-tool acceptance passed. WSLg rendering and GPU acceleration remain untested.'}[target]
    notes = (f'Bravion OS {manifest["version"]} development edition: {target}\n\n{scope}\n\n'
             f'Source: {source}\nInputs: {digest}\n\n'
             'Native source-built base; edition packaging and independent runtime checks passed. '
             'Verify SHA256SUMS. Follow README.txt and REASSEMBLE.txt if present. '
             'Includes exact build source, upstream source archives and license notices.\n\n' + marker(target, digest) + '\n')
    with tempfile.TemporaryDirectory() as temporary:
        path = Path(temporary) / 'notes.md'
        path.write_text(notes)
        if release is None:
            base.gh_release(repository, 'create', tag, '--target', source, '--title', f'Bravion OS {manifest["version"]} — {target}',
                            '--draft', '--prerelease', '--latest=false', '--notes-file', str(path))
        existing = {a['name']: a for a in (release or {}).get('assets', [])}
        for asset in sorted(directory.iterdir()):
            old = existing.get(asset.name, {})
            if (old.get('state'), old.get('size'), old.get('digest')) != ('uploaded', asset.stat().st_size, 'sha256:' + base.checksum(asset)):
                base.gh_release(repository, 'upload', tag, str(asset), '--clobber')
        remote = base.release_for(repository, tag)
        expected = {p.name: (p.stat().st_size, 'sha256:' + base.checksum(p), 'uploaded') for p in directory.iterdir()}
        actual = {p['name']: (p['size'], p.get('digest'), p.get('state')) for p in (remote or {}).get('assets', [])}
        if actual != expected:
            raise ValueError('Incomplete edition upload; draft retained')
        base.gh_release(repository, 'edit', tag, '--draft=false', '--prerelease', '--latest=false', '--notes-file', str(path))
    print('Published ' + tag)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'prepare', 'accept-windows', 'publish'])
    parser.add_argument('--target', choices=['all', *TARGETS], required=True)
    parser.add_argument('--fingerprint')
    parser.add_argument('--source-sha')
    parser.add_argument('--outputs', type=Path)
    parser.add_argument('--destination', type=Path)
    parser.add_argument('--receipt', type=Path)
    args = parser.parse_args()
    if args.action == 'plan':
        matrix = plan(ROOT, args.target, os.environ['GITHUB_REPOSITORY'])
        result = f'changed={str(bool(matrix["include"])).lower()}\nmatrix={json.dumps(matrix,separators=(",",":"))}\n'
        print(result)
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
                stream.write(result)
        return
    if args.target == 'all' or not all([args.fingerprint, args.source_sha, args.destination]):
        parser.error('Specify one target, fingerprint, source-sha and destination')
    if args.action == 'prepare':
        prepare(ROOT, args.target, args.fingerprint, args.source_sha, args.outputs, args.destination)
    elif args.action == 'accept-windows':
        accept_windows(args.destination, args.receipt, args.target, args.fingerprint, args.source_sha)
    else:
        publish(ROOT, args.target, args.fingerprint, args.source_sha, args.destination, os.environ['GITHUB_REPOSITORY'])


if __name__ == '__main__':
    main()
