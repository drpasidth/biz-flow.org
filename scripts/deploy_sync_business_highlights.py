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
    'accounting/models.py',
    'accounting/permissions.py',
    'accounting/package_views.py',
    'accounting/migrations/0178_sync_business_package_highlights.py',
    'templates/accounting/home.html',
    'templates/accounting/package_renew.html',
    'manual_accounting.html',
    'static/brochure/biz-flow-brochure.html',
    'static/brochure/biz-flow-infographic.html',
    'static/brochure/biz-flow-ai-ocr-infographic.html',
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
from django.core.cache import cache
cache.clear()
for code in ("business", "enterprise", "corporation"):
    p = Package.objects.get(code=code)
    keys = p.feature_keys or []
    hl = p.display_highlights()
    print(code, "ai", "ai_ocr_journal" in keys, "aud", "auditor_pack" in keys)
    print("  card:", [x for x in hl if "OCR" in x or "ผู้ตรวจ" in x or "Auditor" in x])
'''
    run(ssh, "cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'\n" + verify + "\nPY")
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
