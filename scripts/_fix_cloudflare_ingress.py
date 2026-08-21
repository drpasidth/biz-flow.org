import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko
import time

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()

CONFIG = '''tunnel: 0bf0da49-1981-4c4c-8845-b6a5656e72ea
credentials-file: /root/.cloudflared/0bf0da49-1981-4c4c-8845-b6a5656e72ea.json
ingress:
  - hostname: biz-flow.org
    service: http://127.0.0.1:3014
  - hostname: www.biz-flow.org
    service: http://127.0.0.1:3014
  - hostname: production-flow.org
    service: http://127.0.0.1:8129
  - hostname: one.biz-flow.org
    service: http://127.0.0.1:8125
  - hostname: bsc.biz-flow.org
    service: http://127.0.0.1:3005
  - hostname: pse.biz-flow.org
    service: http://127.0.0.1:3333
  - hostname: si.biz-flow.org
    service: http://127.0.0.1:3456
  - service: http_status:404
'''

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)

# backup + write
_, o, e = ssh.exec_command(
    'cp -a /etc/cloudflared/config.yml /etc/cloudflared/config.yml.bak.$(date +%Y%m%d%H%M%S)'
)
o.channel.recv_exit_status()

sftp = ssh.open_sftp()
with sftp.file('/etc/cloudflared/config.yml', 'w') as f:
    f.write(CONFIG)
sftp.close()

cmds = [
    'cloudflared tunnel --config /etc/cloudflared/config.yml ingress validate',
    'systemctl restart cloudflared.service',
]
for c in cmds:
    print('$', c)
    _, o, e = ssh.exec_command(c, timeout=30)
    code = o.channel.recv_exit_status()
    print(o.read().decode('utf-8', 'replace'))
    err = e.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err)
    print('[exit]', code)

time.sleep(2)
_, o, e = ssh.exec_command('systemctl is-active cloudflared.service; cat /etc/cloudflared/config.yml; journalctl -u cloudflared.service -n 15 --no-pager')
o.channel.recv_exit_status()
print(o.read().decode('utf-8', 'replace'))
print(e.read().decode('utf-8', 'replace'))

# Also ensure Cloudflare DNS CNAMEs exist reminder via tunnel route list if possible
_, o, e = ssh.exec_command('cloudflared tunnel route dns --help 2>&1 | head -5; cloudflared tunnel info 0bf0da49-1981-4c4c-8845-b6a5656e72ea 2>&1 | head -40')
o.channel.recv_exit_status()
print(o.read().decode('utf-8', 'replace'))
print(e.read().decode('utf-8', 'replace'))

ssh.close()
print('DONE')
