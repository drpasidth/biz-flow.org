#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Try purge Cloudflare cache for /media/ if credentials exist on server."""
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)

cmds = [
    'ls /root/.cloudflared/ 2>&1; ls /etc/cloudflared/ 2>&1',
    # cert.pem allows API for zone owned by that account
    'test -f /root/.cloudflared/cert.pem && echo HAS_CERT || echo NO_CERT',
    # Try purge via curl using cert if we can get zone - hard without API token
    # Soft purge by requesting with CF-Connecting-IP won't work
]
for c in cmds:
    _, o, e = ssh.exec_command(c, timeout=20)
    print(o.read().decode())
    print(e.read().decode())

# Check if local curl without CF still 200 and list a few media paths that were 404-cached
_, o, e = ssh.exec_command(
    'for f in psevolution.png PSLogo2_koNUTcU.jpg IOT-dashboard_HJkPcTO.png; do '
    'echo "== $f"; curl -sI "http://127.0.0.1:3014/media/ecommerce/$f" | head -3; done',
    timeout=30,
)
print(o.read().decode())
ssh.close()
