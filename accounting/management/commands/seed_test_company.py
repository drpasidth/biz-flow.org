"""
Create or reset demo tenant "Test Company" with open FY 2025/2026 and sample journals.

Usage:
  python manage.py seed_test_company
  python manage.py seed_test_company --reset
"""

from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounting.models import (
    CompanySetting,
    FiscalYear,
    FixedAsset,
    Journal,
    Package,
    Tenant,
    UserProfile,
)
from accounting.services import post_journal
from accounting.views import seed_default_accounts, wipe_tenant_business_data

User = get_user_model()

TENANT_SLUG = 'test-company'
TENANT_NAME = 'Test Company'
ADMIN_USERNAME = 'testcompany'
ADMIN_PASSWORD = 'TestCompany2025!'
ADMIN_EMAIL = 'testcompany@example.com'

CAPITAL = Decimal('1000000.00')
COMPUTER_COST = Decimal('50000.00')

MONTHLY_TEMPLATES = (
    ('sales', 'รายได้จากการขายสินค้า/บริการ', [
        ('1102', 'รับเงินเข้าธนาคาร', Decimal('45000.00'), Decimal('0')),
        ('4001', 'รายได้จากการขาย', Decimal('0'), Decimal('45000.00')),
    ]),
    ('rent', 'ค่าเช่าสำนักงาน', [
        ('6002', 'ค่าเช่า', Decimal('12000.00'), Decimal('0')),
        ('1102', 'จ่ายจากธนาคาร', Decimal('0'), Decimal('12000.00')),
    ]),
    ('salary', 'เงินเดือนพนักงาน', [
        ('6201', 'เงินเดือน', Decimal('35000.00'), Decimal('0')),
        ('1102', 'จ่ายจากธนาคาร', Decimal('0'), Decimal('35000.00')),
    ]),
    ('electricity', 'ค่าไฟฟ้า', [
        ('6008', 'ค่าไฟฟ้า', Decimal('4500.00'), Decimal('0')),
        ('1102', 'จ่ายจากธนาคาร', Decimal('0'), Decimal('4500.00')),
    ]),
    ('other', 'รายได้อื่น', [
        ('1102', 'รับเงินเข้าธนาคาร', Decimal('8000.00'), Decimal('0')),
        ('4002', 'รายได้อื่น', Decimal('0'), Decimal('8000.00')),
    ]),
)


def _month_day(year, month, day=15):
    last = monthrange(year, month)[1]
    return date(year, month, min(day, last))


def _scale_lines(lines, factor):
    out = []
    for code, desc, dr, cr in lines:
        out.append((code, desc, (dr * factor).quantize(Decimal('0.01')), (cr * factor).quantize(Decimal('0.01'))))
    return out


class Command(BaseCommand):
    help = 'Create Test Company tenant with FY 2025/2026 (open) and sample journals'

    def add_arguments(self, parser):
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Delete existing business data for test-company and rebuild',
        )

    @transaction.atomic
    def handle(self, *args, **options):
        tenant = Tenant.objects.filter(slug=TENANT_SLUG).first()
        if tenant and options['reset']:
            self.stdout.write(f'Resetting business data for {tenant.name}…')
            wipe_tenant_business_data(tenant)
            FiscalYear.objects.filter(tenant=tenant).delete()
            FixedAsset.objects.filter(tenant=tenant).delete()
            Journal.objects.filter(tenant=tenant).delete()
        elif tenant and Journal.objects.filter(tenant=tenant).exists() and not options['reset']:
            raise CommandError(
                f'Tenant "{TENANT_SLUG}" already has journals. Re-run with --reset to rebuild.'
            )

        if not tenant:
            starter = Package.objects.filter(code=Package.CODE_STARTER, is_active=True).first()
            if starter is None:
                starter = Package.objects.filter(is_active=True).order_by('sort_order', 'id').first()
            tenant = Tenant(slug=TENANT_SLUG, name=TENANT_NAME, is_active=True)
            if starter:
                tenant.apply_package(starter, start_trial=True)
            tenant.save()
            self.stdout.write(self.style.SUCCESS(f'Created tenant {TENANT_NAME} ({TENANT_SLUG})'))
        else:
            tenant.name = TENANT_NAME
            tenant.is_active = True
            tenant.save(update_fields=['name', 'is_active'])

        if not tenant.accounts.exists():
            seed_default_accounts(tenant)

        fy2025, _ = FiscalYear.objects.get_or_create(
            tenant=tenant,
            year_label='2568',
            defaults={
                'start_date': date(2025, 1, 1),
                'end_date': date(2025, 12, 31),
                'is_active': False,
                'is_closed': False,
                'year_end_status': 'open',
            },
        )
        fy2026, _ = FiscalYear.objects.get_or_create(
            tenant=tenant,
            year_label='2569',
            defaults={
                'start_date': date(2026, 1, 1),
                'end_date': date(2026, 12, 31),
                'is_active': True,
                'is_closed': False,
                'year_end_status': 'open',
            },
        )
        FiscalYear.objects.filter(tenant=tenant).exclude(pk__in=[fy2025.pk, fy2026.pk]).delete()
        fy2025.is_active = False
        fy2025.is_closed = False
        fy2025.year_end_status = 'open'
        fy2025.save()
        fy2026.is_active = True
        fy2026.is_closed = False
        fy2026.year_end_status = 'open'
        fy2026.save()

        CompanySetting.objects.update_or_create(
            tenant=tenant,
            defaults={
                'company_name': TENANT_NAME,
                'address': '123 ถนนทดสอบ กรุงเทพฯ',
                'tax_id': '0123456789012',
                'email': ADMIN_EMAIL,
                'phone': '02-000-0000',
                'virtual_journal_enabled': False,
            },
        )

        admin_user = User.objects.filter(username=ADMIN_USERNAME).first()
        if not admin_user:
            admin_user = User.objects.create_user(
                username=ADMIN_USERNAME,
                email=ADMIN_EMAIL,
                password=ADMIN_PASSWORD,
                first_name='Test',
                last_name='Admin',
                is_staff=False,
                is_superuser=False,
            )
        UserProfile.objects.update_or_create(
            user=admin_user,
            tenant=tenant,
            defaults={'role': 'tenant_admin', 'onboarding_completed': True},
        )

        journal_count = 0

        post_journal(
            date(2025, 1, 1),
            'รับทุนจดทะเบียนเริ่มต้น 1,000,000 บาท',
            [
                ('1102', 'เงินฝากธนาคาร', CAPITAL, Decimal('0')),
                ('3001', 'ทุนจดทะเบียน', Decimal('0'), CAPITAL),
            ],
            ref_type='manual',
            ref_id='opening-capital',
            fiscal_year=fy2025,
            tenant=tenant,
            user=admin_user,
            force_posted=True,
        )
        journal_count += 1

        post_journal(
            date(2025, 1, 1),
            'ซื้อคอมพิวเตอร์สำหรับใช้งาน',
            [
                ('1501', 'คอมพิวเตอร์', COMPUTER_COST, Decimal('0')),
                ('1102', 'จ่ายจากธนาคาร', Decimal('0'), COMPUTER_COST),
            ],
            ref_type='manual',
            ref_id='fa-computer',
            fiscal_year=fy2025,
            tenant=tenant,
            user=admin_user,
            force_posted=True,
        )
        journal_count += 1

        FixedAsset.objects.update_or_create(
            tenant=tenant,
            asset_code='FA-PC-001',
            defaults={
                'name': 'คอมพิวเตอร์สำหรับงานบัญชี',
                'category': 'computer',
                'purchase_date': date(2025, 1, 1),
                'purchase_price': COMPUTER_COST,
                'salvage_value': Decimal('0.00'),
                'useful_life_years': 3,
                'note': 'ซื้อวันที่ 1 ม.ค. 2025',
                'is_active': True,
            },
        )

        def seed_year_months(year, fiscal_year, through_month=12):
            nonlocal journal_count
            for month in range(1, through_month + 1):
                factor = Decimal('1.00') + Decimal(month % 4) * Decimal('0.05')
                for idx, (key, title, lines) in enumerate(MONTHLY_TEMPLATES, start=1):
                    jdate = _month_day(year, month, 3 + idx * 5)
                    scaled = _scale_lines(lines, factor)
                    post_journal(
                        jdate,
                        f'{title} ({year}/{month:02d})',
                        scaled,
                        ref_type='manual',
                        ref_id=f'{year}{month:02d}-{key}',
                        fiscal_year=fiscal_year,
                        tenant=tenant,
                        user=admin_user,
                        force_posted=True,
                    )
                    journal_count += 1

        seed_year_months(2025, fy2025, through_month=12)
        seed_year_months(2026, fy2026, through_month=8)

        self.stdout.write(self.style.SUCCESS(
            f'Done — {TENANT_NAME} ({TENANT_SLUG})\n'
            f'  FY 2568 (2025): open, not closed\n'
            f'  FY 2569 (2026): active, open, not closed\n'
            f'  Journals created: {journal_count}\n'
            f'  Login: {ADMIN_USERNAME} / {ADMIN_PASSWORD}\n'
            f'  URL: /{TENANT_SLUG}/dashboard/'
        ))
