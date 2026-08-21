#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Inspect remote /var/www/ppc4 and compare with local apps."""
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmds = [
    'ls -la /var/www/ppc4 | head -40',
    'test -f /var/www/ppc4/manage.py && echo HAS_MANAGE || echo NO_MANAGE',
    'ls /var/www/ppc4/*/apps.py 2>/dev/null | head -20; ls /var/www/ppc4/accounting 2>/dev/null | head -5; ls /var/www/ppc4/tenancy 2>/dev/null | head -5',
    'systemctl list-units --type=service --all | grep -iE "ppc4|gunicorn" | head -30',
    'head -n 40 /etc/systemd/system/gunicorn-ppc4.service 2>/dev/null || head -n 40 /etc/systemd/system/*ppc4* 2>/dev/null || ls /etc/systemd/system/*ppc* 2>/dev/null',
    'grep -n "purchase_orders\\|NAME\\|DATABASES" /var/www/ppc4/*/settings.py /var/www/ppc4/config/settings.py /var/www/ppc4/ppc4/settings.py 2>/dev/null | head -40',
]
for c in cmds:
    print('\n====', c[:100])
    _, o, e = ssh.exec_command(c, timeout=45)
    out = o.read().decode('utf-8', 'replace')
    err = e.read().decode('utf-8', 'replace')
    print(out[-3000:] if out else '')
    if err.strip():
        print('[stderr]', err[-800:])
ssh.close()
