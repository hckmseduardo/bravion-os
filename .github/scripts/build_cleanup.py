"""Remove a finished job's scratch files without discarding build checkpoints."""
import argparse
import fcntl
import os
from pathlib import Path
import re
import shutil
import subprocess

TARGETS = {'amd64', 'pi4-arm64', 'parallels-arm64', 'docker-amd64', 'docker-arm64', 'wsl2-amd64'}


def directory(path):
    if path.is_symlink() or path.resolve() != path or not path.is_dir():
        raise ValueError('Cleanup requires a real directory without symlinked parents')
    return path


def remove(path):
    # Never follow links, including links buried inside an abandoned overlay.
    if path.is_symlink():
        raise ValueError('Refusing symlinked cleanup entry: ' + path.name)
    if path.is_dir():
        # Also refuse any mounted subtree, even if the enclosing lock is free.
        # Linux mountinfo escapes whitespace and backslashes as octal sequences.
        for line in Path('/proc/self/mountinfo').read_text().splitlines():
            mounted = Path(re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), line.split()[4]))
            if mounted == path or path in mounted.parents:
                raise ValueError('Refusing mounted cleanup tree: ' + path.name)
        shutil.rmtree(path)
    else:
        path.unlink()
    print('Removed temporary build entry:', path.name, flush=True)


def clean_storage(storage, kind):
    """Called in a restricted helper with only this storage directory writable."""
    directory(storage)
    lock_path = storage / ('edition.lock' if kind == 'edition' else 'build.lock')
    if not lock_path.exists():
        return  # The builder never initialized this directory.
    with os.fdopen(os.open(lock_path, os.O_RDONLY | os.O_NOFOLLOW)) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if kind == 'edition':
            for path in sorted(storage.glob('work-*')):
                remove(path)
        outputs = storage / 'outputs'
        if not outputs.exists():
            return
        directory(outputs)
        for path in sorted(outputs.iterdir()):
            if (path.name.endswith(('.part', '.tmp'))
                    or path.name.startswith(('.wsl-package-', '.wsl-script-', '.wsl-compress-'))
                    or (kind == 'edition' and (path.name == 'container-context'
                        or re.fullmatch(r'bravion-os-[A-Za-z0-9._-]+-(?:wsl2-amd64\.tar|parallels-arm64\.img)(?:\.sha256)?', path.name)))):
                remove(path)


def clean_transfer(temporary, kind, target, run, attempt):
    directory(temporary)
    prefix = 'edition' if kind == 'edition' else 'bravion-release'
    path = temporary / f'{prefix}-{target}-{run}-{attempt}'
    if path.exists() or path.is_symlink():
        directory(path)
        remove(path)


def stop_builders(kind, target, run, attempt):
    labels = ({'io.bravion.edition-run': run, 'io.bravion.edition-attempt': attempt,
               'io.bravion.edition-target': target} if kind == 'edition' else
              {'io.bravion.run': run, 'io.bravion.attempt': attempt, 'io.bravion.target': target})
    command = ['docker', 'ps', '-aq']
    for key, value in labels.items():
        command += ['--filter', f'label={key}={value}']
    containers = subprocess.check_output(command, text=True, timeout=30).split()
    if containers:
        subprocess.run(['docker', 'stop', '--time', '5', *containers], check=True, timeout=45)


def cleanup(root, storage, temporary, kind, target, run, attempt):
    if target not in TARGETS or not all(re.fullmatch('[0-9]+', value) for value in (run, attempt)):
        raise ValueError('Expected a specific Actions job identity')
    try:
        stop_builders(kind, target, run, attempt)
        if storage is None or not storage.exists():
            return
        directory(root)
        directory(storage)
        pattern = (f'edition-{re.escape(target)}-[0-9a-f]{{64}}' if kind == 'edition' else
                   f'(?:nightly-{re.escape(target)}-[0-9a-f]{{64}}|{run}-{re.escape(target)})')
        if root == Path('/') or storage.parent != root or not re.fullmatch(pattern, storage.name):
            raise ValueError('Refusing storage outside this pipeline job')
        image = ('bravion-edition-builder-' + ('amd64' if target.endswith('amd64') else 'arm64')
                 if kind == 'edition' else 'bravion-builder-' + target)
        # Existing builders supply Python for root-owned export files. No daemon
        # socket, native disk mount, host privilege or shared cache is exposed.
        with Path(__file__).open() as script:
            subprocess.run(['docker', 'run', '--rm', '--interactive', '--network', 'none',
                            '--read-only', '--cap-drop', 'ALL', '--cap-add', 'DAC_OVERRIDE',
                            '--security-opt', 'no-new-privileges',
                            '--mount', f'type=bind,src={storage},dst=/cleanup',
                            '--entrypoint', 'python3', image, '-', '--inside', '--kind', kind],
                           stdin=script, check=True, timeout=210)
    finally:
        # An unavailable daemon or busy build must not retain a multi-GB copy
        # under RUNNER_TEMP. Publication uses the uploaded Actions artifact.
        clean_transfer(temporary, kind, target, run, attempt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kind', choices=['image', 'edition'], required=True)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--storage', type=Path)
    parser.add_argument('--target', choices=sorted(TARGETS))
    parser.add_argument('--inside', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.inside:
        clean_storage(Path('/cleanup'), args.kind)
    else:
        if args.root is None or args.target is None:
            parser.error('--root and --target are required')
        cleanup(args.root, args.storage, Path(os.environ['RUNNER_TEMP']), args.kind,
                args.target, os.environ['GITHUB_RUN_ID'], os.environ['GITHUB_RUN_ATTEMPT'])


if __name__ == '__main__':
    main()
