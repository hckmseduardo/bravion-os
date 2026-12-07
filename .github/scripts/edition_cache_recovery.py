"""Recover only three audited, retired Bravion runtime BuildKit cache records."""
import argparse
import contextlib
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import urllib.request

import edition_cache

# Cache IDs and timestamps were independently inventoried on this ARM worker.
# Every record must also belong to its successful main job and public image.
RECORDS = [
    ('ukk5eywoa711jhs95jaxvrdce', '616307b60783b6bc0f4decb7d6b66f906e30ae7da3a611b048652206bc76d61b', 47715746244, 146291638032),
    ('gk3mq4xiusvnr1plq04feeuq2', 'd6c8b4df93a6db7169ab7201003799db1f1f0a9437259236304fa720ffdeac1c', 47721458515, 146309874519),
    ('4vzskps7p5c214wynpu2xf5hj', 'fafabff8f01115513465c03d276e21e606aaf9f537f41927413308c69920c47e', 47723623027, 146316883806),
]
DESCRIPTION = '[1/2] ADD rootfs.tar.gz /'
DEPENDENTS = {'ukk5eywoa711jhs95jaxvrdce': 'nmhx28cpu8o5zye9i0zybeq5e',
              'gk3mq4xiusvnr1plq04feeuq2': 'fl1895jgi1o797u84ryji8e1s',
              '4vzskps7p5c214wynpu2xf5hj': 'a1ufc23ori6ozdwp28ivkmm4k'}
WORKDIR = '[2/2] WORKDIR /workspace'


def selectors(cache_id, description=DESCRIPTION):
    # Buildx maps its id selector to a regexp. Anchor the full ID, and quote
    # values for the older BuildKit expression parser (not for a shell).
    return ['--filter', 'id=' + json.dumps('^' + cache_id + '$'),
            '--filter', 'type=regular', '--filter', 'description=' + json.dumps(description)]


def records(filters=()):
    data = subprocess.check_output(['docker', 'buildx', 'du', '--format=json', *filters], text=True).strip()
    values = []
    decoder = json.JSONDecoder()
    while data:
        value, index = decoder.raw_decode(data)
        values.extend(value if isinstance(value, list) else [value])
        data = data[index:].lstrip()
    return {value['ID']: value for value in values}


def api(path):
    request = urllib.request.Request(os.environ['GITHUB_API_URL'] + '/repos/' + os.environ['GITHUB_REPOSITORY'] + path,
        headers={'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def instant(value):
    # Older Buildx JSON exposes Go's UTC string rather than RFC3339.
    match = re.fullmatch(r'(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}(?:\.\d+)?) \+0000 UTC', value)
    if match:
        value = match[1] + 'T' + match[2] + '+00:00'
    return datetime.datetime.fromisoformat(value.replace('Z', '+00:00'))


def approximate_bytes(value):
    text = str(value)
    if text.isdigit():
        return int(text)
    match = re.fullmatch(r'([0-9]+(?:\.[0-9]+)?)(B|[kKMGT]i?B)', text)
    if not match:
        raise ValueError('Unknown Buildx size representation')
    unit = match[2]
    multiplier = 1 if unit == 'B' else (1024 if 'i' in unit else 1000) ** ('KMGT'.index(unit[0].upper()) + 1)
    return int(float(match[1]) * multiplier)


def verify_dependent(record, parent, started, completed):
    if (record['Description'] != WORKDIR or record['Parents'] != [parent]
            or record['Type'] != 'regular' or record['Mutable'] is not False
            or record['Shared'] is not False or record['Reclaimable'] is not True
            or not 0 < approximate_bytes(record['Size']) < 1024**2
            or not instant(started) <= instant(record['CreatedAt']) <= instant(completed)):
        raise ValueError('Dependent cache is not the exact retired build reference')


def main(root, apply):
    if os.uname().machine != 'aarch64' or os.environ['GITHUB_REPOSITORY'] != 'hckmseduardo/bravion-os':
        raise ValueError('This audited cache plan belongs only to the native Bravion ARM worker')
    root = root.resolve()
    if root == Path('/') or not root.is_dir():
        raise ValueError('Dedicated Bravion storage is required')
    before = shutil.disk_usage(root).free
    with contextlib.ExitStack() as locks:
        native = {}
        for path in sorted(root.glob('nightly-pi4-arm64-*')):
            if path.is_symlink() or not (path / 'build.ext4').is_file():
                continue
            lock = locks.enter_context((path / 'build.lock').open('r'))
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            info = (path / 'build.ext4').stat()
            native[str(path / 'build.ext4')] = (info.st_size, info.st_mtime_ns)
        inventory = records()
        plan = []
        for cache_id, fingerprint, run_id, job_id in RECORDS:
            if cache_id not in inventory:
                print('Already absent audited cache:', cache_id, flush=True)
                continue
            record = inventory[cache_id]
            if (record['Description'] != DESCRIPTION or record['Type'] != 'regular'
                    or record['Mutable'] is not False or record['Shared'] is not False
                    or record['Reclaimable'] is not True or not 2 * 1024**3 < approximate_bytes(record['Size']) < 4 * 1024**3):
                raise ValueError('Audited record changed or is shared/in use; retaining it')
            target = 'docker-arm64'
            path = root / ('edition-' + target + '-' + fingerprint)
            actual_target, actual_fingerprint, report = edition_cache.candidate(root, path)
            if actual_target != target or actual_fingerprint != fingerprint or not edition_cache.public_copy(target, fingerprint, report):
                raise ValueError('Exact public runtime recovery copy is missing')
            execution = api('/actions/runs/' + str(run_id))
            job = api('/actions/jobs/' + str(job_id))
            if (execution['head_branch'] != 'main' or execution['head_sha'] != report['source_sha']
                    or job['run_id'] != run_id or job['conclusion'] != 'success'
                    or target + ', ' + fingerprint not in job['name'] or not job['name'].endswith('/ build')
                    or not instant(job['started_at']) <= instant(record['CreatedAt']) <= instant(job['completed_at'])):
                raise ValueError('Cache creation does not match the successful native Bravion job')
            if set(records(selectors(cache_id))) != {cache_id}:
                raise ValueError('BuildKit filter did not select exactly the audited cache ID')
            child = DEPENDENTS[cache_id]
            if child in inventory:
                verify_dependent(inventory[child], cache_id, job['started_at'], job['completed_at'])
                if set(records(selectors(child, WORKDIR))) != {child}:
                    raise ValueError('Dependent filter did not select exactly its audited ID')
            else:
                child = None
            plan.append(dict(cache_id=cache_id, reported_size=record['Size'], approximate_bytes=approximate_bytes(record['Size']), fingerprint=fingerprint,
                             source_sha=report['source_sha'], producer_run=run_id, producer_job=job_id,
                             dependent_cache_id=child))
        print('VERIFIED_RETIRED_CACHE_PLAN', json.dumps(plan), flush=True)
        if apply:
            for item in plan:
                # Exact immutable cache ID only. No image, container, volume,
                # network, native file, shared cache or general prune command.
                # The tiny final WORKDIR reference keeps its parent layer alive.
                # Release only that proved leaf first, then its proved parent.
                if item['dependent_cache_id']:
                    subprocess.run(['docker', 'buildx', 'prune', '--force', *selectors(item['dependent_cache_id'], WORKDIR)], check=True)
                subprocess.run(['docker', 'buildx', 'prune', '--force', *selectors(item['cache_id'])], check=True)
        for path, expected in native.items():
            info = Path(path).stat()
            if (info.st_size, info.st_mtime_ns) != expected:
                raise ValueError('Native build disk unexpectedly changed')
        receipt = dict(applied=apply, free_before=before, free_after=shutil.disk_usage(root).free,
                       verified_retired_cache=plan, native_disks_unchanged=True)
        receipt['edition_capacity_ready'] = receipt['free_after'] >= 18 * 1024**3
        Path('build-cache-recovery.json').write_text(json.dumps(receipt, indent=2) + '\n')
        print('RECOVERY_RECEIPT', json.dumps(receipt), flush=True)
        if apply and not receipt['edition_capacity_ready']:
            raise ValueError('Exact cache recovery did not restore the 18 GiB prerequisite')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    main(args.root, args.apply)
