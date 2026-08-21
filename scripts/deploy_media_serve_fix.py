#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy media-serving fix + bump gunicorn upload timeout."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(__file__).resolve().parent.parent
SERVICE = 'gunicorn-accounting_ecommerce.service'

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)

with SCPClient(ssh.get_transport()) as scp:
    scp.put(str(LOCAL / 'config/urls.py'), f'{REMOTE}/config/urls.py')
    print('Uploaded config/urls.py')

# Increase timeout for large image uploads (was hitting WORKER TIMEOUT)
unit = f'''[Unit]
Description=Accounting Ecommerce (E-Shop)
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory={REMOTE}/
Environment="PATH={REMOTE}/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/bin"
Environment="DJANGO_DEBUG=False"
ExecStart={REMOTE}/venv/bin/python3 -m gunicorn --workers 3 --bind 0.0.0.0:3014 --timeout 180 --access-logfile {REMOTE}/logs/gunicorn-access.log --error-logfile {REMOTE}/logs/gunicorn-error.log config.wsgi:application
ExecReload=/bin/kill -s HUP $MAINPID
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
'''
sftp = ssh.open_sftp()
with sftp.file(f'/etc/systemd/system/{SERVICE}', 'w') as f:
    f.write(unit)
sftp.close()
print('Updated systemd unit (timeout=180)')

cmds = [
    'systemctl daemon-reload',
    f'systemctl restart {SERVICE}',
    f'systemctl is-active {SERVICE}',
    'curl -sI http://127.0.0.1:3014/media/ecommerce/IOT-dashboard.png | head -15',
    'curl -sI https://biz-flow.org/media/ecommerce/psevolution.png | head -15',
    'curl -sI https://biz-flow.org/media/ecommerce/PSLogo2_koNUTcU.jpg | head -15',
]
for c in cmds:
    print('\n$', c)
    _, o, e = ssh.exec_command(c, timeout=45)
    print(o.read().decode('utf-8', 'replace'))
    err = e.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err)

ssh.close()
print('DONE')
