#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Upload start-trial required-field changes to cloud ppc4."""
from __future__ import annotations

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/ppc4'
SERVICE = 'gunicorn-ppc4_1.service'

FILES = [
    (r'E:\ppc4\tenancy\views.py', f'{REMOTE}/tenancy/views.py'),
    (
        r'E:\ppc4\tenancy\templates\tenancy\trial_register.html',
        f'{REMOTE}/tenancy/templates/tenancy/trial_register.html',
    ),
]


def run(ssh, cmd, timeout=120):
    print(f'$ {cmd}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out.rstrip())
    if err.strip():
        print(err.rstrip())
    print(f'exit={code}')
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)
    print('Connected')

    with SCPClient(ssh.get_transport()) as scp:
        for local, remote in FILES:
            print(f'Uploading {local} -> {remote}')
            scp.put(local, remote)

    run(ssh, f'systemctl restart {SERVICE}')
    run(ssh, f'systemctl is-active {SERVICE}')
    run(ssh, f"grep -n 'Company name is required' {REMOTE}/tenancy/views.py | head -3")
    run(
        ssh,
        f"grep -n 'company_name\\|company_address\\|tax_id' "
        f"{REMOTE}/tenancy/templates/tenancy/trial_register.html | head -20",
    )
    ssh.close()
    print('DONE')


if __name__ == '__main__':
    main()
