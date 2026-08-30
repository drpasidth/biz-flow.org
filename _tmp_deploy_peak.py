import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmd = r'''
set -e
ls -la /var/www/accounting_3/venv/bin/python /var/www/accounting_3/.venv/bin/python /usr/bin/python3 2>&1 || true
systemctl cat gunicorn-accounting_3.service | sed -n '1,60p'
PY=""
if [ -x /var/www/accounting_3/venv/bin/python ]; then PY=/var/www/accounting_3/venv/bin/python
elif [ -x /var/www/accounting_3/.venv/bin/python ]; then PY=/var/www/accounting_3/.venv/bin/python
else PY=$(command -v python3)
fi
echo "USING_PY=$PY"
cd /var/www/accounting_3
"$PY" manage.py migrate accounting 0097 --noinput
systemctl restart gunicorn-accounting_3.service
systemctl is-active gunicorn-accounting_3.service
'''
stdin, stdout, stderr = ssh.exec_command(cmd)
print(stdout.read().decode())
print(stderr.read().decode())
ssh.close()
