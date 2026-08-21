#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy mobile QR attachment handoff (journals / PV / petty cash) to cloud."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/services.py',
    'accounting/views.py',
    'accounting/urls.py',
    'accounting/permissions.py',
    'accounting/payment_voucher_views.py',
    'accounting/petty_cash_views.py',
    'config/settings.py',
    'templates/accounting/journals.html',
    'templates/accounting/mobile_attach.html',
    'templates/accounting/payment_vouchers.html',
    'templates/accounting/petty_cash.html',
    'templates/accounting/virtual_journals.html',
    'templates/accounting/includes/mobile_handoff_qr.html',
    'templates/accounting/includes/mobile_file_attach.html',
    'static/accounting/js/mobile_file_attach.js',
]

SMOKE = r'''
from django.test import Client
from django.urls import reverse
from accounting.models import Tenant, Journal

t = Tenant.objects.filter(slug="pasidthdr").first() or Tenant.objects.first()
u = t.user_profiles.select_related("user").first().user
c = Client()
c.force_login(u)
slug = t.slug

checks = []
for name, path in [
    ("journals", f"/{slug}/journals/"),
    ("payment_vouchers", f"/{slug}/payment-vouchers/"),
    ("petty_cash", f"/{slug}/petty-cash/"),
    ("virtual_journals", f"/{slug}/journals/virtual/"),
]:
    r = c.get(path, follow=True)
    html = r.content.decode("utf-8", "replace")
    ok = r.status_code == 200
    checks.append((name, r.status_code, ok))
    print(name, "status", r.status_code)

r = c.get(f"/{slug}/journals/", follow=True)
html = r.content.decode("utf-8", "replace")
print("journals_qr_modal", "attachJournalQrImg" in html or "attachJournalHandoff" in html)
print("journals_mobile_js", "mobile_file_attach.js" in html)

r = c.get(f"/{slug}/payment-vouchers/", follow=True)
html = r.content.decode("utf-8", "replace")
print("pv_edit_qr", "editMobileQrImg" in html or "payment_voucher_edit_qr" in html)
print("pv_attach_modal", "attachVoucherModal" in html and "attachVoucherQrImg" in html)
print("pv_attach_action", "attach_voucher_files" in html)

from accounting.models import PaymentVoucher
pv = PaymentVoucher.objects.filter(tenant=t).exclude(status="void").order_by("-id").first()
if pv:
    r = c.get(f"/{slug}/payment-vouchers/{pv.id}/attach-qr.png")
    print("pv_attach_qr_png", r.status_code, r.get("Content-Type", ""))
else:
    print("pv_attach_qr_png", "skipped_no_voucher")

j = Journal.objects.filter(tenant=t, is_posted=True).order_by("-id").first()
if j:
    r = c.get(f"/{slug}/journals/{j.id}/attach-qr.png")
    print("attach_qr_png", r.status_code, r.get("Content-Type", ""))
    r2 = c.get(f"/{slug}/journals/{j.id}/mobile-attach/")
    html2 = r2.content.decode("utf-8", "replace")
    print("journal_mobile_attach", r2.status_code, "js-attach-camera" in html2)
else:
    print("attach_qr_png", "skipped_no_journal")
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
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput | tail -8')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/smoke_mobile_qr_attach.py', 'w') as fh:
        fh.write(SMOKE)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/smoke_mobile_qr_attach.py')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
