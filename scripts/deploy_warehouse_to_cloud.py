import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko
from pathlib import Path

host = '178.128.92.242'
user = 'root'
password=_ssh_password()
remote_root = '/var/www/accounting_3'
local_root = Path(r'E:/accounting_2')

files = [
    'accounting/models.py',
    'accounting/warehouse_stock.py',
    'accounting/cost_accounting.py',
    'accounting/cost_views.py',
    'accounting/views.py',
    'accounting/admin.py',
    'accounting/ui_i18n.py',
    'accounting/migrations/0096_warehouse_stock_balance.py',
    'templates/accounting/company_settings.html',
    'templates/accounting/stock_issue_receive.html',
    'templates/accounting/inventory.html',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(host, username=user, password=password, timeout=30)
sftp = ssh.open_sftp()

for rel in files:
    local = local_root / rel
    remote = f'{remote_root}/{rel.replace(chr(92), "/")}'
    print(f'upload {rel} ({local.stat().st_size})')
    sftp.put(str(local), remote)

cmds = [
    f'cd {remote_root} && ./venv/bin/python manage.py migrate accounting 0096 --noinput',
    'systemctl restart gunicorn-accounting_3.service',
    'systemctl is-active gunicorn-accounting_3.service',
]
# try common venv paths
migrate_cmd = (
    f'cd {remote_root} && '
    f'(test -x venv/bin/python && venv/bin/python manage.py migrate accounting 0096 --noinput || '
    f'test -x .venv/bin/python && .venv/bin/python manage.py migrate accounting 0096 --noinput || '
    f'python3 manage.py migrate accounting 0096 --noinput)'
)
stdin, stdout, stderr = ssh.exec_command(migrate_cmd, timeout=120)
print('migrate out:', stdout.read().decode('utf-8', 'replace'))
print('migrate err:', stderr.read().decode('utf-8', 'replace'))

stdin, stdout, stderr = ssh.exec_command(
    'systemctl restart gunicorn-accounting_3.service && systemctl is-active gunicorn-accounting_3.service'
)
print('service:', stdout.read().decode().strip(), stderr.read().decode().strip())

sftp.close()
ssh.close()
print('done')
