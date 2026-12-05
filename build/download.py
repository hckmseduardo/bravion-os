"""Bounded source transfers with verified, content-addressed worker caching."""
from pathlib import Path
import fcntl
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time


def checksum(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def candidates(url):
    for prefix in ('https://ftpmirror.gnu.org/', 'https://mirrors.kernel.org/gnu/', 'https://ftp.gnu.org/gnu/'):
        if url.startswith(prefix):
            suffix = url[len(prefix):]
            return [base + suffix for base in ('https://ftp.gnu.org/gnu/', 'https://ftpmirror.gnu.org/', 'https://mirrors.kernel.org/gnu/')]
    if url.startswith('https://download.savannah.gnu.org/'):
        return [url, url.replace('https://download.savannah.gnu.org/', 'https://download-mirror.savannah.gnu.org/')]
    return [url]


def verified(path, expected):
    return Path(path).is_file() and checksum(path) == expected


def atomic_copy(source, destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, prefix='.source-', delete=False) as stream:
        temporary = Path(stream.name)
    try:
        shutil.copyfile(source, temporary)
        temporary.chmod(0o644)
        temporary.replace(destination)
    finally:
        temporary.unlink(missing_ok=True)


def fetch(url, destination, expected, *, mirrors=(), cache=None, attempts=3):
    """Never accept incomplete transfers or checksum failures, including in cache."""
    if not re.fullmatch('[0-9a-f]{64}', expected):
        raise ValueError('Missing pinned SHA256: ' + url)
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    cache = cache or os.environ.get('BRAVION_SOURCE_CACHE')
    if cache:
        cache = Path(cache)
        cache.mkdir(parents=True, exist_ok=True)
        # Cache writers serialize by digest; only verified files are committed.
        with (cache / (expected + '.lock')).open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            cached = cache / expected
            if verified(destination, expected):
                if not verified(cached, expected):
                    atomic_copy(destination, cached)
                print(f'SOURCE VERIFIED local name={destination.name} sha256={expected}', flush=True)
                return destination
            if verified(cached, expected):
                atomic_copy(cached, destination)
                print(f'SOURCE VERIFIED cache name={destination.name} sha256={expected}', flush=True)
                return destination
            _transfer(url, destination, expected, mirrors, attempts)
            atomic_copy(destination, cached)
            return destination
    if verified(destination, expected):
        print(f'SOURCE VERIFIED local name={destination.name} sha256={expected}', flush=True)
        return destination
    return _transfer(url, destination, expected, mirrors, attempts)


def _transfer(url, destination, expected, mirrors, attempts):
    urls = list(dict.fromkeys([*candidates(url), *mirrors]))
    failures = []
    for attempt in range(1, attempts + 1):
        for candidate in urls:
            print(f'SOURCE DOWNLOAD name={destination.name} attempt={attempt}/{attempts} URL={candidate}', flush=True)
            # Start each transfer clean: never append bytes from another mirror.
            with tempfile.TemporaryDirectory(dir=destination.parent, prefix='.download-') as directory:
                part = Path(directory) / 'archive'
                result = subprocess.run([
                    'curl', '-4', '--fail', '--location', '--silent', '--show-error',
                    '--connect-timeout', '20', '--max-time', '1200',
                    '--speed-limit', '1024', '--speed-time', '60',
                    '--output', str(part), candidate,
                ], capture_output=True, text=True)
                if result.returncode == 0 and verified(part, expected):
                    part.chmod(0o644)
                    part.replace(destination)
                    print(f'SOURCE VERIFIED download name={destination.name} URL={candidate} sha256={expected}', flush=True)
                    return destination
                reason = f'curl_exit={result.returncode}' if result.returncode else 'SHA256 mismatch'
                # curl errors do not contain redirect headers or signed asset URLs.
                detail = result.stderr.strip().replace('\n', ' ')[:500]
                message = f'name={destination.name} URL={candidate} attempt={attempt} {reason} {detail}'
                failures.append(message)
                print('SOURCE ATTEMPT FAILED ' + message, flush=True)
        if attempt < attempts:
            delay = min(5 * 2 ** (attempt - 1), 60)
            print(f'SOURCE BACKOFF name={destination.name} seconds={delay}', flush=True)
            time.sleep(delay)
    raise RuntimeError('SOURCE FAILED ' + ' | '.join(failures))
