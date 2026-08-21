import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmds = [
    r'''cd /var/www/accounting_ecommerce && ./venv/bin/python -c "
from accounting.models import Tenant
print('tenants:', list(Tenant.objects.filter(is_active=True).values_list('slug', flat=True)[:20]))
"''',
    'grep -n "path(\'online/" /var/www/accounting_ecommerce/accounting/urls.py | head',
    'curl -sI http://127.0.0.1:3014/homelanddwell/online/ 2>&1 | head -20',
    'curl -sI https://biz-flow.org/homelanddwell/online/ 2>&1 | head -20',
    # try first tenant if homelanddwell missing
    r'''SLUG=$(cd /var/www/accounting_ecommerce && ./venv/bin/python -c "from accounting.models import Tenant; t=Tenant.objects.filter(is_active=True).first(); print(t.slug if t else '')"); echo SLUG=$SLUG; curl -sI "http://127.0.0.1:3014/$SLUG/online/" | head -20; echo ----; curl -sI "https://biz-flow.org/$SLUG/online/" | head -20''',
]
for c in cmds:
    print('====')
    _, o, e = ssh.exec_command(c, timeout=60)
    print(o.read().decode('utf-8', 'replace'))
    err = e.read().decode('utf-8', 'replace')
    if err.strip():
        print('[stderr]', err[-1500:])
ssh.close()
