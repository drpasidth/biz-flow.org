#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy 15-minute idle session timeout."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'config/settings.py',
    'config/urls.py',
    'accounting/middleware.py',
    'accounting/views.py',
    'templates/accounting/base.html',
    'templates/accounting/login.html',
    'templates/accounting/packages.html',
    'templates/accounting/tenants.html',
    'templates/accounting/package_applicants.html',
    'templates/accounting/package_applicant_detail.html',
    'templates/accounting/package_payments_admin.html',
    'templates/accounting/contact_messages_admin.html',
    'templates/accounting/partials/idle_session.html',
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
    run(ssh, f'mkdir -p {REMOTE}/templates/accounting/partials')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    verify = r'''
import os, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.conf import settings
from django.urls import reverse
from urllib.request import urlopen
from urllib.error import HTTPError
print("idle", settings.SESSION_IDLE_SECONDS, "cookie_age", settings.SESSION_COOKIE_AGE)
print("keep-alive", reverse("session_keep_alive"))
print("login", urlopen("http://127.0.0.1:3014/login/", timeout=15).getcode())
try:
    print("keep-alive-anon", urlopen("http://127.0.0.1:3014/session/keep-alive/", timeout=15).getcode())
except HTTPError as e:
    print("keep-alive-anon", e.code)
'''
    run(ssh, "cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'\n" + verify + "\nPY")
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
