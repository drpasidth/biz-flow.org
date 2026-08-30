import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmd = r'''
cd /var/www/accounting_3
PY=/var/www/accounting_3/venv/bin/python
"$PY" manage.py showmigrations accounting | tail -20
"$PY" -c "
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
django.setup()
from django.db import connection
with connection.cursor() as c:
    c.execute(\"\"\"SELECT column_name FROM information_schema.columns WHERE table_name='accounting_electricitybill' ORDER BY 1\"\"\")
    cols=[r[0] for r in c.fetchall()]
    print('COLS', cols)
    print('has peak_demand', 'peak_demand' in cols)
    print('has peak_demand_charge', 'peak_demand_charge' in cols)
"
"$PY" manage.py makemigrations accounting --dry-run
grep -n peak_demand accounting/models.py | head
ls -la accounting/migrations/0097*
'''
stdin, stdout, stderr = ssh.exec_command(cmd)
print(stdout.read().decode())
print('ERR:', stderr.read().decode())
ssh.close()
