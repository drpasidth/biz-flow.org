import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmd = r"""
cd /var/www/accounting_3
./venv/bin/python manage.py showmigrations accounting | tail -n 15
./venv/bin/python - <<'PY'
from accounting.models import Warehouse, StockBalance
print('warehouses', Warehouse.objects.count())
print('balances', StockBalance.objects.count())
print('sample', list(Warehouse.objects.values_list('code', 'name', 'is_default')[:5]))
PY
"""
stdin, stdout, stderr = ssh.exec_command(cmd, timeout=90)
print(stdout.read().decode('utf-8', 'replace'))
print(stderr.read().decode('utf-8', 'replace'))

sftp = ssh.open_sftp()
sftp.put(r'E:/accounting_2/accounting/views.py', '/var/www/accounting_3/accounting/views.py')
sftp.close()
stdin, stdout, stderr = ssh.exec_command(
    'systemctl restart gunicorn-accounting_3.service && systemctl is-active gunicorn-accounting_3.service'
)
print('service:', stdout.read().decode().strip())
ssh.close()
