#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy HTML + Word manuals to cloud ecommerce app."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'manual_accounting.html',
    'BizFlow_User_Manual_Detailed.docx',
    'BizFlow_คู่มือการใช้งาน_ละเอียด.docx',
    'static/brochure/biz-flow-infographic.html',
    'accounting/views.py',
    'accounting/urls.py',
    'accounting/permissions.py',
    'accounting/middleware.py',
    'templates/accounting/base.html',
]


def run(ssh, cmd, timeout=120):
    print(f'\n$ {cmd[:160]}')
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
    print(f'Connecting {HOST}...')
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)
    run(ssh, f'mkdir -p {REMOTE}/static/brochure {REMOTE}/assets')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                print('SKIP missing', rel)
                continue
            remote = f'{REMOTE}/{rel.replace(chr(92), "/")}'
            print('Upload', rel, f'({local.stat().st_size} bytes)')
            scp.put(str(local), remote)
    run(ssh, f'chown -R www-data:www-data {REMOTE}/manual_accounting.html {REMOTE}/BizFlow_User_Manual_Detailed.docx {REMOTE}/accounting {REMOTE}/templates {REMOTE}/static')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput', timeout=180)
    run(ssh, f'chown -R www-data:www-data {REMOTE}/staticfiles')
    run(ssh, f'systemctl restart {SERVICE} && systemctl is-active {SERVICE}')
    run(ssh, 'sleep 2; curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/')
    run(ssh, 'curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/manual-accounting.html')
    run(ssh, 'curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/manual-accounting.docx')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
