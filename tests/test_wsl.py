"""WSL packaging, architecture and account recovery tests; no Windows required."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, REPO / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


image = load('wsl_image', 'wsl/image.py')
setup = load('wsl_setup', 'wsl/setup.py')
pipeline = load('wsl_pipeline', 'build/pipeline.py')
stages = load('wsl_stages', 'build/stages.py')
fingerprints = load('wsl_fingerprints', 'build/fingerprints.py')


def fixture(root, machine=62):
    """Tiny synthetic filesystem, deliberately not a bootable distribution."""
    for directory in ('etc', 'home', 'root', 'tmp', 'var/tmp', 'usr/bin', 'usr/lib/systemd', 'usr/sbin'):
        (root / directory).mkdir(parents=True, exist_ok=True)
    for name, value in {
        'etc/lfs-release': '13.0\n',
        'etc/os-release': 'NAME="Bravion OS"\nPRETTY_NAME="Bravion OS (COSMIC)"\n',
        'etc/passwd': 'root:x:0:0:root:/root:/bin/bash\nsshd:x:50:50::/var/lib/sshd:/usr/bin/false\n',
        'etc/shadow': 'root:!:1::::::\nsshd:!!:1::::::\n',
        'etc/resolv.conf': 'builder resolver\n',
    }.items():
        (root / name).write_text(value)
    elf = b'\x7fELF\x02\x01' + bytes(12) + machine.to_bytes(2, 'little')
    (root / 'usr/bin/bash').write_bytes(elf)
    for name in ('usr/bin/python3', 'usr/bin/sudo', 'usr/bin/passwd', 'usr/lib/systemd/systemd'):
        (root / name).write_text('fixture only')
        (root / name).chmod(0o4755 if name.endswith(('sudo', 'passwd')) else 0o755)
    (root / 'tmp').chmod(0o1777)
    (root / 'var/tmp').chmod(0o1777)


class WslPipelineTests(unittest.TestCase):
    def test_wsl_uses_full_app_build_but_no_kernel_or_disk_packager(self):
        for target in image.TARGETS:
            names = [name for name, _ in pipeline.plan(target)]
            self.assertNotIn('kernel', names)
            self.assertIn('cosmic', names)
            self.assertLess(names.index('branding'), names.index('wsl-configuration'))
            self.assertLess(names.index('wsl-configuration'), names.index('package'))
            with patch.object(stages, 'run') as run:
                stages.package(target)
                self.assertIn(Path('/workspace/wsl/image.py'), run.call_args.args)

    def test_cli_chooses_architecture_without_parallels_input(self):
        for arch in ('amd64', 'arm64'):
            result = subprocess.run([str(REPO / 'bravion'), 'build', '--target', 'wsl2-' + arch,
                                     '--storage', '/tmp/wsl-dry-run', '--dry-run'], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('--platform linux/' + arch, result.stdout)
            self.assertNotIn('parallels-tools.iso', result.stdout)

    def test_x86_wsl_uses_x86_lfs_recipes_and_software_graphics(self):
        expected = json.loads((REPO / 'experimental/amd64/scripts/order.json').read_text())
        plan = fingerprints.lfs_inputs(REPO, 'wsl2-amd64')
        self.assertEqual(plan['packages'][0]['script'], expected[0]['script'])
        self.assertEqual(plan['packages'], fingerprints.lfs_inputs(REPO, 'amd64')['packages'])
        source = (REPO / 'desktop/generated/mesa.sh').read_text()
        for target in image.TARGETS:
            recipe = stages.desktop_recipe(target, source)
            self.assertIn('-Dgallium-drivers=softpipe', recipe)
            self.assertNotIn('-Dvulkan-drivers=broadcom', recipe)

    def test_wsl_setup_changes_invalidate_payload_not_compiled_lfs(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory) / 'repo'
            shutil.copytree(REPO, repo, ignore=shutil.ignore_patterns('.git', 'target', '__pycache__', 'logs'))
            before = fingerprints.stage_fingerprints(repo, 'wsl2-amd64')
            path = repo / 'wsl/setup.py'
            path.write_text(path.read_text() + '\n# updated first run\n')
            after = fingerprints.stage_fingerprints(repo, 'wsl2-amd64')
            self.assertEqual(before['lfs'], after['lfs'])
            self.assertNotEqual(before['wsl-configuration'], after['wsl-configuration'])
            self.assertNotEqual(before['package'], after['package'])


class WslArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'rootfs'
        self.outputs = Path(self.temp.name) / 'outputs'
        fixture(self.root)

    def package(self, target='wsl2-amd64'):
        # Fixtures have the test runner's UID. Production keeps real service
        # UIDs; only this synthetic tar maps fixture ownership to root.
        real_run = subprocess.run
        def tar_run(command, **kwargs):
            return real_run(command[:1] + ['--owner=0', '--group=0'] + command[1:], **kwargs)
        with patch.object(image.subprocess, 'run', side_effect=tar_run):
            image.package(self.root, target, self.outputs)

    def test_actual_tar_roundtrip_excludes_runtime_and_build_data(self):
        for name in ('sources/private', 'dev/fake-device', 'run/builder-secret', 'boot/kernel8.img',
                     'root/.bash_history', 'var/log/build.log', 'opt/buildtools/clang'):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('must not be exported')
        image.configure(self.root, 'wsl2-amd64')
        self.assertFalse((self.root / 'etc/resolv.conf').exists())
        self.assertTrue((self.root / 'etc/systemd/system/pi-firstboot.service').is_symlink())
        self.package()
        image.compress('wsl2-amd64', self.outputs)
        report = image.verify('wsl2-amd64', self.outputs)
        self.assertTrue(report['archive_integrity'])
        self.assertFalse(report['windows_import_tested'])
        self.assertFalse(report['wslg_app_launch_tested'])
        self.assertTrue((self.outputs / 'install.ps1').is_file())
        self.assertEqual((self.root / 'usr/bin/sudo').stat().st_mode & 0o7777, 0o4755)

    def test_wrong_architecture_fails_before_archive_publication(self):
        image.configure(self.root, 'wsl2-arm64')
        with self.assertRaisesRegex(ValueError, 'architecture'):
            image.package(self.root, 'wsl2-arm64', self.outputs)
        self.assertFalse(list(self.outputs.glob('*.tar')))

    def test_arm64_archive_roundtrip_and_configuration_retry(self):
        shell = self.root / 'usr/bin/bash'
        shell.write_bytes(shell.read_bytes()[:18] + (183).to_bytes(2, 'little'))
        for _ in range(2):
            image.configure(self.root, 'wsl2-arm64')
        self.assertEqual((self.root / 'etc/os-release').read_text().count('VARIANT_ID='), 1)
        self.package('wsl2-arm64')
        image.compress('wsl2-arm64', self.outputs)
        self.assertTrue(image.verify('wsl2-arm64', self.outputs)['archive_integrity'])

    def test_credentials_or_existing_home_prevent_packaging(self):
        for value in ('root:$6$passwordhash:1::::::\n', 'root::1::::::\n'):
            (self.root / 'etc/shadow').write_text(value)
            with self.assertRaisesRegex(ValueError, 'Password'):
                image.configure(self.root, 'wsl2-amd64')
        (self.root / 'etc/shadow').write_text('root:!:1::::::\n')
        (self.root / 'home/edu').mkdir()
        with self.assertRaisesRegex(ValueError, 'home'):
            image.configure(self.root, 'wsl2-amd64')

    def test_tampering_fails_checksum_and_unknown_output_is_preserved(self):
        image.configure(self.root, 'wsl2-amd64')
        self.package()
        image.compress('wsl2-amd64', self.outputs)
        artifact = self.outputs / (image.basename('wsl2-amd64') + '.wsl')
        artifact.write_bytes(artifact.read_bytes() + b'changed')
        with self.assertRaisesRegex(ValueError, 'checksum'):
            image.verify('wsl2-amd64', self.outputs)
        with self.assertRaisesRegex(ValueError, 'existing output'):
            image.compress('wsl2-amd64', self.outputs)
        self.assertTrue(artifact.read_bytes().endswith(b'changed'))

    def test_export_rejects_wrong_sudo_mode(self):
        (self.root / 'usr/bin/sudo').chmod(0o755)
        image.configure(self.root, 'wsl2-amd64')
        with self.assertRaisesRegex(ValueError, 'setuid'):
            self.package()


class WslSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / 'state/user.json'
        self.config = Path(self.temp.name) / 'wsl.conf'
        self.config.write_text((REPO / 'wsl/wsl.conf').read_text())
        self.account = SimpleNamespace(pw_uid=1000, pw_dir='/home/edu', pw_shell='/bin/bash')
        for name, value in (('STATE', self.state), ('CONFIG', self.config)):
            patcher = patch.object(setup, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_username_validation_rejects_options_and_shell_text(self):
        for name in ('-root', 'root;id', '../edu', 'Edu', '', 'a' * 33):
            self.assertFalse(setup.valid_username(name))
        self.assertTrue(setup.valid_username('edu_01'))

    def test_password_failure_keeps_retryable_intent_and_no_default_user(self):
        with patch.object(setup.os, 'geteuid', return_value=0), \
             patch.object(setup.os, 'uname', return_value=SimpleNamespace(release='microsoft-standard-WSL2')), \
             patch.object(setup.sys.stdin, 'isatty', return_value=True), \
             patch('builtins.input', return_value='edu'), \
             patch.object(setup.pwd, 'getpwnam', side_effect=[KeyError(), KeyError(), self.account]), \
             patch.object(setup.pwd, 'getpwuid', side_effect=KeyError()), \
             patch.object(setup, 'run', side_effect=[None, None, subprocess.CalledProcessError(1, 'passwd')]):
            with self.assertRaises(subprocess.CalledProcessError):
                setup.setup()
        self.assertFalse(json.loads(self.state.read_text())['complete'])
        self.assertNotIn('default', self.config.read_text())

    def test_existing_group_is_rejected_before_saving_account_intent(self):
        with patch.object(setup.os, 'geteuid', return_value=0), \
             patch.object(setup.os, 'uname', return_value=SimpleNamespace(release='microsoft-standard-WSL2')), \
             patch.object(setup.sys.stdin, 'isatty', return_value=True), \
             patch('builtins.input', return_value='wheel'), \
             patch.object(setup.pwd, 'getpwnam', side_effect=KeyError()), \
             patch.object(setup.grp, 'getgrnam', return_value=object()), \
             patch.object(setup, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'existing group'):
                setup.setup()
        run.assert_not_called()
        self.assertFalse(self.state.exists())

    def test_retry_finishes_same_account_and_preserves_windows_settings(self):
        setup.save_state(dict(username='edu', complete=False))
        with patch.object(setup.os, 'geteuid', return_value=0), \
             patch.object(setup.os, 'uname', return_value=SimpleNamespace(release='microsoft-standard-WSL2')), \
             patch.object(setup.sys.stdin, 'isatty', return_value=True), \
             patch.object(setup.pwd, 'getpwnam', return_value=self.account), \
             patch.object(setup, 'run') as run:
            setup.setup()
        self.assertEqual(run.call_args_list[0].args, ('/usr/bin/passwd', 'edu'))
        self.assertTrue(json.loads(self.state.read_text())['complete'])
        text = self.config.read_text()
        self.assertIn('default = edu', text)
        self.assertIn('appendWindowsPath = true', text)
        self.assertIn('systemd = true', text)

    def test_completed_setup_does_not_reset_password(self):
        setup.save_state(dict(username='edu', complete=True))
        with patch.object(setup.os, 'geteuid', return_value=0), \
             patch.object(setup.os, 'uname', return_value=SimpleNamespace(release='microsoft-standard-WSL2')), \
             patch.object(setup.pwd, 'getpwnam', return_value=self.account), \
             patch.object(setup, 'run') as run:
            setup.setup()
        run.assert_not_called()


if __name__ == '__main__':
    unittest.main()
