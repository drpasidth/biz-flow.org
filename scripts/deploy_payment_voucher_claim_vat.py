#!/usr/bin/env python3
"""Deploy payment voucher claim_vat checkbox for non-deductible input VAT."""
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
FILES = [
    'accounting/models.py',
    'accounting/payment_voucher_views.py',
    'accounting/views.py',
    'accounting/migrations/0193_payment_voucher_claim_vat.py',
    'templates/accounting/payment_vouchers.html',
]


def run(ssh, cmd, timeout=120):
    print('\n$', cmd[:200])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1200:])
    if err.strip():
        print('[stderr]', err[-400:])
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
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
