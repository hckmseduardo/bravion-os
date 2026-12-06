import errno
import importlib.util
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('guest_pipeline',Path(__file__).parents[1]/'build/pipeline.py')
pipeline=importlib.util.module_from_spec(spec);spec.loader.exec_module(pipeline)

@unittest.skipUnless(sys.platform=='linux' and hasattr(os,'pidfd_open') and hasattr(signal,'pidfd_send_signal'),'Guest cleanup uses Linux PID handles; native image workers exercise it')
class GuestProcessTests(unittest.TestCase):
 def test_busy_guest_executables_are_released_and_unrelated_processes_survive(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);guests=[];outside=subprocess.Popen(['sleep','60'])
   try:
    for name in ['lfs','desktop-lfs']:
     guest=root/name;binary=guest/'usr/bin/sleep';binary.parent.mkdir(parents=True)
     shutil.copy2(shutil.which('sleep'),binary)
     process=subprocess.Popen(['sleep','60'],executable=str(binary));guests.append(process)
     with self.assertRaises(OSError) as error:binary.open('r+b')
     self.assertEqual(error.exception.errno,errno.ETXTBSY)
    pipeline.quiesce_guest_processes([root/'lfs',root/'desktop-lfs'])
    for process in guests:self.assertEqual(process.wait(timeout=2),-signal.SIGTERM)
    self.assertIsNone(outside.poll())
    for name in ['lfs','desktop-lfs']:
     with (root/name/'usr/bin/sleep').open('r+b'):pass
   finally:
    for process in guests+[outside]:
     if process.poll() is None:process.kill()
     process.wait()
 def test_root_filesystem_is_never_a_guest_scope(self):
  with self.assertRaises(ValueError):pipeline.quiesce_guest_processes(['/'])
 def test_stubborn_guest_is_killed_after_bounded_grace_period(self):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);binary=root/'sleep';shutil.copy2(shutil.which('sleep'),binary)
   process=subprocess.Popen(['sleep','60'],executable=str(binary),preexec_fn=lambda:signal.signal(signal.SIGTERM,signal.SIG_IGN))
   try:
    pipeline.quiesce_guest_processes([root],timeout=0.05)
    self.assertEqual(process.wait(timeout=2),-signal.SIGKILL)
   finally:
    if process.poll() is None:process.kill()
    process.wait()
