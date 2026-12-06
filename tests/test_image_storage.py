import importlib.util,json,os,pathlib,shutil,subprocess,sys,tempfile,unittest
R=pathlib.Path(__file__).parents[1]
spec=importlib.util.spec_from_file_location('image_storage',R/'.github/scripts/image_storage.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class StorageTests(unittest.TestCase):
 def test_snapshot_proof_detects_unknown_tracked_inputs_but_ignores_publishing_and_docs(self):
  with tempfile.TemporaryDirectory() as d:
   repo=pathlib.Path(d)
   subprocess.run(['git','init','-q',str(repo)],check=True)
   def snapshot():
    subprocess.run(['git','-C',str(repo),'add','.'],check=True)
    return subprocess.check_output(['git','-C',str(repo),'write-tree']).decode().strip()
   (repo/'unknown-system-input').write_text('original')
   baseline=m.system_inputs(repo,snapshot())
   (repo/'docs').mkdir();(repo/'docs/readme.md').write_text('docs change')
   (repo/'.github').mkdir();(repo/'.github/publisher.py').write_text('publisher change')
   self.assertEqual(m.system_inputs(repo,snapshot()),baseline)
   (repo/'unknown-system-input').write_text('changed')
   self.assertNotEqual(m.system_inputs(repo,snapshot()),baseline)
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
   self.assertEqual(m.choose_storage(root,'amd64',payload,'3'*64,stages,{'1'*64:{payload},'2'*64:{payload}}),p)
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
 def test_different_release_identity_needs_independent_source_snapshot_proof(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);self.candidate(root,'amd64','1'*64,'a'*64,'lfs')
   self.assertEqual(m.choose_storage(root,'amd64','a'*64,'2'*64,['lfs']),root/('nightly-amd64-'+'2'*64))
 def test_symlinked_requested_storage_is_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);foreign=root/'foreign';foreign.mkdir()
   (foreign/'checkpoint').write_text('preserved')
   (root/('nightly-amd64-'+'1'*64)).symlink_to(foreign,target_is_directory=True)
   with self.assertRaises(ValueError):m.choose_storage(root,'amd64','a'*64,'1'*64,['lfs'])
   self.assertEqual((foreign/'checkpoint').read_text(),'preserved')

class SnapshotProofTests(unittest.TestCase):
 def setup_repo(self,root):
  repo=root/'repo';repo.mkdir();(repo/'build').mkdir()
  def git(*args):
   return subprocess.check_output(['git','-C',str(repo),*args],stderr=subprocess.DEVNULL).decode().strip()
  git('init','-q','-b','main');git('config','user.name','Fixture');git('config','user.email','fixture@example.invalid')
  (repo/'.gitignore').write_text('__pycache__/\n*.pyc\n')
  for name in ['VERSION','bravion','.dockerignore','LICENSE','THIRD_PARTY.md']:(repo/name).write_text('fixture\n')
  for name in ['pipeline.py','fingerprints.py']:shutil.copy2(R/'build'/name,repo/'build'/name)
  fingerprints=m.load_module(repo/'build/fingerprints.py','fixture_inputs')
  (repo/'build/stages.py').write_text('\n'.join('def '+stage.replace('-','_')+'():\n pass' for stage in fingerprints.FILES)+'\ndef main():\n pass\n')
  def commit():
   git('add','.');git('commit','-q','-m','snapshot');git('update-ref','refs/remotes/origin/main','HEAD')
  commit()
  release=m.load_module(R/'.github/scripts/image_release.py','fixture_release')
  old_pipeline=m.load_module(repo/'build/pipeline.py','fixture_original_pipeline')
  digest=release.fingerprint(repo);payload=old_pipeline.source_digest(repo)
  # A failed AMD build has no own release tag; its peer verifies the same global inputs.
  git('tag','nightly-pi4-arm64-'+digest)
  storage=root/'storage';storage.mkdir()
  candidate=StorageTests.candidate(self,storage,'amd64',digest,payload,'branding')
  (candidate/'status/status.json').write_text(json.dumps(dict(target='amd64',source=payload,stage='branding',state='failed')))
  return repo,storage,candidate,digest,payload,release,git,commit
 def test_controller_update_reuses_failed_stage_only_with_identical_full_stage_inputs(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,candidate,digest,payload,release,git,commit=self.setup_repo(pathlib.Path(d))
   with (repo/'build/pipeline.py').open('a') as f:f.write('\n# controller-only lifecycle fix\n')
   commit();pipeline=m.load_module(repo/'build/pipeline.py','fixture_current_pipeline')
   self.assertNotEqual(pipeline.source_digest(repo),payload)
   before={f:f.read_bytes() for f in candidate.rglob('*') if f.is_file()}
   proofs=m.verified_payloads(repo,storage,'amd64',pipeline,release)
   self.assertIn(payload,proofs[digest])
   self.assertIn(pipeline.source_digest(repo),proofs[digest])
   chosen=m.choose_storage(storage,'amd64',pipeline.source_digest(repo),release.fingerprint(repo),[n for n,_ in pipeline.plan('amd64')],proofs)
   self.assertEqual(chosen,candidate)
   self.assertEqual(before,{f:f.read_bytes() for f in candidate.rglob('*') if f.is_file()})
 def test_unknown_tracked_input_blocks_reuse_even_when_compiler_digest_ignores_it(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,_,_,payload,release,git,commit=self.setup_repo(pathlib.Path(d))
   (repo/'unknown-system-input').write_text('material addition\n');commit()
   pipeline=m.load_module(repo/'build/pipeline.py','fixture_current_pipeline')
   self.assertEqual(pipeline.source_digest(repo),payload)
   self.assertEqual(m.verified_payloads(repo,storage,'amd64',pipeline,release),{})
 def test_controller_plan_change_blocks_reuse(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,_,_,_,release,git,commit=self.setup_repo(pathlib.Path(d))
   controller=repo/'build/pipeline.py';old=controller.read_text()
   changed=old.replace("STEPS=('sources','lfs'","STEPS=('lfs','sources'");self.assertNotEqual(old,changed)
   controller.write_text(changed);commit()
   pipeline=m.load_module(controller,'fixture_current_pipeline')
   self.assertEqual(m.verified_payloads(repo,storage,'amd64',pipeline,release),{})
 def test_tag_with_wrong_source_fingerprint_cannot_authorize_reuse(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,_,digest,_,release,git,commit=self.setup_repo(pathlib.Path(d))
   with (repo/'build/pipeline.py').open('a') as f:f.write('\n# controller fix\n')
   commit();git('tag','-f','nightly-pi4-arm64-'+digest)
   pipeline=m.load_module(repo/'build/pipeline.py','fixture_current_pipeline')
   self.assertEqual(m.verified_payloads(repo,storage,'amd64',pipeline,release),{})
 def test_untracked_permission_change_cannot_match_the_old_payload_receipt(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,candidate,digest,payload,release,git,commit=self.setup_repo(pathlib.Path(d))
   with (repo/'build/pipeline.py').open('a') as f:f.write('\n# controller fix\n')
   commit();(repo/'bravion').chmod(0o600)
   pipeline=m.load_module(repo/'build/pipeline.py','fixture_current_pipeline')
   proofs=m.verified_payloads(repo,storage,'amd64',pipeline,release)
   self.assertNotIn(payload,proofs.get(digest,set()))
   chosen=m.choose_storage(storage,'amd64',pipeline.source_digest(repo),release.fingerprint(repo),[n for n,_ in pipeline.plan('amd64')],proofs)
   self.assertNotEqual(chosen,candidate)
 def test_recovery_cli_refuses_fresh_storage_when_no_existing_inputs_match(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d)
   repo,storage,candidate,_,_,release,git,commit=self.setup_repo(root)
   (repo/'unknown-system-input').write_text('changed\n');commit()
   environment=root/'github-env'
   result=subprocess.run([sys.executable,str(R/'.github/scripts/image_storage.py'),'--repo',str(repo),'--root',str(storage),'--target','amd64','--fingerprint',release.fingerprint(repo),'--existing-only'],env={**os.environ,'GITHUB_ENV':str(environment)},capture_output=True,text=True)
   self.assertNotEqual(result.returncode,0)
   self.assertIn('refusing a fresh recovery build',result.stderr)
   self.assertFalse(environment.exists())
   self.assertEqual(list(storage.iterdir()),[candidate])
 def test_second_attempt_reuses_the_controller_identity_saved_in_an_older_directory(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,candidate,_,_,release,git,commit=self.setup_repo(pathlib.Path(d))
   with (repo/'build/pipeline.py').open('a') as f:f.write('\n# first lifecycle correction\n')
   commit();pipeline=m.load_module(repo/'build/pipeline.py','fixture_current_pipeline')
   status=json.loads((candidate/'status/status.json').read_text())
   status['source']=pipeline.source_digest(repo)
   (candidate/'status/status.json').write_text(json.dumps(status))
   proofs=m.verified_payloads(repo,storage,'amd64',pipeline,release)
   self.assertEqual(m.choose_storage(storage,'amd64',status['source'],release.fingerprint(repo),[n for n,_ in pipeline.plan('amd64')],proofs),candidate)
 def test_another_controller_correction_recovers_an_unpublished_main_revision(self):
  with tempfile.TemporaryDirectory() as d:
   repo,storage,candidate,_,_,release,git,commit=self.setup_repo(pathlib.Path(d))
   with (repo/'build/pipeline.py').open('a') as f:f.write('\n# first lifecycle correction\n')
   commit();intermediate=m.load_module(repo/'build/pipeline.py','fixture_intermediate_pipeline')
   status=json.loads((candidate/'status/status.json').read_text())
   status['source']=intermediate.source_digest(repo)
   (candidate/'status/status.json').write_text(json.dumps(status))
   with (repo/'build/pipeline.py').open('a') as f:f.write('\n# next lifecycle correction before publication\n')
   commit();pipeline=m.load_module(repo/'build/pipeline.py','fixture_current_pipeline')
   proofs=m.verified_payloads(repo,storage,'amd64',pipeline,release)
   self.assertEqual(m.choose_storage(storage,'amd64',pipeline.source_digest(repo),release.fingerprint(repo),[n for n,_ in pipeline.plan('amd64')],proofs),candidate)
 def test_historical_controller_commands_are_data_and_are_never_executed(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d)
   repo,storage,candidate,_,_,release,git,commit=self.setup_repo(root)
   controller=repo/'build/pipeline.py';original=controller.read_text();marker=root/'unexpected-command'
   controller.write_text(original+f'\nPath({str(marker)!r}).write_text("unexpected historical execution")\n');commit()
   controller.write_text(original+'\n# corrected controller\n');commit()
   pipeline=m.load_module(controller,'fixture_current_pipeline')
   proofs=m.verified_payloads(repo,storage,'amd64',pipeline,release)
   self.assertFalse(marker.exists())
   self.assertEqual(m.choose_storage(storage,'amd64',pipeline.source_digest(repo),release.fingerprint(repo),[n for n,_ in pipeline.plan('amd64')],proofs),candidate)
