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
from accounting.models import Tenant, CompanySetting, Quotation, Invoice
from accounting.views import get_company_setting_safe

t = Tenant.objects.get(slug='homelanddwell')
cs = get_company_setting_safe(t)
print('TENANT', t.id, t.slug, t.name)
if cs:
    fields = [
        'company_name','tax_id','phone','logo','logo_height',
        'tax_invoice_color','billing_note_color','delivery_note_color','receipt_color',
        'show_signature_on_docs','show_stamp_on_docs',
        'signature_image','stamp_image','vat_rate',
    ]
    for f in fields:
        v = getattr(cs, f, None)
        print(f, ':', v)
    print('address:', repr((cs.address or '')[:200]))
else:
    print('no company settings')

q = Quotation.objects.filter(tenant=t).order_by('-id').first()
inv = Invoice.objects.filter(tenant=t).order_by('-id').first()
print('---')
if q:
    print('QUOT', q.quot_no, q.qdate, 'items', q.items.count(), 'total', q.total)
    print('project', q.project_name, 'ref', q.reference_doc, 'sp', getattr(q.salesperson,'name',None))
else:
    print('no quotation')
if inv:
    print('INV', inv.inv_no, inv.idate, 'items', inv.items.count(), 'total', inv.total)
    print('project', inv.project_name, 'ref', inv.reference_doc)
else:
    print('no invoice')
PY
'''
stdin, stdout, stderr = ssh.exec_command(cmd)
print(stdout.read().decode())
print(stderr.read().decode())
ssh.close()
