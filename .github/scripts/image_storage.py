"""Reuse only storage with the exact target and system-source identity."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import re
import sys


def choose_storage(root, target, payload, fingerprint, stages):
    root = Path(root).resolve()
    if target not in {'amd64', 'pi4-arm64'} or not all(re.fullmatch('[0-9a-f]{64}', v) for v in (payload, fingerprint)):
        raise ValueError('Invalid image storage identity')
    requested = root / f'nightly-{target}-{fingerprint}'
    if requested.is_symlink():
        raise ValueError('Refusing symlinked build storage')
    candidates = []
    for path in root.glob(f'nightly-{target}-*'):
        if path.is_symlink() or not re.fullmatch('nightly-' + re.escape(target) + '-[0-9a-f]{64}', path.name):
            continue
        disk, status = path/'build.ext4', path/'status/status.json'
        if not disk.is_file() or disk.is_symlink() or not status.is_file() or status.is_symlink():
            continue
        try:
            value = json.loads(status.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(value, dict):
            continue
        if value.get('target') != target or value.get('source') != payload or value.get('stage') not in stages:
            continue
        score = (stages.index(value['stage']), value.get('state') == 'complete', str(value.get('updated_utc', '')))
        candidates.append((score, path))
    if candidates:
        return max(candidates, key=lambda item: item[0])[1]
    if (requested/'build.ext4').exists():
        raise ValueError('Existing build storage could not be verified; refusing to mix filesystems')
    return requested


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--target', required=True)
    parser.add_argument('--fingerprint', required=True)
    args = parser.parse_args()
    repo, root = args.repo.resolve(), args.root.resolve()
    if root == Path('/') or root == repo or repo in root.parents or any(c in str(root) for c in '\r\n'):
        raise ValueError('Choose dedicated build storage outside the source checkout')
    spec = importlib.util.spec_from_file_location('payload_pipeline', repo/'build/pipeline.py')
    pipeline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipeline)
    selected = choose_storage(root, args.target, pipeline.source_digest(repo), args.fingerprint,
                              [name for name, _ in pipeline.plan(args.target)])
    print('Selected unchanged-payload build storage: ' + selected.name, file=sys.stderr)
    with open(os.environ['GITHUB_ENV'], 'a') as output:
        output.write('IMAGE_BUILD_STORAGE=' + str(selected) + '\n')


if __name__ == '__main__':
    main()
