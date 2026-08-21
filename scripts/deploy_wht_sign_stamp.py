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
    'accounting/forms.py',
    'accounting/views.py',
    'accounting/exports.py',
    'accounting/migrations/0100_wht_certificate_sign_stamp.py',
    'templates/accounting/withholding_tax_certificate_form.html',
    'templates/accounting/withholding_tax_certificate_print.html',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(host, username=user, password=password, timeout=30)
sftp = ssh.open_sftp()
for rel in files:
    local = local_root / rel
    remote = f'{remote_root}/{rel}'
    print(f'upload {rel} ({local.stat().st_size})')
    sftp.put(str(local), remote)
sftp.close()

cmds = [
    'cd /var/www/accounting_3 && ./venv/bin/python manage.py migrate accounting 0100 --noinput',
    'systemctl restart gunicorn-accounting_3.service && sleep 1 && systemctl is-active gunicorn-accounting_3.service',
    'grep -n "show_signature" /var/www/accounting_3/accounting/models.py | head -5',
    'grep -n "_wht_paste_image\\|show_signature\\|stamp_pos" /var/www/accounting_3/accounting/exports.py | head -15',
    'grep -n "ลงลายเซ็นอิเล็กทรอนิกส์" /var/www/accounting_3/templates/accounting/withholding_tax_certificate_form.html',
]
for cmd in cmds:
    print('===', cmd[:90])
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=120)
    print(stdout.read().decode(errors='replace'))
    err = stderr.read().decode(errors='replace')
    if err.strip():
        print('ERR:', err)

ssh.close()
print('DONE')
