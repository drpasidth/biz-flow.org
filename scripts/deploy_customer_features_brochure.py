#!/usr/bin/env python3
"""Deploy customer-features brochure to cloud static + staticfiles."""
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
    "static/brochure/biz-flow-customer-features-brochure.html",
    "static/brochure/biz-flow-brochure.html",
    "templates/accounting/home.html",
]


def run(ssh, cmd, timeout=180):
    print("\n$", cmd[:220])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    if out.strip():
        print(out[-1500:])
    if err.strip():
        print("[stderr]", err[-600:])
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
            if rel.startswith("static/brochure/"):
                scp.put(str(local), f"{REMOTE}/staticfiles/brochure/{Path(rel).name}")
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f"chown -R www-data:www-data {REMOTE}/staticfiles/brochure {REMOTE}/static/brochure")
    run(ssh, f"cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput | tail -8", timeout=240)
    run(ssh, f"systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}")
    run(
        ssh,
        "curl -s -o /dev/null -w '%{http_code}\\n' "
        "http://127.0.0.1:3014/static/brochure/biz-flow-customer-features-brochure.html",
    )
    ssh.close()
    print("\nDONE")
    print("URL: https://biz-flow.org/static/brochure/biz-flow-customer-features-brochure.html")


if __name__ == "__main__":
    main()
