#!/usr/bin/env python3
"""Deploy accounting_2-pos changes to cloud ecommerce."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = 'pS@0922648640Sp'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/models.py',
    'accounting/views.py',
    'accounting/urls.py',
    'accounting/permissions.py',
    'accounting/ui_i18n.py',
    'accounting/exports.py',
    'accounting/warehouse_stock.py',
    'accounting/migrations/0121_purchase_receive_warehouse.py',
    'accounting/migrations/0122_purchase_stock_received.py',
    'accounting/migrations/0123_stockmove_lot_number.py',
    'accounting/migrations/0124_invoice_sale_warehouse.py',
    'accounting/migrations/0125_invoiceitem_warehouse.py',
    'templates/accounting/purchases.html',
    'templates/accounting/purchase_orders.html',
    'templates/accounting/inventory.html',
    'templates/accounting/sales.html',
    'templates/accounting/sales_history.html',
    'templates/accounting/warehouse_issue_print.html',
    'templates/accounting/credit_debit_notes.html',
    'templates/accounting/base.html',
    'accounting/print_i18n.py',
    'config/urls.py',
]


def run(ssh, cmd, timeout=300):
    print(f'\n$ {cmd[:160]}{"..." if len(cmd) > 160 else ""}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-3000:].encode('ascii', 'replace').decode('ascii'))
    if err.strip():
        print('[stderr]', err[-1500:].encode('ascii', 'replace').decode('ascii'))
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f'Connecting {HOST}...')
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

    run(ssh, f'mkdir -p {REMOTE}/accounting/migrations {REMOTE}/templates/accounting {REMOTE}/config')

    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                print('SKIP missing', rel)
                continue
            remote = f'{REMOTE}/{rel.replace(chr(92), "/")}'
            print('Upload', rel)
            scp.put(str(local), remote)

    cmds = [
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput',
        f'chown -R www-data:www-data {REMOTE}/accounting {REMOTE}/templates {REMOTE}/config',
        f'systemctl restart {SERVICE}',
        f'systemctl is-active {SERVICE}',
        'sleep 2; curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/',
    ]
    for c in cmds:
        code = run(ssh, c)
        if code != 0 and ('migrate' in c or 'restart' in c):
            raise SystemExit(code)

    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
