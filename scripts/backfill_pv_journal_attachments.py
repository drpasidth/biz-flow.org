"""Backfill: copy payment voucher attachments onto journals already posted."""
import os
import sys
from pathlib import Path

import django

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from accounting.models import PaymentVoucher  # noqa: E402
from accounting.services import copy_payment_voucher_attachments_to_journals  # noqa: E402


def main():
    vouchers = (
        PaymentVoucher.objects.filter(attachments__isnull=False)
        .distinct()
        .prefetch_related('attachments', 'settlements')
    )
    total_files = 0
    touched = 0
    for voucher in vouchers:
        copied = copy_payment_voucher_attachments_to_journals(voucher)
        if copied:
            touched += 1
            total_files += copied
            print(f'{voucher.voucher_no}: +{copied} ไฟล์เข้าสมุดรายวัน')
    print(f'done: vouchers={touched} files={total_files} scanned={vouchers.count()}')


if __name__ == '__main__':
    main()
