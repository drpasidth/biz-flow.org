#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmds = [
    # Can media files be fetched?
    'curl -sI http://127.0.0.1:3014/media/ecommerce/IOT-dashboard.png | head -20',
    'curl -sI https://biz-flow.org/media/ecommerce/IOT-dashboard.png | head -20',
    # Compare other working sites
    'grep -n "DEBUG\\|MEDIA\\|static(" /var/www/accounting_3/config/urls.py /var/www/accounting_3/config/settings.py 2>/dev/null | head -40',
    'systemctl cat gunicorn-accounting_3.service 2>/dev/null | grep -E "DEBUG|Environment|ExecStart"',
    # error log
    'tail -n 100 /var/www/accounting_ecommerce/logs/gunicorn-error.log 2>&1',
    'tail -n 80 /var/www/accounting_ecommerce/logs/gunicorn-access.log 2>&1 | grep -iE "ecommerce|media|product|POST" | tail -40',
    # client max / DATA
    'grep -n "DATA_UPLOAD\\|FILE_UPLOAD\\|MAX" /var/www/accounting_ecommerce/config/settings.py || true',
    # urls media serving
    'tail -n 30 /var/www/accounting_ecommerce/config/urls.py',
    'python3 -c "import django; from django.conf.urls.static import static; import inspect; print(inspect.getsource(static))" 2>&1 | head -30',
]
for c in cmds:
    print('\n====', c[:100])
    _, o, e = ssh.exec_command(c, timeout=45)
    print(o.read().decode('utf-8', 'replace')[-3500:])
    err = e.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err[-1000:])
ssh.close()
