#!/usr/bin/env python3
"""Deploy Revenue Department compliance changes."""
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
    'accounting/views.py',
    'accounting/services.py',
    'accounting/urls.py',
    'accounting/context_processors.py',
    'accounting/audit_trail_views.py',
    'accounting/tax_compliance.py',
    'accounting/rd_compliance.py',
    'accounting/rd_views.py',
    'accounting/migrations/0205_rd_compliance_fields.py',
    'templates/accounting/base.html',
    'templates/accounting/invoice_print.html',
    'templates/accounting/abb_tax_invoice_print.html',
    'templates/accounting/credit_debit_notes.html',
    'templates/accounting/credit_debit_note_print.html',
    'templates/accounting/audit_trail.html',
    'templates/accounting/tax_reports.html',
    'templates/accounting/editor_password.html',
    'templates/accounting/system_flowchart.html',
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
        print('[stderr]', err[-800:])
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
    code = run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
    if code != 0:
        raise SystemExit(code)
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
