#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=60)
cmd = r"""
python3 - <<'PY'
from pathlib import Path
p=Path('/var/www/accounting_ecommerce/accounting/ui_i18n.py')
t=p.read_text(encoding='utf-8', errors='replace')
print('size', len(t))
for needle in ['def nav_icon_class', 'def nav_label', 'def translate_phrase', 'nav.caption.home', '_get_phrase_map']:
    print(needle, needle in t)
print('phrases file', Path('/var/www/accounting_ecommerce/accounting/ui_phrases_en.py').exists())
# look for backup
import os
for root, dirs, files in os.walk('/var/www/accounting_ecommerce'):
    for f in files:
        if 'ui_i18n' in f and f.endswith(('.py','.bak','.old')):
            print('found', os.path.join(root,f))
PY
"""
_, o, e = ssh.exec_command(cmd, timeout=60)
print(o.read().decode())
print(e.read().decode())
ssh.close()
