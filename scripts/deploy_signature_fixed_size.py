#!/usr/bin/env python3
"""Deploy fixed signature/stamp display size on print forms."""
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
    "templates/accounting/_document_print_styles.html",
    "templates/accounting/invoice_print.html",
    "templates/accounting/quotation_print.html",
    "templates/accounting/receipt_print.html",
    "templates/accounting/customer_deposit_print.html",
    "templates/accounting/combined_billing_note_print.html",
    "templates/accounting/package_quotation_preview.html",
    "templates/accounting/company_settings.html",
    "templates/accounting/withholding_tax_certificate_print.html",
    "templates/accounting/withholding_tax_certificate_form.html",
]


def run(ssh, cmd, timeout=120):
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
    with SCPClient(ssh.get_transport(), socket_timeout=180) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                raise SystemExit(f"Missing: {local}")
            print("Upload", rel)
            scp.put(str(local), f"{REMOTE}/{rel}")
    run(ssh, f'chown www-data:www-data {" ".join(f"{REMOTE}/{r}" for r in FILES)}')
    run(ssh, f"systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}")
    run(ssh, "curl -s -o /dev/null -w '%{http_code}\\n' http://127.0.0.1:3014/")
    ssh.close()
    print("\nDONE")


if __name__ == "__main__":
    main()
