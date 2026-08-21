#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy package feature-list sync (settings checkboxes → home / renew cards)."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'accounting/models.py',
    'accounting/permissions.py',
    'accounting/package_views.py',
    'accounting/package_renewal_views.py',
    'accounting/views.py',
    'accounting/admin.py',
    'accounting/migrations/0179_sync_package_public_highlights.py',
    'accounting/migrations/0180_package_overwrite_public_highlights.py',
    'templates/accounting/home.html',
    'templates/accounting/package_renew.html',
    'templates/accounting/packages.html',
]


def run(ssh, cmd, timeout=180):
    print('\n$', cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1800:])
    if err.strip():
        print('[stderr]', err[-600:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=_ssh_password(), timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput | tail -5')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    verify = r'''
import os, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from accounting.models import Package
from accounting.permissions import attach_public_feature_lines
from django.core.cache import cache
from urllib.request import urlopen
cache.clear()
pkgs = list(Package.objects.filter(is_active=True).order_by("sort_order", "id"))
attach_public_feature_lines(pkgs)
for p in pkgs:
    intro = getattr(p, "public_feature_intro", "") or ""
    items = getattr(p, "public_feature_items", []) or []
    print(p.code, "ow", p.overwrite_public_highlights, "keys", len(p.enabled_feature_keys()), "intro", bool(intro), "items", len(items))
    if intro:
        print(" ", intro)
    print(" ", items[:3], "..." if len(items) > 3 else "")
code = urlopen("http://127.0.0.1:3014/", timeout=15).getcode()
print("home", code)
'''
    run(ssh, "cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'\n" + verify + "\nPY")
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
