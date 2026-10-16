#!/usr/bin/env python3
"""Deploy Software storefront drag-drop layout builder."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402

import paramiko
from scp import SCPClient

HOST = "178.128.92.242"
REMOTE = "/var/www/accounting_ecommerce"
LOCAL = Path(__file__).resolve().parents[1]
SERVICE = "gunicorn-accounting_ecommerce.service"

FILES = [
    "accounting/models.py",
    "accounting/storefront_builder.py",
    "accounting/urls.py",
    "accounting/permissions.py",
    "accounting/views.py",
    "accounting/migrations/0216_storefront_block.py",
    "accounting/migrations/0217_storefront_block_hero_images.py",
    "templates/accounting/ecommerce_layout_builder.html",
    "templates/accounting/ecommerce_settings.html",
    "templates/accounting/online_products_software.html",
]


def run(ssh, cmd, timeout=240):
    print("\n$", cmd[:240])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    if out.strip():
        print(out[-2500:])
    if err.strip():
        print("[stderr]", err[-800:])
    print("[exit]", code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username="root", password=ssh_password(), timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                raise SystemExit(f"Missing: {local}")
            print("Upload", rel)
            scp.put(str(local), f"{REMOTE}/{rel}")
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(
        ssh,
        f"cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0217_storefront_block_hero_images --noinput",
        timeout=180,
    )
    run(ssh, f"systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}")
    run(ssh, "curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:3014/")
    ssh.close()
    print("\nDONE")


if __name__ == "__main__":
    main()
