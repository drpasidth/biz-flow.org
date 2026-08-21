#!/usr/bin/env python3
"""Deploy consent scroll-lock fix on home.html."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
REL = 'templates/accounting/home.html'


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=ssh_password(), timeout=30)
    with SCPClient(ssh.get_transport()) as scp:
        scp.put(str(LOCAL / REL), f'{REMOTE}/{REL}')
        print('uploaded', REL)
    _, o, e = ssh.exec_command(
        'systemctl restart gunicorn-accounting_ecommerce.service; '
        'sleep 2; systemctl is-active gunicorn-accounting_ecommerce.service; '
        "curl -s -o /dev/null -w '%{http_code}\\n' "
        "-H 'X-Forwarded-Proto: https' http://127.0.0.1:3014/"
    )
    print(o.read().decode('utf-8', errors='replace'))
    err = e.read().decode('utf-8', errors='replace')
    if err.strip():
        print(err)
    ssh.close()


if __name__ == '__main__':
    main()
