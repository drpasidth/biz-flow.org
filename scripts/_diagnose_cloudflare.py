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
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

cmds = [
    'systemctl is-active cloudflared cloudflared.service 2>/dev/null; systemctl list-units --type=service --all | grep -i cloud || true',
    'ls -la /etc/cloudflared/ 2>/dev/null; ls -la ~/.cloudflared/ 2>/dev/null; ls /etc/systemd/system/*cloud* 2>/dev/null',
    'find /etc /root /home /var/www -name "config.yml" 2>/dev/null | head -20',
    'journalctl -u cloudflared -n 80 --no-pager 2>/dev/null || journalctl -u cloudflared.service -n 80 --no-pager 2>/dev/null || true',
    'ss -tlnp | grep 3014 || true',
    'curl -sI http://127.0.0.1:3014/ | head -n 20',
    'curl -sI -H "Host: biz-flow.org" http://127.0.0.1:3014/ | head -n 25',
    'grep -n "ALLOWED_HOSTS\\|CSRF_TRUSTED\\|SECURE_PROXY\\|SITE_URL\\|DEBUG" /var/www/accounting_ecommerce/config/settings.py | head -40',
]

for c in cmds:
    print('\n====', c[:90])
    _, o, e = ssh.exec_command(c, timeout=60)
    out = o.read().decode('utf-8', 'replace')
    err = e.read().decode('utf-8', 'replace')
    try:
        print(out[:5000] if out else '')
        if err.strip():
            print('[stderr]', err[:1500])
    except UnicodeEncodeError:
        print(out.encode('ascii', 'replace').decode()[:5000])

ssh.close()
