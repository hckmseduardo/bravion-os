"""Verify transferred assets, reassemble one package, and check its whole digest."""
from pathlib import Path
import hashlib
import json
import shutil
import sys


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def reassemble(source, destination):
    manifest = json.loads((source / 'release-manifest.json').read_text())
    checked = {}
    for line in (source / 'SHA256SUMS').read_text().splitlines():
        digest, name = line.split('  ',1)
        if Path(name).name != name or name in checked:
            raise ValueError('Unsafe asset manifest')
        path = source / name
        if path.is_symlink() or not path.is_file() or checksum(path) != digest:
            raise ValueError('Transferred asset checksum mismatch: '+name)
        checked[name] = digest
    if 'release-manifest.json' not in checked or any(name not in checked for name in manifest['parts']):
        raise ValueError('Unchecked package parts or provenance')
    name = manifest['artifact']
    if Path(name).name != name:
        raise ValueError('Unsafe package name')
    destination.mkdir(parents=True,exist_ok=True)
    output = destination / name
    with output.open('xb') as stream:
        for part in manifest['parts']:
            with (source/part).open('rb') as item:
                shutil.copyfileobj(item,stream,8*1024**2)
    if output.stat().st_size != manifest['bytes'] or checksum(output) != manifest['sha256']:
        raise ValueError('Whole reassembled package mismatch')
    (destination/(name+'.sha256')).write_text(manifest['sha256']+'  '+name+'\n')


if __name__ == '__main__':
    reassemble(Path(sys.argv[1]),Path(sys.argv[2]))
