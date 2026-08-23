#!/usr/bin/env python3
"""Deploy claim_vat fix: save after pay, orphan exclude, rebalance journals."""
import sys
from pathlib import Path
from textwrap import dedent

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'accounting/payment_voucher_views.py',
    'accounting/views.py',
    'templates/accounting/payment_vouchers.html',
]

REPAIR = dedent('''
import os, django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()
from accounting.models import PaymentVoucher, JournalLine
from accounting.payment_voucher_views import _rebalance_pv_vat_claim_journals
from accounting.views import build_monthly_vat_report

v = PaymentVoucher.objects.filter(voucher_no="PV00044").select_related("tenant").first()
if not v:
    print("PV00044 not found")
else:
    print("before", v.tenant.slug, v.claim_vat, v.vat)
    v.claim_vat = False
    v.save(update_fields=["claim_vat"])
    n = _rebalance_pv_vat_claim_journals(v)
    print("rebalanced", n)
    for s in v.settlements.filter(is_void=False):
        for line in JournalLine.objects.filter(journal_id=s.journal_id).select_related("account"):
            print(line.account.code, line.debit, line.credit)
    report = build_monthly_vat_report(v.tenant, v.vdate.strftime("%Y-%m"))
    hits = [r for r in report["purchase_vat_rows"] if "PV00044" in str(r.get("doc_no", ""))]
    print("pv00044_in_report", hits)
    print("ok")
''')


def run(ssh, cmd, timeout=180):
    print('\n$', cmd[:240])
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
    ssh.connect(HOST, username='root', password=ssh_password(), timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
        repair_path = f'{REMOTE}/_tmp_repair_pv00044.py'
        print('Upload repair script')
        scp.putfo(__import__('io').BytesIO(REPAIR.encode('utf-8')), repair_path)
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python _tmp_repair_pv00044.py')
    run(ssh, f'rm -f {REMOTE}/_tmp_repair_pv00044.py')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
