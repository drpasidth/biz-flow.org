#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Upload updated HTML + Word manuals to accounting_ecommerce cloud."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(__file__).resolve().parent.parent
SERVICE = 'gunicorn-accounting_ecommerce.service'


def run(ssh, cmd, timeout=120):
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    print(stdout.read().decode('utf-8', 'replace')[-1500:])
    err = stderr.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err[-800:])
    print('[exit]', code)
    return code


def main():
    files = [
        LOCAL / 'manual_accounting.html',
        LOCAL / 'BizFlow_User_Manual_Detailed.docx',
        LOCAL / 'BizFlow_คู่มือการใช้งาน_ละเอียด.docx',
    ]
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for local in files:
            if not local.exists():
                print('SKIP missing', local.name.encode('ascii', 'replace').decode())
                continue
            remote = f'{REMOTE}/{local.name}'
            scp.put(str(local), remote)
            print('uploaded', local.stat().st_size, 'bytes')
    run(ssh, f'chown www-data:www-data {REMOTE}/manual_accounting.html {REMOTE}/BizFlow_*.docx')
    run(ssh, f'systemctl restart {SERVICE} && systemctl is-active {SERVICE}')
    ssh.close()
    print('DONE')


if __name__ == '__main__':
    main()
