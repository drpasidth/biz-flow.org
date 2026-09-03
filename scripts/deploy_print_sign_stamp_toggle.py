#!/usr/bin/env python3
"""Deploy print-page signature/stamp toggle buttons."""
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
    'accounting/views.py',
    'accounting/receipt_voucher_views.py',
    'accounting/combined_docs_views.py',
    'templates/accounting/_print_doc_sign_images.html',
    'templates/accounting/_print_sign_stamp_toolbar.html',
    'templates/accounting/_print_sign_stamp_script.html',
    'templates/accounting/_invoice_print_copy.html',
    'templates/accounting/_receipt_print_copy.html',
    'templates/accounting/_quotation_print_copy.html',
    'templates/accounting/_combined_billing_note_copy.html',
    'templates/accounting/_receipt_voucher_print_copy.html',
    'templates/accounting/_legacy_receipt_voucher_print_copy.html',
    'templates/accounting/invoice_print.html',
    'templates/accounting/receipt_print.html',
    'templates/accounting/quotation_print.html',
    'templates/accounting/combined_billing_note_print.html',
    'templates/accounting/receipt_voucher_print.html',
    'templates/accounting/customer_deposit_print.html',
    'templates/accounting/abb_tax_invoice_print.html',
]


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1500:])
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
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
