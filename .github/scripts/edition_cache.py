"""Reclaim only this pipeline's transferred or publicly verified edition exports.

Native nightly-* disks, source-cache, source checkouts and user data are outside
this namespace. The uploaded Actions artifact remains the publishing input.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.request

import edition_release as release

NAME = re.compile(r'edition-(parallels-arm64|docker-amd64|docker-arm64|wsl2-amd64)-([0-9a-f]{64})')


def candidate(root, path):
    if (path.parent != root or path.is_symlink() or path.resolve() != path
            or not (match := NAME.fullmatch(path.name))):
        raise ValueError('Expected owned edition cache, never native build storage')
    target, fingerprint = match.groups()
    proof = json.loads(release.base.regular(path / 'base-proof.json').read_text())
    report_file = path / 'outputs' / (target + '-validation.json')
    if not report_file.is_file():
        report_file = path / 'retained-validation.json'
    report = json.loads(release.base.regular(report_file).read_text())
    if (proof.get('target') != target or proof.get('fingerprint') != fingerprint
            or report.get('target') != target or report.get('fingerprint') != fingerprint
            or report.get('source_sha') != proof.get('source_sha')
            or not re.fullmatch('[0-9a-f]{40}', report.get('source_sha', ''))
            or not re.fullmatch('[0-9a-f]{64}', report.get('sha256', ''))
            or report.get('archive_integrity') is not True or report.get('base_inputs_verified') is not True):
        raise ValueError('Edition cache provenance is incomplete')
    return target, fingerprint, report


def remote_json(release_data, name):
    asset = next(a for a in release_data['assets'] if a['name'] == name)
    with urllib.request.urlopen(asset['browser_download_url'], timeout=30) as response:
        data = response.read(1024 * 1024 + 1)
    if (len(data) > 1024 * 1024 or len(data) != asset['size']
            or asset.get('digest') != 'sha256:' + hashlib.sha256(data).hexdigest()
            or asset.get('state') != 'uploaded'):
        raise ValueError('Public cache recovery receipt failed verification')
    return json.loads(data)


def public_copy(target, fingerprint, report):
    published = release.base.release_for(os.environ['GITHUB_REPOSITORY'], release.identity(target, fingerprint))
    if not release.published(published, target, fingerprint):
        return False
    manifest = remote_json(published, 'release-manifest.json')
    remote = remote_json(published, target + '-validation.json')
    keys = ['target', 'fingerprint', 'source_sha', 'sha256', 'artifact']
    if (any(report.get(k) != manifest.get(k) or report.get(k) != remote.get(k) for k in keys)
            or published['target_commitish'] != report['source_sha']):
        raise ValueError('Public edition does not recover this exact cache')
    if target.startswith('docker-') and remote.get('image_id') != report.get('image_id'):
        raise ValueError('Public Docker image ID does not recover this exact runtime')
    return True


def reclaim(path, target, report):
    outputs = path / 'outputs'
    if outputs.exists():
        # Retain small audit metadata and the exact image ID for future cache
        # collection. Root-owned tar/context files are removed by an unprivileged
        # container which can see only this dedicated edition directory.
        (path / 'retained-validation.json').write_text(json.dumps(report, indent=2) + '\n')
        arch = 'amd64' if target.endswith('amd64') else 'arm64'
        code = ("from pathlib import Path; import shutil; "
                "p=Path('/cache/outputs'); "
                "assert not p.is_symlink() and p.is_dir(); shutil.rmtree(p)")
        subprocess.run(['docker', 'run', '--rm', '--network', 'none',
                        '--mount', f'type=bind,src={path},dst=/cache',
                        'bravion-edition-builder-' + arch, 'python3', '-c', code], check=True)
        print('Reclaimed transferred edition export:', path.name, flush=True)


def reclaim_untagged_runtime(report):
    image = report.get('image_id', '')
    if not re.fullmatch('sha256:[0-9a-f]{64}', image):
        return
    result = subprocess.run(['docker', 'image', 'inspect', image], capture_output=True, text=True)
    if result.returncode:
        return
    info = json.loads(result.stdout)[0]
    labels = info.get('Config', {}).get('Labels') or {}
    if (info.get('RepoTags')
            or labels.get('org.opencontainers.image.source') != 'https://github.com/hckmseduardo/bravion-os'
            or labels.get('org.opencontainers.image.title') != 'Bravion OS Container'):
        return
    # Content digests alone do not make this publicly recoverable owned cache
    # a user tag. No --force or parent pruning: a tag, derived image or running
    # container keeps its references. The exact archive is already public.
    subprocess.run(['docker', 'image', 'rm', '--no-prune', image], check=False)


def main(root, uploaded=None):
    root = root.resolve()
    if root == Path('/') or not root.is_dir():
        raise ValueError('Dedicated build storage is required')
    if uploaded is not None:
        if uploaded.name != 'outputs' or uploaded.is_symlink():
            raise ValueError('Expected this job\'s completed export directory')
        path = uploaded.parent
        target, fingerprint, report = candidate(root, path)
        if (target != os.environ['EDITION_TARGET'] or fingerprint != os.environ['EDITION_FINGERPRINT']
                or report['source_sha'] != os.environ['EDITION_SOURCE_SHA']):
            raise ValueError('Uploaded cache belongs to another job')
        # Called only after upload-artifact succeeded, preserving its verified
        # runtime package, sources and reports for the independent publisher.
        with (path / 'edition.lock').open('r') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            reclaim(path, target, report)
    for path in root.iterdir():
        if path.is_symlink() or not path.is_dir() or not NAME.fullmatch(path.name):
            continue
        try:
            target, fingerprint, report = candidate(root, path)
            if not public_copy(target, fingerprint, report):
                continue
            with (path / 'edition.lock').open('r') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                reclaim(path, target, report)
                if target.startswith('docker-'):
                    reclaim_untagged_runtime(report)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, StopIteration) as error:
            print('Retained unproved or busy edition cache:', path.name, type(error).__name__, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--uploaded', type=Path)
    args = parser.parse_args()
    main(args.root, args.uploaded)
