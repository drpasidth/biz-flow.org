#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy contact-mail fix files only."""
from pathlib import Path
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/mail_notify.py',
    'accounting/views.py',
    'accounting/permissions.py',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
print(f'Connecting {HOST}...')
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

with SCPClient(ssh.get_transport(), socket_timeout=120) as scp:
    for rel in FILES:
        local = LOCAL / rel
        remote = f'{REMOTE}/{rel}'
        print('Upload', rel)
        scp.put(str(local), remote)

cmds = [
    f'chown www-data:www-data {" ".join(f"{REMOTE}/{f}" for f in FILES)}',
    f'systemctl restart {SERVICE}',
    f'systemctl is-active {SERVICE}',
    'sleep 2; curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/',
]
for c in cmds:
    print('\n$', c[:140])
    _, stdout, stderr = ssh.exec_command(c, timeout=120)
    print(stdout.read().decode('utf-8', 'replace'))
    err = stderr.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err[-500:])
ssh.close()
print('DONE')
