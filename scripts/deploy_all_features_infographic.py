#!/usr/bin/env python3
"""Deploy all-features infographic into static + staticfiles (WhiteNoise)."""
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
    "static/brochure/biz-flow-all-features-infographic.html",
    "static/brochure/biz-flow-infographic.html",
    "templates/accounting/home.html",
    "manual_accounting.html",
]


def run(ssh, cmd, timeout=180):
    print("\n$", cmd[:240])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", "replace")
    err = stderr.read().decode("utf-8", "replace")
    if out.strip():
        print(out[-2000:])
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
            # Also place brochure HTML into staticfiles (served by WhiteNoise)
            if rel.startswith("static/brochure/"):
                name = Path(rel).name
                dest = f"{REMOTE}/staticfiles/brochure/{name}"
                print("Copy to", dest)
                scp.put(str(local), dest)

    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(
        ssh,
        f"chown -R www-data:www-data {REMOTE}/staticfiles/brochure "
        f"{REMOTE}/static/brochure",
    )
    run(
        ssh,
        f"cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput | tail -15",
        timeout=240,
    )
    run(ssh, f"chown -R www-data:www-data {REMOTE}/staticfiles/brochure")
    run(ssh, f"systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}")

    # Verify: file exists + HTTP status (follow one redirect max, show Location)
    checks = [
        "ls -la /var/www/accounting_ecommerce/staticfiles/brochure/biz-flow-all-features-infographic.html",
        "curl -sI http://127.0.0.1:3014/static/brochure/biz-flow-all-features-infographic.html | head -15",
        "curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:3014/static/brochure/biz-flow-all-features-infographic.html",
        "curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:3014/static/brochure/biz-flow-infographic.html",
    ]
    for c in checks:
        run(ssh, c)
    ssh.close()
    print("\nDONE")


if __name__ == "__main__":
    main()
