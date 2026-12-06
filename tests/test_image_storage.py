import importlib.util,json,pathlib,tempfile,unittest
R=pathlib.Path(__file__).parents[1]
spec=importlib.util.spec_from_file_location('image_storage',R/'.github/scripts/image_storage.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class StorageTests(unittest.TestCase):
 def candidate(self,root,target,release,payload,stage):
  p=root/f'nightly-{target}-{release}';(p/'status').mkdir(parents=True)
  (p/'build.ext4').write_bytes(b'checkpointed filesystem')
  (p/'status/status.json').write_text(json.dumps(dict(target=target,source=payload,stage=stage,state='complete')))
  return p
 def test_control_only_update_reuses_most_advanced_matching_payload_without_writes(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);payload='a'*64;stages=['lfs','cosmic','verify-artifacts']
   self.candidate(root,'amd64','1'*64,payload,'lfs')
   p=self.candidate(root,'amd64','2'*64,payload,'verify-artifacts')
   before={f:f.read_bytes() for f in p.rglob('*') if f.is_file()}
   self.assertEqual(m.choose_storage(root,'amd64',payload,'3'*64,stages),p)
   self.assertEqual(before,{f:f.read_bytes() for f in p.rglob('*') if f.is_file()})
 def test_source_or_target_changes_require_new_storage(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);self.candidate(root,'amd64','1'*64,'a'*64,'lfs')
   self.assertEqual(m.choose_storage(root,'amd64','b'*64,'2'*64,['lfs']),root/('nightly-amd64-'+'2'*64))
   self.assertEqual(m.choose_storage(root,'pi4-arm64','a'*64,'2'*64,['lfs']),root/('nightly-pi4-arm64-'+'2'*64))
 def test_unverified_existing_filesystem_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);p=self.candidate(root,'amd64','1'*64,'a'*64,'lfs')
   (p/'status/status.json').write_text('incomplete')
   with self.assertRaises(ValueError):m.choose_storage(root,'amd64','a'*64,'1'*64,['lfs'])
 def test_symlinked_requested_storage_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);foreign=root/'foreign';foreign.mkdir()
   (foreign/'checkpoint').write_text('preserved')
   (root/('nightly-amd64-'+'1'*64)).symlink_to(foreign,target_is_directory=True)
   with self.assertRaises(ValueError):m.choose_storage(root,'amd64','a'*64,'1'*64,['lfs'])
   self.assertEqual((foreign/'checkpoint').read_text(),'preserved')
