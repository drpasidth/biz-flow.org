#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy permission-cache freshness fix + sync petty cash permissions."""
from pathlib import Path
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
FILES = [
    'accounting/permissions.py',
]

SYNC_SCRIPT = '''
from django.core.cache import cache
from accounting.models import Tenant
from accounting.permissions import sync_tenant_package_permissions, invalidate_tenant_permissions

for t in Tenant.objects.all():
    sync_tenant_package_permissions(t)
    invalidate_tenant_permissions(t)
    print(t.slug, 'petty_cash:', 'petty_cash' in t.enabled_feature_keys())
'''


def run(ssh, cmd, timeout=240):
    print('\n$', cmd[:200])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1500:])
    if err.strip():
        print('[stderr]', err[-500:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=_ssh_password(), timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/sync_perms.py', 'w') as fh:
        fh.write(SYNC_SCRIPT)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/sync_perms.py')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
