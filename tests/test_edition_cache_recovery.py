"""Keep actual older/newer Buildx metadata comparable with immutable job proofs."""
import datetime
import importlib.util
from pathlib import Path
from copy import deepcopy
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.github/scripts'))
spec = importlib.util.spec_from_file_location('cache_recovery', ROOT / '.github/scripts/edition_cache_recovery.py')
recovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(recovery)


class CacheMetadataTests(unittest.TestCase):
    def test_buildx_and_github_timestamps_preserve_the_same_utc_creation_time(self):
        old = recovery.instant('2026-12-06 23:28:28.5575554 +0000 UTC')
        new = recovery.instant('2026-12-06T23:28:28.5575554Z')
        self.assertEqual(old, new)
        self.assertEqual(old.utcoffset(), datetime.timedelta(0))
        self.assertTrue(recovery.instant('2026-12-06T23:22:17Z') < old < recovery.instant('2026-12-06T23:37:41Z'))

    def test_reported_sizes_keep_units_and_reject_ambiguous_values(self):
        self.assertEqual(recovery.approximate_bytes('3.078GB'), 3078000000)
        self.assertEqual(recovery.approximate_bytes('3077535400'), 3077535400)
        self.assertEqual(recovery.approximate_bytes('3GiB'), 3 * 1024**3)
        for value in ('3.078', '3GB free', '-3GB', 'unknown'):
            with self.assertRaises(ValueError):
                recovery.approximate_bytes(value)

    def test_dependent_reference_must_have_exact_parent_job_and_unused_state(self):
        record=dict(Description=recovery.WORKDIR,Parents=['owned-parent'],Type='regular',
                    Mutable=False,Shared=False,Reclaimable=True,Size='4.128kB',CreatedAt='2026-12-06T23:28:29Z')
        recovery.verify_dependent(record,'owned-parent','2026-12-06T23:22:17Z','2026-12-06T23:37:41Z')
        for change in [dict(Parents=['another-build']),dict(Shared=True),dict(Mutable=True),dict(Reclaimable=False),dict(CreatedAt='2026-12-07T00:00:00Z')]:
            with self.assertRaisesRegex(ValueError,'exact retired build'):
                recovery.verify_dependent(record|change,'owned-parent','2026-12-06T23:22:17Z','2026-12-06T23:37:41Z')
