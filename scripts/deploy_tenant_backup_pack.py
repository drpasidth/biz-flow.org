#!/usr/bin/env python3
"""Deploy Tenant backup pack (ZIP + schedule + backup log + SLA/DPA) to cloud."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\biz-flow')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/models.py',
    'accounting/tenant_backup_pack.py',
    'accounting/tenant_backup_views.py',
    'accounting/tenant_sql_backup.py',
    'accounting/activity_log.py',
    'accounting/admin.py',
    'accounting/consent.py',
    'accounting/legal_views.py',
    'accounting/middleware.py',
    'accounting/permissions.py',
    'accounting/sidebar_menu.py',
    'accounting/ui_i18n.py',
    'accounting/urls.py',
    'accounting/migrations/0220_tenant_backup_pack.py',
    'accounting/management/commands/run_scheduled_tenant_backups.py',
    'config/urls.py',
    'templates/accounting/tenant_backup.html',
    'templates/accounting/tenant_backup_evidence.html',
    'templates/accounting/legal_sla.html',
    'templates/accounting/legal_dpa.html',
    'templates/accounting/legal_terms_body.html',
    'templates/accounting/company_settings.html',
    'templates/accounting/base.html',
    'templates/accounting/home.html',
]


def run(ssh, cmd, timeout=180):
    print(f'\n$ {cmd[:160]}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', errors='replace')
    err = stderr.read().decode('utf-8', errors='replace')
    if out.strip():
        print(out.rstrip())
    if err.strip():
        print('STDERR:', err.rstrip())
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=ssh_password(), timeout=60)
    try:
        with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
            for rel in FILES:
                local = LOCAL / rel.replace('/', '\\')
                if not local.exists():
                    raise SystemExit(f'Missing local file: {local}')
                scp.put(str(local), f'{REMOTE}/{rel}')
        run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
        run(ssh, f'mkdir -p {REMOTE}/media/tenant_backups && chown www-data:www-data {REMOTE}/media/tenant_backups')
        code = run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput')
        if code != 0:
            raise SystemExit(code)
        code = run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
        if code != 0:
            raise SystemExit(code)
        # Ensure cron for scheduled backups (idempotent)
        cron_line = (
            f'*/10 * * * * cd {REMOTE} && ./venv/bin/python manage.py '
            f'run_scheduled_tenant_backups >> /var/log/tenant_backup_cron.log 2>&1'
        )
        run(
            ssh,
            "bash -lc "
            + repr(
                f'(crontab -l 2>/dev/null | grep -v run_scheduled_tenant_backups; echo "{cron_line}") | crontab -'
            ),
        )
        run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
        code = run(ssh, 'curl -s -o /dev/null -w "%{http_code}" http://127.0.0.1:3014/')
        print(f'\nHTTP :3014 => exit={code}')
    finally:
        ssh.close()


if __name__ == '__main__':
    main()
