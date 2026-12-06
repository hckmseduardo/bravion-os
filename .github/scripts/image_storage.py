"""Reuse storage only after proving the target, material inputs and stage plan."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import subprocess
import tempfile
import stat


def system_inputs(repo, revision='HEAD'):
    """Cover unknown tracked inputs; controller changes need separate stage/plan proof."""
    digest = hashlib.sha256()
    for record in subprocess.check_output(['git','-C',str(repo),'ls-tree','-r','-z',revision]).split(b'\0'):
        if not record:
            continue
        path = record.split(b'\t',1)[1].decode()
        if (path.startswith(('.github/','docs/','tests/','desktop/tests/','logs/'))
                or path == 'build/pipeline.py'
                or path in {'README.md','README.pt-BR.md','CONTRIBUTING.md','AGENTS.md'}):
            continue
        digest.update(record + b'\0')
    return digest.hexdigest()


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def verified_payloads(repo, root, target, pipeline, release):
    """Prove identical stage inputs and plans across controller-only updates.

    The release fingerprint covers both targets. Immutable tags and recent
    main history identify revisions, including attempts that never published.
    A reused directory keeps its original name when its controller is updated.
    The normal Runner still independently checks every started-stage receipt.
    """
    candidates = {path.name.rsplit('-',1)[-1] for path in root.glob(f'nightly-{target}-*')
                  if not path.is_symlink() and re.fullmatch(f'nightly-{re.escape(target)}-[0-9a-f]{{64}}',path.name)}
    if not candidates:
        return {}
    fingerprints = load_module(repo/'build/fingerprints.py', 'storage_stage_inputs')
    current_inputs = system_inputs(repo)
    current_stages = fingerprints.stage_fingerprints(repo, target)
    current_plan = pipeline.plan(target)
    sources, invalid, snapshots = {}, set(), {}
    tags = subprocess.check_output(['git','-C',str(repo),'for-each-ref','--format=%(refname:strip=2)','refs/tags/nightly-*']).decode().splitlines()
    for tag in tags:
        match = re.fullmatch('nightly-(?:amd64|pi4-arm64)-([0-9a-f]{64})',tag)
        if not match:
            continue
        previous = match[1]
        try:
            source = subprocess.check_output(['git','-C',str(repo),'rev-parse','--verify',f'refs/tags/{tag}^{{commit}}'],stderr=subprocess.DEVNULL).decode().strip()
            subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',source,'origin/main'],check=True,stderr=subprocess.DEVNULL)
        except subprocess.CalledProcessError:
            invalid.add(previous)
            continue
        if release.fingerprint(repo, source) != previous:
            invalid.add(previous)
            continue
        sources[source] = previous
    # Failed controller revisions have no release tag. Their immutable main
    # commits still prove their complete inputs; never trust an arbitrary SHA.
    history = subprocess.check_output(['git','-C',str(repo),'rev-list','--max-count=128','origin/main']).decode().splitlines()
    for source in history:
        if source not in sources:
            sources[source] = release.fingerprint(repo, source)
    anchors, payloads = set(), {pipeline.source_digest(repo)}
    for source, previous in sources.items():
        if system_inputs(repo, source) != current_inputs:
            continue
        tree = subprocess.check_output(['git','-C',str(repo),'rev-parse',source+'^{tree}']).decode().strip()
        if tree not in snapshots:
            with tempfile.TemporaryDirectory(prefix='bravion-input-proof-') as directory:
                temporary = Path(directory);snapshot = temporary/'source';snapshot.mkdir()
                archive = temporary/'source.tar'
                with archive.open('wb') as output:
                    subprocess.run(['git','-C',str(repo),'archive','--format=tar',source],stdout=output,check=True)
                subprocess.run(['tar','--extract','--no-same-owner','--file',str(archive),'--directory',str(snapshot)],check=True)
                # Git stores executable bits, not a checkout's complete mode.
                # Reconstruct with the current checkout modes, then require
                # the complete historical digest to match the worker receipt.
                # A changed mode therefore cannot authorize an old filesystem.
                for historical_file in snapshot.rglob('*'):
                    current_file = repo/historical_file.relative_to(snapshot)
                    if (historical_file.is_file() and not historical_file.is_symlink()
                            and current_file.is_file() and not current_file.is_symlink()):
                        historical_file.chmod(stat.S_IMODE(current_file.stat().st_mode))
                historical = load_module(snapshot/'build/pipeline.py', 'storage_historical_pipeline')
                try:
                    historical_plan = historical.plan(target)
                except (ValueError, AttributeError):
                    historical_plan = None
                same = (historical_plan == current_plan and
                        fingerprints.stage_fingerprints(snapshot, target) == current_stages)
                snapshots[tree] = historical.source_digest(snapshot) if same else None
        if snapshots[tree] is not None:
            payloads.add(snapshots[tree])
            if previous in candidates and previous not in invalid:
                anchors.add(previous)
    return {anchor:set(payloads) for anchor in anchors}


def choose_storage(root, target, payload, fingerprint, stages, verified_releases=None):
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
        allowed = set((verified_releases or {}).get(path.name.rsplit('-',1)[-1], ()))
        if path == requested:
            allowed.add(payload)
        if not allowed:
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
        if value.get('target') != target or value.get('source') not in allowed or value.get('stage') not in stages:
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
    parser.add_argument('--existing-only', action='store_true', help='Fail instead of starting a fresh recovery build')
    args = parser.parse_args()
    repo, root = args.repo.resolve(), args.root.resolve()
    if root == Path('/') or root == repo or repo in root.parents or any(c in str(root) for c in '\r\n'):
        raise ValueError('Choose dedicated build storage outside the source checkout')
    spec = importlib.util.spec_from_file_location('payload_pipeline', repo/'build/pipeline.py')
    pipeline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipeline)
    release_spec = importlib.util.spec_from_file_location('release_contract', Path(__file__).with_name('image_release.py'))
    release = importlib.util.module_from_spec(release_spec)
    release_spec.loader.exec_module(release)
    source = release.git(repo, 'rev-parse', 'HEAD').decode().strip()
    release.verify_source(repo, args.fingerprint, source)
    subprocess.run(['git','-C',str(repo),'merge-base','--is-ancestor',source,'origin/main'],check=True)
    verified = verified_payloads(repo, root, args.target, pipeline, release)
    selected = choose_storage(root, args.target, pipeline.source_digest(repo), args.fingerprint,
                              [name for name, _ in pipeline.plan(args.target)], verified)
    if args.existing_only and not (selected/'build.ext4').is_file():
        raise ValueError('No independently verified existing storage matches; refusing a fresh recovery build')
    print('Selected verified-stage-input build storage: ' + selected.name, file=sys.stderr)
    with open(os.environ['GITHUB_ENV'], 'a') as output:
        output.write('IMAGE_BUILD_STORAGE=' + str(selected) + '\n')


if __name__ == '__main__':
    main()
