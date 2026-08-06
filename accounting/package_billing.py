"""Create Customer + tax Invoice for package payments in the platform billing tenant."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.utils import timezone

from .models import (
    AppSetting,
    CompanySetting,
    Customer,
    Invoice,
    InvoiceItem,
    PackageApplicant,
    Quotation,
    QuotationItem,
)
from .services import next_no


TWOPLACES = Decimal('0.01')


def get_billing_tenant():
    app = AppSetting.get_singleton()
    if app.billing_tenant_id:
        return app.billing_tenant
    return None


def get_quotation_tenant():
    """Tenant that receives package-request quotations (defaults to billing tenant)."""
    app = AppSetting.get_singleton()
    if app.package_quotation_tenant_id:
        return app.package_quotation_tenant
    return get_billing_tenant()


def load_payer_defaults(tenant, user=None):
    """Defaults for payment page from CompanySetting / applicant / user."""
    company_name = tenant.name if tenant else ''
    address = ''
    tax_id = ''
    phone = ''
    email = ''
    contact_name = ''

    cs = None
    if tenant:
        try:
            cs = CompanySetting.objects.filter(tenant=tenant).first()
        except Exception:
            cs = None
    if cs:
        company_name = cs.company_name or company_name
        address = cs.address or ''
        tax_id = cs.tax_id or ''
        phone = cs.phone or ''
        email = cs.email or ''

    applicant = None
    if tenant:
        applicant = PackageApplicant.objects.filter(tenant=tenant).first()
    if applicant:
        company_name = applicant.company_name or company_name
        address = applicant.address or address
        tax_id = applicant.tax_id or tax_id
        phone = applicant.phone or phone
        email = applicant.email or email
        contact_name = applicant.applicant_full_name or contact_name

    if user is not None:
        contact_name = contact_name or ' '.join(
            p for p in [(user.first_name or '').strip(), (user.last_name or '').strip()] if p
        ).strip()
        email = email or (user.email or '')
        profile = getattr(user, 'profile', None)
        if profile and getattr(profile, 'phone', None):
            phone = phone or profile.phone

    return {
        'payer_company_name': (company_name or '').strip(),
        'payer_address': (address or '').strip(),
        'payer_tax_id': (tax_id or '').strip(),
        'payer_contact_name': (contact_name or '').strip(),
        'payer_phone': (phone or '').strip(),
        'payer_email': (email or '').strip(),
    }


def apply_payer_to_payment(payment, data):
    payment.payer_company_name = (data.get('payer_company_name') or '').strip()[:255]
    payment.payer_address = (data.get('payer_address') or '').strip()
    payment.payer_tax_id = (data.get('payer_tax_id') or '').strip()[:50]
    payment.payer_contact_name = (data.get('payer_contact_name') or '').strip()[:255]
    payment.payer_phone = (data.get('payer_phone') or '').strip()[:50]
    payment.payer_email = (data.get('payer_email') or '').strip()[:254]


def sync_payer_to_tenant_company(tenant, payment):
    """Keep paying tenant CompanySetting in sync with confirmed billing details."""
    if not tenant:
        return
    cs, _ = CompanySetting.objects.get_or_create(tenant=tenant)
    changed = []
    mapping = [
        ('company_name', payment.payer_company_name),
        ('address', payment.payer_address),
        ('tax_id', payment.payer_tax_id),
        ('phone', payment.payer_phone),
        ('email', payment.payer_email),
    ]
    for field, value in mapping:
        if value and getattr(cs, field, '') != value:
            setattr(cs, field, value)
            changed.append(field)
    if changed:
        cs.save(update_fields=changed)


def _customer_code_for_tenant(subscriber_tenant):
    slug = (subscriber_tenant.slug if subscriber_tenant else 'cust')[:12].upper()
    return f'PKG-{slug}'[:20]


@transaction.atomic
def upsert_platform_customer(payment):
    """
    Create/update Customer in AppSetting.billing_tenant from payment payer fields.
    Returns Customer or None if billing tenant not configured.
    """
    billing_tenant = get_billing_tenant()
    if billing_tenant is None:
        return None
    return upsert_tenant_customer(payment, billing_tenant, link_payment=True)


@transaction.atomic
def upsert_tenant_customer(payment, tenant, *, link_payment=True):
    """Create/update Customer in the given tenant from payment payer fields."""
    if tenant is None:
        return None

    name = payment.payer_company_name or (payment.tenant.name if payment.tenant_id else '') or 'ลูกค้าแพ็กเกจ'
    code = _customer_code_for_tenant(payment.tenant)
    customer = None
    if link_payment and payment.customer_id and payment.customer and payment.customer.tenant_id == tenant.id:
        customer = payment.customer
    if customer is None and payment.payer_tax_id:
        customer = Customer.objects.filter(
            tenant=tenant, tax_id=payment.payer_tax_id,
        ).order_by('id').first()
    if customer is None:
        customer = Customer.objects.filter(tenant=tenant, code=code).first()
    if customer is None:
        base = code
        n = 1
        while Customer.objects.filter(tenant=tenant, code=code).exists():
            code = f'{base[:16]}{n}'[:20]
            n += 1
        customer = Customer(tenant=tenant, code=code)

    customer.name = name[:255]
    customer.tax_id = (payment.payer_tax_id or '')[:50]
    customer.address = payment.payer_address or ''
    customer.phone = (payment.payer_phone or '')[:50]
    customer.email = (payment.payer_email or '')[:254]
    if not customer.branch_code:
        customer.branch_code = '00000'
    customer.save()

    if link_payment:
        payment.customer = customer
        payment.save(update_fields=['customer'])
    return customer


def _split_vat_inclusive(total, vat_rate):
    total = Decimal(total or 0).quantize(TWOPLACES)
    rate = Decimal(vat_rate or 0)
    if rate <= 0 or total <= 0:
        return total, Decimal('0.00'), total
    divisor = Decimal('1') + (rate / Decimal('100'))
    subtotal = (total / divisor).quantize(TWOPLACES, rounding=ROUND_HALF_UP)
    vat = (total - subtotal).quantize(TWOPLACES)
    return subtotal, vat, total


@transaction.atomic
def create_package_tax_invoice(payment):
    """
    Issue tax invoice in billing tenant for approved package payment.
    Amount is treated as VAT-inclusive when billing company is VAT-registered.
    """
    if payment.invoice_id:
        return payment.invoice

    billing_tenant = get_billing_tenant()
    if billing_tenant is None:
        return None

    customer = payment.customer or upsert_platform_customer(payment)
    if customer is None:
        return None

    cs = CompanySetting.objects.filter(tenant=billing_tenant).first()
    vat_rate = Decimal(getattr(cs, 'vat_rate', None) or '7.00')
    if cs and not getattr(cs, 'is_vat_registered', True):
        vat_rate = Decimal('0.00')

    subtotal, vat, total = _split_vat_inclusive(payment.amount, vat_rate)
    today = timezone.localdate()
    inv_no = next_no('INV', Invoice, 'inv_no', billing_tenant)
    contact = payment.payer_contact_name or ''
    note_parts = [
        f'ชำระแพ็กเกจ {payment.package.name}',
        f'Tenant: {payment.tenant.slug if payment.tenant_id else "-"}',
    ]
    if contact:
        note_parts.append(f'ผู้ติดต่อ: {contact}')
    if payment.payer_phone:
        note_parts.append(f'โทร: {payment.payer_phone}')

    invoice = Invoice.objects.create(
        tenant=billing_tenant,
        inv_no=inv_no,
        idate=today,
        due_date=today,
        customer=customer,
        subtotal=subtotal,
        discount=Decimal('0.00'),
        vat=vat,
        total=total,
        status='paid',
        payment_date=today,
        reference_doc=f'PKG-PAY-{payment.pk}',
        note='\n'.join(note_parts),
    )
    unit_price = subtotal
    InvoiceItem.objects.create(
        invoice=invoice,
        description=f'ค่าบริการแพ็กเกจ {payment.package.name} ({payment.get_billing_kind_display()})',
        unit='รายการ',
        qty=Decimal('1.00'),
        price=unit_price,
        amount=unit_price,
    )
    payment.invoice = invoice
    payment.save(update_fields=['invoice'])
    return invoice


def _quotation_line_description(payment, period_days):
    package = payment.package
    kind_label = payment.get_billing_kind_display()
    if payment.billing_kind == 'upgrade_diff':
        return f'ค่าบริการอัปเกรดแพ็กเกจ Biz-Flow {package.name} ({kind_label})'
    return (
        f'ค่าบริการแพ็กเกจ Biz-Flow {package.name} ({kind_label}) '
        f'ระยะเวลา {period_days} วัน'
    )


def _package_quotation_fields(payment):
    """Shared field calculation for preview and saved quotation."""
    quotation_tenant = get_quotation_tenant()
    if quotation_tenant is None:
        return None, 'ยังไม่ได้ตั้ง Tenant รับใบเสนอราคา (Super Admin → ตั้งค่าบริษัท → Tenant ใบเสนอราคา)'

    if not payment.payer_company_name:
        defaults = load_payer_defaults(payment.tenant, payment.user)
        apply_payer_to_payment(payment, defaults)

    cs = CompanySetting.objects.filter(tenant=quotation_tenant).first()
    vat_rate = Decimal(getattr(cs, 'vat_rate', None) or '7.00')
    if cs and not getattr(cs, 'is_vat_registered', True):
        vat_rate = Decimal('0.00')

    subtotal, vat, total = _split_vat_inclusive(payment.amount, vat_rate)
    today = timezone.localdate()
    valid_until = today + timedelta(days=30)
    period_days = payment.package.billing_period_days() or 365
    line_desc = _quotation_line_description(payment, period_days)

    note_parts = [
        f'ใบเสนอราคาค่าบริการแพ็กเกจ {payment.package.name}',
        f'Tenant: {payment.tenant.slug if payment.tenant_id else "-"}',
    ]
    if payment.payer_contact_name:
        note_parts.append(f'ผู้ติดต่อ: {payment.payer_contact_name}')
    if payment.payer_phone:
        note_parts.append(f'โทร: {payment.payer_phone}')

    return {
        'quotation_tenant': quotation_tenant,
        'subtotal': subtotal,
        'vat': vat,
        'total': total,
        'qdate': today,
        'valid_until': valid_until,
        'line_desc': line_desc,
        'note': '\n'.join(note_parts),
        'payment_terms': (
            'ชำระเงินผ่าน PromptPay ภายใน 30 วันนับจากวันที่ใบเสนอราคา\n'
            'ออกใบกำกับภาษีหลังได้รับการอนุมัติการชำระเงิน'
        ),
        'project_name': f'Biz-Flow แพ็กเกจ {payment.package.name}',
        'reference_doc': f'PKG-QT-{payment.pk}',
        'period_days': period_days,
    }, None


class _PreviewCustomer:
    def __init__(self, payment):
        self.name = payment.payer_company_name or (payment.tenant.name if payment.tenant_id else 'ลูกค้า')
        self.address = payment.payer_address or ''
        self.tax_id = payment.payer_tax_id or ''


class _PreviewQuotationItem:
    def __init__(self, line_desc, subtotal):
        self.line_no = '1'
        self.description = line_desc
        self.unit = 'รายการ'
        self.qty = Decimal('1.00')
        self.unit_price = subtotal
        self.amount = subtotal
        self.product = None
        self.product_id = None


class _PreviewQuotation:
    def __init__(self, fields, payment):
        self.quot_no = '(รอออกเลขเมื่อยืนยัน)'
        self.qdate = fields['qdate']
        self.valid_until = fields['valid_until']
        self.customer = _PreviewCustomer(payment)
        self.subtotal = fields['subtotal']
        self.discount = Decimal('0.00')
        self.discount_type = 'amount'
        self.discount_percent = Decimal('0.00')
        self.vat = fields['vat']
        self.total = fields['total']
        self.vat_type = 'exclusive'
        self.project_name = fields['project_name']
        self.reference_doc = fields['reference_doc']
        self.payment_terms = fields['payment_terms']
        self.note = fields['note']
        self.status = 'draft'
        self.salesperson = None

    def get_status_display(self):
        return 'ตัวอย่าง (ยังไม่บันทึก)'


def build_package_quotation_preview(payment):
    """
    Build in-memory quotation preview (not saved yet).
    Returns (preview_quot, items, quotation_tenant, error).
    """
    fields, error = _package_quotation_fields(payment)
    if error:
        return None, [], None, error

    quot = _PreviewQuotation(fields, payment)
    items = [_PreviewQuotationItem(fields['line_desc'], fields['subtotal'])]
    return quot, items, fields['quotation_tenant'], None


@transaction.atomic
def create_package_quotation(payment, *, billing_info=None):
    """
    Save quotation in billing tenant (e.g. PS Evolution) after user confirms preview.
    Returns (Quotation, error_message).
    """
    fields, error = _package_quotation_fields(payment)
    if error:
        return None, error

    quotation_tenant = fields['quotation_tenant']
    if not payment.payer_company_name:
        payment.save()

    customer = upsert_tenant_customer(payment, quotation_tenant, link_payment=False)
    if customer is None:
        return None, 'ไม่สามารถบันทึกลูกค้าได้ — กรุณากรอกชื่อบริษัทในหน้าชำระเงิน'

    subtotal = fields['subtotal']
    vat = fields['vat']
    total = fields['total']
    today = fields['qdate']
    valid_until = fields['valid_until']
    line_desc = fields['line_desc']
    note = fields['note']
    payment_terms = fields['payment_terms']
    project_name = fields['project_name']
    reference_doc = fields['reference_doc']

    quot = payment.quotation
    if quot is not None and quot.tenant_id != quotation_tenant.id:
        quot = None

    if quot is None:
        quot_no = next_no('QT', Quotation, 'quot_no', quotation_tenant)
        quot = Quotation.objects.create(
            tenant=quotation_tenant,
            quot_no=quot_no,
            qdate=today,
            valid_until=valid_until,
            customer=customer,
            subtotal=subtotal,
            discount=Decimal('0.00'),
            vat=vat,
            total=total,
            vat_type='exclusive',
            project_name=project_name,
            reference_doc=reference_doc,
            payment_terms=payment_terms,
            note=note,
            status='sent',
        )
        QuotationItem.objects.create(
            quotation=quot,
            line_no='1',
            description=line_desc,
            unit='รายการ',
            qty=Decimal('1.00'),
            unit_price=subtotal,
            amount=subtotal,
        )
        payment.quotation = quot
        payment.save(update_fields=['quotation'])
        return quot, None

    quot.qdate = today
    quot.valid_until = valid_until
    quot.customer = customer
    quot.subtotal = subtotal
    quot.vat = vat
    quot.total = total
    quot.project_name = project_name
    quot.reference_doc = reference_doc
    quot.payment_terms = payment_terms
    quot.note = note
    quot.status = 'sent'
    quot.save()

    item = quot.items.order_by('id').first()
    if item is None:
        QuotationItem.objects.create(
            quotation=quot,
            line_no='1',
            description=line_desc,
            unit='รายการ',
            qty=Decimal('1.00'),
            unit_price=subtotal,
            amount=subtotal,
        )
    else:
        item.description = line_desc
        item.unit_price = subtotal
        item.amount = subtotal
        item.save(update_fields=['description', 'unit_price', 'amount'])

    return quot, None
