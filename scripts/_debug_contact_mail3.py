#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
import paramiko

ssh = paramiko.SSHClient()
ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
ssh.connect('178.128.92.242', username='root', password=_ssh_password(), timeout=60)

cmd = r'''cd /var/www/accounting_ecommerce && ./venv/bin/python - <<'PY'
import django, os
os.environ.setdefault('DJANGO_SETTINGS_MODULE','config.settings')
django.setup()
from django.test import Client
from django.contrib.auth import get_user_model
from accounting.models import Tenant, EcommerceContactMessage, UserProfile
from accounting.permissions import user_has_feature_permission

User = get_user_model()
for slug in ['pasidthdr','psevolution','homelanddwell']:
    t = Tenant.objects.filter(slug=slug).first()
    if not t:
        continue
    print('===', slug)
    # anonymous POST
    c = Client(HTTP_HOST='178.128.92.242')
    # get csrf via page
    r = c.get(f'/{slug}/online/')
    print('GET anon', r.status_code)
    csrf = c.cookies.get('csrftoken')
    csrf_val = csrf.value if csrf else ''
    r2 = c.post(f'/{slug}/online/contact/', {
        'csrfmiddlewaretoken': csrf_val,
        'name': 'Anon Test',
        'email': 'anon@example.com',
        'phone': '',
        'subject': 'form test',
        'message': 'hello from anon form post test xx',
    }, follow=False)
    print('POST anon', r2.status_code, r2.get('Location',''))
    m = EcommerceContactMessage.objects.filter(tenant=t, email='anon@example.com').order_by('-id').first()
    print('msg', None if not m else (m.id, m.email_sent))

    # logged-in non-admin if any
    profiles = list(UserProfile.objects.filter(tenant=t).select_related('user')[:5])
    for p in profiles:
        u = p.user
        print(' user', u.username, 'admin?', getattr(p,'is_tenant_admin',None),
              'ecom create', user_has_feature_permission(u, t, 'ecommerce', 'create'),
              'ecom view', user_has_feature_permission(u, t, 'ecommerce', 'view'))
        c2 = Client(HTTP_HOST='178.128.92.242')
        c2.force_login(u)
        r = c2.get(f'/{slug}/online/')
        csrf = c2.cookies.get('csrftoken')
        csrf_val = csrf.value if csrf else ''
        r2 = c2.post(f'/{slug}/online/contact/', {
            'csrfmiddlewaretoken': csrf_val,
            'name': 'Auth Test',
            'email': f'auth-{u.id}@example.com',
            'phone': '',
            'subject': 'auth form',
            'message': 'hello from auth form post test xx',
        }, follow=False)
        print(' POST auth', u.username, r2.status_code, (r2.content[:120] if r2.status_code>=400 else r2.get('Location','')))
PY'''

_, stdout, stderr = ssh.exec_command(cmd, timeout=180)
print(stdout.read().decode('utf-8','replace'))
print(stderr.read().decode('utf-8','replace')[-3000:])
ssh.close()
