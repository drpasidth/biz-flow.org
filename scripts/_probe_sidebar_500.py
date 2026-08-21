#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=60)

cmds = [
    'curl -s -o /tmp/out.html -w "%{http_code}" http://127.0.0.1:3014/; echo',
    'python3 - <<"PY"\nfrom pathlib import Path\np=Path("/tmp/out.html")\nt=p.read_text(errors="replace")\nprint(t[:1200])\nPY',
    'cd /var/www/accounting_ecommerce && ./venv/bin/python - <<"PY"\nfrom accounting.ui_i18n import MESSAGES, translate\nprint("ok", len(MESSAGES))\nprint(translate("nav.caption.home", "th"))\nPY',
    'cd /var/www/accounting_ecommerce && ./venv/bin/python manage.py check 2>&1 | tail -30',
]

for cmd in cmds:
    print('\n===', cmd[:80])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=90)
    code = stdout.channel.recv_exit_status()
    print(stdout.read().decode('utf-8', 'replace')[-2500:])
    err = stderr.read().decode('utf-8', 'replace')
    if err.strip():
        print('ERR', err[-1200:])
    print('exit', code)

ssh.close()
