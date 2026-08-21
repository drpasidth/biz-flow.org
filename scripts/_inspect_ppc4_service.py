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
    'ls /etc/systemd/system/ | grep -iE "ppc4|gunicorn" || true',
    'systemctl is-active gunicorn-ppc4.service 2>/dev/null; systemctl is-active ppc4.service 2>/dev/null; systemctl is-active gunicorn.service 2>/dev/null',
    'grep -l "ppc4" /etc/systemd/system/*.service 2>/dev/null | head',
    'for f in /etc/systemd/system/*ppc4* /etc/systemd/system/gunicorn*ppc*; do [ -f "$f" ] && echo "=== $f" && head -35 "$f"; done',
    'ss -lntp | grep -E "8129|3456|3000|8000|8080|gunicorn" | head -20 || netstat -lntp 2>/dev/null | grep -E "ppc|gunicorn" | head',
]
for c in cmds:
    print('====', c[:80])
    _, o, e = ssh.exec_command(c, timeout=30)
    raw = o.read() + e.read()
    print(raw.decode('ascii', 'replace')[-2500:])
ssh.close()
