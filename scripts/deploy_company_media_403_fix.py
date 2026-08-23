#!/usr/bin/env python3
"""Deploy fix: allow authenticated users to load company logo/signature/stamp media."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
PASSWORD = 'pS@0922648640Sp'
FILES = [
    'config/urls.py',
]


def run(ssh, cmd, timeout=120):
    print('\n$', cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-2000:])
    if err.strip():
        print('[stderr]', err[-600:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=PASSWORD, timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=120) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    verify = r'''
import os, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from django.contrib.auth import get_user_model
from django.test import Client
from accounting.models import CompanySetting
from pathlib import Path
from django.conf import settings

cs = CompanySetting.objects.exclude(logo="").exclude(logo__isnull=True).first()
print("sample logo", cs.logo.name if cs else None, "exists",
      (Path(settings.MEDIA_ROOT) / cs.logo.name).exists() if cs and cs.logo.name else None)
User = get_user_model()
u = User.objects.filter(is_active=True).first()
c = Client()
c.force_login(u)
if cs and cs.logo:
    r = c.get(cs.logo.url)
    print("auth media", r.status_code, r.get("Content-Type", ""))
c2 = Client()
r2 = c2.get(cs.logo.url) if cs and cs.logo else None
print("anon media", getattr(r2, "status_code", None), getattr(r2, "url", None) or "")
'''
    run(ssh, "cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'\n" + verify + "\nPY")
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
