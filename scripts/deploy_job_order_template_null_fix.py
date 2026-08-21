#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Fix VariableDoesNotExist crash from `default:` args that touch nullable relations."""
from pathlib import Path
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'templates/accounting/payroll.html',
    'templates/accounting/sales.html',
    'templates/accounting/purchases.html',
    'templates/accounting/purchase_orders.html',
    'templates/accounting/edit_purchase.html',
    'templates/accounting/payments.html',
    'templates/accounting/job_orders.html',
    'templates/accounting/job_order_detail.html',
    'templates/accounting/job_cost_report.html',
    'templates/accounting/overhead_allocate.html',
    'templates/accounting/edit_receipt.html',
]

SMOKE = r'''
from django.test import Client
from accounting.models import Tenant
t = Tenant.objects.filter(slug="pasidthdr").first() or Tenant.objects.first()
u = t.user_profiles.select_related("user").first().user
c = Client(); c.force_login(u)
for path in ["payroll/", "sales/", "purchases/", "purchase-orders/", "payments/",
             "job-orders/", "job-cost-report/", "payment-vouchers/"]:
    r = c.get(f"/{t.slug}/{path}", follow=True)
    print(path, r.status_code)
'''


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-2500:])
    if err.strip():
        print('[stderr]', err[-1500:])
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
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/smoke_job_templates.py', 'w') as fh:
        fh.write(SMOKE)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/smoke_job_templates.py')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
