#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=60)

cmds = [
    "ls -lt /var/www/accounting_ecommerce/*.log /var/log/gunicorn* 2>/dev/null; ls /var/www/accounting_ecommerce/",
    "grep -RIn --include='*.log' -E 'contact|E-Shop|smtp|Failed' /var/www/accounting_ecommerce/ /var/log/ 2>/dev/null | tail -40",
    "cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'\nfrom pathlib import Path\nimport django, os\nos.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')\ndjango.setup()\nfrom django.test import Client\nfrom accounting.models import Tenant, EcommerceContactMessage\nfrom accounting.mail_notify import notify_ecommerce_contact_message, company_smtp_configured, get_company_setting_for_mail, get_online_order_admin_emails\nfor slug in ['pasidthdr','psevolution','homelanddwell']:\n t=Tenant.objects.filter(slug=slug).first()\n if not t: print('missing',slug); continue\n c=get_company_setting_for_mail(t)\n print('===',slug,'smtp',company_smtp_configured(c),'recip',get_online_order_admin_emails(t))\n try:\n  notify_ecommerce_contact_message(tenant=t,name='Debug Bot',email='debug@example.com',phone='080',subject='smtp debug',message='hello from debug script',request=None)\n  m=EcommerceContactMessage.objects.filter(tenant=t).order_by('-id').first()\n  print('saved id',m.id,'email_sent',m.email_sent)\n except Exception as e:\n  print('ERR',type(e),e)\nPY",
]

for c in cmds:
    print('\n====')
    _, stdout, stderr = ssh.exec_command(c, timeout=180)
    print(stdout.read().decode('utf-8','replace')[-5000:])
    err = stderr.read().decode('utf-8','replace')
    if err.strip():
        print('[stderr]', err[-2500:])
ssh.close()
