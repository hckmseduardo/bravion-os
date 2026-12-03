import importlib.util
import json
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, REPO / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load('container_build', 'containers/build.py')
image = load('container_image', 'containers/image.py')
pipeline = load('container_pipeline', 'build/pipeline.py')
fingerprints = load('container_fingerprints', 'build/fingerprints.py')


class ContainerTests(unittest.TestCase):
    def root(self, parent):
        root = parent / 'root'
        (root / 'build-done').mkdir(parents=True)
        (root / 'build-done/chapter08-e2fsprogs.sh').touch()
        ca = parent / 'ca.crt'
        ca.write_text('test CA bundle\n')
        with patch.object(build.os, 'chown'):
            build.configure(root, (REPO / 'VERSION').read_text().strip(), 'docker-amd64', {'source': 'test-fixture'}, ca)
        return root

    def test_container_plan_does_not_build_a_kernel_or_desktop(self):
        for target in ['docker-amd64', 'docker-arm64']:
            sources = ['sources', 'target-sources'] if target == 'docker-amd64' else ['sources']
            self.assertEqual([name for name, _ in pipeline.plan(target)],
                             sources + ['lfs', 'container-tools', 'container-configuration', 'container-package'])

    def test_amd64_supplemental_sources_precede_lfs(self):
        for target in ['amd64', 'docker-amd64']:
            self.assertEqual([name for name, _ in pipeline.plan(target)][:3],
                             ['sources', 'target-sources', 'lfs'])
        for target in ['pi4-arm64', 'parallels-arm64', 'docker-arm64']:
            self.assertNotIn('target-sources', [name for name, _ in pipeline.plan(target)])

    def test_docker_amd64_uses_the_pc_toolchain_recipes(self):
        self.assertEqual(fingerprints.lfs_inputs(REPO, 'docker-amd64')['packages'],
                         fingerprints.lfs_inputs(REPO, 'amd64')['packages'])

    def test_docker_arm64_uses_the_arm_toolchain_recipes(self):
        self.assertEqual(fingerprints.lfs_inputs(REPO, 'docker-arm64')['packages'],
                         fingerprints.lfs_inputs(REPO, 'pi4-arm64')['packages'])

    def test_public_cli_dry_run_covers_build_and_runtime_verification(self):
        for arch in ['amd64', 'arm64']:
            result = subprocess.check_output([str(REPO / 'bravion'), 'build', '--target', 'docker-' + arch,
                                              '--storage', '/tmp/bravion-container-dry-run', '--dry-run'], text=True)
            self.assertIn('--platform linux/' + arch, result)
            self.assertIn('containers/image.py', result)
            self.assertNotIn('parallels-tools.iso', result)

    def test_configuration_has_locked_accounts_and_runtime_dns(self):
        with tempfile.TemporaryDirectory() as directory:
            root = self.root(Path(directory))
            self.assertIn('bravion:x:1000:1000:', (root / 'etc/passwd').read_text())
            self.assertTrue(all(line.split(':')[1] == '!' for line in (root / 'etc/shadow').read_text().splitlines()))
            self.assertEqual((root / 'etc/shadow').stat().st_mode & 0o777, 0o600)
            self.assertFalse((root / 'etc/resolv.conf').is_symlink())
            self.assertEqual((root / 'etc/resolv.conf').read_text(), '')
            self.assertEqual((root / 'tmp').stat().st_mode & 0o7777, 0o1777)
            self.assertIn('hosts: files dns', (root / 'etc/nsswitch.conf').read_text())

    def test_incomplete_lfs_cannot_be_rebranded_as_a_container(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, 'completed LFS'):
                build.configure(Path(directory), 'test', 'docker-amd64', {'source': 'test'})

    def test_rootfs_omits_build_data_and_virtual_filesystems_but_keeps_git_helpers(self):
        with tempfile.TemporaryDirectory() as directory:
            parent = Path(directory)
            root = self.root(parent)
            for name in ['sources/archive', 'tools/compiler', 'dev/device', 'proc/host-data', 'run/build-secret',
                         'var/log/build.log', 'root/.bash_history', 'etc/ssh/ssh_host_ed25519_key',
                         'usr/lib/modules/kernel', 'usr/libexec/git-core/git-remote-https']:
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('fixture\n')
            output = parent / 'context/rootfs.tar.gz'
            build.package(root, output)
            with tarfile.open(output) as archive:
                names = archive.getnames()
                self.assertIn('./usr/libexec/git-core/git-remote-https', names)
                self.assertIn('./etc/ssl/certs/ca-certificates.crt', names)
                self.assertIn('dev', names)
                for forbidden in ['sources/', 'tools/', 'dev/', 'proc/', 'run/', 'var/log/build.log',
                                  'ssh_host_', 'root/.bash_history', 'usr/lib/modules/']:
                    self.assertFalse(any(forbidden in name for name in names), forbidden)
            metadata, _ = image.metadata(output.parent, 'docker-amd64')
            self.assertEqual(metadata['source'], 'test-fixture')
            with self.assertRaisesRegex(ValueError, 'target/version'):
                image.metadata(output.parent, 'docker-arm64')
            with output.open('ab') as stream:
                stream.write(b'corrupt')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                image.metadata(output.parent, 'docker-amd64')

    def test_runtime_failure_removes_stale_success_report_and_records_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = Path(directory)
            (storage / 'outputs').mkdir()
            report = storage / 'outputs/docker-amd64-validation.json'
            report.write_text('{"runtime_smoke":true}')
            with patch.object(image, 'metadata', return_value=({'version': 'test', 'source': 'test'}, 'hash')):
                with patch.object(image.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, ['docker'])):
                    with self.assertRaises(subprocess.CalledProcessError):
                        image.finalize(storage, 'docker-amd64')
            self.assertFalse(report.exists())
            self.assertEqual(json.loads((storage / 'status/status.json').read_text())['state'], 'failed')

    def test_wrong_runtime_architecture_is_rejected_before_running(self):
        with patch.object(image, 'inspect', return_value={'Architecture': 'arm64', 'Config': {'User': '1000:1000'}}):
            with self.assertRaisesRegex(ValueError, 'architecture/user'):
                image.verify('sha256:fixture', 'linux/amd64')

    def test_rootfs_verification_failure_also_invalidates_prior_success(self):
        with tempfile.TemporaryDirectory() as directory:
            storage = Path(directory)
            (storage / 'outputs').mkdir()
            report = storage / 'outputs/docker-amd64-validation.json'
            report.write_text('{}')
            with patch.object(image, 'metadata', side_effect=ValueError('checksum mismatch')):
                with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                    image.finalize(storage, 'docker-amd64')
            self.assertFalse(report.exists())
            self.assertEqual(json.loads((storage / 'status/status.json').read_text())['state'], 'failed')


if __name__ == '__main__':
    unittest.main()
