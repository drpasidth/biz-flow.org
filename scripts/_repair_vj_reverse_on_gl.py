#!/usr/bin/env python3
"""Neutralize posted Reverse Entry of virtual journals (VJ*) that never hit real GL."""
import os
import sys

sys.path.insert(0, os.environ.get('DJANGO_ROOT', '/var/www/accounting_ecommerce'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

import django

django.setup()

from accounting.models import Journal, Tenant
from accounting.views import _void_journal_with_reverse


def main():
    fixed = []
    for tenant in Tenant.objects.all():
        qs = Journal.objects.filter(tenant=tenant, ref_type='reverse_entry', is_posted=True).order_by('id')
        for rev in qs:
            desc = rev.description or ''
            if 'Reverse entry of VJ' not in desc:
                continue
            if Journal.objects.filter(tenant=tenant, ref_type='reverse_entry', ref_id=str(rev.id)).exists():
                continue
            created = _void_journal_with_reverse(tenant, rev, reverse_date=rev.jdate)
            fixed.append({
                'tenant': tenant.slug,
                'bad': rev.entry_no,
                'fix': created.entry_no if created else None,
                'desc': desc[:100],
            })
    print(f'fixed={len(fixed)}')
    for row in fixed:
        print(f"{row['tenant']} {row['bad']} -> {row['fix']} | {row['desc']}")


if __name__ == '__main__':
    main()
