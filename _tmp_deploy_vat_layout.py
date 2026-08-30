import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import json
import paramiko
from pathlib import Path

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_3'
LOCAL = Path(r'E:/accounting_2')
GLOBAL_KEY = '_global'

files = [
    'accounting/views.py',
    'templates/accounting/tax_reports.html',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)
sftp = ssh.open_sftp()

for rel in files:
    local = LOCAL / rel
    remote = f'{REMOTE}/{rel}'
    sftp.put(str(local), remote)
    print('uploaded', rel)

# Migrate vat_form_layouts.json to global if needed
cfg_path = f'{REMOTE}/vat_form_layouts.json'
try:
    with sftp.open(cfg_path, 'r') as f:
        raw = f.read().decode('utf-8')
    config = json.loads(raw) if raw.strip() else {}
except (IOError, OSError, json.JSONDecodeError):
    config = {}
    print('no existing vat_form_layouts.json or unreadable')

changed = False
if isinstance(config, dict) and config:
    if GLOBAL_KEY in config and isinstance(config[GLOBAL_KEY], dict):
        print('already global')
    elif 'sales' in config and isinstance(config.get('sales'), dict) and (
        'header' in config['sales'] or 'table' in config['sales']
    ):
        config = {GLOBAL_KEY: {'sales': config.get('sales') or {}, 'purchase': config.get('purchase') or {}}}
        changed = True
        print('normalized top-level sales/purchase to _global')
    else:
        picked = None
        for key, value in config.items():
            if str(key).startswith('_'):
                continue
            if isinstance(value, dict) and ('sales' in value or 'purchase' in value):
                picked = value
                print('migrating tenant key', key, 'to _global')
                break
        if picked is not None:
            config = {GLOBAL_KEY: picked}
            changed = True

if changed:
    with sftp.open(cfg_path, 'w') as f:
        f.write(json.dumps(config, ensure_ascii=False, indent=2))
    print('wrote migrated vat_form_layouts.json')
elif not config:
    print('no layout overrides yet — defaults will be used')

stdin, stdout, stderr = ssh.exec_command(
    'systemctl restart gunicorn-accounting_3.service; systemctl is-active gunicorn-accounting_3.service'
)
print(stdout.read().decode(), stderr.read().decode())

# quick sanity: functions present
stdin, stdout, stderr = ssh.exec_command(
    f"grep -n \"VAT_LAYOUT_GLOBAL_KEY\\|can_edit_vat_pdf_layout\\|get_vat_layout\" "
    f"{REMOTE}/accounting/views.py {REMOTE}/templates/accounting/tax_reports.html | head -20"
)
print(stdout.read().decode())
sftp.close()
ssh.close()
