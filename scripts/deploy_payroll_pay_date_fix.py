#!/usr/bin/env python3
"""Deploy the payroll/stock pay_date parsing fix to biz-flow.org.

Target: root@178.128.92.242:/var/www/accounting_ecommerce (config.wsgi, port 3014)
Service: gunicorn-accounting_ecommerce.service

Fixes 'str' object has no attribute 'year' when recording a salary/wage payment:
posted date strings are now parsed to datetime.date before reaching post_journal().
Ships accounting/views.py only — no model changes, so no migrations.
"""
from __future__ import annotations

import sys as _sys
import time
from pathlib import Path

import paramiko
from scp import SCPClient

_sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_host, ssh_password, ssh_user  # noqa: E402

REMOTE = '/var/www/accounting_ecommerce'
SERVICE = 'gunicorn-accounting_ecommerce.service'
PORT = 3014
LOCAL_FILE = Path(__file__).resolve().parent.parent / 'accounting' / 'views.py'
REMOTE_FILE = f'{REMOTE}/accounting/views.py'

BUGGY = "request.POST.get('pay_date') or date.today()"


def run(ssh, cmd, timeout=300):
    print(f'\n$ {cmd[:200]}{"..." if len(cmd) > 200 else ""}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out.rstrip()[-4000:])
    if err.strip():
        print('[stderr]', err.rstrip()[-2000:])
    print('[exit]', code)
    return code, out, err


def main() -> None:
    if not LOCAL_FILE.is_file():
        raise SystemExit(f'missing {LOCAL_FILE}')
    local_src = LOCAL_FILE.read_text(encoding='utf-8')
    if BUGGY in local_src:
        raise SystemExit('local views.py still contains the buggy pay_date line — aborting')

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f'Connecting to {ssh_host()} ...')
    ssh.connect(ssh_host(), username=ssh_user(), password=ssh_password(), timeout=60)

    stamp = time.strftime('%Y%m%d_%H%M%S')
    backup = f'{REMOTE_FILE}.bak_{stamp}'

    code, _, _ = run(ssh, f'cp -a {REMOTE_FILE} {backup} && ls -l {backup}')
    if code != 0:
        ssh.close()
        raise SystemExit('backup failed — aborting before upload')

    print(f'\nUploading {LOCAL_FILE.name} -> {REMOTE_FILE}')
    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        scp.put(str(LOCAL_FILE), REMOTE_FILE)
    run(ssh, f'chown www-data:www-data {REMOTE_FILE}')

    # Syntax gate: never restart on a file that will not import.
    code, _, _ = run(ssh, f'cd {REMOTE} && ./venv/bin/python -m py_compile accounting/views.py')
    if code != 0:
        print('py_compile FAILED — rolling back')
        run(ssh, f'cp -a {backup} {REMOTE_FILE}')
        ssh.close()
        raise SystemExit('rolled back, service untouched')

    code, _, _ = run(ssh, f'cd {REMOTE} && ./venv/bin/python manage.py check')
    if code != 0:
        print('django check FAILED — rolling back')
        run(ssh, f'cp -a {backup} {REMOTE_FILE}')
        ssh.close()
        raise SystemExit('rolled back, service untouched')

    run(ssh, f'grep -n "_parse_date_input(request.POST.get(\'pay_date\'))" {REMOTE_FILE}')
    run(ssh, f'grep -c "{BUGGY}" {REMOTE_FILE} || true')

    code, _, _ = run(ssh, f'systemctl restart {SERVICE}')
    if code != 0:
        print('restart FAILED — rolling back')
        run(ssh, f'cp -a {backup} {REMOTE_FILE}')
        run(ssh, f'systemctl restart {SERVICE}')
        ssh.close()
        raise SystemExit('rolled back')

    time.sleep(4)
    run(ssh, f'systemctl is-active {SERVICE}')
    run(ssh, f'curl -sI -o /dev/null -w "local http %{{http_code}}\\n" http://127.0.0.1:{PORT}/ || true')
    run(ssh, f'journalctl -u {SERVICE} -n 15 --no-pager')

    print(f'\nDONE — fix live on biz-flow.org. Backup kept at {backup}')
    ssh.close()


if __name__ == '__main__':
    main()
