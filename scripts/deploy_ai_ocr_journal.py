#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy AI-OCR Journal Entry Draft feature to cloud."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/ai_ocr_views.py',
    'accounting/models.py',
    'accounting/migrations/0170_alter_userprofile_options_and_more.py',
    'accounting/migrations/0171_merge_20260817_1005.py',
    'accounting/migrations/0172_package_ai_ocr_journal_feature.py',
    'accounting/migrations/0173_ai_ocr_saved_document.py',
    'accounting/urls.py',
    'accounting/permissions.py',
    'accounting/ui_i18n.py',
    'accounting/views.py',
    'accounting/payment_voucher_views.py',
    'accounting/templatetags/accounting_extras.py',
    'config/settings.py',
    'templates/accounting/ai_ocr_journal.html',
    'templates/accounting/base.html',
    'templates/accounting/journals.html',
    'templates/accounting/payment_vouchers.html',
    'templates/accounting/purchase_orders.html',
]

SMOKE = r'''
from django.test import Client
from accounting.models import Tenant

t = Tenant.objects.filter(slug="pasidthdr").first() or Tenant.objects.first()
u = t.user_profiles.select_related("user").first().user
c = Client()
c.force_login(u)
slug = t.slug

for name, path in [
    ("ai_ocr_journal", f"/{slug}/ai-ocr/journal/"),
    ("ai_ocr_qr", f"/{slug}/ai-ocr/journal/qr.png"),
    ("journals", f"/{slug}/journals/"),
]:
    r = c.get(path, follow=True)
    html = r.content.decode("utf-8", "replace")
    print(name, "status", r.status_code)
    if name == "ai_ocr_journal":
        print("  ocr_form", "ocrFile" in html or "ai-ocr-form" in html or "AI-OCR" in html)
    if name == "journals":
        print("  ocr_shortcut", "ai-ocr/journal" in html)
'''


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:240])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-2000:])
    if err.strip():
        print('[stderr]', err[-800:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=_ssh_password(), timeout=60)
    parents = sorted({str((Path(REMOTE) / rel).parent).replace('\\', '/') for rel in FILES})
    for parent in parents:
        run(ssh, f'mkdir -p {parent}')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'mkdir -p {REMOTE}/media/ai_ocr && chown www-data:www-data {REMOTE}/media/ai_ocr')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    # Fake duplicate 0170 if already applied on DB schema
    run(
        ssh,
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0170_alter_userprofile_options_and_more --fake 2>&1 || true',
    )
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput | tail -8')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/smoke_ai_ocr.py', 'w') as fh:
        fh.write(SMOKE)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/smoke_ai_ocr.py')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
