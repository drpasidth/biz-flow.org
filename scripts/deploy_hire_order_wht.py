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
    'accounting/views.py',
    'accounting/migrations/0099_purchase_doc_kind_withholding.py',
    'templates/accounting/purchases.html',
    'templates/accounting/edit_purchase.html',
    'templates/accounting/print_purchase.html',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(host, username=user, password=password, timeout=30)
sftp = ssh.open_sftp()
for rel in files:
    local = local_root / rel
    remote = f'{remote_root}/{rel}'
    print(f'upload {rel} ({local.stat().st_size} bytes)')
    sftp.put(str(local), remote)
sftp.close()

cmds = [
    'cd /var/www/accounting_3 && ./venv/bin/python manage.py migrate accounting 0099 --noinput',
    'systemctl restart gunicorn-accounting_3.service && sleep 1 && systemctl is-active gunicorn-accounting_3.service',
    'grep -n "doc_kind" /var/www/accounting_3/accounting/models.py | head -5',
    'grep -n "purchaseWhtSection" /var/www/accounting_3/templates/accounting/purchases.html | head -3',
    'grep -n "wht_payable" /var/www/accounting_3/accounting/views.py | head -8',
    'grep -n "def _purchase_wht_amount" /var/www/accounting_3/accounting/views.py',
]
for cmd in cmds:
    print('===', cmd)
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=120)
    print(stdout.read().decode())
    err = stderr.read().decode()
    if err.strip():
        print('ERR:', err)

ssh.close()
print('DONE')
