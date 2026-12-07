"""Edition source boundaries, archive transport and mandatory runtime gates."""
import ast
import gzip
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]


def load(name, path):
    spec=importlib.util.spec_from_file_location(name,REPO/path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


m=load('edition_contract','.github/scripts/edition_release.py')
transport=load('edition_transport','editions/reassemble.py')
uefi=load('edition_uefi','editions/uefi_boot.py')
proofs=load('edition_proofs','editions/base_proof.py')
runtimes=load('edition_runtimes_tests','editions/runtimes.py')
sys.path.insert(0,str(REPO/'.github/scripts'))
cache=load('edition_cache_tests','.github/scripts/edition_cache.py')


class EditionTests(unittest.TestCase):
    def setUp(self):
        self.temporary=tempfile.TemporaryDirectory();self.addCleanup(self.temporary.cleanup)
        self.root=Path(self.temporary.name);self.repo=self.root/'repo';self.repo.mkdir()
        self.git('init','-q');self.git('config','user.name','Fixture');self.git('config','user.email','fixture@example.invalid')
        (self.repo/'VERSION').write_text('0.12.0-dev\n')
        self.commit()

    def git(self,*args):
        return subprocess.check_output(['git','-C',str(self.repo),*args],stderr=subprocess.DEVNULL)

    def commit(self):
        self.git('add','.');self.git('commit','-qm','fixture')
        self.source=self.git('rev-parse','HEAD').decode().strip();self.digest=m.fingerprint(self.repo)

    def test_edition_changes_rebuild_editions_without_invalidating_native_base(self):
        native=m.base.fingerprint(self.repo)
        old=self.digest
        p=self.repo/'editions/guest.py';p.parent.mkdir();p.write_text('updated packaging')
        self.commit()
        self.assertEqual(m.base.fingerprint(self.repo),native)
        self.assertNotEqual(self.digest,old)
        old=self.digest
        p=self.repo/'.github/workflows/release-edition.yml';p.parent.mkdir(parents=True);p.write_text('new publication gate')
        self.commit()
        self.assertNotEqual(self.digest,old)
        self.assertEqual(m.base.fingerprint(self.repo),native)

    def test_all_new_python_and_shell_sources_parse(self):
        for p in (REPO/'editions').rglob('*'):
            if p.suffix=='.py':ast.parse(p.read_text(),filename=str(p))
            if p.suffix=='.sh':subprocess.run(['bash','-n',str(p)],check=True)
        for name in ['edition_build.py','edition_release.py','edition_cache.py']:
            ast.parse((REPO/'.github/scripts'/name).read_text())

    def test_rust_compiler_payload_rejects_corrupted_llvm_before_packaging(self):
        component=self.root/'pinned-rust'; installed=self.root/'installed'
        for name in ['bin/rustc','lib/librustc_driver-test.so','lib/libLLVM.so.23.1-rust']:
            for folder in [component/'rustc',installed/'usr']:
                path=folder/name;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(b'\x7fELF'+name.encode())
        receipt=runtimes.verify_compiler(installed,component)
        self.assertEqual(len(receipt),3)
        (installed/'usr/lib/libLLVM.so.23.1-rust').write_bytes(b'altered ELF load segments')
        with self.assertRaisesRegex(ValueError,'differs from pinned payload'):
            runtimes.verify_compiler(installed,component)

    def fixture(self,target='docker-amd64',part_bytes=100):
        outputs=self.root/'outputs';outputs.mkdir()
        artifact=outputs/m.artifact(target,'0.12.0-dev')
        artifact.write_bytes(gzip.compress(bytes(range(256))*20))
        digest=m.base.checksum(artifact)
        (outputs/(artifact.name+'.sha256')).write_text(digest+'  '+artifact.name+'\n')
        flags=['runtime_smoke','non_root','c_and_rust_compilation','save_load_tested','network_access_tested',
               'persistence_tested','signal_forwarding_tested','archive_integrity','base_inputs_verified','rootfs_configuration_checked']
        report=dict(target=target,artifact=artifact.name,sha256=digest,bytes=artifact.stat().st_size,
                    source_sha=self.source,fingerprint=self.digest,native_rust_compilation=True,
                    pinned_rust_payloads_verified=dict.fromkeys(['bin/rustc','lib/librustc_driver-fixture.so','lib/libLLVM.so.fixture'],'a'*64),
                    **dict.fromkeys(flags,True))
        (outputs/(target+'-validation.json')).write_text(json.dumps(report))
        destination=self.root/'assets'
        m.prepare(self.repo,target,self.digest,self.source,outputs,destination,part_bytes=part_bytes)
        return outputs,destination,report

    def test_split_package_reassembles_and_detects_tampering(self):
        _,assets,report=self.fixture()
        transport.reassemble(assets,self.root/'whole')
        self.assertEqual(m.base.checksum(self.root/'whole'/report['artifact']),report['sha256'])
        self.assertEqual((assets/(report['artifact']+'.sha256')).read_text().strip(),
                         report['sha256']+'  '+report['artifact'])
        part=next(assets.glob('*.part-*'));part.write_bytes(b'corrupt transfer')
        with self.assertRaisesRegex(ValueError,'checksum'):
            transport.reassemble(assets,self.root/'corrupt')

    def test_docker_runtime_failure_blocks_publication_before_remote_mutation(self):
        _,assets,_=self.fixture()
        path=assets/'docker-amd64-validation.json';report=json.loads(path.read_text());report['save_load_tested']=False
        path.write_text(json.dumps(report));m.checksums(assets)
        with patch.object(m.base,'gh_release') as gh:
            with self.assertRaisesRegex(ValueError,'validation incomplete'):
                m.publish(self.repo,'docker-amd64',self.digest,self.source,assets,'owner/repo')
            gh.assert_not_called()

    def test_wsl_requires_independent_receipt_for_exact_source_and_whole_image(self):
        _,assets,report=self.fixture('wsl2-amd64')
        receipt=self.root/'windows.json'
        good=dict(image_sha256=report['sha256'],source_sha=self.source,target='wsl2-amd64',
                  passed=True,windows_import_tested=True,windows_first_boot_tested=True,
                  interactive_account_setup_tested=True,sudo_and_developer_tools_tested=True)
        for changed in [dict(image_sha256='0'*64),dict(source_sha='0'*40),dict(windows_import_tested=False),dict(passed=False)]:
            receipt.write_text(json.dumps(good|changed))
            with self.assertRaisesRegex(ValueError,'does not prove'):
                m.accept_windows(assets,receipt,'wsl2-amd64',self.digest,self.source)
        receipt.write_text(json.dumps(good));m.accept_windows(assets,receipt,'wsl2-amd64',self.digest,self.source)
        m.base.verify_transfer(assets,'wsl2-amd64',self.digest,self.source)
        self.assertTrue((assets/'windows-validation.json').is_file())

    def test_desktop_rust_failure_blocks_publication_before_remote_mutation(self):
        _,assets,report=self.fixture('wsl2-amd64')
        report['native_rust_compilation']=False
        (assets/'wsl2-amd64-validation.json').write_text(json.dumps(report));m.checksums(assets)
        with patch.object(m.base,'gh_release') as gh:
            with self.assertRaisesRegex(ValueError,'Rust payload or native compilation'):
                m.publish(self.repo,'wsl2-amd64',self.digest,self.source,assets,'owner/repo')
            gh.assert_not_called()

    def test_parallels_uses_firmware_disk_boot_without_kernel_injection(self):
        command=uefi.command(Path('/tmp/disk.img'),Path('/tmp/firmware.fd'))
        self.assertIn('-bios',command)
        self.assertNotIn('-kernel',command)
        self.assertNotIn('-append',command)
        self.assertTrue(any('snapshot=on' in arg for arg in command))

    def test_resumed_identity_can_differ_from_last_progress_but_needs_full_git_and_stage_proof(self):
        old,new='a'*64,'b'*64
        proof=dict(base_target='pi4-arm64',base_source=old,base_verified_identities=[old,new])
        actual=dict(target='pi4-arm64',source=new)
        stages=dict(lfs='1'*64,cosmic='2'*64)
        self.assertEqual(proofs.validate_identity(proof,actual,stages,stages,True),new)
        for identity,recorded,complete in [(actual|{'source':'c'*64},stages,True),
                (actual|{'target':'amd64'},stages,True),(actual,stages|{'lfs':'3'*64},True),(actual,stages,False)]:
            with self.assertRaisesRegex(ValueError,'verified Git proof'):
                proofs.validate_identity(proof,identity,recorded,stages,complete)

    def test_unchanged_published_editions_skip_and_failed_editions_retry(self):
        target='docker-amd64'
        release=dict(draft=False,body=m.marker(target,self.digest),assets=[{'name':n} for n in
                     ['SHA256SUMS','release-manifest.json',target+'-validation.json','bravion-os-test-docker-amd64.tar.gz']])
        with patch.object(m.base,'release_for',return_value=release),patch.object(m.base,'tag_for',return_value=None):
            self.assertEqual(m.plan(self.repo,target,'owner/repo'),{'include':[]})
        with patch.object(m.base,'release_for',return_value=None),patch.object(m.base,'tag_for',return_value=None):
            self.assertEqual(len(m.plan(self.repo,target,'owner/repo')['include']),1)

    def cache_fixture(self):
        path=self.root/('edition-docker-amd64-'+'a'*64);(path/'outputs').mkdir(parents=True)
        proof=dict(target='docker-amd64',fingerprint='a'*64,source_sha='b'*40)
        (path/'base-proof.json').write_text(json.dumps(proof))
        report=proof|dict(artifact='image.tar.gz',sha256='c'*64,archive_integrity=True,base_inputs_verified=True)
        (path/'outputs/docker-amd64-validation.json').write_text(json.dumps(report))
        (path/'edition.lock').touch()
        return path,report

    def test_cache_collection_never_selects_native_storage_or_symlinks(self):
        native=self.root/('nightly-amd64-'+'a'*64);native.mkdir();(native/'build.ext4').write_text('preserved')
        with self.assertRaisesRegex(ValueError,'never native'):
            cache.candidate(self.root,native)
        alias=self.root/('edition-docker-amd64-'+'d'*64);alias.symlink_to(native,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'never native'):
            cache.candidate(self.root,alias)
        self.assertEqual((native/'build.ext4').read_text(),'preserved')

    def test_unpublished_or_busy_cache_is_retained(self):
        import fcntl
        path,_=self.cache_fixture()
        with patch.object(cache,'public_copy',return_value=False),patch.object(cache,'reclaim') as reclaim:
            cache.main(self.root);reclaim.assert_not_called()
        with (path/'edition.lock').open('r') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            with patch.object(cache,'public_copy',return_value=True),patch.object(cache,'reclaim') as reclaim:
                cache.main(self.root);reclaim.assert_not_called()
        self.assertTrue((path/'outputs/docker-amd64-validation.json').is_file())

    def test_uploaded_cleanup_refuses_another_jobs_source(self):
        path,_=self.cache_fixture()
        with patch.dict(cache.os.environ,EDITION_TARGET='docker-amd64',EDITION_FINGERPRINT='a'*64,EDITION_SOURCE_SHA='d'*40),patch.object(cache,'reclaim') as reclaim:
            with self.assertRaisesRegex(ValueError,'another job'):
                cache.main(self.root,path/'outputs')
            reclaim.assert_not_called()

    def test_public_cache_recovery_requires_exact_source_and_payload(self):
        _,report=self.cache_fixture()
        remote=dict(target_commitish=report['source_sha'],assets=[])
        with patch.object(cache.release.base,'release_for',return_value=remote),patch.object(cache.release,'published',return_value=True),patch.object(cache,'remote_json',side_effect=[report|{'sha256':'d'*64},report]),patch.dict(cache.os.environ,GITHUB_REPOSITORY='owner/repo'):
            with self.assertRaisesRegex(ValueError,'exact cache'):
                cache.public_copy('docker-amd64','a'*64,report)

    def test_runtime_cache_keeps_tags_and_never_forces_content_digest_removal(self):
        image='sha256:'+'a'*64
        info=dict(RepoTags=[],RepoDigests=['bravion-os@'+image],Config=dict(Labels={
            'org.opencontainers.image.source':'https://github.com/hckmseduardo/bravion-os',
            'org.opencontainers.image.title':'Bravion OS Container'}))
        with patch.object(cache.subprocess,'run',side_effect=[SimpleNamespace(returncode=0,stdout=json.dumps([info])),SimpleNamespace(returncode=0)]) as run:
            cache.reclaim_untagged_runtime({'image_id':image})
            self.assertEqual(run.call_args.args[0],['docker','image','rm','--no-prune',image])
        info['RepoTags']=['bravion-os:current']
        with patch.object(cache.subprocess,'run',return_value=SimpleNamespace(returncode=0,stdout=json.dumps([info]))) as run:
            cache.reclaim_untagged_runtime({'image_id':image})
            self.assertEqual(run.call_count,1)
