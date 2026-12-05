import concurrent.futures
import contextlib
import hashlib
import http.server
import importlib.util
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'build'))
import download
import source_downloads

PAYLOAD = b'checksum-pinned source fixture\n'
DIGEST = hashlib.sha256(PAYLOAD).hexdigest()


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.destination = self.root / 'archive.tar.gz'
        self.cache = self.root / 'cache'
        self.calls = []

    def transfer(self, arguments, **kwargs):
        self.calls.append(arguments)
        Path(arguments[arguments.index('--output') + 1]).write_bytes(PAYLOAD)
        return subprocess.CompletedProcess(arguments, 0, '', '')

    def test_verified_local_archive_is_imported_and_reused_across_builds_without_network(self):
        self.destination.write_bytes(PAYLOAD)
        with patch.object(download.subprocess, 'run') as network:
            download.fetch('https://source.test/archive', self.destination, DIGEST, cache=self.cache)
            target = self.root / 'new-build/source.tar.gz'
            download.fetch('https://source.test/archive', target, DIGEST, cache=self.cache)
        network.assert_not_called()
        self.assertEqual(target.read_bytes(), PAYLOAD)

    def test_corrupt_cache_and_partial_local_file_are_replaced_only_after_verification(self):
        self.cache.mkdir()
        (self.cache / DIGEST).write_bytes(b'bad cache')
        self.destination.write_bytes(b'incomplete source')
        with patch.object(download.subprocess, 'run', side_effect=self.transfer):
            download.fetch('https://source.test/archive', self.destination, DIGEST, cache=self.cache)
        self.assertEqual(self.destination.read_bytes(), PAYLOAD)
        self.assertEqual((self.cache / DIGEST).read_bytes(), PAYLOAD)

    def test_timeout_immediately_tries_another_mirror_and_reports_the_exact_url(self):
        def transfer(arguments, **kwargs):
            if arguments[-1] == 'https://primary.test/archive':
                return subprocess.CompletedProcess(arguments, 28, '', 'Connection timed out')
            return self.transfer(arguments, **kwargs)
        output = io.StringIO()
        with patch.object(download.subprocess, 'run', side_effect=transfer), contextlib.redirect_stdout(output):
            download.fetch('https://primary.test/archive', self.destination, DIGEST, mirrors=['https://mirror.test/archive'])
        self.assertIn('URL=https://primary.test/archive attempt=1 curl_exit=28', output.getvalue())
        self.assertEqual(self.destination.read_bytes(), PAYLOAD)

    def test_checksum_mismatch_is_retried_without_committing_bad_bytes(self):
        def corrupt(arguments, **kwargs):
            Path(arguments[arguments.index('--output') + 1]).write_bytes(b'bad bytes')
            return subprocess.CompletedProcess(arguments, 0, '', '')
        with patch.object(download.subprocess, 'run', side_effect=corrupt), patch.object(download.time, 'sleep') as sleep:
            with self.assertRaisesRegex(RuntimeError, 'SOURCE FAILED.*SHA256 mismatch'):
                download.fetch('https://source.test/archive', self.destination, DIGEST, cache=self.cache)
        self.assertFalse(self.destination.exists())
        self.assertFalse((self.cache / DIGEST).exists())
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [5, 10])
        self.assertFalse(list(self.root.glob('.download-*')))

    def test_transfer_timeout_is_bounded_and_existing_verified_archives_are_not_overwritten(self):
        with patch.object(download.subprocess, 'run', side_effect=self.transfer):
            download.fetch('https://source.test/archive', self.destination, DIGEST)
        for flag in ['--connect-timeout', '--max-time', '--speed-time', '--speed-limit']:
            self.assertIn(flag, self.calls[0])
        self.assertNotIn('--insecure', self.calls[0])

    def test_gnu_sources_have_independent_mirror_fallbacks(self):
        for name in ['bash/bash-5.3.tar.gz', 'findutils/findutils-4.10.0.tar.xz', 'gawk/gawk-5.3.2.tar.xz', 'gcc/gcc-15.2.0/gcc-15.2.0.tar.xz', 'gettext/gettext-1.0.tar.xz', 'glibc/glibc-2.43.tar.xz', 'grub/grub-2.14.tar.xz']:
            urls = download.candidates('https://ftpmirror.gnu.org/' + name)
            self.assertEqual(urls[0], 'https://ftp.gnu.org/gnu/' + name)
            self.assertEqual(len(urls), 3)

    def test_parallel_failures_are_all_visible_in_the_final_summary(self):
        records = [dict(url='https://source.test/' + name, name=name, directory='sources', sha256=DIGEST) for name in ['one', 'two']]
        output = io.StringIO()
        with patch.object(source_downloads, 'fetch', side_effect=RuntimeError('download failed')), contextlib.redirect_stdout(output):
            with self.assertRaisesRegex(RuntimeError, '2 source downloads failed'):
                source_downloads.fetch_all(records, self.root)
        for record in records:
            self.assertIn('SOURCE FAILED name=' + record['name'] + ' URL=' + record['url'], output.getvalue())

    def test_seed_imports_only_current_verified_sources(self):
        sources = self.root / 'old/sources'
        sources.mkdir(parents=True)
        (sources / 'good').write_bytes(PAYLOAD)
        (sources / 'bad').write_bytes(b'partial')
        records = [dict(url='https://source.test/' + name, name=name, directory='sources', sha256=DIGEST) for name in ['good', 'bad', 'missing']]
        with patch.object(download.subprocess, 'run') as network:
            source_downloads.seed_cache(records, self.root / 'old', self.cache)
        network.assert_not_called()
        self.assertEqual((self.cache / DIGEST).read_bytes(), PAYLOAD)
        self.assertEqual((sources / 'bad').read_bytes(), b'partial')

    def test_concurrent_cache_users_fetch_a_digest_once(self):
        with patch.object(download.subprocess, 'run', side_effect=self.transfer), concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(download.fetch, 'https://source.test/archive', self.root / str(index), DIGEST, cache=self.cache) for index in range(2)]
            for future in futures:
                future.result()
        self.assertEqual(len(self.calls), 1)

    def test_real_curl_recovers_from_http_failure_and_reuses_cache(self):
        requests = []
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append(self.path)
                self.send_response(503 if self.path == '/primary' else 200)
                self.end_headers()
                self.wfile.write(b'unavailable' if self.path == '/primary' else PAYLOAD)
            def log_message(self, *args):
                pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            url = f'http://127.0.0.1:{server.server_port}'
            with patch.dict(os.environ, {'NO_PROXY': '127.0.0.1'}):
                download.fetch(url + '/primary', self.destination, DIGEST, mirrors=[url + '/mirror'], cache=self.cache)
                download.fetch(url + '/primary', self.root / 'another', DIGEST, cache=self.cache)
            self.assertEqual(requests, ['/primary', '/mirror'])
        finally:
            server.shutdown()
            server.server_close()
            worker.join()

    def test_image_catalog_requires_pins_and_covers_all_original_lfs_downloads(self):
        records = source_downloads.catalog()
        self.assertEqual(len({(r['directory'], r['name']) for r in records}), len(records))
        for record in records:
            self.assertRegex(record['sha256'], r'^[0-9a-f]{64}$')
        self.assertEqual(len(source_downloads.catalog(container=True)), 92)

    def test_generated_receipts_work_with_the_actual_blfs_consumer_and_reject_corruption(self):
        sources = self.root / 'lfs/sources'
        sources.mkdir(parents=True)
        (self.root / 'pi').mkdir()
        records = []
        for name in ['libnl-3.12.0.tar.gz', 'openssl-3.5.9.tar.gz']:
            (sources / name).write_bytes(PAYLOAD)
            records.append(dict(name=name, sha256=DIGEST, md5=hashlib.md5(PAYLOAD).hexdigest(), group='blfs'))
        for name in ['linux-ab437207.tar.gz', 'wifi-firmware.tar.gz']:
            records.append(dict(name=name, sha256=DIGEST))
        source_downloads.write_receipts(records, self.root)
        self.assertTrue((sources / 'blfs-md5sums').is_file())
        self.assertEqual((sources / 'openssl-3.5.9.tar.gz.sha256').read_text(), DIGEST + '  openssl-3.5.9.tar.gz\n')
        script = source_downloads.REPO / 'build/blfs.sh'
        environment = dict(os.environ, BRAVION_BLFS_SOURCES=str(sources))
        good = subprocess.run(['bash', str(script), '--check-sources'], env=environment, capture_output=True, text=True)
        self.assertEqual(good.returncode, 0, good.stderr)
        (sources / 'libnl-3.12.0.tar.gz').write_bytes(b'corrupt')
        bad = subprocess.run(['bash', str(script), '--check-sources'], env=environment, capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn('FAILED', bad.stdout)

    def test_blfs_source_check_fails_before_compilation_when_receipt_is_missing(self):
        environment = dict(os.environ, BRAVION_BLFS_SOURCES=str(self.root))
        result = subprocess.run(['bash', str(source_downloads.REPO / 'build/blfs.sh'), '--check-sources'], env=environment, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('blfs-source-sha256.txt', result.stderr)

    def test_source_preflight_runs_the_same_blfs_verifier_before_lfs_compilation(self):
        with patch.object(source_downloads, 'fetch_all'), patch.object(source_downloads, 'write_receipts'), patch.object(source_downloads.subprocess, 'run') as run, patch.object(sys, 'argv', ['source_downloads.py', '--build-root', str(self.root)]):
            source_downloads.main()
        self.assertEqual(run.call_args_list[1].args[0], ['bash', str(source_downloads.REPO / 'build/blfs.sh'), '--check-sources'])

    def test_build_entrypoint_passes_shared_cache_into_the_container(self):
        repo = Path(__file__).resolve().parents[1]
        result = subprocess.check_output([str(repo / 'bravion'), 'build', '--target', 'amd64', '--storage', str(self.root / 'build'), '--source-cache', str(self.cache), '--dry-run'], text=True)
        self.assertIn('dst=/source-cache', result)
        self.assertIn('BRAVION_SOURCE_CACHE=/source-cache', result)
