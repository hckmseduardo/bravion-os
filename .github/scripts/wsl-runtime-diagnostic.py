"""Read-only runtime diagnostics in the disposable hosted Windows WSL image."""
import glob
import hashlib
import json
import os
from pathlib import Path
import subprocess

if 'microsoft' not in os.uname().release.lower() or os.geteuid() != 0:
    raise RuntimeError('Use only in the disposable imported Windows WSL image')


def command(*args, env=None):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=30, env=env)
        print(json.dumps(dict(command=args, code=result.returncode,
                              stdout=result.stdout[-24000:], stderr=result.stderr[-24000:])), flush=True)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(json.dumps(dict(command=args, error=str(error))), flush=True)


command('uname', '-a')
command('/usr/bin/ldd', '--version')
for binary in ('rustc', 'cargo', 'node', 'npm', 'gcc', 'python3'):
    path = Path('/usr/bin') / binary
    print('BINARY', str(path), 'RESOLVED', str(path.resolve()), flush=True)
    if path.is_file():
        with path.open('rb') as stream:
            print('SHA256', hashlib.file_digest(stream, 'sha256').hexdigest(), flush=True)
    command(str(path), '--version')
    command('/usr/bin/ldd', str(path))
for pattern in ('/usr/lib/librustc_driver*', '/usr/lib/libLLVM*', '/usr/lib/rustlib/*/lib/libstd-*.so'):
    for name in glob.glob(pattern):
        print('LIBRARY', name, 'BYTES', Path(name).stat().st_size, flush=True)
        command('/usr/bin/ldd', name)
        command('/usr/bin/readelf', '-d', name)
command('/usr/bin/rustc', '--version', env=dict(os.environ, LD_DEBUG='libs,versions'))
command('/usr/bin/rustc', '--version', env=dict(os.environ, LD_BIND_NOW='1'))
command('/usr/bin/dmesg', '--level=err,warn')
