import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)

cmds = [
    # try to create/fix DNS routes for apex + www to this tunnel
    'cloudflared tunnel route dns 0bf0da49-1981-4c4c-8845-b6a5656e72ea biz-flow.org 2>&1',
    'cloudflared tunnel route dns 0bf0da49-1981-4c4c-8845-b6a5656e72ea www.biz-flow.org 2>&1',
    'cloudflared tunnel route ip show 2>&1 | head -20',
    'ls -la /root/.cloudflared/ /etc/cloudflared/ 2>&1',
    # recent request errors after restart
    'journalctl -u cloudflared.service --since "3 min ago" --no-pager | grep -iE "ERR|error|request|3014|biz-flow" | tail -40',
]
for c in cmds:
    print('====', c)
    _, o, e = ssh.exec_command(c, timeout=45)
    print(o.read().decode('utf-8', 'replace'))
    err = e.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err)
    print('[exit]', o.channel.recv_exit_status())

ssh.close()
