import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import json
import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_3'
GLOBAL_KEY = '_global'

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)
sftp = ssh.open_sftp()

# Find psevolution tenant id
cmd = f'''
cd {REMOTE}
/var/www/accounting_3/venv/bin/python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
django.setup()
from accounting.models import Tenant
for t in Tenant.objects.all().order_by('id'):
    print(t.id, t.slug, getattr(t,'name',''))
"
'''
stdin, stdout, stderr = ssh.exec_command(cmd)
print('TENANTS:')
print(stdout.read().decode())
print(stderr.read().decode())

# Read current config and any backups / history
cfg_path = f'{REMOTE}/vat_form_layouts.json'
try:
    with sftp.open(cfg_path, 'r') as f:
        raw = f.read().decode('utf-8')
    config = json.loads(raw) if raw.strip() else {}
except Exception as e:
    config = {}
    print('config read error', e)

print('CONFIG_KEYS:', list(config.keys()) if isinstance(config, dict) else type(config))
print('HAS_GLOBAL:', GLOBAL_KEY in config if isinstance(config, dict) else False)

# Check git history or backup for old per-tenant config
cmd2 = f'''
cd {REMOTE}
ls -la vat_form_layouts.json vat_form_layouts.json.bak* 2>&1 | head
# try recover old tenant layouts from git if tracked
git log --oneline -- vat_form_layouts.json 2>&1 | head -5
'''
stdin, stdout, stderr = ssh.exec_command(cmd2)
print(stdout.read().decode())
print(stderr.read().decode())

sftp.close()
ssh.close()
