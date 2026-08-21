#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""One-off: inspect ecommerce contact mail state on cloud."""
import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

cmds = [
    "journalctl -u gunicorn-accounting_ecommerce.service -n 120 --no-pager",
    r"""cd /var/www/accounting_ecommerce && ./venv/bin/python manage.py shell -c '
from accounting.models import EcommerceContactMessage, CompanySetting, Tenant
from accounting.mail_notify import get_online_order_admin_emails, company_smtp_configured, get_company_setting_for_mail
msgs = list(EcommerceContactMessage.objects.select_related("tenant").order_by("-id")[:8])
print("CONTACT_MSGS")
for m in msgs:
    print(m.id, m.tenant.slug, m.email, "sent=", m.email_sent, m.created_at, m.subject[:40])
print("TENANTS_SMTP")
for t in Tenant.objects.all():
    cs = CompanySetting.objects.filter(tenant=t).first()
    if not cs:
        continue
    has_smtp = company_smtp_configured(cs)
    recip = get_online_order_admin_emails(t)
    print(t.slug, "company_email=", repr((cs.email or "")[:50]), "smtp=", has_smtp, "user=", (cs.smtp_username or "")[:40], "host=", (cs.smtp_host or "")[:30], "recipients=", recip)
'
""",
]

for c in cmds:
    print('\n==== CMD ====')
    print(c[:120])
    _, stdout, stderr = ssh.exec_command(c, timeout=120)
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    print(out[-5000:])
    if err.strip():
        print('[stderr]', err[-2000:])

ssh.close()
