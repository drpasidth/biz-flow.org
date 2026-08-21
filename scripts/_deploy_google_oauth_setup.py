#!/usr/bin/env python3
import sys
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password
import paramiko
from scp import SCPClient

LOCAL = Path(r'e:\accounting_2-pos')
REMOTE = '/var/www/accounting_ecommerce'
FILES = [
    'accounting/google_oauth.py',
    'accounting/registration_views.py',
    'accounting/views.py',
    'config/urls.py',
    'templates/accounting/google_oauth_callback.html',
    'templates/accounting/home.html',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=ssh_password(), timeout=30)
with SCPClient(ssh.get_transport()) as scp:
    for rel in FILES:
        scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
        print('uploaded', rel)
_, o, e = ssh.exec_command(
    'systemctl restart gunicorn-accounting_ecommerce.service; sleep 2; '
    'systemctl is-active gunicorn-accounting_ecommerce.service; '
    "curl -s -o /dev/null -w 'home:%{http_code}\\n' -H 'X-Forwarded-Proto: https' -H 'Host: biz-flow.org' http://127.0.0.1:3014/; "
    "curl -s -o /dev/null -w 'setup:%{http_code}\\n' -H 'X-Forwarded-Proto: https' -H 'Host: biz-flow.org' http://127.0.0.1:3014/register/google/setup/; "
    "curl -s -H 'X-Forwarded-Proto: https' -H 'Host: biz-flow.org' http://127.0.0.1:3014/register/google/setup/ | tr -d '\\r' | grep -oE 'redirect_uri_mismatch|biz-flow.org/register/google/callback/|207079419082' | head -10"
)
print(o.read().decode('utf-8', errors='replace'))
print(e.read().decode('utf-8', errors='replace'))
ssh.close()
