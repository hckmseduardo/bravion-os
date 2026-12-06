#!/usr/bin/env python3
"""Checkpointed source-to-image build, executed inside the isolated builder."""
from pathlib import Path
import argparse, datetime, hashlib, json, os, subprocess, stat, select, signal, time
TARGETS={'pi4-arm64':'aarch64','parallels-arm64':'aarch64','amd64':'x86_64','docker-arm64':'aarch64','docker-amd64':'x86_64'}
STEPS=('sources','lfs','blfs','kernel','desktop','runtimes','desktop-packages','cosmic','configuration','branding','package','compress','verify-artifacts')
CONTAINER_STEPS=('sources','lfs','container-tools','container-configuration','container-package')
def plan(target):
 if target not in TARGETS:raise ValueError('Unknown image target: '+target)
 steps=CONTAINER_STEPS if target.startswith('docker-') else STEPS
 if target in {'amd64','docker-amd64'}:steps=(steps[0],'target-sources',*steps[1:])
 return [(name,['python3','/workspace/build/stages.py',name,target]) for name in steps]
def atomic_json(path,value):
 tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(value,indent=2)+'\n');tmp.replace(path)
 if path.name=='status.json' and os.environ.get('BRAVION_STATUS'):
  mirror=Path(os.environ['BRAVION_STATUS']);mirror.write_text(path.read_text())
def pending_lfs_update_allowed(state,old,new):
 """Preserve the completed package prefix and all partially executed recipes."""
 state=Path(state);root=state.parent
 if (state/'lfs.done').exists() or not old or not new or old.get('control')!=new.get('control'):return False
 try:
  before=old['packages'];after=new['packages']
  if any(p['phase'] not in {'bootstrap','chroot'} for p in before+after):return False
  def key(p):return p['script']
  if len({key(p) for p in before})!=len(before) or len({key(p) for p in after})!=len(after):return False
  def paths(p):
   base=root if p['phase']=='bootstrap' else root/'lfs'
   prefix='' if p['phase']=='bootstrap' else 'build-'
   return base/(prefix+'done')/p['script'],base/(prefix+'logs')/p['script'].replace('.sh','.log')
  def completed(p):return paths(p)[0].exists()
  def touched(p):return any(q.exists() for q in paths(p))
  last_done=max((i for i,p in enumerate(before) if completed(p)),default=-1)
  if after[:last_done+1]!=before[:last_done+1]:return False
  oldmap={key(p):p for p in before};newmap={key(p):p for p in after}
  if any(newmap.get(key(p))!=p for p in before if touched(p)):return False
  if any(touched(p) for p in after if key(p) not in oldmap):return False
  return True
 except (KeyError,TypeError):return False

def quiesce_guest_processes(roots=(Path('/build/lfs'),Path('/build/desktop-lfs')),timeout=5):
 """Stop build daemons before stripping executables, inside this builder's PID namespace."""
 roots=tuple(Path(root).resolve() for root in roots)
 if not roots or Path('/') in roots:raise ValueError('Dedicated guest roots are required')
 def guest(pid):
  executable=(Path('/proc')/str(pid)/'exe').resolve(strict=True)
  return any(root in executable.parents for root in roots)
 def remaining(handles):
  pending=set(handles);poll=select.poll()
  for handle in pending:poll.register(handle,select.POLLIN)
  deadline=time.monotonic()+timeout
  while pending and time.monotonic()<deadline:
   for handle,_ in poll.poll(max(1,int((deadline-time.monotonic())*1000))):
    pending.discard(handle);poll.unregister(handle)
  return pending
 handles=[]
 try:
  for entry in Path('/proc').iterdir():
   if not entry.name.isdecimal():continue
   handle=None
   try:
    if not guest(entry.name):continue
    handle=os.pidfd_open(int(entry.name))
    # Recheck after acquiring the handle; PID reuse must not target another process.
    if not guest(entry.name):os.close(handle);handle=None;continue
    handles.append(handle);handle=None
    signal.pidfd_send_signal(handles[-1],signal.SIGTERM)
   except (FileNotFoundError,ProcessLookupError,PermissionError):
    if handle is not None:os.close(handle)
  pending=remaining(handles)
  for handle in pending:
   try:signal.pidfd_send_signal(handle,signal.SIGKILL)
   except ProcessLookupError:pass
  if remaining(pending):raise RuntimeError('Guest build processes did not exit before branding')
  print('Stopped',len(handles),'leftover guest build processes before branding',flush=True)
 finally:
  for handle in handles:os.close(handle)

class Runner:
 def __init__(self,state,target,source,fingerprints=None,lfs_plan=None):
  if target not in TARGETS:raise ValueError('Unknown image target')
  self.state=Path(state);self.state.mkdir(parents=True,exist_ok=True)
  self.identity={'target':target,'source':source};identity=self.state/'identity.json'
  inputs=self.state/'inputs.json';lfs_inputs_file=self.state/'lfs-inputs.json'
  if identity.exists():
   previous=json.loads(identity.read_text())
   changed_identity=previous!=self.identity
   if previous.get('target')!=target or (changed_identity and (fingerprints is None or not inputs.exists())):
    raise ValueError('Build state belongs to a different target/source revision. Use a new storage directory; do not mix root filesystems.')
   old=json.loads(inputs.read_text()) if inputs.exists() else fingerprints
   changed=sorted(k for k in set(old or {})|set(fingerprints or {}) if (old or {}).get(k)!=(fingerprints or {}).get(k))
   protected=[k for k in changed if (self.state/(k+'.done')).exists() or (self.state/(k+'.log')).exists()]
   lfs_pending=False
   if 'lfs' in protected and lfs_plan is not None and lfs_inputs_file.exists():
    if pending_lfs_update_allowed(self.state,json.loads(lfs_inputs_file.read_text()),lfs_plan):
     protected.remove('lfs');lfs_pending=True
   if protected:raise ValueError('Source change affects a stage already started. Use a new storage directory.')
   if changed_identity or changed:
    with (self.state/'source-updates.jsonl').open('a') as log:
     log.write(json.dumps({'from':previous['source'],'to':source,'changed_stages':changed,'validated_pending_lfs_update':lfs_pending})+'\n')
  atomic_json(identity,self.identity)
  if fingerprints is not None:atomic_json(inputs,fingerprints)
  if lfs_plan is not None:atomic_json(lfs_inputs_file,lfs_plan)
 def completed(self,name):return (self.state/(name+'.done')).exists()
 def run(self,name,command):
  if self.completed(name):print('RESUME',name,flush=True);return
  now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
  status=self.state/'status.json';atomic_json(status,dict(self.identity,stage=name,state='running',updated_utc=now()))
  print('BUILD',name,flush=True)
  if name=='branding':quiesce_guest_processes()
  with (self.state/(name+'.log')).open('a') as log:
   if name in {'sources','target-sources'}:
    # Source failures must remain attributable even when other parallel
    # downloads finish later. Keep every source URL visible in Actions.
    with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,errors='replace') as result:
     for line in result.stdout:
      log.write(line);log.flush();print(line,end='',flush=True)
     result.wait()
   else:result=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT)
  if result.returncode:
   atomic_json(status,dict(self.identity,stage=name,state='failed',exit_code=result.returncode,updated_utc=now()))
   print((self.state/(name+'.log')).read_text(errors='replace')[-6000:],flush=True)
   raise subprocess.CalledProcessError(result.returncode,command)
  (self.state/(name+'.done')).touch()
  atomic_json(status,dict(self.identity,stage=name,state='complete',updated_utc=now()))
  print('DONE',name,flush=True)
def source_digest(repo):
 h=hashlib.sha256();h.update((repo/'VERSION').read_bytes())
 for name in ['bravion','.dockerignore','LICENSE','THIRD_PARTY.md']:
  p=repo/name;h.update(name.encode());h.update(str(stat.S_IMODE(p.stat().st_mode)).encode());h.update(p.read_bytes())
 for directory in ['build','containers','desktop','kernel','patches','rootfs','ai-tools','branding','scripts','research','templates','licenses','experimental/amd64']:
  for p in sorted((repo/directory).rglob('*')):
   if (p.is_file() or p.is_symlink()) and '__pycache__' not in p.parts and 'target' not in p.parts:
    h.update(str(p.relative_to(repo)).encode());h.update(str(stat.S_IMODE(p.lstat().st_mode)).encode())
    h.update(('LINK:'+str(p.readlink())).encode() if p.is_symlink() else p.read_bytes())
 return h.hexdigest()
def main():
 p=argparse.ArgumentParser();p.add_argument('target',choices=TARGETS);p.add_argument('--plan',action='store_true');a=p.parse_args()
 if a.plan:
  print('\n'.join(name for name,_ in plan(a.target)));return
 if os.geteuid()!=0 or os.uname().machine!=TARGETS[a.target]:raise SystemExit('Use ./bravion build: the builder must match the target architecture.')
 repo=Path('/workspace')
 from fingerprints import stage_fingerprints,lfs_inputs
 r=Runner('/build/pipeline-state',a.target,source_digest(repo),fingerprints=stage_fingerprints(repo,a.target),lfs_plan=lfs_inputs(repo,a.target))
 for name,command in plan(a.target):r.run(name,command)
 print('ROOTFS_COMPLETE' if a.target.startswith('docker-') else 'IMAGE_COMPLETE',a.target,flush=True)
if __name__=='__main__':main()
