#!/usr/bin/env python3
"""Deploy POS 80mm abbreviated tax-invoice print font settings."""
import sys as _sys
from pathlib import Path as _Path

_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402

import paramiko
from pathlib import Path
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'accounting/models.py',
    'accounting/forms.py',
    'accounting/views.py',
    'accounting/migrations/0203_ai_chat_qa_library.py',
    'accounting/migrations/0204_companysetting_pos_print_font.py',
    'templates/accounting/company_settings.html',
    'templates/accounting/abb_tax_invoice_print.html',
]


def run(ssh, cmd, timeout=180):
    print('\n$', cmd[:240])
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
    run(ssh, f'mkdir -p {REMOTE}/accounting/migrations {REMOTE}/templates/accounting')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    run(ssh, f'grep -n "pos-ink\\|pos_print_font_size\\|ม้วน 80" {REMOTE}/templates/accounting/abb_tax_invoice_print.html {REMOTE}/templates/accounting/company_settings.html | head -20')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
