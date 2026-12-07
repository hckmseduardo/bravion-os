"""Exercise real account/password setup in a disposable imported CI image."""
from pathlib import Path
import errno
import json
import os
import pty
import pwd
import re
import secrets
import select
import signal
import sys
import time


def terminal(command, responses, timeout=180):
    """Supply interactive prompts on a real PTY, retaining redacted diagnostics."""
    responses = list(responses)
    hidden = [value for _, value in responses]
    child, master = pty.fork()
    if child == 0:
        os.execv(command[0], command)
    os.set_blocking(master, False)
    transcript = pending = ''
    status = None
    deadline = time.monotonic() + timeout

    def receive():
        nonlocal transcript, pending
        try:
            data = os.read(master, 65536)
        except OSError as error:
            if error.errno in (errno.EIO, errno.EAGAIN):
                return False
            raise
        if not data:
            return False
        text = data.decode(errors='replace')
        transcript += text
        pending += text
        while responses:
            match = re.search(responses[0][0], pending, re.IGNORECASE)
            if not match:
                break
            _, value = responses.pop(0)
            pending = pending[match.end():]
            os.write(master, (value + '\n').encode())
        return True

    try:
        while time.monotonic() < deadline:
            if select.select([master], [], [], 0.1)[0]:
                receive()
            finished, result = os.waitpid(child, os.WNOHANG)
            if finished:
                status = result
                while receive():
                    pass
                break
        if status is None:
            raise RuntimeError('Interactive Windows image test timed out')
        if os.waitstatus_to_exitcode(status) != 0 or responses:
            raise RuntimeError('Interactive Windows image test failed or missed a prompt')
    finally:
        if status is None:
            try:
                os.killpg(child, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os.waitpid(child, 0)
        os.close(master)
        for value in hidden:
            transcript = transcript.replace(value, '[redacted]')
        print(transcript, flush=True)


def main(mode):
    if 'microsoft' not in os.uname().release.lower() or 'wsl2' not in os.uname().release.lower():
        raise RuntimeError('Use only in the disposable imported WSL2 CI image')
    record = Path('/home/bravionci/.wsl-ci-account.json')
    if mode == 'setup':
        if os.geteuid() != 0:
            raise RuntimeError('Initial account setup requires root in the disposable CI image')
        if record.exists():
            raise RuntimeError('Refusing an existing CI account record')
        name = 'bravionci'
        password = secrets.token_urlsafe(36) + '!Aa9'
        terminal(['/usr/sbin/bravion-wsl-setup'], [
            (r'Linux username:\s*', name),
            (r'(?<!retype )new password:\s*', password),
            (r'retype new password:\s*', password),
        ])
        with os.fdopen(os.open(record, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
            json.dump(dict(username=name, password=password), stream)
        account = pwd.getpwnam(name)
        if account.pw_uid != 1000:
            raise RuntimeError('Unexpected CI account identity')
        os.chown(record, account.pw_uid, account.pw_gid)
    elif mode == 'smoke':
        if os.geteuid() != 1000:
            raise RuntimeError('Run terminal acceptance through the real WSL default-user login')
        try:
            account = json.loads(record.read_text())
            name = account['username']
            if name != 'bravionci' or pwd.getpwnam(name).pw_uid != 1000:
                raise RuntimeError('Unexpected CI test account')
            terminal(['/usr/libexec/bravion/wsl-smoke'], [
                (r'password for [^:\r\n]+:\s*', account['password']),
            ])
        finally:
            record.unlink(missing_ok=True)
    else:
        raise ValueError('Expected setup or smoke')


if __name__ == '__main__':
    main(sys.argv[1])
