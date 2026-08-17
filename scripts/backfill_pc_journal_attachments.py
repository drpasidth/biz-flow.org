"""Backfill: copy petty-cash voucher attachments onto replenishment journals."""
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from accounting.models import PettyCashReplenishment  # noqa: E402
from accounting.services import _copy_petty_cash_replenishment_files_to_journal  # noqa: E402


def main():
    reps = (
        PettyCashReplenishment.objects.filter(journal__isnull=False)
        .select_related('journal')
        .prefetch_related('vouchers__attachments')
    )
    touched = 0
    total_files = 0
    for rep in reps:
        copied = _copy_petty_cash_replenishment_files_to_journal(rep.journal, rep)
        if copied:
            touched += 1
            total_files += copied
            print(f'{rep.rep_no} -> {rep.journal.entry_no}: +{copied}')
    print(f'done: replenishments={touched} files={total_files} scanned={reps.count()}')


if __name__ == '__main__':
    main()
