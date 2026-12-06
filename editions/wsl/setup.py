#!/usr/bin/env python3
"""Create the first Bravion WSL account, with recoverable password setup."""
from pathlib import Path
import configparser
import grp
import json
import os
import pwd
import re
import subprocess
import sys

STATE = Path('/var/lib/bravion/wsl-user.json')
CONFIG = Path('/etc/wsl.conf')


def valid_username(name):
    return re.fullmatch(r'[a-z][a-z0-9_-]{0,31}', name) is not None


def save_state(value):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(value) + '\n')
    tmp.chmod(0o600)
    tmp.replace(STATE)


def set_default_user(name):
    config = configparser.ConfigParser()
    config.optionxform = str
    config.read(CONFIG)
    if not config.has_section('user'):
        config.add_section('user')
    config['user']['default'] = name
    tmp = CONFIG.with_suffix('.tmp')
    with tmp.open('w') as stream:
        config.write(stream)
    tmp.chmod(0o644)
    tmp.replace(CONFIG)


def run(*command):
    subprocess.run(command, check=True)


def setup():
    release = os.uname().release.lower()
    if os.geteuid() != 0 or 'microsoft' not in release or 'wsl2' not in release:
        raise ValueError('Run as root inside the imported Bravion WSL2 distribution')
    previous = json.loads(STATE.read_text()) if STATE.exists() else None
    if previous:
        name = previous['username']
        if not valid_username(name):
            raise ValueError('Invalid setup state')
    else:
        if not sys.stdin.isatty():
            raise ValueError('An interactive terminal is required to choose an account and password')
        print('Create your Bravion OS account. There is no default password.')
        name = input('Linux username: ').strip()
        if not valid_username(name):
            raise ValueError('Use 1–32 lowercase letters, digits, underscores or hyphens; start with a letter')
        try:
            pwd.getpwnam(name)
        except KeyError:
            pass
        else:
            raise ValueError('This username already belongs to another account')
        try:
            grp.getgrnam(name)
        except KeyError:
            pass
        else:
            raise ValueError('This username already belongs to an existing group')
        try:
            pwd.getpwuid(1000)
        except KeyError:
            pass
        else:
            raise ValueError('UID 1000 already belongs to another account')
        # Write intent before useradd so interruptions can resume safely.
        save_state(dict(username=name, complete=False))
    try:
        account = pwd.getpwnam(name)
    except KeyError:
        run('/usr/sbin/groupadd', '-f', 'wheel')
        run('/usr/sbin/useradd', '--uid', '1000', '--create-home', '--user-group',
            '--groups', 'wheel', '--shell', '/bin/bash', name)
        account = pwd.getpwnam(name)
    if account.pw_uid != 1000 or account.pw_dir != '/home/' + name or account.pw_shell != '/bin/bash':
        raise ValueError('Existing account does not match the setup record')
    if not previous or not previous.get('complete'):
        if not sys.stdin.isatty():
            raise ValueError('An interactive terminal is required to set your password')
        run('/usr/bin/passwd', name)
        run('/usr/sbin/visudo', '-c')
    set_default_user(name)
    save_state(dict(username=name, complete=True))
    print('Account ready. Restart this distribution from PowerShell to use your new account.')


if __name__ == '__main__':
    try:
        setup()
    except (ValueError, subprocess.CalledProcessError) as error:
        print('Bravion setup: ' + str(error), file=sys.stderr)
        raise SystemExit(1)
