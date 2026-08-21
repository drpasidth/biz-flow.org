#!/usr/bin/env python3
import sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password
import paramiko
from scp import SCPClient

LOCAL = Path(r'e:\accounting_2-pos')
REMOTE = '/var/www/accounting_ecommerce'
FILES = [
    'templates/accounting/home.html',
    'accounting/views.py',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=ssh_password(), timeout=30)
with SCPClient(ssh.get_transport()) as scp:
    for rel in FILES:
        scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
        print('uploaded', rel)
_, o, e = ssh.exec_command(
    'systemctl restart gunicorn-accounting_ecommerce.service; sleep 2; '
    'systemctl is-active gunicorn-accounting_ecommerce.service; '
    "grep -o 'data-consent-lock=\"[^\"]*\"' /var/www/accounting_ecommerce/templates/accounting/home.html; "
    "grep -c 'consent-scroll-pad' /var/www/accounting_ecommerce/templates/accounting/home.html; "
    "curl -sI -H 'X-Forwarded-Proto: https' http://127.0.0.1:3014/ | tr -d '\\r' | grep -iE 'HTTP/|cache-control|pragma'"
)
print(o.read().decode('utf-8', errors='replace'))
print(e.read().decode('utf-8', errors='replace'))
ssh.close()
