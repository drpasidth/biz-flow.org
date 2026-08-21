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
    'accounting/cost_accounting.py',
    'accounting/payment_voucher_views.py',
    'accounting/cost_views.py',
    'accounting/migrations/0169_payment_voucher_job_order.py',
    'templates/accounting/payment_vouchers.html',
    'templates/accounting/payment_voucher_print.html',
    'templates/accounting/job_order_detail.html',
]

SMOKE = r'''
from django.test import Client
from accounting.models import Tenant, PaymentVoucher
t = Tenant.objects.filter(slug="pasidthdr").first() or Tenant.objects.first()
u = t.user_profiles.select_related("user").first().user
c = Client(); c.force_login(u)
r = c.get(f"/{t.slug}/payment-vouchers/", follow=True)
html = r.content.decode("utf-8", "replace")
print("status", r.status_code)
print("job_select", "เชื่อมใบสั่งงาน" in html and "job_order_id" in html)
print("has_field", hasattr(PaymentVoucher, "job_order_id") or any(f.name=="job_order" for f in PaymentVoucher._meta.get_fields()))
'''


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1800:])
    if err.strip():
        print('[stderr]', err[-400:])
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
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0169 --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/smoke_pv_job.py', 'w') as fh:
        fh.write(SMOKE)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/smoke_pv_job.py')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
