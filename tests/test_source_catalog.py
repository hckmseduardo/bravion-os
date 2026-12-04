import json,pathlib,unittest
from urllib.parse import urlparse
R=pathlib.Path(__file__).parents[1]
class SourceCatalogTests(unittest.TestCase):
 def test_every_lfs_recipe_archive_has_a_pinned_download(self):
  base={line.split()[1] for line in (R/'research/lfs-sha256.txt').read_text().splitlines() if line.strip()}
  extra_file=R/'build/target-sources.json'
  extras=json.loads(extra_file.read_text()) if extra_file.exists() else {}
  for target,directory in [('arm64','build/scripts'),('amd64','experimental/amd64/scripts')]:
   available=set(base)
   for package in extras.get(target,[]):
    self.assertRegex(package['sha256'],r'^[0-9a-f]{64}$')
    self.assertEqual(urlparse(package['url']).scheme,'https')
    available.add(pathlib.PurePosixPath(urlparse(package['url']).path).name)
   required={item['archive'] for item in json.loads((R/directory/'order.json').read_text()) if item.get('archive')}
   self.assertFalse(required-available,f'{target} recipe sources are not pinned for download: {sorted(required-available)}')
 def test_downloads_match_verified_systemd_sources(self):
  checks={l.split()[1].lstrip('*') for l in (R/'research/md5sums').read_text().splitlines() if l.strip()}
  downloads={pathlib.PurePosixPath(urlparse(u).path).name for u in (R/'research/wget-list').read_text().splitlines() if u.strip()}
  self.assertEqual(downloads,checks)
 def test_man_db_dependency_is_in_both_architecture_plans(self):
  import json
  for directory in ['build/scripts','experimental/amd64/scripts']:
   names=[x['script'] for x in json.loads((R/directory/'order.json').read_text())]
   self.assertLess(names.index('chapter08-libpipeline.sh'),names.index('chapter08-man-db.sh'))
