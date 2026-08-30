import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import json
from pathlib import Path

import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_3'
GLOBAL_KEY = '_global'
LOCAL = Path(r'E:/accounting_2/vat_form_layouts.json')

with open(LOCAL, encoding='utf-8') as f:
    local_cfg = json.load(f)

# Prefer explicit psevolution key "2", else nested _global, else first sales/purchase block
if '2' in local_cfg and isinstance(local_cfg['2'], dict):
    layouts = local_cfg['2']
    source = 'local key 2 (psevolution)'
elif GLOBAL_KEY in local_cfg:
    layouts = local_cfg[GLOBAL_KEY]
    source = 'local _global'
else:
    raise SystemExit('cannot find psevolution layouts in local file')

out = {
    '_meta': {
        'source_tenant_slug': 'psevolution',
        'source_tenant_id': 2,
        'note': 'Global VAT PDF form positions based on psevolution; same for all tenants',
    },
    GLOBAL_KEY: {
        'sales': layouts['sales'],
        'purchase': layouts['purchase'],
    },
}

payload = json.dumps(out, ensure_ascii=False, indent=2)
with open(LOCAL, 'w', encoding='utf-8') as f:
    f.write(payload)
print('local rewritten from', source)

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)
sftp = ssh.open_sftp()
remote_path = f'{REMOTE}/vat_form_layouts.json'
with sftp.open(remote_path, 'w') as f:
    f.write(payload)
print('remote written', remote_path)

# Verify loader picks psevolution values
cmd = f'''
cd {REMOTE}
/var/www/accounting_3/venv/bin/python - <<'PY'
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
django.setup()
from accounting.views import get_vat_layout, load_vat_layout_config
cfg = load_vat_layout_config()
print('meta', cfg.get('_meta'))
sales = get_vat_layout('sales')
purchase = get_vat_layout('purchase')
print('sales.company', sales['header']['company'])
print('sales.taxable_x', sales['table']['taxable_x'])
print('purchase.company', purchase['header']['company'])
print('purchase.taxable_x', purchase['table']['taxable_x'])
assert sales['header']['company'] == [220.0, 700.0]
assert sales['table']['taxable_x'] == 486.0
assert purchase['header']['company'] == [215.0, 710.0]
assert purchase['table']['taxable_x'] == 500.0
print('OK psevolution prototype loaded')
PY
systemctl restart gunicorn-accounting_3.service
systemctl is-active gunicorn-accounting_3.service
'''
stdin, stdout, stderr = ssh.exec_command(cmd)
print(stdout.read().decode())
err = stderr.read().decode()
if err.strip():
    print('ERR', err)
sftp.close()
ssh.close()
