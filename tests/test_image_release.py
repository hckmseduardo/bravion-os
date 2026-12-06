"""Release behavior: change detection, retries, verified assets and publication."""
import hashlib
import importlib.util
import json
import lzma
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('image_release', ROOT / '.github/scripts/image_release.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class ReleaseTests(unittest.TestCase):
    def test_draft_lookup_falls_back_to_authenticated_paginated_listing(self):
        draft = dict(id=42, tag_name='nightly-test', draft=True, assets=[])
        page = [dict(tag_name='other-' + str(i)) for i in range(100)]
        with patch.object(m, 'api', side_effect=[None, page, [draft]]) as api:
            self.assertEqual(m.release_for('owner/repo', 'nightly-test'), draft)
            self.assertTrue(api.call_args.args[0].endswith('page=2'))

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.base = Path(self.temporary.name)
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        self.git('init', '-q')
        self.git('config', 'user.name', 'Release Test')
        self.git('config', 'user.email', 'release-test@example.invalid')
        for name, content in {'VERSION': '0.12.0-dev\n', 'rootfs/payload': 'system',
                              'README.md': 'docs', 'tests/test.py': '# test',
                              'desktop/tests/test.py': '# test',
                              '.github/scripts/image_release.py': '# helper'}.items():
            p = self.repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content)
        self.commit()
        self.source = self.git('rev-parse', 'HEAD').decode().strip()
        self.digest = m.fingerprint(self.repo)
        tag_lookup = patch.object(m, 'tag_for', return_value=None)
        self.tag_lookup = tag_lookup.start()
        self.addCleanup(tag_lookup.stop)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], stderr=subprocess.DEVNULL)

    def commit(self):
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')

    def release(self, draft=False):
        return dict(draft=draft, target_commitish=self.source,
                    body=m.marker('pi4-arm64', self.digest),
                    assets=[{'name': name} for name in ['SHA256SUMS', 'release-manifest.json',
                                                       'pi4-arm64-validation.json', 'system.img.xz']])

    def prepared(self, split=False):
        outputs = self.base / 'outputs'
        outputs.mkdir()
        image = outputs / 'bravion-os-0.12.0-dev-raspberry-pi4-arm64.img.xz'
        image.write_bytes(lzma.compress(bytes(range(256)) * 4))
        sha = m.checksum(image)
        (outputs / (image.name + '.sha256')).write_text(sha + '  ' + image.name + '\n')
        report = dict(version='0.12.0-dev', target='pi4-arm64', artifact=image.name,
                      bytes=image.stat().st_size, sha256=sha, archive_integrity=True,
                      kernel_and_first_boot_service_smoke=True, physical_hardware_tested=False)
        (outputs / 'pi4-arm64-validation.json').write_text(json.dumps(report))
        destination = self.base / 'assets'
        manifest = m.prepare(self.repo, 'pi4-arm64', self.digest, self.source, outputs, destination,
                             part_bytes=100 if split else m.PART_BYTES)
        return outputs, destination, manifest

    def test_docs_tests_and_untracked_output_do_not_request_a_rebuild(self):
        for path in ['README.md', 'tests/test.py', 'desktop/tests/test.py']:
            (self.repo / path).write_text('changed docs or tests')
        self.commit()
        (self.repo / 'untracked-image.img').write_bytes(b'output')
        self.assertEqual(m.fingerprint(self.repo), self.digest)
        result = m.plan(self.repo, 'pi4-arm64', 'owner/repo', lambda *_: self.release())
        self.assertEqual(result, {'include': []})

    def test_content_rename_mode_symlink_and_new_inputs_change_identity(self):
        operations = [lambda: (self.repo / 'rootfs/payload').write_text('new content'),
                      lambda: (self.repo / 'rootfs/payload').rename(self.repo / 'rootfs/renamed'),
                      lambda: (self.repo / 'rootfs/renamed').chmod(0o755),
                      lambda: (self.repo / 'rootfs/link').symlink_to('renamed'),
                      lambda: (self.repo / 'new-build-input').write_text('fail closed')]
        previous = self.digest
        for operation in operations:
            operation()
            self.commit()
            current = m.fingerprint(self.repo)
            self.assertNotEqual(current, previous)
            previous = current

    def test_resume_workflow_does_not_change_the_verified_payload_identity(self):
        workflow = self.repo / '.github/workflows/resume-image.yml'
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text('name: Resume one verified image\n')
        self.commit()
        self.assertEqual(m.fingerprint(self.repo), self.digest)
        result = m.plan(self.repo, 'pi4-arm64', 'owner/repo', lambda *_: self.release())
        self.assertEqual(result, {'include': []})

    def test_publication_policy_is_part_of_the_release_identity(self):
        workflow = self.repo / '.github/workflows/publish-image.yml'
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text('name: Publish verified assets\n')
        self.commit()
        self.assertNotEqual(m.fingerprint(self.repo), self.digest)

    def test_missing_and_draft_releases_are_retried(self):
        for release in [None, self.release(draft=True)]:
            result = m.plan(self.repo, 'pi4-arm64', 'owner/repo', lambda *_: release)
            self.assertEqual(len(result['include']), 1)
            self.assertEqual(result['include'][0]['source_sha'], self.source)

    def test_incomplete_public_release_requires_repair_instead_of_overwrite(self):
        with self.assertRaisesRegex(ValueError, 'restore its assets'):
            m.plan(self.repo, 'pi4-arm64', 'owner/repo', lambda *_: dict(draft=False, body='', assets=[]))

    def test_successful_target_does_not_rebuild_when_other_target_failed(self):
        result = m.plan(self.repo, 'all', 'owner/repo',
                        lambda _, tag: self.release() if 'pi4-arm64' in tag else None)
        self.assertEqual([e['target'] for e in result['include']], ['amd64'])

    def test_draft_retry_keeps_exact_original_source_after_documentation_commit(self):
        (self.repo / 'README.md').write_text('new docs')
        self.commit()
        result = m.plan(self.repo, 'pi4-arm64', 'owner/repo', lambda *_: self.release(draft=True))
        self.assertEqual(result['include'][0]['source_sha'], self.source)

    def test_read_only_planner_recovers_source_when_draft_is_not_visible(self):
        (self.repo / 'README.md').write_text('new docs')
        self.commit()
        self.tag_lookup.return_value = {'object': {'type': 'commit', 'sha': self.source}}
        result = m.plan(self.repo, 'pi4-arm64', 'owner/repo', lambda *_: None)
        self.assertEqual(result['include'][0]['source_sha'], self.source)

    def test_source_tag_is_created_before_draft_and_never_moved(self):
        reference = {'object': {'type': 'commit', 'sha': self.source}}
        with patch.object(m, 'api', return_value=reference) as api:
            m.ensure_source_tag('owner/repo', 'nightly-test', self.source)
            self.assertEqual(api.call_args.args[1], {'ref': 'refs/tags/nightly-test', 'sha': self.source})
        self.tag_lookup.return_value = reference
        with patch.object(m, 'api') as api:
            m.ensure_source_tag('owner/repo', 'nightly-test', self.source)
            api.assert_not_called()
            with self.assertRaisesRegex(ValueError, 'refusing to move'):
                m.ensure_source_tag('owner/repo', 'nightly-test', '0' * 40)

    def test_api_permission_and_server_errors_are_not_treated_as_no_changes(self):
        with patch.dict(m.os.environ, GH_TOKEN='test-value'):
            for code in [403, 429, 500]:
                error = urllib.error.HTTPError('https://api.github.com/test', code, 'error', {}, None)
                with patch.object(m.urllib.request, 'urlopen', side_effect=error):
                    with self.assertRaises(RuntimeError):
                        m.api('/test')
            error = urllib.error.HTTPError('https://api.github.com/test', 404, 'missing', {}, None)
            with patch.object(m.urllib.request, 'urlopen', side_effect=error):
                self.assertIsNone(m.api('/test'))

    def test_prepare_only_exports_compressed_verified_image_and_public_receipts(self):
        _, destination, manifest = self.prepared()
        self.assertEqual(m.verify_transfer(destination, 'pi4-arm64', self.digest, self.source), manifest)
        self.assertEqual(len(manifest['parts']), 1)
        self.assertFalse(any(p.name.endswith('.img') for p in destination.iterdir()))

    def test_large_asset_parts_reassemble_with_original_checksum(self):
        outputs, destination, manifest = self.prepared(split=True)
        self.assertGreater(len(manifest['parts']), 1)
        data = b''.join((destination / name).read_bytes() for name in manifest['parts'])
        self.assertEqual(data, (outputs / manifest['artifact']).read_bytes())
        self.assertEqual(hashlib.sha256(data).hexdigest(), manifest['sha256'])
        self.assertTrue(all((destination / name).stat().st_size <= 100 for name in manifest['parts']))
        m.verify_transfer(destination, 'pi4-arm64', self.digest, self.source)

    def test_changed_download_or_unchecked_file_blocks_publication(self):
        _, destination, manifest = self.prepared()
        extra = destination / 'unexpected.txt'
        extra.write_text('not verified')
        with self.assertRaises(ValueError):
            m.verify_transfer(destination, 'pi4-arm64', self.digest, self.source)
        extra.unlink()
        (destination / manifest['parts'][0]).write_bytes(b'corrupt download')
        with self.assertRaises(ValueError):
            m.verify_transfer(destination, 'pi4-arm64', self.digest, self.source)

    def test_unverified_report_or_modified_source_blocks_preparation(self):
        outputs, _, _ = self.prepared()
        report_path = outputs / 'pi4-arm64-validation.json'
        report = json.loads(report_path.read_text())
        report['kernel_and_first_boot_service_smoke'] = False
        report_path.write_text(json.dumps(report))
        with self.assertRaises(ValueError):
            m.prepare(self.repo, 'pi4-arm64', self.digest, self.source, outputs, self.base / 'bad')
        (self.repo / 'rootfs/payload').write_text('dirty source')
        with self.assertRaises(ValueError):
            m.verify_source(self.repo, self.digest, self.source)

    def test_interrupted_upload_never_publishes_draft(self):
        _, destination, _ = self.prepared()
        commands = []
        def fail_upload(repository, *command):
            commands.append(command)
            if 'upload' in command:
                raise subprocess.CalledProcessError(1, command)
        with patch.object(m, 'release_for', return_value=None), patch.object(m, 'ensure_source_tag'), patch.object(m, 'gh_release', side_effect=fail_upload):
            with self.assertRaises(subprocess.CalledProcessError):
                m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
        self.assertTrue(any('create' in command and '--draft' in command for command in commands))
        self.assertFalse(any('edit' in command for command in commands))

    def test_remote_assets_must_all_exist_before_draft_is_published(self):
        _, destination, _ = self.prepared()
        release = {'assets': [{'name': p.name, 'size': p.stat().st_size, 'digest': 'sha256:' + m.checksum(p), 'state': 'uploaded'} for p in destination.iterdir()]}
        with patch.object(m, 'release_for', side_effect=[None, release]), patch.object(m, 'ensure_source_tag'), patch.object(m, 'gh_release') as command:
            m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
            self.assertIn('--draft=false', command.call_args.args)
        with patch.object(m, 'release_for', side_effect=[None, {'assets': []}]), patch.object(m, 'ensure_source_tag'), patch.object(m, 'gh_release') as command:
            with self.assertRaises(ValueError):
                m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
            self.assertFalse(any('edit' in call.args for call in command.call_args_list))

    def test_verified_draft_assets_are_reused_and_remote_digest_mismatch_blocks_publication(self):
        _, destination, _ = self.prepared()
        release = dict(draft=True, assets=[dict(name=p.name, size=p.stat().st_size, digest='sha256:' + m.checksum(p), state='uploaded') for p in destination.iterdir()])
        with patch.object(m, 'release_for', return_value=release), patch.object(m, 'ensure_source_tag'), patch.object(m, 'gh_release') as command:
            m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
            self.assertFalse(any(c.args[1] == 'upload' for c in command.call_args_list))
            self.assertIn('--draft=false', command.call_args.args)
        release['assets'][0]['digest'] = 'sha256:' + '0' * 64
        with patch.object(m, 'release_for', return_value=release), patch.object(m, 'ensure_source_tag'), patch.object(m, 'gh_release') as command:
            with self.assertRaisesRegex(ValueError, 'Remote release assets'):
                m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
            self.assertFalse(any('--draft=false' in c.args for c in command.call_args_list))

    def test_invisible_uploaded_draft_is_retained_without_publishing(self):
        _, destination, _ = self.prepared()
        with patch.object(m, 'release_for', return_value=None), patch.object(m, 'ensure_source_tag'), patch.object(m, 'gh_release') as command:
            with self.assertRaisesRegex(ValueError, 'draft is not visible'):
                m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
            self.assertFalse(any('--draft=false' in c.args for c in command.call_args_list))

    def test_public_release_is_never_overwritten(self):
        _, destination, _ = self.prepared()
        with patch.object(m, 'release_for', return_value=self.release()), patch.object(m, 'gh_release') as command:
            m.publish(self.repo, 'pi4-arm64', self.digest, self.source, destination, 'owner/repo')
            command.assert_not_called()


if __name__ == '__main__':
    unittest.main()
