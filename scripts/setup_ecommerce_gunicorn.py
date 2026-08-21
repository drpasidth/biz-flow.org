"""Setup venv + gunicorn for /var/www/accounting_ecommerce on cloud."""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402

from __future__ import annotations

import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
PORT = 3014
SERVICE = 'gunicorn-accounting_ecommerce.service'


def run(ssh, cmd, timeout=600):
    print('\n$ ' + cmd[:200] + ('...' if len(cmd) > 200 else ''))
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')

    def _safe(s):
        try:
            print(s)
        except UnicodeEncodeError:
            print(s.encode('ascii', 'replace').decode('ascii'))

    if out.strip():
        _safe(out[-4000:])
    if err.strip():
        _safe('[stderr] ' + err[-2000:])
    print('[exit]', code)
    return code, out, err


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

    # Locate python3.10
    code, out, _ = run(ssh, 'command -v python3.10 || ls /usr/bin/python3.10')
    py = out.strip().splitlines()[-1].strip() if out.strip() else ''
    if not py or 'not found' in py.lower():
        raise SystemExit('python3.10 not found on server')
    print('Using', py)

    # Ensure venv package / create venv
    run(ssh, f'{py} -m venv {REMOTE}/venv')
    run(
        ssh,
        f'{REMOTE}/venv/bin/pip install --upgrade pip setuptools wheel',
        timeout=300,
    )
    # Install project deps + gunicorn (+ qrcode used by PromptPay)
    run(
        ssh,
        f'{REMOTE}/venv/bin/pip install -r {REMOTE}/requirements.txt gunicorn "qrcode>=7.4,<9.0"',
        timeout=900,
    )

    # Permissions for www-data
    run(ssh, f'mkdir -p {REMOTE}/media {REMOTE}/staticfiles {REMOTE}/logs')
    run(ssh, f'chown -R www-data:www-data {REMOTE}')
    # keep root ownership of venv bin fine; www-data needs read/exec
    run(ssh, f'chmod -R a+rX {REMOTE}/venv')

    # collectstatic + migrate
    run(
        ssh,
        f'cd {REMOTE} && sudo -u www-data {REMOTE}/venv/bin/python manage.py collectstatic --noinput',
        timeout=300,
    )
    run(
        ssh,
        f'cd {REMOTE} && sudo -u www-data {REMOTE}/venv/bin/python manage.py migrate --noinput',
        timeout=600,
    )

    unit = f'''[Unit]
Description=Accounting Ecommerce (E-Shop)
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory={REMOTE}/
Environment="PATH={REMOTE}/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/bin"
Environment="DJANGO_DEBUG=False"
ExecStart={REMOTE}/venv/bin/python3 -m gunicorn --workers 3 --bind 0.0.0.0:{PORT} --timeout 90 --access-logfile {REMOTE}/logs/gunicorn-access.log --error-logfile {REMOTE}/logs/gunicorn-error.log config.wsgi:application
ExecReload=/bin/kill -s HUP $MAINPID
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
'''
    # Write unit file via sftp
    sftp = ssh.open_sftp()
    with sftp.file(f'/etc/systemd/system/{SERVICE}', 'w') as f:
        f.write(unit)
    sftp.close()

    run(ssh, 'systemctl daemon-reload')
    run(ssh, f'systemctl enable {SERVICE}')
    run(ssh, f'systemctl restart {SERVICE}')
    run(ssh, f'systemctl is-active {SERVICE}; systemctl status {SERVICE} --no-pager -l | head -n 25')
    run(ssh, f'ss -tlnp | grep {PORT} || true')
    run(ssh, f'curl -s -o /dev/null -w "%{{http_code}}" http://127.0.0.1:{PORT}/ || true')

    ssh.close()
    print('\nDONE gunicorn on port', PORT)


if __name__ == '__main__':
    main()
