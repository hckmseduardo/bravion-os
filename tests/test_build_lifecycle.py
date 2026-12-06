import importlib.machinery,importlib.util,json,os,pathlib,signal,subprocess,sys,tempfile,time,unittest
from unittest.mock import patch
REPO=pathlib.Path(__file__).parents[1]
loader=importlib.machinery.SourceFileLoader('bravion_cli',str(REPO/'bravion'))
spec=importlib.util.spec_from_loader(loader.name,loader);cli=importlib.util.module_from_spec(spec);loader.exec_module(cli)

class LifecycleTests(unittest.TestCase):
 def test_cleanup_does_not_stop_a_container_owned_by_another_invocation(self):
  with patch.object(cli.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'someone-else\n','')) as run:
   cli.stop_owned_builder('bravion-amd64','my-invocation')
   self.assertEqual(run.call_count,1)
 def test_sigterm_stops_the_labelled_builder_and_preserves_checkpoints(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);storage=root/'storage';storage.mkdir()
   (storage/'build.ext4').touch();checkpoint=storage/'checkpoint';checkpoint.write_text('preserved')
   fake=root/'docker'
   fake.write_text('#!'+sys.executable+'\n'+'''import json,os,pathlib,sys,time
r=pathlib.Path(os.environ['BRAVION_TEST_DOCKER']);args=sys.argv[1:]
with (r/'commands').open('a') as f:f.write(json.dumps(args)+'\\n')
if args[0]=='run':
 labels=dict(args[i+1].split('=',1) for i,a in enumerate(args) if a=='--label')
 (r/'owner').write_text(labels['io.bravion.invocation'])
 (r/'ready').touch()
 while True:time.sleep(.05)
elif args[0]=='inspect':print((r/'owner').read_text())
elif args[0]=='stop':(r/'stopped').touch()
''');fake.chmod(0o755)
   env=dict(os.environ,PATH=d+os.pathsep+os.environ['PATH'],BRAVION_TEST_DOCKER=d)
   process=subprocess.Popen([str(REPO/'bravion'),'build','--target','amd64','--storage',str(storage)],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,start_new_session=True)
   try:
    deadline=time.monotonic()+10
    while not (root/'ready').exists() and process.poll() is None and time.monotonic()<deadline:time.sleep(.05)
    self.assertTrue((root/'ready').exists())
    process.send_signal(signal.SIGTERM)
    out,err=process.communicate(timeout=15)
    self.assertEqual(process.returncode,143,(out,err))
    self.assertTrue((root/'stopped').exists())
    self.assertEqual(checkpoint.read_text(),'preserved')
    commands=[json.loads(l) for l in (root/'commands').read_text().splitlines()]
    self.assertTrue(any(c[0]=='run' and '--init' in c for c in commands))
    self.assertFalse(any(c[0] in {'rm','volume'} for c in commands))
   finally:
    if process.poll() is None:os.killpg(process.pid,signal.SIGKILL);process.communicate()
