import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import unittest

spec = importlib.util.spec_from_file_location('acceptance', Path(__file__).with_name('wsl_guest_acceptance.py'))
acceptance = importlib.util.module_from_spec(spec)
spec.loader.exec_module(acceptance)


class InteractiveAcceptanceTests(unittest.TestCase):
    def test_real_terminal_supplies_passwords_and_redacts_diagnostics(self):
        script = 'import getpass; name=input("Linux username: "); p=getpass.getpass("New password: "); q=getpass.getpass("Retype new password: "); assert name=="ciuser" and p==q; print("fixture done")'
        log = io.StringIO()
        with contextlib.redirect_stdout(log):
            acceptance.terminal([sys.executable, '-c', script], [
                (r'Linux username:\s*', 'ciuser'),
                (r'New password:\s*', 'temporary-test-password'),
                (r'Retype new password:\s*', 'temporary-test-password'),
            ], timeout=5)
        self.assertIn('fixture done', log.getvalue())
        self.assertNotIn('temporary-test-password', log.getvalue())
        self.assertNotIn('ciuser', log.getvalue())

    def test_failed_child_and_missing_prompts_reject_success(self):
        for script, prompts in [('raise SystemExit(2)', []), ('pass', [('unseen', 'secret')])]:
            with self.subTest(script=script), contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(RuntimeError):
                    acceptance.terminal([sys.executable, '-c', script], prompts, timeout=5)

    def test_timeout_stops_the_owned_child(self):
        with contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, 'timed out'):
                acceptance.terminal([sys.executable, '-c', 'import time; time.sleep(60)'], [], timeout=0.2)
