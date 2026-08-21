#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
from pathlib import Path
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'accounting/migrations/0177_force_auditor_pack_on_business.py',
    'accounting/package_views.py',
    'accounting/permissions.py',
]


def run(ssh, cmd, timeout=180):
    print('\n$', cmd[:200])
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
    ssh.connect(HOST, username='root', password=_ssh_password(), timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    verify = r'''
import os, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from accounting.models import Package
from django.core.cache import cache
cache.clear()
for code in ("business", "enterprise", "corporation"):
    p = Package.objects.filter(code=code).first()
    if not p:
        print(code, "MISSING")
        continue
    keys = p.feature_keys or []
    print(code, "auditor_pack", "auditor_pack" in keys, "ai_ocr_journal", "ai_ocr_journal" in keys)
'''
    run(ssh, "cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'\n" + verify + "\nPY")
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
