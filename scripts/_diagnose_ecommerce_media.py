#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Diagnose ecommerce image upload failures on cloud."""
import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
SERVICE = 'gunicorn-accounting_ecommerce.service'

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)

cmds = [
    f'ls -la {REMOTE}/media 2>&1; echo ----; ls -la {REMOTE}/media/ecommerce 2>&1; echo ----; ls -la {REMOTE}/media/products 2>&1 | head -30',
    f'stat -c "%U:%G %a %n" {REMOTE} {REMOTE}/media {REMOTE}/media/ecommerce {REMOTE}/media/products {REMOTE}/media/online_orders 2>&1',
    f'grep -E "MEDIA_|DEBUG|STATIC" {REMOTE}/config/settings.py',
    f'systemctl cat {SERVICE} | head -60',
    f'journalctl -u {SERVICE} -n 80 --no-pager 2>&1 | tail -80',
    # try write as www-data
    f'su -s /bin/bash www-data -c "touch {REMOTE}/media/ecommerce/_perm_test && rm -f {REMOTE}/media/ecommerce/_perm_test && echo WRITE_OK" 2>&1',
    f'su -s /bin/bash www-data -c "mkdir -p {REMOTE}/media/ecommerce/_tdir && rmdir {REMOTE}/media/ecommerce/_tdir && echo MKDIR_OK" 2>&1',
    # disk space
    'df -h /var/www /tmp 2>&1',
    # django check media root via manage.py
    f'cd {REMOTE} && ./venv/bin/python manage.py shell -c "from django.conf import settings; print(settings.MEDIA_ROOT); print(settings.MEDIA_URL); import os; print(\'exists\', os.path.isdir(settings.MEDIA_ROOT)); print(\'writable\', os.access(settings.MEDIA_ROOT, os.W_OK))" 2>&1',
]

for c in cmds:
    print('\n====', c[:120])
    _, o, e = ssh.exec_command(c, timeout=60)
    out = o.read().decode('utf-8', 'replace')
    err = e.read().decode('utf-8', 'replace')
    print(out[-4000:] if out else '')
    if err.strip():
        print('[stderr]', err[-2000:])

ssh.close()
