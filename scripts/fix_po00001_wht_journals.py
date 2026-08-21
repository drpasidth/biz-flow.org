import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko
from pathlib import Path

host = '178.128.92.242'
user = 'root'
password=_ssh_password()
remote_root = '/var/www/accounting_3'
local_root = Path(r'E:/accounting_2')

files = [
    'accounting/views.py',
    'templates/accounting/purchases.html',
]

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect(host, username=user, password=password, timeout=30)
sftp = ssh.open_sftp()
for rel in files:
    local = local_root / rel
    remote = f'{remote_root}/{rel}'
    print(f'upload {rel}')
    sftp.put(str(local), remote)
sftp.close()

# Neutralize orphan reverse journals for PO00001 (originals were hard-deleted)
fix_cmd = r'''
cd /var/www/accounting_3
./venv/bin/python - <<'PY'
import os, django
from collections import defaultdict
from decimal import Decimal
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()
from accounting.models import Journal, JournalLine, Tenant, Purchase
from accounting.services import post_journal
from datetime import date

t = Tenant.objects.get(slug='psevolution')
p = Purchase.objects.get(tenant=t, pur_no='PO00001')
keep_id = p.journal_id
orphans = list(
    Journal.objects.filter(tenant=t, description__icontains='PO00001')
    .exclude(id=keep_id)
    .order_by('id')
)
print('keep', p.journal.entry_no if p.journal_id else None)
print('orphans', [j.entry_no for j in orphans])
for j in orphans:
    # create counter-reverse to neutralize orphan reverse (safer than hard delete)
    lines = []
    for line in j.lines.select_related('account').order_by('id'):
        lines.append((line.account.code, line.description, line.credit, line.debit))
    rev = post_journal(
        date.today(),
        f'Correct orphan reverse of {j.entry_no}: {j.description}',
        lines,
        'reverse_entry',
        str(j.id),
        tenant=t,
    )
    print('neutralized', j.entry_no, '->', rev.entry_no)

net = defaultdict(lambda: Decimal('0'))
for j in Journal.objects.filter(tenant=t, description__icontains='PO00001').order_by('id'):
    for line in j.lines.select_related('account'):
        net[f'{line.account.code}'] += line.debit - line.credit
print('NET after fix:')
for k, v in sorted(net.items()):
    print(k, float(v))
print('Expected: 60=+32000, 1102=-31040, 2121=-960')
PY
'''

cmds = [
    fix_cmd,
    'systemctl restart gunicorn-accounting_3.service && sleep 1 && systemctl is-active gunicorn-accounting_3.service',
]
for cmd in cmds:
    print('=== run ===')
    stdin, stdout, stderr = ssh.exec_command(cmd, timeout=120)
    print(stdout.read().decode(errors='replace'))
    err = stderr.read().decode(errors='replace')
    if err.strip():
        print('ERR:', err)

ssh.close()
print('DONE')
