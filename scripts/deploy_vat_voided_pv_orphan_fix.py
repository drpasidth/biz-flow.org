#!/usr/bin/env python3
"""Deploy VAT report fix: suppress voided payment-voucher journals from orphan VAT."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = ['accounting/views.py']


def run(ssh, cmd, timeout=120):
    print('\n$', cmd[:200])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1500:])
    if err.strip():
        print('[stderr]', err[-500:])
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
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    # verify JV00384 no longer in Feb VAT
    verify = r'''cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from decimal import Decimal
from accounting.models import Tenant
from accounting.views import build_monthly_vat_report
tenant = Tenant.objects.get(slug='pasidthdr')
rep = build_monthly_vat_report(tenant, '2026-02')
hits = [r for r in rep['purchase_vat_rows'] if 'JV00384' in str(r.get('doc_no','')) or (str(r.get('doc_no','')) in ('PV00035','') and Decimal(str(r.get('vat') or 0))==Decimal('86.22') and r.get('doc_kind')=='journal')]
print('purchase_vat_total', rep['purchase_vat_total'])
print('JV00384 orphan rows', len([r for r in rep['purchase_vat_rows'] if r.get('doc_no')=='JV00384']))
for r in rep['purchase_vat_rows']:
    if Decimal(str(r.get('vat') or 0)) == Decimal('86.22'):
        print('86.22', r['doc_no'], r.get('doc_kind'), r.get('status'), r.get('party_name','')[:40])
PY'''
    run(ssh, verify, timeout=120)
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
