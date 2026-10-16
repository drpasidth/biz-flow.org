#!/usr/bin/env python3
"""Deploy WHT RD Prep .txt address columns fix to Biz-Flow cloud."""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402

from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(__file__).resolve().parent.parent
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'accounting/wht_exports.py',
]


def run(ssh, cmd, timeout=120):
    print('\n$', cmd[:180])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1000:])
    if err.strip():
        print('[stderr]', err[-800:])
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
    run(
        ssh,
        f'cd {REMOTE} && ./venv/bin/python manage.py shell -c "'
        "from types import SimpleNamespace; from datetime import date; from decimal import Decimal; "
        "from accounting.wht_exports import _build_certificate_row; "
        "c=SimpleNamespace(payee_tax_id='3102201279270',payee_branch_code='00000',"
        "payee_name='นายอัษฎง ภูวรักษ์',payment_date=date(2026,9,11),certificate_date=date(2026,9,11),"
        "income_type='other',income_description='ค่าที่ปรึกษา',tax_rate=Decimal('3'),"
        "gross_amount=Decimal('48000'),withheld_amount=Decimal('1440'),payer_condition='withhold',"
        "payee_address='8/242 ซ.พหลโยธิน 54/1 แยก 1 แขวงสายไหม เขตสายไหม กรุงเทพมหานคร',"
        "purchase=None,payment_voucher=None); "
        "from accounting.wht_exports import RD_PREP_PND3_HEADERS, export_rd_prep_pnd3_txt; "
        "r=_build_certificate_row(c,1); "
        "assert r[0]=='00001' and r[2]=='คุณ' and r[10]=='03.00' and len(r)==14; "
        "assert RD_PREP_PND3_HEADERS and RD_PREP_PND3_HEADERS[0]=='ลำดับที่'; "
        "txt=export_rd_prep_pnd3_txt({'pnd3_certificates':[c],'tax_month_value':'2026-09'}).decode('utf-8-sig'); "
        "assert txt.startswith('ลำดับที่|'); "
        "print('ok header+row')"
        '"',
    )
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w "%{http_code}\\n" https://biz-flow.org/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
