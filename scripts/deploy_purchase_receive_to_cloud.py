#!/usr/bin/env python3
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
PASSWORD = ssh_password()

FILES = [
    'accounting/models.py',
    'accounting/forms.py',
    'accounting/trial_promo.py',
    'accounting/registration_views.py',
    'accounting/views.py',
    'accounting/migrations/0190_appsetting_trial_promo.py',
    'templates/accounting/home.html',
    'templates/accounting/company_settings.html',
]


def run(ssh, cmd, timeout=180):
    print(f'\n$ {cmd[:150]}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-2500:].encode('ascii', 'replace').decode('ascii'))
    if err.strip():
        print('[stderr]', err[-1000:].encode('ascii', 'replace').decode('ascii'))
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=PASSWORD, timeout=60)
    run(ssh, f'mkdir -p {REMOTE}/templates/accounting {REMOTE}/accounting/migrations')
    with SCPClient(ssh.get_transport(), socket_timeout=180) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                print('SKIP', rel)
                continue
            print('Upload', rel)
            scp.put(str(local), f'{REMOTE}/{rel.replace(chr(92), "/")}')

    for c in [
        f'chown -R www-data:www-data {REMOTE}/accounting',
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0190 --noinput',
        f'systemctl restart {SERVICE}',
        f'systemctl is-active {SERVICE}',
        'sleep 2; curl -s -o /dev/null -w "%{http_code}\\n" -H "X-Forwarded-Proto: https" http://127.0.0.1:3014/',
        f'cd {REMOTE} && ./venv/bin/python manage.py shell -c "'
        "from accounting.models import AppSetting; "
        "a=AppSetting.get_singleton(); "
        "print('promo', getattr(a,'trial_promo_enabled',None), getattr(a,'trial_promo_months',None))\"",
    ]:
        code = run(ssh, c)
        if code != 0 and ('migrate' in c or 'restart' in c):
            raise SystemExit(code)
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
