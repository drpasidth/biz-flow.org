#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy WHT print-from-reports changes. Local only — do not commit."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/views.py',
    'accounting/permissions.py',
    'templates/accounting/wht_reports.html',
]


def run(ssh, cmd, timeout=120):
    print(f'\n$ {cmd[:200]}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1500:])
    if err.strip():
        print('[stderr]', err[-500:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            local = LOCAL / rel
            remote = f'{REMOTE}/{rel}'
            print('Upload', rel, local.stat().st_size)
            scp.put(str(local), remote)
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'systemctl restart {SERVICE} && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3014/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
