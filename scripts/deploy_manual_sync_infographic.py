#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy synced Word manual + updated infographics."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'manual_accounting.html',
    'BizFlow_คู่มือการใช้งาน_ละเอียด.docx',
    'BizFlow_User_Manual_Detailed.docx',
    'assets/BizFlow_คู่มือการใช้งาน_ละเอียด.docx',
    'static/brochure/biz-flow-infographic.html',
    'static/brochure/biz-flow-ai-ocr-infographic.html',
    'static/brochure/biz-flow-function-map.html',
    'static/brochure/biz-flow-brochure.html',
    'templates/accounting/home.html',
]


def run(ssh, cmd, timeout=120):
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
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                print('SKIP missing', rel)
                continue
            print('Upload', rel, local.stat().st_size, 'bytes')
            scp.put(str(local), f'{REMOTE}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput | tail -8', timeout=180)
    run(ssh, f'chown -R www-data:www-data {REMOTE}/staticfiles/brochure')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    for url in [
        'http://127.0.0.1:3014/manual-accounting.html',
        'http://127.0.0.1:3014/manual-accounting.docx',
        'http://127.0.0.1:3014/static/brochure/biz-flow-infographic.html',
        'http://127.0.0.1:3014/static/brochure/biz-flow-ai-ocr-infographic.html',
    ]:
        run(ssh, f'curl -s -o /dev/null -w "%{{http_code}} {url}\\n" {url}')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
