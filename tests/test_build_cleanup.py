"""Filesystem and ownership boundaries for end-of-job cleanup."""
import fcntl
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('build_cleanup', REPO / '.github/scripts/build_cleanup.py')
cleanup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cleanup)


class CleanupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.storage = self.root / ('edition-docker-amd64-' + 'a' * 64)
        self.outputs = self.storage / 'outputs'
        self.outputs.mkdir(parents=True)
        self.temporary = self.root / 'runner-temp'
        self.temporary.mkdir()
        for name in ['edition.lock', 'build.lock', 'build.ext4', 'base-proof.json']:
            (self.storage / name).write_text('preserved')
        for name in ['image.tar.gz', 'image.tar.gz.sha256', 'image.tar.gz.part-0001', 'docker-amd64-validation.json']:
            (self.outputs / name).write_text('preserved')
        self.before = {path: path.read_bytes() for path in self.storage.rglob('*') if path.is_file()}

    def assert_preserved(self):
        self.assertEqual({path: path.read_bytes() for path in self.storage.rglob('*') if path.is_file()}, self.before)

    def test_success_and_failure_cleanup_preserve_final_outputs_and_checkpoints(self):
        for kind in ['image', 'edition']:
            with self.subTest(kind=kind):
                (self.outputs / 'image.tar.gz.part').write_bytes(b'partial archive')
                (self.outputs / 'status.tmp').write_text('partial metadata')
                work = self.outputs / '.wsl-compress-abandoned'
                work.mkdir()
                (work / 'rootfs.wsl').write_bytes(b'partial WSL export')
                cleanup.clean_storage(self.storage, kind)
                cleanup.clean_storage(self.storage, kind)
                self.assert_preserved()

    def test_abandoned_overlay_does_not_follow_links_into_native_storage(self):
        native = self.root / 'native'
        native.mkdir()
        disk = native / 'build.ext4'
        disk.write_text('native checkpoints')
        work = self.storage / 'work-abandoned'
        work.mkdir()
        (work / 'root-upper').mkdir()
        (work / 'root-upper' / 'foreign').symlink_to(native, target_is_directory=True)
        cleanup.clean_storage(self.storage, 'edition')
        self.assertFalse(work.exists())
        self.assertEqual(disk.read_text(), 'native checkpoints')
        self.assert_preserved()

    def test_only_editions_discard_regenerable_intermediate_exports(self):
        intermediates = ['container-context', 'bravion-os-0.12.0-dev-wsl2-amd64.tar',
                         'bravion-os-0.12.0-dev-parallels-arm64.img',
                         'bravion-os-0.12.0-dev-parallels-arm64.img.sha256']
        context = self.outputs / intermediates[0]
        context.mkdir()
        (context / 'rootfs.tar.gz').write_bytes(b'packaging input')
        for name in intermediates[1:]:
            (self.outputs / name).touch()
        (self.outputs / 'upstream-sources.tar').write_bytes(b'required release sources')
        cleanup.clean_storage(self.storage, 'image')
        self.assertTrue(all((self.outputs / name).exists() for name in intermediates))
        cleanup.clean_storage(self.storage, 'edition')
        self.assertFalse(any((self.outputs / name).exists() for name in intermediates))
        self.assertEqual((self.outputs / 'upstream-sources.tar').read_bytes(), b'required release sources')

    def test_busy_storage_is_retained(self):
        partial = self.outputs / 'image.part'
        partial.touch()
        with (self.storage / 'edition.lock').open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with self.assertRaises(BlockingIOError):
                cleanup.clean_storage(self.storage, 'edition')
        self.assertTrue(partial.exists())

    def test_symlinked_storage_outputs_and_scratch_are_refused(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.storage, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symlinked'):
            cleanup.clean_storage(alias, 'edition')
        work = self.storage / 'work-alias'
        work.symlink_to(self.outputs, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symlinked'):
            cleanup.clean_storage(self.storage, 'edition')
        work.unlink()
        self.outputs.rename(self.storage / 'saved-outputs')
        self.outputs.symlink_to(self.storage / 'saved-outputs', target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symlinked'):
            cleanup.clean_storage(self.storage, 'edition')

    def test_mounted_scratch_tree_is_refused(self):
        work = self.storage / 'work-mounted'
        work.mkdir()
        mounted = work / 'lower'
        mountinfo = f'42 41 0:1 / {mounted} rw - ext4 /dev/fake rw\n'
        with patch.object(Path, 'read_text', return_value=mountinfo):
            with self.assertRaisesRegex(ValueError, 'mounted'):
                cleanup.remove(work)
        self.assertTrue(work.exists())

    def test_transfer_cleanup_only_removes_exact_job_attempt_and_is_idempotent(self):
        names = ['edition-docker-amd64-12-2', 'edition-docker-amd64-12-1',
                 'edition-docker-arm64-12-2', 'edition-docker-amd64-13-2', 'unrelated']
        for name in names:
            path = self.temporary / name
            path.mkdir()
            (path / 'archive').write_text('transfer')
        cleanup.clean_transfer(self.temporary, 'edition', 'docker-amd64', '12', '2')
        cleanup.clean_transfer(self.temporary, 'edition', 'docker-amd64', '12', '2')
        self.assertEqual({p.name for p in self.temporary.iterdir()}, set(names[1:]))

    def test_transfer_symlink_cannot_delete_another_directory(self):
        alias = self.temporary / 'edition-docker-amd64-12-2'
        alias.symlink_to(self.storage, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'symlinked'):
            cleanup.clean_transfer(self.temporary, 'edition', 'docker-amd64', '12', '2')
        self.assert_preserved()

    def test_daemon_failure_still_cleans_transfer_and_remains_visible(self):
        path = self.temporary / 'edition-docker-amd64-12-2'
        path.mkdir()
        with patch.object(cleanup, 'stop_builders', side_effect=subprocess.CalledProcessError(1, 'docker')):
            with self.assertRaises(subprocess.CalledProcessError):
                cleanup.cleanup(self.root, self.storage, self.temporary, 'edition', 'docker-amd64', '12', '2')
        self.assertFalse(path.exists())
        self.assert_preserved()

    def test_foreign_storage_is_never_given_to_cleanup_helper(self):
        for storage in [self.root, self.root / 'native', self.storage / self.storage.name]:
            if not storage.exists():
                storage.mkdir()
            with self.subTest(storage=storage), patch.object(cleanup, 'stop_builders'), patch.object(cleanup.subprocess, 'run') as run:
                with self.assertRaisesRegex(ValueError, 'outside this pipeline'):
                    cleanup.cleanup(self.root, storage, self.temporary, 'edition', 'docker-amd64', '12', '2')
                run.assert_not_called()

    def test_stop_filters_include_target_run_and_attempt(self):
        for kind in ['image', 'edition']:
            with self.subTest(kind=kind), patch.object(cleanup.subprocess, 'check_output', return_value='owned-id\n') as listing, patch.object(cleanup.subprocess, 'run') as stop:
                cleanup.stop_builders(kind, 'docker-amd64', '12', '2')
                command = listing.call_args.args[0]
                labels = [command[i + 1] for i, value in enumerate(command) if value == '--filter']
                prefix = 'io.bravion.edition-' if kind == 'edition' else 'io.bravion.'
                self.assertEqual(set(labels), {f'label={prefix}run=12', f'label={prefix}attempt=2', f'label={prefix}target=docker-amd64'})
                self.assertEqual(stop.call_args.args[0], ['docker', 'stop', '--time', '5', 'owned-id'])

    def test_helper_only_exposes_selected_storage_without_host_privileges(self):
        with patch.object(cleanup, 'stop_builders'), patch.object(cleanup.subprocess, 'run') as run:
            cleanup.cleanup(self.root, self.storage, self.temporary, 'edition', 'docker-amd64', '12', '2')
        command = run.call_args.args[0]
        self.assertNotIn('--privileged', command)
        self.assertIn('--read-only', command)
        mounts = [command[i + 1] for i, value in enumerate(command) if value == '--mount']
        self.assertEqual(mounts, [f'type=bind,src={self.storage},dst=/cleanup'])
        self.assertEqual(command[command.index('--network') + 1], 'none')
