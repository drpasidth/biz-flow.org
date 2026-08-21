import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)
sftp = ssh.open_sftp()
sftp.put(r'E:/accounting_2/accounting/exports.py', '/var/www/accounting_3/accounting/exports.py')
sftp.close()
cmd = (
    "grep -n signature_pos /var/www/accounting_3/accounting/exports.py; "
    "grep -n stamp_pos /var/www/accounting_3/accounting/exports.py; "
    "grep -n WHT_EXPORT_REV /var/www/accounting_3/accounting/exports.py | head -3; "
    "systemctl restart gunicorn-accounting_3.service; sleep 1; "
    "systemctl is-active gunicorn-accounting_3.service"
)
stdin, stdout, stderr = ssh.exec_command(cmd, timeout=60)
print(stdout.read().decode())
print(stderr.read().decode())
ssh.close()
