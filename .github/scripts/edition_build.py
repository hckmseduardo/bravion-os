"""Build an edition in an isolated overlay of an independently verified base."""
import argparse
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import edition_release as release

ROOT = Path(__file__).resolve().parents[2]


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def select_base(repo, root, target):
    storage = load(repo / '.github/scripts/image_storage.py', 'edition_storage')
    pipeline = load(repo / 'build/pipeline.py', 'edition_pipeline')
    base_target = release.TARGETS[target]
    digest = release.base.fingerprint(repo)
    proofs = storage.verified_payloads(repo, root, base_target, pipeline, release.base)
    selected = storage.choose_storage(root, base_target, pipeline.source_digest(repo), digest,
                                     [s for s, _ in pipeline.plan(base_target)], proofs)
    if not (selected / 'build.ext4').is_file():
        raise ValueError('A verified completed native base is required; run the primary image target first')
    state = json.loads((selected / 'status/status.json').read_text())
    if state.get('state') != 'complete' or state.get('stage') != 'verify-artifacts':
        raise ValueError('Native base did not complete its boot and archive checks')
    allowed = proofs.get(selected.name.rsplit('-', 1)[-1], set()) | {pipeline.source_digest(repo)}
    if state.get('source') not in allowed:
        raise ValueError('Native base source receipt does not match the verified Git snapshot')
    # status.json records the last stage that actually ran. A verified resume
    # may update identity.json without running that already completed stage.
    # Preserve every independently proved equivalent identity for the mounted
    # check, rather than confusing this progress snapshot with identity.json.
    return selected, state | {'verified_identities': sorted(allowed)}


def build(target, root, fingerprint, source):
    release.verify_source(ROOT, fingerprint, source)
    subprocess.run(['git', '-C', str(ROOT), 'merge-base', '--is-ancestor', source, 'origin/main'], check=True)
    expected = 'x86_64' if release.TARGETS[target] == 'amd64' else 'aarch64'
    if os.uname().machine != expected:
        raise ValueError('Edition requires the native Linux architecture')
    parent, state = select_base(ROOT, root, target)
    output = root / ('edition-' + target + '-' + fingerprint)
    if output.is_symlink():
        raise ValueError('Refusing symlinked edition storage')
    output.mkdir(exist_ok=True)
    (output / 'outputs').mkdir(exist_ok=True)
    (output / 'status').mkdir(exist_ok=True)
    with (parent / 'build.lock').open('r') as base_lock, (output / 'edition.lock').open('w') as edition_lock:
        fcntl.flock(base_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        fcntl.flock(edition_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if shutil.disk_usage(root).free < 18 * 1024**3:
            raise ValueError('Edition packaging needs 18 GiB free without removing existing checkpoints')
        proof = dict(target=target, fingerprint=fingerprint, source_sha=source,
                     base_target=state['target'], base_source=state['source'], base_storage=parent.name,
                     base_verified_identities=state['verified_identities'])
        (output / 'base-proof.json').write_text(json.dumps(proof, indent=2) + '\n')
        arch = 'amd64' if expected == 'x86_64' else 'arm64'
        image = 'bravion-edition-builder-' + arch
        subprocess.run(['docker', 'build', '--platform', 'linux/' + arch, '-t', image,
                        '-f', str(ROOT / 'build/Dockerfile'), str(ROOT)], check=True)
        name = f'bravion-edition-{target}-{os.environ["GITHUB_RUN_ID"]}-{os.environ["GITHUB_RUN_ATTEMPT"]}'
        command = ['docker', 'run', '--rm', '--init', '--privileged', '--name', name,
                   '--cpus', '3', '--memory', '5g', '--label', 'io.bravion.edition-run=' + os.environ['GITHUB_RUN_ID'],
                   '--label', 'io.bravion.edition-attempt=' + os.environ['GITHUB_RUN_ATTEMPT'],
                   '--label', 'io.bravion.edition-target=' + target,
                   '--mount', f'type=bind,src={parent},dst=/base,readonly',
                   '--mount', f'type=bind,src={output},dst=/edition',
                   '--mount', f'type=bind,src={root}/source-cache,dst=/source-cache',
                   '-e', 'BRAVION_SOURCE_CACHE=/source-cache', '-e', 'BRAVION_JOBS=1',
                   '-e', 'BRAVION_VERSION=' + (ROOT / 'VERSION').read_text().strip(),
                   image, 'python3', '/workspace/editions/guest.py', target]
        try:
            subprocess.run(command, check=True)
        finally:
            subprocess.run(['docker', 'stop', '--time', '5', name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        outputs = output / 'outputs'
        if target.startswith('docker-'):
            # Finalization and acceptance require the host Docker daemon, never
            # a Docker socket mounted inside the privileged source builder.
            subprocess.run([sys.executable, str(ROOT / 'containers/image.py'), target, '--storage', str(output)], check=True)
            subprocess.run([sys.executable, str(ROOT / 'editions/docker_acceptance.py'), target, str(outputs)], check=True)
            report_file = outputs / (target + '-validation.json')
            report = json.loads(report_file.read_text())
            report.update(proof, base_inputs_verified=True, archive_integrity=True,
                          bytes=(outputs / report['artifact']).stat().st_size)
            report_file.write_text(json.dumps(report, indent=2) + '\n')
        for name in ['LICENSE', 'THIRD_PARTY.md']:
            shutil.copyfile(ROOT / name, outputs / name)
        with open(os.environ['GITHUB_ENV'], 'a') as environment:
            environment.write('EDITION_OUTPUTS=' + str(outputs) + '\n')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=release.TARGETS, required=True)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--fingerprint', required=True)
    parser.add_argument('--source-sha', required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    if root == Path('/') or root == ROOT or ROOT in root.parents:
        parser.error('Choose dedicated storage outside the source checkout')
    build(args.target, root, args.fingerprint, args.source_sha)
