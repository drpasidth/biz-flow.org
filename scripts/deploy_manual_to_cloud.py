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
    ('manual_accounting.html', 'manual_accounting.html'),
    ('media/chart_of_accounts/standard_thai_account.xlsx', 'media/chart_of_accounts/standard_thai_account.xlsx'),
    ('media/chart_of_accounts/standard_thai_account.csv', 'media/chart_of_accounts/standard_thai_account.csv'),
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(host, username=user, password=password, timeout=30)
sftp = ssh.open_sftp()

stdin, stdout, stderr = ssh.exec_command(f'mkdir -p {remote_root}/media/chart_of_accounts')
stdout.channel.recv_exit_status()

for rel_local, rel_remote in files:
    local = local_root / rel_local
    remote = f'{remote_root}/{rel_remote}'
    print(f'upload {local} -> {remote} ({local.stat().st_size} bytes)')
    sftp.put(str(local), remote)

cmd = (
    f"grep -n 'พร้อมบัญชีคุม' {remote_root}/manual_accounting.html | head -n 5; "
    f"wc -l {remote_root}/manual_accounting.html; "
    f"ls -la {remote_root}/media/chart_of_accounts/standard_thai_account.*"
)
stdin, stdout, stderr = ssh.exec_command(cmd)
print(stdout.read().decode('utf-8', 'replace'))
err = stderr.read().decode('utf-8', 'replace')
if err.strip():
    print('stderr:', err)

stdin, stdout, stderr = ssh.exec_command(
    'systemctl restart gunicorn-accounting_3.service && systemctl is-active gunicorn-accounting_3.service'
)
print('service:', stdout.read().decode().strip(), stderr.read().decode().strip())

sftp.close()
ssh.close()
print('done')
