import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko
from pathlib import Path

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)
sftp = ssh.open_sftp()
root = Path(r'E:/accounting_2')
remote = '/var/www/accounting_3'
for rel in ['accounting/views.py', 'templates/accounting/tax_reports.html']:
    sftp.put(str(root / rel), f'{remote}/{rel}')
    print('uploaded', rel)
stdin, stdout, stderr = ssh.exec_command(
    'systemctl restart gunicorn-accounting_3.service; '
    'systemctl is-active gunicorn-accounting_3.service; '
    f'grep -n "_user_can_edit_vat_pdf_layout\\|user.is_superuser" {remote}/accounting/views.py {remote}/templates/accounting/tax_reports.html'
)
print(stdout.read().decode())
print(stderr.read().decode())
sftp.close()
ssh.close()
