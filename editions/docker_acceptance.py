"""Accept the actual saved native Docker edition, including persistence and stop."""
from pathlib import Path
import json
import subprocess
import sys
import time
import uuid


def docker(*args, **kwargs):
    try:
        return subprocess.run(['docker', *map(str,args)], check=True, capture_output=True, text=True, timeout=300, **kwargs).stdout.strip()
    except subprocess.CalledProcessError as error:
        raise RuntimeError('Docker acceptance command failed:\n' + (error.stdout + error.stderr)[-6000:]) from error


def accept(target, outputs):
    path = outputs / (target+'-validation.json')
    report = json.loads(path.read_text())
    image, image_id = report['image'], report['image_id']
    docker('load','--input', outputs / report['artifact'])
    if json.loads(docker('image','inspect',image))[0]['Id'] != image_id:
        raise ValueError('Loaded Docker archive differs from the verified native image')
    docker('run','--rm','--init',image,'bash','-lc',
           'set -e; test "$(id -u)" = 1000; getent hosts github.com; '
           'curl --fail --connect-timeout 20 --max-time 90 --retry 3 --head https://github.com; '
           'git ls-remote https://github.com/hckmseduardo/bravion-os.git HEAD')
    docker('run','--rm','--init',image,'python3','-c',
           'import ssl, sqlite3; assert ssl.create_default_context().get_ca_certs(); '
           'assert sqlite3.connect(":memory:").execute("select 1").fetchone()==(1,)')
    name = 'bravion-accept-' + uuid.uuid4().hex
    home, projects = name+'-home', name+'-projects'
    volumes = []
    try:
        for volume in [home, projects]:
            docker('volume','create',volume)
            volumes.append(volume)
        mounts=['--mount',f'type=volume,src={home},dst=/home/bravion',
                '--mount',f'type=volume,src={projects},dst=/workspace']
        docker('run','--rm','--init',*mounts,image,'bash','-lc',
               'set -e; echo persistent > /home/bravion/probe; echo project > /workspace/probe; '
               'mkdir -p /tmp/local-cli; cd /tmp/local-cli; '
               'printf \'{"name":"bravion-accept-cli","version":"1.0.0","bin":{"bravion-accept-cli":"cli.js"}}\' > package.json; '
               'printf \'#!/usr/bin/env node\nconsole.log("CLI_OK")\n\' > cli.js; chmod +x cli.js; '
               'npm pack --ignore-scripts >/dev/null; '
               'npm install --global --ignore-scripts --no-audit --no-fund ./bravion-accept-cli-1.0.0.tgz; '
               'test "$(bravion-accept-cli)" = CLI_OK')
        docker('run','--rm','--init',*mounts,image,'bash','-lc',
               'set -e; test "$(cat ~/probe)" = persistent; test "$(cat /workspace/probe)" = project; '
               'test "$(bravion-accept-cli)" = CLI_OK')
        docker('run','--detach','--init','--name',name,image,'bash','-c',
               'trap \'echo BRAVION_SIGNAL_OK; exit 0\' TERM; echo READY; while :; do sleep 1 & wait $!; done')
        deadline=time.monotonic()+20
        while 'READY' not in docker('logs',name):
            if time.monotonic()>deadline:
                raise ValueError('Signal test did not start')
            time.sleep(0.2)
        docker('stop','--time','10',name)
        status=json.loads(docker('inspect',name))[0]['State']
        if status['ExitCode'] != 0 or 'BRAVION_SIGNAL_OK' not in docker('logs',name):
            raise ValueError('Docker PID1 signal forwarding failed')
    finally:
        subprocess.run(['docker','rm','--force',name],capture_output=True)
        for volume in volumes:
            subprocess.run(['docker','volume','rm',volume],check=True,capture_output=True)
    report.update(save_load_tested=True, network_access_tested=True, persistence_tested=True,
                  signal_forwarding_tested=True, user_npm_install_tested=True, python_ssl_sqlite_tested=True)
    path.write_text(json.dumps(report,indent=2)+'\n')
    print('PASS: native Docker archive load, user, tools, HTTPS/Git, SSL/sqlite, user CLI, persistent volumes and signals')


if __name__ == '__main__':
    accept(sys.argv[1],Path(sys.argv[2]))
