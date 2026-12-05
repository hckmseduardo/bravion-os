"""Fetch pinned image sources; aggregate parallel errors with exact source URLs."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlparse

from download import fetch, verified

REPO = Path(__file__).resolve().parents[1]


def catalog(container=False):
    checks = dict((line.split()[1], line.split()[0]) for line in (REPO / 'research/lfs-sha256.txt').read_text().splitlines() if line.strip())
    sources = []
    for url in (REPO / 'research/wget-list').read_text().splitlines():
        if not url.strip():
            continue
        name = Path(urlparse(url).path).name
        sources.append(dict(url=url, name=name, directory='lfs/sources', sha256=checks[name]))
    if not container:
        for record in json.loads((REPO / 'build/image-sources.json').read_text()):
            sources.append(dict(record, name=Path(urlparse(record['url']).path).name, directory='lfs/sources', group='blfs'))
        sources += [
            dict(url='https://codeload.github.com/raspberrypi/linux/tar.gz/ab4372076bb840600e522ae776887ae2bc488fa6', name='linux-ab437207.tar.gz', directory='pi', sha256='a9b89c16608aa9c7fedd49e68715e1225a8a333f6e36cd9c4fecb48726b41f72'),
            dict(url='https://codeload.github.com/RPi-Distro/firmware-nonfree/tar.gz/5d2295b633d94641253e16ba90fc847436fc9d4a', name='wifi-firmware.tar.gz', directory='pi', sha256='a8fcbcd42240d3b127aa946514c3678332dbca94e350f1711cbf98a39ed07b36'),
        ]
    return sources


def seed_cache(records, root, cache):
    """Read the old volume, importing only archives with current pinned hashes."""
    count = 0
    for record in records:
        source = root / record['directory'] / record['name']
        if verified(source, record['sha256']):
            fetch(record['url'], source, record['sha256'], cache=cache)
            count += 1
        else:
            print(f'SOURCE NOT REUSABLE name={record["name"]} URL={record["url"]}', flush=True)
    print(f'SOURCE CACHE IMPORT verified={count}/{len(records)}', flush=True)


def fetch_all(records, root):
    failures = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = {pool.submit(fetch, record['url'], root / record['directory'] / record['name'], record['sha256']): record for record in records}
        for future in as_completed(pending):
            record = pending[future]
            try:
                future.result()
            except Exception as error:
                failures.append(f'SOURCE FAILED name={record["name"]} URL={record["url"]}: {error}')
    if failures:
        print('\nSOURCE FAILURE SUMMARY\n' + '\n'.join(failures), flush=True)
        raise RuntimeError(f'{len(failures)} source downloads failed; see SOURCE FAILURE SUMMARY')


def write_receipts(records, root, container=False):
    sources = root / 'lfs/sources'
    for name in ['wget-list', 'md5sums']:
        shutil.copyfile(REPO / 'research' / name, sources / name)
    if container:
        return
    blfs = [item for item in records if item.get('group') == 'blfs']
    (sources / 'blfs-source-sha256.txt').write_text(''.join(item['sha256'] + '  ' + item['name'] + '\n' for item in blfs))
    # Retain the legacy receipts for existing scripts and source provenance.
    (sources / 'blfs-md5sums').write_text(''.join(item['md5'] + '  ' + item['name'] + '\n' for item in blfs if 'md5' in item))
    for item in blfs:
        if item['name'].startswith('openssl-'):
            (sources / (item['name'] + '.sha256')).write_text(item['sha256'] + '  ' + item['name'] + '\n')
    for name, receipt in [('linux-ab437207.tar.gz', 'linux-source.sha256'), ('wifi-firmware.tar.gz', 'wifi-source.sha256')]:
        record = next(item for item in records if item['name'] == name)
        (root / 'pi' / receipt).write_text(record['sha256'] + '  ' + name + '\n')

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--container', action='store_true')
    parser.add_argument('--build-root', type=Path, default=Path('/build'))
    parser.add_argument('--seed', type=Path)
    args = parser.parse_args()
    root = args.build_root
    records = catalog(args.container)
    if args.seed:
        cache = os.environ['BRAVION_SOURCE_CACHE']
        seed_cache(records, args.seed, cache)
    fetch_all(records, root)
    write_receipts(records, root, args.container)
    sources = root / 'lfs/sources'
    subprocess.run(['md5sum', '-c', 'md5sums'], cwd=sources, check=True)
    if args.container:
        return
    # Exercise the same source verification consumed by the next build stage.
    environment = dict(os.environ, BRAVION_BLFS_SOURCES=str(sources))
    subprocess.run(['bash', str(REPO / 'build/blfs.sh'), '--check-sources'], env=environment, check=True)
    subprocess.run(['tar', '-xf', str(root / 'pi/wifi-firmware.tar.gz'), '-C', str(root / 'pi')], check=True)


if __name__ == '__main__':
    main()
