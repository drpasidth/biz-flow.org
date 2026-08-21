#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy Quick Tutorial UI update (base.html + migration) to cloud."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE_ROOT = '/var/www/accounting_ecommerce'
LOCAL_ROOT = Path(__file__).resolve().parent.parent
SERVICE = 'gunicorn-accounting_ecommerce.service'

UPLOAD_FILES = [
    'templates/accounting/base.html',
    'accounting/migrations/0152_update_quick_tutorials_ui.py',
]


def run(ssh, cmd, timeout=120):
    print(f'\n$ {cmd}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out.strip()[-3000:])
    if err.strip():
        print('[stderr]', err.strip()[-1500:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f'Connecting to {HOST}...')
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

    run(ssh, f'mkdir -p {REMOTE_ROOT}/templates/accounting {REMOTE_ROOT}/accounting/migrations')
    with SCPClient(ssh.get_transport(), socket_timeout=180) as scp:
        for rel in UPLOAD_FILES:
            local = LOCAL_ROOT / rel
            remote = f'{REMOTE_ROOT}/{rel.replace(chr(92), "/")}'
            print(f'Upload {rel} ({local.stat().st_size} bytes)')
            scp.put(str(local), remote)

    run(ssh, f'chown -R www-data:www-data {REMOTE_ROOT}/templates/accounting/base.html {REMOTE_ROOT}/accounting/migrations/0152_update_quick_tutorials_ui.py')
    run(ssh, f'systemctl restart {SERVICE}')
    run(ssh, f'systemctl is-active {SERVICE}')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
