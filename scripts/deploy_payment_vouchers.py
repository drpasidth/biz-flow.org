#!/usr/bin/env python3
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
    'accounting/models.py',
    'accounting/payment_voucher_views.py',
    'accounting/permissions.py',
    'accounting/urls.py',
    'accounting/ui_i18n.py',
    'accounting/services.py',
    'accounting/migrations/0164_payment_vouchers.py',
    'accounting/migrations/0165_package_payment_vouchers_feature.py',
    'templates/accounting/payment_vouchers.html',
    'templates/accounting/payment_voucher_print.html',
    'templates/accounting/base.html',
]

SYNC = '''
from accounting.models import Tenant, Package
from accounting.permissions import sync_tenant_package_permissions, invalidate_tenant_permissions
for p in Package.objects.filter(code__in=('business','enterprise','corporation')):
    keys = list(p.feature_keys or [])
    changed = False
    for k in ('payment_vouchers', 'petty_cash'):
        if k not in keys:
            keys.append(k)
            changed = True
    if changed:
        p.feature_keys = keys
        p.save(update_fields=['feature_keys'])
        print('updated package', p.code)
for t in Tenant.objects.all():
    sync_tenant_package_permissions(t)
    invalidate_tenant_permissions(t)
    print(t.slug, 'payment_vouchers:', 'payment_vouchers' in t.enabled_feature_keys())
'''


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:220])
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
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0165 --noinput')
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/sync_pv.py', 'w') as fh:
        fh.write(SYNC)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/sync_pv.py')
    run(ssh, f'systemctl restart {SERVICE} && sleep 3 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    smoke = r'''
from django.test import Client
from accounting.models import Tenant
t = Tenant.objects.filter(slug='pasidthdr').first() or Tenant.objects.first()
u = t.user_profiles.select_related('user').first().user
c = Client(); c.force_login(u)
r = c.get(f'/{t.slug}/payment-vouchers/', follow=True)
html = r.content.decode('utf-8', 'replace')
print('status', r.status_code, 'has_page', 'ใบสำคัญจ่าย' in html, 'len', len(r.content))
'''
    sftp = ssh.open_sftp()
    with sftp.file('/tmp/smoke_pv.py', 'w') as fh:
        fh.write(smoke)
    sftp.close()
    run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py shell < /tmp/smoke_pv.py')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
