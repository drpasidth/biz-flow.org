#!/usr/bin/env python3
"""Deploy free-trial vs paid leftover upgrade billing."""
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
    'accounting/package_rules.py',
    'accounting/package_renewal_views.py',
    'accounting/applicant_tracker.py',
    'accounting/ui_phrases_en.py',
    'templates/accounting/package_renew.html',
    'templates/accounting/package_payment.html',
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
    return code, out, err


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=ssh_password(), timeout=60)
    code, out, _ = run(ssh, 'ls -d /var/www/accounting_ecommerce /var/www/accounting-ecommerce 2>/dev/null || true')
    remote = REMOTE
    if '/var/www/accounting-ecommerce' in (out or '') and '/var/www/accounting_ecommerce' not in (out or '').split():
        remote = '/var/www/accounting-ecommerce'
    print('Remote root:', remote)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{remote}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{remote}/{r}" for r in FILES)}')
    run(ssh, f'cd {remote} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
