#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy homepage contact info block to cloud."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/models.py',
    'accounting/forms.py',
    'accounting/views.py',
    'accounting/contact_views.py',
    'accounting/migrations/0174_appsetting_contact_facebook.py',
    'templates/accounting/home.html',
    'templates/accounting/company_settings.html',
]


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:240])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-2000:])
    if err.strip():
        print('[stderr]', err[-800:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=_ssh_password(), timeout=60)
    parents = sorted({str((Path(REMOTE) / rel).parent).replace('\\', '/') for rel in FILES})
    for parent in parents:
        run(ssh, f'mkdir -p {parent}')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
