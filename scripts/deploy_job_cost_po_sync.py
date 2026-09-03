#!/usr/bin/env python3
"""Deploy job-cost PO sync fix and backfill linked purchases missing JobCost rows."""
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
    'accounting/cost_accounting.py',
    'accounting/cost_views.py',
    'accounting/views.py',
]

BACKFILL = '''
from accounting.models import Purchase
from accounting.cost_accounting import sync_purchase_job_costs

count = 0
for purchase in Purchase.objects.filter(
    job_order_id__isnull=False,
).exclude(status='voided').select_related('job_order', 'tenant'):
    sync_purchase_job_costs(purchase.tenant, purchase)
    count += 1
    print('synced', purchase.pur_no, '->', purchase.job_order.job_no)
print('TOTAL', count)
'''


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-3000:])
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
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/backfill_job_cost_po.py', 'w') as fh:
        fh.write(BACKFILL)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/backfill_job_cost_po.py')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
