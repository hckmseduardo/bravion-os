#!/usr/bin/env python3
"""Plan changed images and publish only complete, verified development builds."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
TARGETS = {'pi4-arm64': 'raspberry-pi4-arm64', 'amd64': 'amd64'}
PART_BYTES = 1900 * 1024**2  # GitHub requires each release asset to be under 2 GiB.
RELEASE_INPUTS = {'.github/scripts/image_release.py',
                  '.github/scripts/image_storage.py', '.github/workflows/publish-image.yml',
                  '.github/workflows/nightly-images.yml', '.github/workflows/release-image.yml'}


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args])


def fingerprint(repo, revision='HEAD'):
    """Hash tracked image inputs, including names, executable modes and symlinks.

    Unknown files are included. Only known documentation, tests and unrelated
    GitHub configuration are excluded; untracked build output is never hashed.
    """
    h = hashlib.sha256()
    for record in git(repo, 'ls-tree', '-r', '-z', revision).split(b'\0'):
        if not record:
            continue
        _, path_bytes = record.split(b'\t', 1)
        path = path_bytes.decode()
        if (path.startswith(('docs/', 'tests/', 'desktop/tests/', 'logs/', 'editions/'))
                or path in {'README.md', 'README.pt-BR.md', 'CONTRIBUTING.md', 'AGENTS.md'}
                or (path.startswith('.github/') and path not in RELEASE_INPUTS)):
            continue
        h.update(record + b'\0')
    return h.hexdigest()


def identity(target, digest):
    if target not in TARGETS or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('Invalid public image target or source fingerprint')
    return f'nightly-{target}-{digest}'


def marker(target, digest):
    return f'<!-- bravion-image:{identity(target, digest)} -->'


def api(path, data=None):
    request = urllib.request.Request(
        os.environ.get('GITHUB_API_URL', 'https://api.github.com') + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'],
                 'Content-Type': 'application/json',
                 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.load(response)
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404 and data is None:
            return None
        raise RuntimeError(f'GitHub API failed with HTTP {error.code}; refusing to assume no release') from None


def release_for(repository, tag):
    release = api(f'/repos/{repository}/releases/tags/{urllib.parse.quote(tag, safe="")}')
    if release is not None:
        return release
    # Drafts can be absent from the tag endpoint even for the publishing token.
    # Authenticated release listings retain the draft and its uploaded assets.
    page = 1
    while True:
        releases = api(f'/repos/{repository}/releases?per_page=100&page={page}')
        if not isinstance(releases, list):
            raise RuntimeError('Cannot list releases; refusing to assume a draft is absent')
        for release in releases:
            if release['tag_name'] == tag:
                return release
        if len(releases) < 100:
            return None
        page += 1


def tag_for(repository, tag):
    return api(f'/repos/{repository}/git/ref/tags/{urllib.parse.quote(tag, safe="")}')


def tag_commit(reference):
    if reference['object']['type'] != 'commit':
        raise ValueError('Expected a lightweight image release tag')
    return reference['object']['sha']


def ensure_source_tag(repository, tag, source):
    reference = tag_for(repository, tag)
    if reference is None:
        reference = api(f'/repos/{repository}/git/refs', {'ref': 'refs/tags/' + tag, 'sha': source})
    if tag_commit(reference) != source:
        raise ValueError('Release tag points at a different source commit; refusing to move it')


def published(release, target, digest):
    if not release or release.get('draft'):
        return False
    names = {asset['name'] for asset in release.get('assets', [])}
    return (marker(target, digest) in (release.get('body') or '')
            and {'SHA256SUMS', 'release-manifest.json', f'{target}-validation.json'} <= names
            and any(name.endswith('.img.xz') or '.img.xz.part-' in name for name in names))


def plan(repo, target, repository, lookup=release_for):
    digest = fingerprint(repo)
    sha = git(repo, 'rev-parse', 'HEAD').decode().strip()
    entries = []
    for name in TARGETS if target == 'all' else [target]:
        tag = identity(name, digest)
        release = lookup(repository, tag)
        if published(release, name, digest):
            print(f'{name}: inputs already released; skipping compilation')
            continue
        if release and not release.get('draft'):
            raise ValueError('Existing public release is incomplete; restore its assets before retrying')
        # Read-only tokens may not see drafts. Persist the source in a public Git
        # tag before creating a draft, so retries can always recover its commit.
        reference = tag_for(repository, tag)
        source = tag_commit(reference) if reference else (release['target_commitish'] if release else sha)
        if not re.fullmatch(r'[0-9a-f]{40}', source):
            raise ValueError('Expected an exact release source commit')
        if source != sha and fingerprint(repo, source) != digest:
            raise ValueError('Existing draft belongs to different image inputs')
        entries.append(dict(target=name, fingerprint=digest, source_sha=source))
    return {'include': entries}


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_source(repo, digest, source):
    if git(repo, 'rev-parse', 'HEAD').decode().strip() != source or fingerprint(repo) != digest:
        raise ValueError('Checkout does not match the planned source commit and image inputs')
    if git(repo, 'status', '--porcelain', '--untracked-files=no').strip():
        raise ValueError('Tracked source files were modified after checkout')


def regular(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError('Expected regular release file: ' + path.name)
    return path


def prepare(repo, target, digest, source, outputs, destination, part_bytes=PART_BYTES):
    identity(target, digest)
    verify_source(repo, digest, source)
    version = (repo / 'VERSION').read_text().strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', version):
        raise ValueError('Invalid image version')
    artifact = f'bravion-os-{version}-{TARGETS[target]}.img.xz'
    image = regular(outputs / artifact)
    report_path = regular(outputs / f'{target}-validation.json')
    report = json.loads(report_path.read_text())
    image_hash = checksum(image)
    expected = dict(target=target, version=version, artifact=artifact,
                    bytes=image.stat().st_size, sha256=image_hash,
                    archive_integrity=True, kernel_and_first_boot_service_smoke=True)
    if any(report.get(key) != value for key, value in expected.items()):
        raise ValueError('Image validation report does not match the verified artifact')
    if regular(outputs / (artifact + '.sha256')).read_text().strip() != image_hash + '  ' + artifact:
        raise ValueError('Artifact checksum sidecar does not match')
    # Verify compression again at the release boundary, independently of receipts.
    subprocess.run(['xz', '-t', str(image)], check=True)
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('Release staging directory must be empty')
    names = []
    if image.stat().st_size <= part_bytes:
        shutil.copyfile(image, destination / artifact)
        names.append(artifact)
    else:
        with image.open('rb') as stream:
            number = 0
            while stream.tell() < image.stat().st_size:
                name = artifact + f'.part-{number:03d}'
                remaining = part_bytes
                with (destination / name).open('wb') as part:
                    while remaining and (chunk := stream.read(min(remaining, 8 * 1024**2))):
                        part.write(chunk)
                        remaining -= len(chunk)
                names.append(name)
                number += 1
        (destination / 'REASSEMBLE.txt').write_text(
            'Download all parts and SHA256SUMS into one directory, then run:\n'
            f'sha256sum -c SHA256SUMS\ncat {artifact}.part-* > {artifact}\n'
            f"printf '%s  %s\\n' '{image_hash}' '{artifact}' | sha256sum -c -\n"
            f'xz -t {artifact}\n'
            'The concatenated file is a normal compressed disk image.\n')
    shutil.copyfile(report_path, destination / report_path.name)
    boot_log = outputs / f'{target}-boot.log'
    if boot_log.exists():
        shutil.copyfile(regular(boot_log), destination / boot_log.name)
    manifest = dict(target=target, fingerprint=digest, source_sha=source, version=version,
                    artifact=artifact, bytes=image.stat().st_size, sha256=image_hash, parts=names)
    (destination / 'release-manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    files = sorted(destination.iterdir())
    (destination / 'SHA256SUMS').write_text(''.join(checksum(p) + '  ' + p.name + '\n' for p in files))
    return manifest


def verify_transfer(destination, target, digest, source):
    manifest = json.loads(regular(destination / 'release-manifest.json').read_text())
    if any(manifest.get(k) != v for k, v in dict(target=target, fingerprint=digest, source_sha=source).items()):
        raise ValueError('Release provenance does not match the plan')
    listed = set()
    for line in regular(destination / 'SHA256SUMS').read_text().splitlines():
        expected, name = line.split('  ', 1)
        if not re.fullmatch(r'[0-9a-f]{64}', expected) or Path(name).name != name or name in listed:
            raise ValueError('Invalid checksum manifest')
        if checksum(regular(destination / name)) != expected:
            raise ValueError('Transferred release asset failed checksum: ' + name)
        listed.add(name)
    if listed != {p.name for p in destination.iterdir()} - {'SHA256SUMS'}:
        raise ValueError('Release contains missing or unchecked files')
    return manifest


def gh_release(repository, *args):
    subprocess.run(['gh', 'release', *args, '--repo', repository], check=True)


def publish(repo, target, digest, source, destination, repository):
    tag = identity(target, digest)
    verify_source(repo, digest, source)
    manifest = verify_transfer(destination, target, digest, source)
    release = release_for(repository, tag)
    if published(release, target, digest):
        print('Image already published; leaving released assets unchanged')
        return
    if release and not release.get('draft'):
        raise ValueError('Refusing to modify an existing incomplete published release')
    ensure_source_tag(repository, tag, source)
    notes = (f'Bravion OS {manifest["version"]} development image: {target}\n\n'
             f'Source commit: {source}\nImage inputs: {digest}\n\n'
             'Compilation, archive integrity, SHA-256 and kernel/first-boot service checks passed. '
             'Fresh graphical login and physical hardware compatibility remain separate tests. '
             'AMD64 is experimental.\n\n'
             'Verify downloads with SHA256SUMS. If the image is split, follow REASSEMBLE.txt.\n\n'
             + marker(target, digest) + '\n')
    # Keep the notes outside the verified asset directory.
    import tempfile
    with tempfile.TemporaryDirectory() as temporary:
        notes_path = Path(temporary) / 'notes.md'
        notes_path.write_text(notes)
        if release is None:
            gh_release(repository, 'create', tag, '--target', source, '--title', f'Bravion OS {manifest["version"]} — {target}',
               '--draft', '--prerelease', '--latest=false', '--notes-file', str(notes_path))
        existing = {a['name']: a for a in (release or {}).get('assets', [])}
        for path in sorted(destination.iterdir()):
            asset = existing.get(path.name, {})
            if (asset.get('state') == 'uploaded' and asset.get('size') == path.stat().st_size
                    and asset.get('digest') == 'sha256:' + checksum(path)):
                continue
            gh_release(repository, 'upload', tag, str(path), '--clobber')
        # A failed or interrupted upload leaves a draft, so tomorrow retries.
        release = release_for(repository, tag)
        if release is None:
            raise ValueError('Uploaded draft is not visible; draft retained for a publishing retry')
        actual = {a['name']: (a['size'], a.get('digest'), a.get('state')) for a in release['assets']}
        expected = {p.name: (p.stat().st_size, 'sha256:' + checksum(p), 'uploaded') for p in destination.iterdir()}
        if actual != expected:
            raise ValueError('Remote release assets are incomplete or unexpected; draft retained')
        gh_release(repository, 'edit', tag, '--draft=false', '--prerelease', '--latest=false', '--notes-file', str(notes_path))
    print('Published ' + tag)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan', 'prepare', 'publish'])
    parser.add_argument('--target', choices=['all', *TARGETS], required=True)
    parser.add_argument('--fingerprint')
    parser.add_argument('--source-sha')
    parser.add_argument('--outputs', type=Path)
    parser.add_argument('--destination', type=Path)
    args = parser.parse_args()
    if args.action == 'plan':
        matrix = plan(ROOT, args.target, os.environ['GITHUB_REPOSITORY'])
        changed = bool(matrix['include'])
        output = f'changed={str(changed).lower()}\nmatrix={json.dumps(matrix, separators=(",", ":"))}\n'
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
                stream.write(output)
        print(output)
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as stream:
                stream.write('Image targets needing a release: ' +
                             (', '.join(e['target'] for e in matrix['include']) if changed else 'none; sources unchanged') + '\n')
        return
    if args.target == 'all' or not args.fingerprint or not args.source_sha or not args.destination:
        parser.error('prepare/publish require one target, fingerprint, source-sha and destination')
    if args.action == 'prepare':
        if not args.outputs:
            parser.error('prepare requires outputs')
        prepare(ROOT, args.target, args.fingerprint, args.source_sha, args.outputs, args.destination)
    else:
        publish(ROOT, args.target, args.fingerprint, args.source_sha, args.destination, os.environ['GITHUB_REPOSITORY'])


if __name__ == '__main__':
    main()
