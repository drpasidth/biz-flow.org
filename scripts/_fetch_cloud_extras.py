#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko
from scp import SCPClient
from pathlib import Path

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=60)
out = Path(r'E:\accounting_2-pos\scripts\_cloud_tmp')
out.mkdir(exist_ok=True)
with SCPClient(ssh.get_transport()) as scp:
    scp.get('/var/www/accounting_ecommerce/accounting/templatetags/accounting_extras.py', str(out / 'accounting_extras.py'))
    # also get a backup of current remote ui_i18n before we broke it? too late
_, o, e = ssh.exec_command(
    "grep -n \"nav_icon\\|nav_label\\|ui_t\\|translate_phrase\" "
    "/var/www/accounting_ecommerce/accounting/templatetags/accounting_extras.py | head -40"
)
print(o.read().decode())
print(e.read().decode())
ssh.close()
print('saved to', out)
