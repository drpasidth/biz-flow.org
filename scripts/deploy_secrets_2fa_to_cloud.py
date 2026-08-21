#!/usr/bin/env python3
"""Deploy secret encryption + elevated 2FA enforcement to cloud."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/secret_crypto.py',
    'accounting/models.py',
    'accounting/middleware.py',
    'accounting/security_utils.py',
    'accounting/two_factor_views.py',
    'accounting/migrations/0185_encrypt_secrets_fields.py',
    'accounting/management/commands/encrypt_stored_secrets.py',
    'config/https_enforce.py',
    'templates/accounting/two_factor_setup.html',
    'requirements.txt',
]


def run(ssh, cmd):
    print('>>', cmd)
    _, stdout, stderr = ssh.exec_command(cmd)
    out = stdout.read().decode()
    err = stderr.read().decode()
    if out:
        print(out)
    if err:
        print(err)
    return stdout.channel.recv_exit_status()


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=30)

    with SCPClient(ssh.get_transport()) as scp:
        for rel in FILES:
            local = LOCAL / rel
            remote = f'{REMOTE}/{rel.replace(chr(92), "/")}'
            run(ssh, f'mkdir -p "$(dirname "{remote}")"')
            print('upload', rel)
            scp.put(str(local), remote)

    py = f'{REMOTE}/venv/bin/python'
    pip = f'{REMOTE}/venv/bin/pip'
    run(ssh, f'{pip} install "cryptography>=42.0,<47.0" -q')
    run(ssh, f'cd {REMOTE} && {py} manage.py migrate accounting --noinput')
    run(ssh, f'cd {REMOTE} && {py} manage.py encrypt_stored_secrets')
    run(ssh, f'systemctl restart {SERVICE}')
    run(ssh, f'systemctl is-active {SERVICE}')
    # Health: trust proxy proto so SSL redirect does not 301 the check
    code = run(
        ssh,
        "curl -s -o /dev/null -w '%{http_code}' "
        "-H 'X-Forwarded-Proto: https' -H 'Host: localhost' "
        'http://127.0.0.1:3014/login/',
    )
    # Also verify settings load with 2FA flag
    run(
        ssh,
        f'cd {REMOTE} && {py} -c "'
        'import django; import os; '
        "os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings'); "
        'django.setup(); from django.conf import settings; '
        "print('REQUIRE_SUPERUSER_2FA=', settings.REQUIRE_SUPERUSER_2FA); "
        "print('MW=', 'RequireElevated2FAMiddleware' in str(settings.MIDDLEWARE))"
        '"',
    )
    ssh.close()
    print('health_exit', code)


if __name__ == '__main__':
    main()
