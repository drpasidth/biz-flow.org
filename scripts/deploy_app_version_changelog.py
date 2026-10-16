#!/usr/bin/env python3
"""Deploy App Version + CHANGELOG reader to cloud."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\biz-flow')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'VERSION',
    'CHANGELOG.md',
    'accounting/release_log.py',
    'accounting/views.py',
    'templates/accounting/app_version.html',
    'scripts/bump_revision.py',
]


def run(ssh, cmd, timeout=180):
    print(f'\n$ {cmd[:160]}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', errors='replace')
    err = stderr.read().decode('utf-8', errors='replace')
    if out.strip():
        print(out.rstrip())
    if err.strip():
        print('STDERR:', err.rstrip())
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=ssh_password(), timeout=60)
    try:
        with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
            for rel in FILES:
                scp.put(str(LOCAL / rel.replace('/', '\\')), f'{REMOTE}/{rel}')
        run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
        code = run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
        if code != 0:
            raise SystemExit(code)
        run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    finally:
        ssh.close()


if __name__ == '__main__':
    main()
