#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy superuser create-package feature to cloud ecommerce."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(__file__).resolve().parent.parent
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/models.py',
    'accounting/package_views.py',
    'templates/accounting/packages.html',
    'accounting/migrations/0120_package_code_custom.py',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)

with SCPClient(ssh.get_transport()) as scp:
    for rel in FILES:
        local = LOCAL / rel
        remote = f'{REMOTE}/{rel.replace(chr(92), "/")}'
        print('Upload', rel)
        scp.put(str(local), remote)

cmds = [
    f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput',
    f'systemctl restart {SERVICE}',
    f'systemctl is-active {SERVICE}',
    f'grep -n "create_package\\|เพิ่มแพ็กเกจ" {REMOTE}/accounting/package_views.py {REMOTE}/templates/accounting/packages.html | head',
]
for c in cmds:
    print('\n$', c)
    _, o, e = ssh.exec_command(c, timeout=120)
    print(o.read().decode('utf-8', 'replace')[-2500:])
    err = e.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err[-1500:])

ssh.close()
print('DONE')
