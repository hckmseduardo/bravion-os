"""Read-only source failure diagnosis for a retained worker volume."""
import hashlib
from pathlib import Path
import re
import sys
from urllib.parse import urlparse

root, repo = map(Path, sys.argv[1:])
log = root / 'pipeline-state/sources.log'
print('SOURCE LOG (redirect query strings omitted)', flush=True)
print(re.sub(r'(https?://[^\s?]+)\?[^\s]+', r'\1?[query omitted]', log.read_text(errors='replace')))
checks = {line.split()[1]: line.split()[0] for line in (repo / 'research/lfs-sha256.txt').read_text().splitlines() if line.strip()}
verified = 0
for url in (repo / 'research/wget-list').read_text().splitlines():
    name = Path(urlparse(url).path).name
    archive = root / 'lfs/sources' / name
    actual = hashlib.file_digest(archive.open('rb'), 'sha256').hexdigest() if archive.is_file() else None
    if actual == checks[name]:
        verified += 1
    else:
        print(f'FAILED SOURCE: name={name} URL={url} bytes={archive.stat().st_size if archive.exists() else 0} sha256={actual} expected={checks[name]}', flush=True)
print(f'Verified cached LFS sources: {verified}/{len(checks)}', flush=True)
