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
    'cat /etc/cloudflared/config.yml',
    'cat /root/.cloudflared/config.yml',
    'cat /etc/systemd/system/cloudflared.service',
    'journalctl -u cloudflared.service -n 60 --no-pager',
    'curl -sI -H "Host: biz-flow.org" http://127.0.0.1:3014/ | head -n 30',
    'curl -sI http://127.0.0.1:3014/tenants/ | head -n 20',
    'sed -n "1,120p" /var/www/accounting_ecommerce/config/settings.py',
]

for c in cmds:
    print('\n====', c[:80])
    _, o, e = ssh.exec_command(c, timeout=25)
    # wait via exit status first
    code = o.channel.recv_exit_status()
    out = o.read().decode('utf-8', 'replace')
    err = e.read().decode('utf-8', 'replace')
    text = (out or '') + (('\n[stderr]\n' + err) if err.strip() else '')
    try:
        print(text[:6000])
    except UnicodeEncodeError:
        print(text.encode('ascii', 'replace').decode()[:6000])
    print('[exit]', code)

ssh.close()
