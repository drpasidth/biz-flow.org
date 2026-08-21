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
    'accounting/views.py',
    'accounting/urls.py',
    'accounting/permissions.py',
    'accounting/print_i18n.py',
    'accounting/combined_docs_views.py',
    'accounting/migrations/0160_combined_billing_receipt.py',
    'templates/accounting/sales_receivables.html',
    'templates/accounting/combined_billing_note_print.html',
    'templates/accounting/_combined_billing_note_copy.html',
    'templates/accounting/receipt_print.html',
    'templates/accounting/_receipt_print_copy.html',
]


def run(ssh, cmd, timeout=180):
    print('\n$', cmd[:200])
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
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0160 --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/homelanddwell/sales/receivables/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
