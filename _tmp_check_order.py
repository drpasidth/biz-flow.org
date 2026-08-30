import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent if (_Path(__file__).resolve().parent / '_ssh_env.py').exists() else _Path(__file__).resolve().parent / 'scripts'))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=30)
cmd = r'''
cd /var/www/accounting_3
/var/www/accounting_3/venv/bin/python <<'PY'
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
django.setup()
from accounting.models import Tenant, Quotation, Invoice, QuotationItem, InvoiceItem

t = Tenant.objects.get(slug='homelanddwell')
q = Quotation.objects.filter(tenant=t, quot_no='QT690609-001').first()
inv = Invoice.objects.filter(tenant=t, inv_no='INV00001').first()
print('Q Meta ordering', QuotationItem._meta.ordering)
print('I Meta ordering', InvoiceItem._meta.ordering)
print('--- QUOTATION items order ---')
for i, it in enumerate(q.items.all(), 1):
    print(i, 'id', it.id, 'line', repr(it.line_no), 'price', it.unit_price, (it.description or '')[:60])
print('--- INVOICE items order (default) ---')
for i, it in enumerate(inv.items.all(), 1):
    print(i, 'id', it.id, 'line', repr(it.line_no), 'price', it.price, (it.description or '')[:60])
print('--- INVOICE order_by id ---')
for i, it in enumerate(inv.items.order_by('id'), 1):
    print(i, 'id', it.id, 'line', repr(it.line_no))
PY
'''
stdin, stdout, stderr = ssh.exec_command(cmd)
print(stdout.read().decode())
print(stderr.read().decode())
ssh.close()
