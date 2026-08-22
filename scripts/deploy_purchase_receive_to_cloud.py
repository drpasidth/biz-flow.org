#!/usr/bin/env python3
import secrets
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
    'accounting/security_monitor.py',
    'accounting/security_views.py',
    'accounting/management/commands/poll_security_escalations.py',
    'accounting/migrations/0189_security_pending_review_escalation.py',
    'config/urls.py',
    'templates/accounting/security_incidents.html',
    'templates/accounting/security_incidents_platform.html',
    'templates/accounting/legal_privacy.html',
    'docs/n8n_pdpa_escalation_poll.json',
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
    run(ssh, f'mkdir -p {REMOTE}/accounting/migrations {REMOTE}/accounting/management/commands {REMOTE}/docs {REMOTE}/templates/accounting')
    with SCPClient(ssh.get_transport(), socket_timeout=180) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                print('SKIP', rel)
                continue
            print('Upload', rel)
            scp.put(str(local), f'{REMOTE}/{rel.replace(chr(92), "/")}')

    # Ensure poll token in systemd drop-in
    conf = '/etc/systemd/system/gunicorn-accounting_ecommerce.service.d/security-2fa.conf'
    _, o, _ = ssh.exec_command(f'grep SECURITY_INCIDENT_POLL_TOKEN {conf} || true')
    has = o.read().decode()
    if 'SECURITY_INCIDENT_POLL_TOKEN' not in has:
        token = secrets.token_urlsafe(32)
        run(ssh, f"printf '\\nEnvironment=SECURITY_INCIDENT_POLL_TOKEN={token}\\n' >> {conf}")
        print('Generated SECURITY_INCIDENT_POLL_TOKEN')
    else:
        print('SECURITY_INCIDENT_POLL_TOKEN already set')

    # Cron every 15 minutes
    cron_line = (
        f'*/15 * * * * cd {REMOTE} && '
        f'export $(systemctl show {SERVICE} -p Environment --value | xargs -n1) && '
        f'./venv/bin/python manage.py poll_security_escalations >> /var/log/bizflow-security-escalation.log 2>&1'
    )
    run(
        ssh,
        "crontab -l 2>/dev/null | grep -v poll_security_escalations > /tmp/cronbiz || true; "
        f"echo '{cron_line}' >> /tmp/cronbiz; crontab /tmp/cronbiz; crontab -l | grep poll_security || true",
    )

    for c in [
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting 0189_security_pending_review_escalation --noinput',
        f'cd {REMOTE} && ./venv/bin/python manage.py shell -c "from accounting.models import SecurityIncident; '
        f'n=SecurityIncident.objects.filter(status=\\"open\\").update(status=\\"pending_review\\"); print(\'migrated_open\', n)"',
        f'chown -R www-data:www-data {REMOTE}/accounting {REMOTE}/templates {REMOTE}/config {REMOTE}/docs',
        'systemctl daemon-reload',
        f'systemctl restart {SERVICE}',
        f'systemctl is-active {SERVICE}',
        'sleep 2; curl -s -o /dev/null -w "%{http_code}\\n" -H "X-Forwarded-Proto: https" http://127.0.0.1:3014/',
        f'cd {REMOTE} && export $(systemctl show {SERVICE} -p Environment --value | xargs -n1) && '
        './venv/bin/python manage.py poll_security_escalations --dry-run',
    ]:
        code = run(ssh, c)
        if code != 0 and ('migrate' in c or 'restart' in c):
            raise SystemExit(code)
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
