#!/usr/bin/env python3
"""Upload missing AI Q&A library include that base.html requires (fixes login 500)."""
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
    'templates/accounting/includes/ai_chat_qa_library.html',
]


def run(ssh, cmd, timeout=180):
    print('\n$', cmd[:240])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-2000:])
    if err.strip():
        print('[stderr]', err[-800:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=_ssh_password(), timeout=60)
    run(ssh, f'mkdir -p {REMOTE}/templates/accounting/includes')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'chown -R www-data:www-data {REMOTE}/templates/accounting/includes')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
