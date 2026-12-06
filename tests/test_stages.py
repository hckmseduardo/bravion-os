import importlib.util,pathlib,unittest,subprocess,tempfile,os,json,contextlib,io,shutil
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('stages',pathlib.Path(__file__).parents[1]/'build/stages.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class ResumeTests(unittest.TestCase):
 def test_guest_restores_virtual_filesystems_after_container_restart(self):
  root=pathlib.Path('/isolated/root')
  with patch.object(m,'mounts') as mounts,patch.object(m,'run') as run:
   m.guest(root,'rustc','--version')
   mounts.assert_called_once_with(root)
   self.assertEqual(run.call_args.args[:2],('chroot',root))

class DnsTests(unittest.TestCase):
 def test_build_dns_preserves_runtime_resolver_symlink(self):
  import tempfile,os
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);(root/'etc').mkdir()
   resolver=root/'etc/resolv.conf';resolver.symlink_to('/run/systemd/resolve/stub-resolv.conf')
   with patch.object(m.subprocess,'call',return_value=0),patch.object(m,'run'):
    m.mounts(root)
   self.assertTrue(resolver.is_symlink())
   self.assertTrue((root/'run/systemd/resolve/stub-resolv.conf').is_file())

class PcGraphicsTests(unittest.TestCase):
 def test_x86_assembler_precedes_dav1d_and_is_not_selected_on_arm(self):
  packages=json.loads((pathlib.Path(__file__).parents[1]/'desktop/manifest.json').read_text())['packages']
  names=[p['name'] for p in m.desktop_package_order('amd64',packages)]
  self.assertLess(names.index('nasm'),names.index('dav1d'))
  for target in ['pi4-arm64','parallels-arm64']:
   arm=[p['name'] for p in m.desktop_package_order(target,packages)]
   self.assertNotIn('nasm',arm)
   self.assertIn('dav1d',arm)
 def test_pc_shader_dependencies_are_pinned_and_keep_llvm_versions_compatible(self):
  records=json.loads((pathlib.Path(__file__).parents[1]/'desktop/amd64-shader-tools.json').read_text())
  names=[r['name'] for r in records]
  self.assertLess(names.index('spirv-headers'),names.index('spirv-tools'))
  self.assertLess(names.index('spirv-tools'),names.index('spirv-llvm-translator'))
  self.assertLess(names.index('spirv-llvm-translator'),names.index('libclc'))
  for r in records:
   if 'url' in r:self.assertRegex(r['sha256'],r'^[0-9a-f]{64}$')
  with tempfile.TemporaryDirectory() as d,patch.object(m,'ROOT',pathlib.Path(d)),patch.object(m,'fetch'),patch.object(m,'extract'),patch.object(m,'guest') as guest:
   (pathlib.Path(d)/'desktop-done').mkdir()
   (pathlib.Path(d)/'sources').mkdir()
   m.llvm()
   configure=guest.call_args_list[0].args
   self.assertIn('-DLLVM_ENABLE_PROJECTS=clang',configure)
   self.assertIn('-DLLVM_PARALLEL_LINK_JOBS=1',configure)
  self.assertIn('21.1.0',records[names.index('spirv-llvm-translator')]['folder'])
  self.assertIn('21.1.8',records[names.index('libclc')]['folder'])
 def test_pc_pci_dependency_precedes_gpu_libraries(self):
  packages=[{'name':n} for n in ['wayland','libdrm','pixman','libpciaccess','mesa']]
  names=[p['name'] for p in m.desktop_package_order('amd64',packages)]
  self.assertLess(names.index('libpciaccess'),names.index('libdrm'))
  self.assertEqual(len(names),len(set(names)))
 def test_pc_recipe_enables_intel_and_amd_libraries(self):
  source=(pathlib.Path(__file__).parents[1]/'desktop/generated/libdrm.sh').read_text()
  recipe=m.desktop_recipe('amd64',source)
  for flag in ['-Dintel=enabled','-Dradeon=enabled','-Damdgpu=enabled']:
   self.assertIn(flag,recipe)
  self.assertEqual(m.desktop_recipe('pi4-arm64',source),source)

class ClangLinkTests(unittest.TestCase):
 @unittest.skipUnless(shutil.which('cc') and shutil.which('readelf'),'ELF fixture needs native C tools; required in hosted CI, supplied by the builder on image workers')
 def test_soname_alias_fixes_linked_executables_and_is_idempotent(self):
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);library=root/'libclang.so';program=root/'probe'
   (root/'library.c').write_text('int clang_probe(void){return 0;}\n')
   (root/'probe.c').write_text('extern int clang_probe(void);int main(void){return clang_probe();}\n')
   subprocess.run(['cc','-shared','-fPIC','-Wl,-soname,libclang-14.so.13',str(root/'library.c'),'-o',str(library)],check=True)
   subprocess.run(['cc',str(root/'probe.c'),'-L'+d,'-lclang','-o',str(program)],check=True)
   env=dict(os.environ,LD_LIBRARY_PATH=d)
   failed=subprocess.run([str(program)],env=env,capture_output=True,text=True)
   self.assertEqual(failed.returncode,127)
   self.assertIn('libclang-14.so.13',failed.stderr)
   m.library_soname_alias(library);m.library_soname_alias(library)
   self.assertTrue((root/'libclang-14.so.13').samefile(library))
   subprocess.run([str(program)],env=env,check=True)
   (root/'libclang-14.so.13').unlink()
   (root/'libclang-14.so.13').write_text('conflict')
   with self.assertRaises(ValueError):m.library_soname_alias(library)

class PackageLogTests(unittest.TestCase):
 def test_package_error_is_reported_to_the_pipeline_log(self):
  with tempfile.TemporaryDirectory() as d:
   log=pathlib.Path(d)/'mesa.log';capture=io.StringIO()
   def fail(*args,**kw):
    kw['stdout'].write("ERROR: Program 'glslangValidator' not found\n");kw['stdout'].flush()
    raise subprocess.CalledProcessError(1,['bash','mesa.sh'])
   with patch.object(m,'guest',side_effect=fail),contextlib.redirect_stdout(capture):
    with self.assertRaises(subprocess.CalledProcessError):m.logged_desktop_recipe('mesa.sh',log)
   self.assertIn("ERROR: Program 'glslangValidator' not found",capture.getvalue())

class LfsIdentityTests(unittest.TestCase):
 def test_finalization_adds_release_metadata_to_verified_lfs_root(self):
  import tempfile
  with tempfile.TemporaryDirectory() as d:
   base=pathlib.Path(d)/'base';root=pathlib.Path(d)/'desktop'
   (base/'build-done').mkdir(parents=True);(root/'etc').mkdir(parents=True)
   (base/'build-done/chapter08-e2fsprogs.sh').touch()
   with patch.object(m,'BASE',base),patch.object(m,'ROOT',root):m.finalize_lfs_identity()
   self.assertEqual((root/'etc/lfs-release').read_text().strip(),'13.0')
 def test_release_marker_requires_completed_base(self):
  import tempfile
  with tempfile.TemporaryDirectory() as d:
   root=pathlib.Path(d);(root/'etc').mkdir()
   with patch.object(m,'BASE',root/'missing'),patch.object(m,'ROOT',root):
    with self.assertRaises(ValueError):m.finalize_lfs_identity()
   self.assertFalse((root/'etc/lfs-release').exists())
