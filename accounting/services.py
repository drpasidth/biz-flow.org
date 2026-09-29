from decimal import Decimal
from pathlib import Path

from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Max, Q, Sum

from .models import Account, FiscalYear, Invoice, Journal, JournalAttachment, JournalLine, Payment, Product, Purchase, Receipt


def thb(value):
    amount = value or Decimal('0.00')
    return f'฿{amount:,.2f}'


def resolve_account_code(tenant, preferred_codes, keywords=None, account_types=None, exclude_keywords=None):
    accounts = Account.objects.filter(tenant=tenant, is_active=True)
    if account_types:
        accounts = accounts.filter(type__in=account_types)
    if exclude_keywords:
        for word in exclude_keywords:
            accounts = accounts.exclude(name__icontains=word)
    if keywords:
        for keyword in keywords:
            match = accounts.filter(name__icontains=keyword).order_by('code').first()
            if match:
                return match.code
    for code in preferred_codes:
        if accounts.filter(code=code).exists():
            return code
    if account_types:
        fallback = accounts.filter(type__in=account_types).order_by('code').first()
        if fallback:
            return fallback.code
    raise ValueError(
        f'ไม่พบบัญชีที่ใช้ลงรายการ ({", ".join(preferred_codes)}) — กรุณาเพิ่มในผังบัญชีก่อน'
    )


def resolve_cogs_account(tenant):
    return resolve_account_code(
        tenant,
        preferred_codes=['5001', '5100', '5000'],
        keywords=['ต้นทุนขาย'],
        account_types=['cogs'],
    )


def resolve_inventory_account(tenant):
    return resolve_account_code(
        tenant,
        preferred_codes=['1301', '1300'],
        keywords=['สินค้าคงเหลือ', 'inventory'],
        account_types=['asset'],
        exclude_keywords=['ลูกหนี้', 'เงินสด', 'ธนาคาร'],
    )


def resolve_labor_expense_account(tenant):
    return resolve_account_code(
        tenant,
        preferred_codes=['6201', '6001'],
        keywords=['เงินเดือน', 'ค่าแรง'],
        account_types=['expense'],
    )


DOC_NUMBER_DEFAULTS = {
    'quotation': {'prefix': 'QT', 'format': '{PREFIX}{SEQ}', 'digits': 5},
    'invoice': {'prefix': 'INV', 'format': '{PREFIX}{SEQ}', 'digits': 5},
    'receipt': {'prefix': 'REC', 'format': '{PREFIX}{SEQ}', 'digits': 5},
    'delivery_note': {'prefix': 'DN', 'format': '{PREFIX}{SEQ}', 'digits': 5},
}

# Legacy next_no() prefixes → configured doc keys
DOC_PREFIX_TO_KEY = {
    'QT': 'quotation',
    'INV': 'invoice',
    'REC': 'receipt',
    'DN': 'delivery_note',
    'quotation': 'quotation',
    'invoice': 'invoice',
    'receipt': 'receipt',
    'delivery_note': 'delivery_note',
}


def next_no(prefix, model, field_name, tenant=None):
    """
    Next document number for a prefix (e.g. JV00001, VJ00001, INV00012).

    Sales docs (QT/INV/REC/DN) use CompanySetting prefix/format/digits.
    Other prefixes keep classic ``prefix + 5-digit`` sequence.

    Must filter by prefix: Journal stores both JV (real) and VJ (virtual) in the
    same ``entry_no`` column. Lexicographic Max() would pick VJ* over JV* and
    collide with existing real JV numbers when posting virtual → real.
    """
    doc_key = DOC_PREFIX_TO_KEY.get(prefix)
    if doc_key:
        return next_configured_no(tenant, doc_key, model, field_name)

    qs = model.objects.all()
    if tenant is not None:
        qs = qs.filter(tenant=tenant)
    qs = qs.filter(**{f'{field_name}__startswith': prefix})
    current = qs.aggregate(value=Max(field_name))['value']
    if current:
        text = str(current)
        suffix = text[len(prefix):] if text.startswith(prefix) else text
        digits = ''.join(ch for ch in suffix if ch.isdigit())
        seq = int(digits or '0') + 1
    else:
        seq = 1
    # Skip any legacy gaps / collisions (e.g. unpadded numbers, races)
    while True:
        candidate = f'{prefix}{seq:05d}'
        exists_qs = model.objects.filter(**{field_name: candidate})
        if tenant is not None:
            exists_qs = exists_qs.filter(tenant=tenant)
        if not exists_qs.exists():
            return candidate
        seq += 1


def get_numbering_mode(tenant, doc_key):
    """doc_key: quotation | invoice | receipt | delivery_note"""
    cfg = get_numbering_config(tenant, doc_key)
    return cfg['mode']


def get_numbering_config(tenant, doc_key):
    """Return mode/prefix/format/digits for a sales document type."""
    defaults = DOC_NUMBER_DEFAULTS.get(doc_key) or DOC_NUMBER_DEFAULTS['invoice']
    result = {
        'mode': 'auto',
        'prefix': defaults['prefix'],
        'format': defaults['format'],
        'digits': defaults['digits'],
    }
    if not tenant:
        return result
    from .models import CompanySetting
    settings_obj = CompanySetting.objects.filter(tenant=tenant).first()
    if not settings_obj:
        return result
    mode = getattr(settings_obj, f'{doc_key}_numbering_mode', 'auto') or 'auto'
    prefix = (getattr(settings_obj, f'{doc_key}_number_prefix', '') or '').strip() or defaults['prefix']
    fmt = (getattr(settings_obj, f'{doc_key}_number_format', '') or '').strip() or defaults['format']
    digits = int(getattr(settings_obj, f'{doc_key}_number_digits', defaults['digits']) or defaults['digits'])
    if digits not in (4, 5):
        digits = defaults['digits']
    if '{seq}' in fmt and '{SEQ}' not in fmt:
        fmt = fmt.replace('{seq}', '{SEQ}')
    if '{SEQ}' not in fmt:
        fmt = f'{fmt}{{SEQ}}' if fmt.endswith(('-', '/', '_')) else f'{fmt}{{SEQ}}'
    result.update({'mode': mode, 'prefix': prefix, 'format': fmt, 'digits': digits})
    return result


def _number_date_tokens(doc_date):
    from datetime import date as date_cls
    d = doc_date or date_cls.today()
    if hasattr(d, 'year'):
        year, month, day = d.year, d.month, d.day
    else:
        today = date_cls.today()
        year, month, day = today.year, today.month, today.day
    return {
        '{PREFIX}': '',  # filled by caller
        '{YYYY}': f'{year:04d}',
        '{YY}': f'{year % 100:02d}',
        '{MM}': f'{month:02d}',
        '{DD}': f'{day:02d}',
    }


def render_doc_number(fmt, prefix, seq, digits, doc_date=None):
    """Build final document number from format template."""
    tokens = _number_date_tokens(doc_date)
    tokens['{PREFIX}'] = prefix or ''
    tokens['{SEQ}'] = f'{int(seq):0{int(digits)}d}'
    out = fmt or '{PREFIX}{SEQ}'
    for key, value in tokens.items():
        out = out.replace(key, value)
        out = out.replace(key.lower(), value)  # tolerate lowercase tokens in template
    return out


def _number_series_stem(fmt, prefix, doc_date=None):
    """Prefix of the number series used to find the next running SEQ."""
    tokens = _number_date_tokens(doc_date)
    tokens['{PREFIX}'] = prefix or ''
    # Split on SEQ token (case-insensitive)
    upper = (fmt or '{PREFIX}{SEQ}')
    marker = '{SEQ}'
    idx = upper.upper().find('{SEQ}')
    if idx < 0:
        stem_fmt = upper
    else:
        # Use original-case slice before {SEQ}/{seq}
        raw = fmt or '{PREFIX}{SEQ}'
        # find actual marker in raw
        low = raw.lower()
        pos = low.find('{seq}')
        stem_fmt = raw[:pos] if pos >= 0 else raw
    out = stem_fmt
    for key, value in tokens.items():
        if key == '{SEQ}':
            continue
        out = out.replace(key, value)
        out = out.replace(key.lower(), value)
    return out


def next_configured_no(tenant, doc_key, model, field_name, doc_date=None):
    """Next auto number using CompanySetting prefix/format/digits."""
    cfg = get_numbering_config(tenant, doc_key)
    prefix = cfg['prefix']
    fmt = cfg['format']
    digits = cfg['digits']
    stem = _number_series_stem(fmt, prefix, doc_date)

    qs = model.objects.all()
    if tenant is not None:
        qs = qs.filter(tenant=tenant)
    if stem:
        qs = qs.filter(**{f'{field_name}__startswith': stem})
    current = qs.aggregate(value=Max(field_name))['value']
    seq = 1
    if current:
        text = str(current)
        # Prefer digits after stem; else trailing digit run
        suffix = text[len(stem):] if stem and text.startswith(stem) else text
        digit_run = ''.join(ch for ch in suffix if ch.isdigit())
        if not digit_run:
            # fallback: trailing digits of whole value
            i = len(text)
            while i > 0 and text[i - 1].isdigit():
                i -= 1
            digit_run = text[i:]
        seq = int(digit_run or '0') + 1

    while True:
        candidate = render_doc_number(fmt, prefix, seq, digits, doc_date)
        exists_qs = model.objects.filter(**{field_name: candidate})
        if tenant is not None:
            exists_qs = exists_qs.filter(tenant=tenant)
        if not exists_qs.exists():
            return candidate
        seq += 1


def resolve_configured_doc_no(tenant, doc_key, model, field_name, doc_date=None, manual_value=''):
    """Allocate document number from settings (auto format or manual value)."""
    cfg = get_numbering_config(tenant, doc_key)
    if cfg['mode'] == 'manual':
        value = (manual_value or '').strip()
        if not value:
            raise ValueError('กรุณาระบุเลขที่เอกสาร')
        qs = model.objects.filter(**{field_name: value})
        if tenant is not None:
            qs = qs.filter(tenant=tenant)
        if qs.exists():
            raise ValueError(f'เลขที่เอกสาร {value} มีอยู่แล้วในระบบ')
        return value
    return next_configured_no(tenant, doc_key, model, field_name, doc_date=doc_date)


def resolve_doc_no(prefix, model, field_name, tenant, mode='auto', manual_value='', doc_date=None):
    """Return document number for auto or manual mode.

    When *prefix* is a known sales doc key/prefix (QT/INV/REC/DN),
    uses CompanySetting prefix/format/digits. Otherwise falls back to classic
    ``prefix + 5-digit`` sequence (JV, PO, …).
    """
    doc_key = DOC_PREFIX_TO_KEY.get(prefix)
    if doc_key:
        if (mode or 'auto') == 'manual':
            return resolve_configured_doc_no(
                tenant, doc_key, model, field_name,
                doc_date=doc_date, manual_value=manual_value,
            )
        return next_configured_no(tenant, doc_key, model, field_name, doc_date=doc_date)

    if (mode or 'auto') == 'manual':
        value = (manual_value or '').strip()
        if not value:
            raise ValueError('กรุณาระบุเลขที่เอกสาร')
        qs = model.objects.filter(**{field_name: value})
        if tenant is not None:
            qs = qs.filter(tenant=tenant)
        if qs.exists():
            raise ValueError(f'เลขที่เอกสาร {value} มีอยู่แล้วในระบบ')
        return value
    return next_no(prefix, model, field_name, tenant)


def normalize_wht_certificate_no(value):
    """Normalize WHT doc no to mm-xxx when possible; otherwise keep trimmed text."""
    import re
    raw = (value or '').strip()
    if not raw:
        return ''
    match = re.match(r'^(\d{1,2})\s*[-/]\s*(\d{1,6})$', raw)
    if match:
        return f'{int(match.group(1)):02d}-{int(match.group(2)):03d}'
    return raw


def next_wht_certificate_no(tenant, cert_date):
    """
    Monthly running number: mm-xxx (e.g. 07-001).
    Running resets each calendar month and is unique within that month for the tenant.
    """
    from .models import WithholdingTaxCertificate

    if not cert_date:
        from datetime import date as _date
        cert_date = _date.today()
    month = int(cert_date.month)
    year = int(cert_date.year)
    prefix = f'{month:02d}-'
    existing = WithholdingTaxCertificate.objects.filter(
        tenant=tenant,
        certificate_date__year=year,
        certificate_date__month=month,
        certificate_no__startswith=prefix,
    ).values_list('certificate_no', flat=True)
    max_run = 0
    for no in existing:
        normalized = normalize_wht_certificate_no(no)
        parts = normalized.split('-')
        if len(parts) == 2 and parts[0] == f'{month:02d}':
            try:
                max_run = max(max_run, int(parts[1]))
            except ValueError:
                continue
    return f'{month:02d}-{max_run + 1:03d}'


def wht_certificate_no_is_unique(tenant, certificate_no, cert_date, *, exclude_pk=None):
    """True if certificate_no is free within the same tenant + year/month."""
    from .models import WithholdingTaxCertificate

    if not tenant or not certificate_no or not cert_date:
        return True
    qs = WithholdingTaxCertificate.objects.filter(
        tenant=tenant,
        certificate_no=certificate_no,
        certificate_date__year=cert_date.year,
        certificate_date__month=cert_date.month,
    )
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return not qs.exists()


# ref_types that must hit the real GL immediately (no virtual staging)
IMMEDIATE_JOURNAL_REF_TYPES = frozenset({
    'year_end_closing',
    'year_end_opening',
    'reverse_entry',
})

# ref_types that may post even when the calendar month is closed (year-end only)
FISCAL_MONTH_CLOSE_BYPASS_REF_TYPES = frozenset({
    'year_end_closing',
    'year_end_opening',
})


def fiscal_month_period_label(jdate):
    """Thai month label e.g. ม.ค. 2568."""
    if not jdate:
        return ''
    thai_months = (
        '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
        'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
    )
    return f'{thai_months[jdate.month]} {jdate.year + 543}'


def is_fiscal_month_closed(tenant, jdate):
    """True when the calendar month of jdate is locked via FiscalMonthClose."""
    if not tenant or not jdate:
        return False
    from .models import FiscalMonthClose
    return FiscalMonthClose.objects.filter(
        tenant=tenant, year=jdate.year, month=jdate.month,
    ).exists()


def assert_fiscal_month_open(tenant, jdate):
    """Raise ValueError if jdate falls in a closed accounting month."""
    if not tenant or not jdate:
        return
    if is_fiscal_month_closed(tenant, jdate):
        label = fiscal_month_period_label(jdate)
        raise ValueError(
            f'เดือน {label} ปิดงวดแล้ว แก้ไขไม่ได้ — '
            f'Tenant Admin ต้องเปิดงบที่หน้าปีงบประมาณก่อน'
        )


def resolve_fiscal_year_for_date(tenant, jdate):
    """Return the fiscal year whose date range contains jdate."""
    if not tenant or not jdate:
        return None
    from .models import FiscalYear
    return (
        FiscalYear.objects.filter(
            tenant=tenant,
            start_date__lte=jdate,
            end_date__gte=jdate,
        )
        .order_by('-start_date')
        .first()
    )


def assert_fiscal_year_open_for_journal(tenant, jdate, *, ref_type='manual'):
    """Block posting when jdate falls in a year-end closed fiscal year."""
    if ref_type in FISCAL_MONTH_CLOSE_BYPASS_REF_TYPES:
        return
    if not tenant or not jdate:
        return
    from accounting.date_display import format_tenant_date
    fy = resolve_fiscal_year_for_date(tenant, jdate)
    if fy is None:
        raise ValueError(
            f'วันที่ {format_tenant_date(jdate, tenant=tenant)} ไม่อยู่ในช่วงปีงบประมาณใด — '
            f'กรุณาสร้างปีงบประมาณที่ครอบคลุมวันนี้ก่อน'
        )
    if fy.is_closed or fy.year_end_status == 'posted':
        raise ValueError(
            f'ปีงบประมาณ {fy.year_label} ปิดบัญชีแล้ว — '
            f'ไม่สามารถบันทึกรายการวันที่ {format_tenant_date(jdate, tenant=tenant)} ได้'
        )


def assert_can_reverse_journal(tenant, source_journal, reverse_jdate=None):
    """Block reverse when the source or reverse posting date is in a closed month."""
    from datetime import date as date_cls

    if not source_journal:
        raise ValueError('ไม่พบรายการต้นทาง')
    assert_fiscal_year_open_for_journal(
        tenant, source_journal.jdate, ref_type=source_journal.ref_type or 'manual',
    )
    assert_fiscal_month_open(tenant, source_journal.jdate)
    reverse_on = reverse_jdate or date_cls.today()
    assert_fiscal_year_open_for_journal(tenant, reverse_on, ref_type='reverse_entry')
    assert_fiscal_month_open(tenant, reverse_on)


def assert_journal_editable(tenant, journal, *, new_jdate=None):
    """Block edit when the journal date (current or new) is in a closed month."""
    if not journal:
        raise ValueError('ไม่พบรายการ')
    assert_fiscal_year_open_for_journal(
        tenant, journal.jdate, ref_type=journal.ref_type or 'manual',
    )
    assert_fiscal_month_open(tenant, journal.jdate)
    if new_jdate and new_jdate != journal.jdate:
        assert_fiscal_year_open_for_journal(
            tenant, new_jdate, ref_type=journal.ref_type or 'manual',
        )
        assert_fiscal_month_open(tenant, new_jdate)


def iter_fiscal_year_months(fiscal_year):
    """Yield (year, month, start, end) for each calendar month overlapping the FY."""
    from calendar import monthrange
    from datetime import date

    cursor = fiscal_year.start_date.replace(day=1)
    end = fiscal_year.end_date
    guard = 0
    while cursor <= end and guard < 36:
        last_day = monthrange(cursor.year, cursor.month)[1]
        month_start = max(cursor, fiscal_year.start_date)
        month_end = min(date(cursor.year, cursor.month, last_day), end)
        yield cursor.year, cursor.month, month_start, month_end
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
        guard += 1


# จำนวนวัน (นับจาก jdate) ที่รายการค้างในสมุดเสมือนแล้วถือว่าเกินกำหนด Post
VIRTUAL_JOURNAL_STALE_DAYS = 10


def is_virtual_journal_enabled(tenant):
    """Company setting + package feature: stage journals before Post to real GL."""
    if not tenant:
        return False
    from .permissions import get_tenant_package_features
    if 'virtual_journals' not in get_tenant_package_features(tenant):
        return False
    from .models import CompanySetting
    settings_obj = CompanySetting.objects.filter(tenant=tenant).only('virtual_journal_enabled').first()
    return bool(settings_obj and settings_obj.virtual_journal_enabled)


def posted_lines(qs):
    """Restrict JournalLine queryset to journals already posted to the real GL."""
    return qs.filter(journal__is_posted=True)


def _attach_filefield_to_journal(journal, file_field, *, original_name='', content_type=''):
    """Duplicate a FileField onto JournalAttachment without sharing storage path."""
    if not journal or not file_field:
        return 0
    name = (original_name or '').strip() or Path(getattr(file_field, 'name', '') or 'attachment').name
    if JournalAttachment.objects.filter(journal=journal, original_name=name).exists():
        return 0
    try:
        file_field.open('rb')
        data = file_field.read()
    except Exception:
        return 0
    finally:
        try:
            file_field.close()
        except Exception:
            pass
    if not data:
        return 0
    JournalAttachment.objects.create(
        journal=journal,
        file=ContentFile(data, name=name),
        original_name=name,
        content_type=content_type or '',
    )
    return 1


def copy_related_attachments_to_journal(journal):
    """Copy source document files (PO attachment) onto the journal book."""
    if not journal:
        return 0
    ref_type = (journal.ref_type or '').strip()
    ref_id = (journal.ref_id or '').strip()
    copied = 0
    if ref_type == 'purchase' and ref_id:
        purchase = Purchase.objects.filter(tenant_id=journal.tenant_id, pur_no=ref_id).first()
        if purchase and purchase.attachment:
            copied += _attach_filefield_to_journal(
                journal,
                purchase.attachment,
                original_name=purchase.attachment_name or Path(purchase.attachment.name).name,
                content_type=purchase.attachment_content_type or '',
            )
        if purchase and purchase.payment_proof:
            copied += _attach_filefield_to_journal(
                journal,
                purchase.payment_proof,
                original_name=purchase.payment_proof_name or Path(purchase.payment_proof.name).name,
                content_type=purchase.payment_proof_content_type or '',
            )
    if ref_type == 'payment' and ref_id:
        payment = Payment.objects.filter(tenant_id=journal.tenant_id, pay_no=ref_id).first()
        if payment and payment.attachment:
            copied += _attach_filefield_to_journal(
                journal,
                payment.attachment,
                original_name=payment.attachment_name or Path(payment.attachment.name).name,
                content_type=payment.attachment_content_type or '',
            )
        elif payment and payment.purchase_id and getattr(payment.purchase, 'payment_proof', None):
            copied += _attach_filefield_to_journal(
                journal,
                payment.purchase.payment_proof,
                original_name=payment.purchase.payment_proof_name or Path(payment.purchase.payment_proof.name).name,
                content_type=payment.purchase.payment_proof_content_type or '',
            )
    if ref_type == 'payment_voucher' and ref_id:
        from .models import PaymentVoucherPayment
        settlement = PaymentVoucherPayment.objects.filter(
            tenant_id=journal.tenant_id, pay_no=ref_id,
        ).select_related('voucher').first()
        if settlement and settlement.attachment:
            copied += _attach_filefield_to_journal(
                journal,
                settlement.attachment,
                original_name=settlement.attachment_name or Path(settlement.attachment.name).name,
                content_type='',
            )
        if settlement and settlement.voucher_id:
            copied += _copy_payment_voucher_files_to_journal(journal, settlement.voucher)
    if ref_type == 'petty_cash_replenish' and ref_id:
        from .models import PettyCashReplenishment
        rep = PettyCashReplenishment.objects.filter(
            tenant_id=journal.tenant_id, rep_no=ref_id,
        ).first()
        if rep:
            copied += _copy_petty_cash_replenishment_files_to_journal(journal, rep)
    return copied


def _copy_payment_voucher_files_to_journal(journal, voucher):
    """Copy files attached to a payment voucher onto the journal book."""
    copied = 0
    for att in voucher.attachments.all():
        if not att.file:
            continue
        copied += _attach_filefield_to_journal(
            journal,
            att.file,
            original_name=att.original_name or Path(att.file.name).name,
        )
    return copied


def copy_payment_voucher_attachments_to_journals(voucher):
    """Push voucher files to journals of its settlements (files added after posting)."""
    if not voucher:
        return 0
    copied = 0
    for settlement in voucher.settlements.filter(is_void=False).select_related('journal'):
        if settlement.journal_id:
            copied += _copy_payment_voucher_files_to_journal(settlement.journal, voucher)
    return copied


def _copy_petty_cash_replenishment_files_to_journal(journal, replenishment):
    """Copy files from all vouchers in a replenishment onto the journal book."""
    if not journal or not replenishment:
        return 0
    copied = 0
    vouchers = replenishment.vouchers.prefetch_related('attachments')
    for voucher in vouchers:
        for att in voucher.attachments.all():
            if not att.file:
                continue
            # Prefix with voucher no so same filenames from different vouchers don't collide.
            base_name = att.original_name or Path(att.file.name).name
            display_name = f'{voucher.voucher_no}_{base_name}'
            copied += _attach_filefield_to_journal(
                journal,
                att.file,
                original_name=display_name,
            )
    return copied


def copy_petty_cash_attachments_to_journal(voucher):
    """Push a petty-cash voucher's files onto its replenishment journal (if already posted)."""
    if not voucher or not voucher.replenishment_id:
        return 0
    replenishment = voucher.replenishment
    journal = getattr(replenishment, 'journal', None)
    if journal is None and replenishment:
        from .models import PettyCashReplenishment
        replenishment = PettyCashReplenishment.objects.select_related('journal').filter(pk=replenishment.pk).first()
        journal = replenishment.journal if replenishment else None
    if not journal:
        return 0
    copied = 0
    for att in voucher.attachments.all():
        if not att.file:
            continue
        base_name = att.original_name or Path(att.file.name).name
        display_name = f'{voucher.voucher_no}_{base_name}'
        copied += _attach_filefield_to_journal(
            journal,
            att.file,
            original_name=display_name,
        )
    return copied


@transaction.atomic
@transaction.atomic
def post_journal(jdate, description, lines, ref_type='manual', ref_id='', fiscal_year=None, tenant=None, *, user=None, force_posted=False, force_virtual=False, fx_note=''):
    """
    Create a journal entry.

    When company setting ``virtual_journal_enabled`` is on, entries go to the
    virtual journal book (is_posted=False) until a tenant admin / superuser Posts
    them. When the setting is off, entries hit the real GL immediately.
    Year-end and reverse entries are always posted immediately.
    Pass ``force_virtual=True`` to stage in the virtual book even if the setting is off
    (used by auto journal / quick entry).
    ``fx_note`` stores multi-currency conversion text (GL amounts remain base currency).
    """
    from django.utils import timezone
    from .models import Account, FiscalYear, JobOrder
    fy = fiscal_year
    if jdate and tenant:
        assert_fiscal_year_open_for_journal(tenant, jdate, ref_type=ref_type)
        fy_for_date = resolve_fiscal_year_for_date(tenant, jdate)
        if fy_for_date is not None:
            fy = fy_for_date
    if fy is None:
        fy = FiscalYear.objects.filter(is_active=True, tenant=tenant).first() if tenant else FiscalYear.objects.filter(is_active=True).first()
    if fy is not None and (fy.is_closed or fy.year_end_status == 'posted'):
        raise ValueError(f'ปีงบประมาณ {fy.year_label} ถูกปิดบัญชีแล้ว ไม่สามารถบันทึกรายการเพิ่มได้')
    if ref_type not in FISCAL_MONTH_CLOSE_BYPASS_REF_TYPES:
        assert_fiscal_month_open(tenant, jdate)
        if ref_type == 'reverse_entry' and ref_id:
            from .models import Journal as JournalModel
            try:
                source = JournalModel.objects.filter(pk=int(ref_id), tenant=tenant).first()
            except (TypeError, ValueError):
                source = None
            if source:
                assert_fiscal_month_open(tenant, source.jdate)

    resolved_lines = []
    missing = []
    for line in lines:
        if len(line) >= 5:
            account_code, line_desc, debit, credit, job_order_id = line[:5]
        else:
            account_code, line_desc, debit, credit = line
            job_order_id = None
        try:
            account = Account.objects.get(code=account_code, tenant=tenant)
        except Account.DoesNotExist:
            missing.append(str(account_code or ''))
            continue
        job_order = None
        if job_order_id:
            job_order = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()
        resolved_lines.append((account, line_desc or '', debit, credit, job_order))
    if missing:
        raise ValueError(f'ไม่พบบัญชีรหัส: {", ".join(missing)} ใน Chart of Accounts — กรุณาเพิ่มบัญชีก่อนบันทึก')
    if not resolved_lines:
        raise ValueError('รายการไม่มีบรรทัดบัญชี')
    total_debit = sum((Decimal(str(debit or 0)) for _, _, debit, _, _ in resolved_lines), Decimal('0'))
    total_credit = sum((Decimal(str(credit or 0)) for _, _, _, credit, _ in resolved_lines), Decimal('0'))
    if total_debit != total_credit:
        raise ValueError(f'ยอดเดบิต/เครดิตไม่เท่ากัน (Dr {total_debit} / Cr {total_credit}) — ระบบบัญชีคู่')

    immediate = force_posted or (ref_type in IMMEDIATE_JOURNAL_REF_TYPES)
    if force_virtual and not force_posted and ref_type not in IMMEDIATE_JOURNAL_REF_TYPES:
        immediate = False
    elif not immediate and not is_virtual_journal_enabled(tenant):
        immediate = True
    prefix = 'JV' if immediate else 'VJ'
    entry_no = next_no(prefix, Journal, 'entry_no', tenant)

    now = timezone.now() if immediate else None
    journal = Journal.objects.create(
        tenant=tenant,
        entry_no=entry_no,
        jdate=jdate,
        description=(description or '')[:255],
        ref_type=ref_type,
        ref_id=(ref_id or '')[:50],
        fiscal_year=fy,
        is_posted=immediate,
        posted_at=now if immediate else None,
        posted_by=user if immediate else None,
        created_by=user,
        fx_note=(fx_note or '')[:255],
    )
    JournalLine.objects.bulk_create([
        JournalLine(
            journal=journal,
            account=account,
            description=(line_desc or '')[:255],
            debit=Decimal(str(debit or 0)),
            credit=Decimal(str(credit or 0)),
            job_order=job_order,
        )
        for account, line_desc, debit, credit, job_order in resolved_lines
    ])
    copy_related_attachments_to_journal(journal)
    return journal


@transaction.atomic
def commit_virtual_journal(journal, *, user=None):
    """Promote a virtual (unposted) journal into the real general ledger."""
    from django.utils import timezone
    from .models import FiscalYear

    if journal.is_posted:
        return journal
    assert_fiscal_year_open_for_journal(
        journal.tenant, journal.jdate, ref_type=journal.ref_type or 'manual',
    )
    fy = resolve_fiscal_year_for_date(journal.tenant, journal.jdate)
    if fy is None and journal.tenant_id:
        fy = journal.fiscal_year or FiscalYear.objects.filter(is_active=True, tenant=journal.tenant).first()
    if fy is not None and (fy.is_closed or fy.year_end_status == 'posted'):
        raise ValueError(f'ปีงบประมาณ {fy.year_label} ถูกปิดบัญชีแล้ว ไม่สามารถ Post รายการได้')
    assert_fiscal_month_open(journal.tenant, journal.jdate)

    lines = list(journal.lines.select_related('account'))
    if not lines:
        raise ValueError('รายการไม่มีบรรทัดบัญชี')
    total_debit = sum((line.debit or Decimal('0')) for line in lines)
    total_credit = sum((line.credit or Decimal('0')) for line in lines)
    if total_debit != total_credit:
        raise ValueError(f'ยอดเดบิต/เครดิตไม่เท่ากัน (Dr {total_debit} / Cr {total_credit})')

    # Allocate a real JV number when promoting from VJ
    # (next_no filters by JV prefix so it does not collide with VJ* sequence)
    if (journal.entry_no or '').startswith('VJ'):
        journal.entry_no = next_no('JV', Journal, 'entry_no', journal.tenant)

    journal.is_posted = True
    journal.posted_at = timezone.now()
    journal.posted_by = user
    if fy:
        journal.fiscal_year = fy
    journal.save()
    copy_related_attachments_to_journal(journal)
    return journal


def _fy_filter(qs, fiscal_year, prefix='journal__'):
    """Filter a JournalLine queryset by fiscal year date range."""
    if fiscal_year is not None:
        qs = qs.filter(**{
            f'{prefix}jdate__gte': fiscal_year.start_date,
            f'{prefix}jdate__lte': fiscal_year.end_date,
        })
    return qs


def _tenant_filter(qs, tenant):
    """Filter queryset by tenant."""
    if tenant is not None:
        qs = qs.filter(tenant=tenant)
    return qs


def account_balance(code, fiscal_year=None, tenant=None):
    try:
        account = Account.objects.get(code=code, tenant=tenant) if tenant else Account.objects.get(code=code)
    except Account.DoesNotExist:
        return Decimal('0.00')
    child_accounts = Account.objects.filter(parent=code, is_active=True).values_list('code', flat=True)
    account_codes = [code] + list(child_accounts)
    qs = JournalLine.objects.filter(account__code__in=account_codes)
    qs = posted_lines(qs)
    qs = _fy_filter(qs, fiscal_year)
    if tenant:
        qs = qs.filter(journal__tenant=tenant)
    totals = qs.aggregate(debit=Sum('debit'), credit=Sum('credit'))
    debit = totals['debit'] or Decimal('0.00')
    credit = totals['credit'] or Decimal('0.00')
    return debit - credit if account.normal == 'debit' else credit - debit


def get_balances(fiscal_year=None, tenant=None):
    balances = []
    accounts = Account.objects.filter(is_active=True)
    if tenant:
        accounts = accounts.filter(tenant=tenant)
    accounts = accounts.order_by('code')
    for account in accounts:
        qs = _fy_filter(account.journalline_set.filter(journal__is_posted=True), fiscal_year)
        totals = qs.aggregate(debit=Sum('debit'), credit=Sum('credit'))
        debit = totals['debit'] or Decimal('0.00')
        credit = totals['credit'] or Decimal('0.00')
        movement = debit - credit if account.normal == 'debit' else credit - debit
        opening = account.opening_balance or Decimal('0.00')
        # balance = period movement only (P&L / year-end close rely on this)
        # ending_balance = opening + movement (trial balance / accounts page)
        balances.append({
            'code': account.code,
            'name': account.name,
            'type': account.type,
            'normal': account.normal,
            'opening_balance': opening,
            'debit': debit,
            'credit': credit,
            'balance': movement,
            'ending_balance': opening + movement,
        })
    return balances


def dashboard_metrics(fiscal_year=None, tenant=None):
    balances = get_balances(fiscal_year, tenant=tenant)
    revenue = sum(item['balance'] for item in balances if item['type'] == 'revenue')
    cogs = sum(item['balance'] for item in balances if item['type'] == 'cogs')
    expense_total = sum(item['balance'] for item in balances if item['type'] == 'expense')
    gross_profit = revenue - cogs
    net_profit = gross_profit - expense_total
    cash_items = [item for item in balances if item['type'] == 'asset' and item['code'].startswith('11')]
    cash = sum(item['balance'] for item in cash_items)
    ar_items = [item for item in balances if item['type'] == 'asset' and item['code'].startswith('12')]
    ar = sum(item['balance'] for item in ar_items)
    ap_items = [item for item in balances if item['type'] == 'liability' and item['code'].startswith('21')]
    ap = sum(item['balance'] for item in ap_items)
    inv_items = [item for item in balances if item['type'] == 'asset' and item['code'].startswith('13')]
    inventory = sum(item['balance'] for item in inv_items)
    return {
        'cash': cash,
        'ar': ar,
        'ap': ap,
        'inventory': inventory,
        'revenue': revenue,
        'cogs': cogs,
        'gross_profit': gross_profit,
        'net_profit': net_profit,
    }


def open_invoices():
    return Invoice.objects.select_related('customer').filter(status='issued').order_by('due_date')


def open_purchases():
    return Purchase.objects.select_related('supplier').filter(status='issued').order_by('due_date')


def get_user_profile(user, tenant=None):
    """Return UserProfile for user (+ optional tenant). Prefer matching tenant."""
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    from .models import UserProfile
    qs = UserProfile.objects.filter(user=user).select_related('tenant')
    if tenant is not None:
        match = qs.filter(tenant=tenant).first()
        if match:
            return match
    return qs.first()


def ensure_superusers_are_tenant_admins(tenants=None):
    """
    Link every Django superuser as tenant_admin on every (active) tenant.
    Safe to call repeatedly.
    """
    from django.contrib.auth import get_user_model
    from .models import Tenant, UserProfile

    User = get_user_model()
    superusers = list(User.objects.filter(is_superuser=True, is_active=True))
    if not superusers:
        return 0
    if tenants is None:
        tenants = list(Tenant.objects.filter(is_active=True))
    else:
        tenants = list(tenants)
    created = 0
    for tenant in tenants:
        if not tenant:
            continue
        for user in superusers:
            _, was_created = UserProfile.objects.get_or_create(
                user=user,
                tenant=tenant,
                defaults={
                    'role': 'tenant_admin',
                    'onboarding_completed': True,
                },
            )
            if was_created:
                created += 1
            else:
                # Ensure role stays tenant_admin for superuser memberships
                profile = UserProfile.objects.filter(user=user, tenant=tenant).first()
                if profile and profile.role != 'tenant_admin':
                    profile.role = 'tenant_admin'
                    profile.save(update_fields=['role'])
    return created


def is_tenant_admin_user(user, tenant=None):
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if user.is_superuser:
        return True
    return is_tenant_admin_member(user, tenant)


def is_tenant_admin_member(user, tenant=None):
    """True only when user has tenant_admin role on the tenant (not superuser bypass)."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    from .models import UserProfile
    qs = UserProfile.objects.filter(user=user, role='tenant_admin')
    if tenant is not None:
        return qs.filter(tenant=tenant).exists()
    return qs.exists()


def resolve_retained_earnings_account(tenant):
    return resolve_account_code(
        tenant,
        preferred_codes=['3002'],
        keywords=['กำไรสะสม', 'retained earnings'],
        account_types=['equity'],
    )


def build_year_end_checklist(tenant, fiscal_year, *, all_fiscal_years, closed_months):
    """
    Pre-close checklist for a fiscal year.
    ``ready`` is True when all required items pass (warnings may remain).
    """
    items = []

    next_fys = [
        fy for fy in all_fiscal_years
        if not fy.is_closed and fy.year_end_status != 'posted'
        and fy.id != fiscal_year.id
        and fy.start_date > fiscal_year.end_date
    ]
    items.append({
        'level': 'required',
        'ok': bool(next_fys),
        'title': 'มีปีงบประมาณถัดไปสำหรับยกยอด',
        'detail': (
            'พร้อม: ' + ', '.join(fy.year_label for fy in next_fys)
            if next_fys else
            'ยังไม่มี — สร้างปีงบประมาณใหม่ที่เริ่มหลัง '
            f'{fiscal_year.end_date.strftime("%d/%m/%Y")} ก่อนอนุมัติ'
        ),
    })

    re_code = resolve_retained_earnings_account(tenant)
    items.append({
        'level': 'required',
        'ok': bool(re_code),
        'title': 'มีบัญชีกำไรสะสมในผังบัญชี',
        'detail': f'ใช้รหัส {re_code}' if re_code else 'ไม่พบบัญชี 3002 / กำไรสะสม — เพิ่มในผังบัญชีก่อน',
    })

    preview_error = ''
    try:
        prepare_year_end_close(tenant, fiscal_year)
        preview_ok = True
    except Exception as exc:
        preview_ok = False
        preview_error = str(exc)
    items.append({
        'level': 'required',
        'ok': preview_ok,
        'title': 'คำนวณรายการปิดบัญชีสิ้นปีได้',
        'detail': preview_error or 'พร้อมสร้างใบปิดปีและใบยกยอดต้นปีถัดไป',
    })

    open_months_with_jv = []
    for year_i, month_i, month_start, month_end in iter_fiscal_year_months(fiscal_year):
        if (year_i, month_i) in closed_months:
            continue
        jv_count = Journal.objects.filter(
            tenant=tenant,
            is_posted=True,
            jdate__gte=month_start,
            jdate__lte=month_end,
        ).count()
        if jv_count > 0:
            open_months_with_jv.append(f'{fiscal_month_period_label(month_start)} ({jv_count} JV)')
    items.append({
        'level': 'warn',
        'ok': not open_months_with_jv,
        'title': 'ปิดงบเดือนที่มียอดแล้ว (แนะนำ)',
        'detail': (
            'ปิดงบเดือนครบสำหรับเดือนที่มีรายการแล้ว'
            if not open_months_with_jv else
            'เดือนที่ยังเปิดแต่มี JV: ' + ', '.join(open_months_with_jv)
        ),
    })

    vj_pending = Journal.objects.filter(
        tenant=tenant,
        is_posted=False,
        jdate__gte=fiscal_year.start_date,
        jdate__lte=fiscal_year.end_date,
    ).count()
    items.append({
        'level': 'warn',
        'ok': vj_pending == 0,
        'title': 'ไม่มีรายการสมุดเสมือนค้างในปีนี้ (แนะนำ)',
        'detail': (
            'ไม่มีรายการค้าง'
            if vj_pending == 0 else
            f'ค้าง {vj_pending} รายการ — Post หรือลบในสมุดเสมือนก่อนปิดปี'
        ),
    })

    ready = all(item['ok'] for item in items if item['level'] == 'required')
    return {'items': items, 'ready': ready}


def _postable_accounts(tenant, account_types=None):
    accounts = Account.objects.filter(tenant=tenant, is_active=True).order_by('code')
    if account_types:
        accounts = accounts.filter(type__in=account_types)
    parent_codes = set(accounts.exclude(parent='').values_list('parent', flat=True))
    return [acc for acc in accounts if acc.code not in parent_codes]


def prepare_year_end_close(tenant, fiscal_year):
    """Compute year-end closing preview for a fiscal year."""
    balances = get_balances(fiscal_year, tenant=tenant)
    retained_code = resolve_retained_earnings_account(tenant)
    pl_types = {'revenue', 'cogs', 'expense'}
    bs_types = {'asset', 'liability', 'equity'}
    account_map = {
        acc.code: acc
        for acc in Account.objects.filter(tenant=tenant, is_active=True)
    }

    closing_lines = []
    revenue_total = Decimal('0.00')
    cogs_total = Decimal('0.00')
    expense_total = Decimal('0.00')

    for item in balances:
        balance = Decimal(item['balance'] or 0)
        if balance == 0 or item['type'] not in pl_types:
            continue
        if item['type'] == 'revenue':
            revenue_total += balance
            closing_lines.append({
                'code': item['code'],
                'name': item['name'],
                'type': item['type'],
                'debit': balance,
                'credit': Decimal('0.00'),
                'note': 'ปิดบัญชีรายได้',
            })
        else:
            if item['type'] == 'cogs':
                cogs_total += balance
            else:
                expense_total += balance
            closing_lines.append({
                'code': item['code'],
                'name': item['name'],
                'type': item['type'],
                'debit': Decimal('0.00'),
                'credit': balance,
                'note': 'ปิดบัญชีค่าใช้จ่าย/ต้นทุน',
            })

    net_profit = (revenue_total - cogs_total - expense_total).quantize(Decimal('0.01'))
    if net_profit > 0:
        closing_lines.append({
            'code': retained_code,
            'name': 'กำไรสะสม',
            'type': 'equity',
            'debit': Decimal('0.00'),
            'credit': net_profit,
            'note': 'โอนกำไรสุทธิเข้ากำไรสะสม',
        })
    elif net_profit < 0:
        loss = abs(net_profit)
        closing_lines.append({
            'code': retained_code,
            'name': 'กำไรสะสม',
            'type': 'equity',
            'debit': loss,
            'credit': Decimal('0.00'),
            'note': 'โอนขาดทุนสุทธิหักกำไรสะสม',
        })

    # Estimated BS carry-forward after closing P&L into RE
    # ending = opening_balance + FY movement (+ net profit into RE)
    parent_codes = set(
        Account.objects.filter(tenant=tenant, is_active=True)
        .exclude(parent='')
        .values_list('parent', flat=True)
    )
    carry_rows = []
    for item in balances:
        if item['type'] not in bs_types:
            continue
        if item['code'] in parent_codes:
            continue
        account = account_map.get(item['code'])
        opening = Decimal(account.opening_balance if account else 0)
        ending = (opening + Decimal(item['balance'] or 0)).quantize(Decimal('0.01'))
        if item['code'] == retained_code:
            ending = (ending + net_profit).quantize(Decimal('0.01'))
        if ending == 0:
            continue
        carry_rows.append({
            'code': item['code'],
            'name': item['name'],
            'type': item['type'],
            'normal': item['normal'],
            'ending_balance': ending,
        })

    return {
        'fiscal_year': fiscal_year,
        'retained_earnings_code': retained_code,
        'revenue_total': revenue_total,
        'cogs_total': cogs_total,
        'expense_total': expense_total,
        'net_profit': net_profit,
        'closing_lines': closing_lines,
        'carry_rows': carry_rows,
        'can_close': True,
    }


def _proforma_money(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'))


def _proforma_split(row):
    opening = _proforma_money(row.get('opening_balance'))
    if row.get('period_movement') is not None:
        period = _proforma_money(row.get('period_movement'))
    else:
        period = (_proforma_money(row.get('balance')) - opening).quantize(Decimal('0.01'))
    remaining = (opening + period).quantize(Decimal('0.01'))
    return opening, period, remaining


def _annotate_proforma_row(row, opening, period, remaining, **extra):
    annotated = {**row}
    annotated.update({
        'opening_balance': opening,
        'period_movement': period,
        'remaining': remaining,
        'balance': remaining,
        **extra,
    })
    return annotated


def _sum_proforma(rows, field):
    return sum((_proforma_money(row.get(field)) for row in rows), Decimal('0.00'))


def build_proforma_closed_balance_sheet(assets, liabilities, equity, net_profit, tenant=None):
    """
    In-memory balance sheet as if year-end close had posted P&L into retained earnings.

    Columns: opening (ยอดยกมา), period (ยอดงวดนี้), remaining (ยอดยกมา + ยอดงวดนี้).
    Does not create journals, change Account.opening_balance, or write any GL rows.
    """
    net_profit = _proforma_money(net_profit)
    retained_code = ''
    retained_name = 'กำไรสะสม'
    if tenant:
        try:
            retained_code = resolve_retained_earnings_account(tenant) or ''
        except ValueError:
            retained_code = ''
        if retained_code:
            acc = Account.objects.filter(tenant=tenant, code=retained_code, is_active=True).first()
            if acc:
                retained_name = acc.name or retained_name

    def _prepare(rows):
        prepared = []
        for row in rows:
            opening, period, remaining = _proforma_split(row)
            prepared.append(_annotate_proforma_row(row, opening, period, remaining))
        return prepared

    pf_assets = _prepare(assets)
    pf_liab = _prepare(liabilities)
    pf_equity = _prepare(equity)

    re_before = Decimal('0.00')
    folded = False

    def _fold_into(row):
        nonlocal re_before, folded, retained_code, retained_name
        opening = _proforma_money(row.get('opening_balance'))
        orig_period = _proforma_money(row.get('period_movement'))
        re_before = (opening + orig_period).quantize(Decimal('0.01'))
        period = (orig_period + net_profit).quantize(Decimal('0.01'))
        remaining = (opening + period).quantize(Decimal('0.01'))
        row.update({
            'opening_balance': opening,
            'period_movement': period,
            'remaining': remaining,
            'balance': remaining,
            'before_close': re_before,
            'close_amount': net_profit,
            'proforma_note': 'รวมกำไร(ขาดทุน)สุทธิเสมือนปิดงบ',
        })
        folded = True
        if row.get('code'):
            retained_code = row['code']
        if row.get('name'):
            retained_name = row['name']

    for row in pf_equity:
        if retained_code and row.get('code') == retained_code:
            _fold_into(row)
            break
    if not folded:
        for row in pf_equity:
            name = row.get('name') or ''
            if 'กำไรสะสม' in name and 'ยกมา' not in name:
                _fold_into(row)
                break
    if not folded and net_profit:
        pf_equity.append(_annotate_proforma_row(
            {
                'code': retained_code or '—',
                'name': retained_name,
                'type': 'equity',
            },
            Decimal('0.00'),
            net_profit,
            net_profit,
            before_close=Decimal('0.00'),
            close_amount=net_profit,
            proforma_note='โอนจากงบกำไรขาดทุนเสมือนปิดงบ',
        ))

    def _keep(row):
        return bool(row.get('opening_balance') or row.get('period_movement') or row.get('remaining'))

    pf_assets = [row for row in pf_assets if _keep(row)]
    pf_liab = [row for row in pf_liab if _keep(row)]
    pf_equity = [row for row in pf_equity if _keep(row)]

    total_assets_opening = _sum_proforma(pf_assets, 'opening_balance')
    total_assets_period = _sum_proforma(pf_assets, 'period_movement')
    total_assets = _sum_proforma(pf_assets, 'remaining')
    total_liab_opening = _sum_proforma(pf_liab, 'opening_balance')
    total_liab_period = _sum_proforma(pf_liab, 'period_movement')
    total_liab = _sum_proforma(pf_liab, 'remaining')
    total_equity_opening = _sum_proforma(pf_equity, 'opening_balance')
    total_equity_period = _sum_proforma(pf_equity, 'period_movement')
    total_equity = _sum_proforma(pf_equity, 'remaining')
    financing_opening = total_liab_opening + total_equity_opening
    financing_period = total_liab_period + total_equity_period
    financing = total_liab + total_equity
    difference_opening = (total_assets_opening - financing_opening).quantize(Decimal('0.01'))
    difference_period = (total_assets_period - financing_period).quantize(Decimal('0.01'))
    difference = (total_assets - financing).quantize(Decimal('0.01'))
    re_after = (re_before + net_profit).quantize(Decimal('0.01'))

    return {
        'proforma_assets': pf_assets,
        'proforma_liabilities': pf_liab,
        'proforma_equity': pf_equity,
        'proforma_total_assets_opening': total_assets_opening,
        'proforma_total_assets_period': total_assets_period,
        'proforma_total_assets': total_assets,
        'proforma_total_liabilities_opening': total_liab_opening,
        'proforma_total_liabilities_period': total_liab_period,
        'proforma_total_liabilities': total_liab,
        'proforma_total_equity_opening': total_equity_opening,
        'proforma_total_equity_period': total_equity_period,
        'proforma_total_equity': total_equity,
        'proforma_financing_opening': financing_opening,
        'proforma_financing_period': financing_period,
        'proforma_financing_total': financing,
        'proforma_difference_opening': difference_opening,
        'proforma_difference_period': difference_period,
        'proforma_difference': difference,
        'proforma_is_balanced': difference == Decimal('0.00'),
        'proforma_net_profit_closed': net_profit,
        'proforma_retained_code': retained_code,
        'proforma_retained_name': retained_name,
        'proforma_retained_before': re_before,
        'proforma_retained_after': re_after,
    }


@transaction.atomic
def post_year_end_close(tenant, fiscal_year, next_fiscal_year, user):
    """
    Post year-end closing:
    1) Close revenue/cogs/expense into retained earnings
    2) Carry BS balances into next fiscal year as opening journal
    3) Update Account.opening_balance and lock the closed year
    """
    if fiscal_year.is_closed or fiscal_year.year_end_status == 'posted':
        raise ValueError(f'ปีงบประมาณ {fiscal_year.year_label} ปิดบัญชีไปแล้ว')
    if next_fiscal_year.tenant_id != tenant.id or fiscal_year.tenant_id != tenant.id:
        raise ValueError('ปีงบประมาณไม่ตรงกับ tenant')
    if next_fiscal_year.id == fiscal_year.id:
        raise ValueError('ปีงบประมาณถัดไปต้องไม่ใช่ปีเดียวกับปีที่ปิด')
    if next_fiscal_year.start_date <= fiscal_year.end_date:
        raise ValueError('วันเริ่มต้นของปีถัดไปต้องอยู่หลังวันสิ้นสุดปีที่ปิด')

    preview = prepare_year_end_close(tenant, fiscal_year)
    closing_payload = []
    for row in preview['closing_lines']:
        closing_payload.append((
            row['code'],
            row['note'],
            row['debit'],
            row['credit'],
        ))
    if not closing_payload and not preview['carry_rows']:
        raise ValueError('ไม่มีรายการที่ต้องปิดบัญชีหรือยกยอด')

    closing_journal = None
    if closing_payload:
        # Allow posting into the year being closed even if pending; unlock briefly by using fiscal_year before lock.
        closing_journal = _post_journal_allowing_closed_year(
            fiscal_year.end_date,
            f'ปิดบัญชีสิ้นปี {fiscal_year.year_label} — โอนกำไรสุทธิเข้ากำไรสะสม',
            closing_payload,
            'year_end_closing',
            str(fiscal_year.id),
            fiscal_year=fiscal_year,
            tenant=tenant,
        )

    opening_payload = []
    for row in preview['carry_rows']:
        bal = Decimal(row['ending_balance'])
        if row['normal'] == 'debit':
            debit, credit = (bal if bal >= 0 else Decimal('0.00'), abs(bal) if bal < 0 else Decimal('0.00'))
        else:
            credit, debit = (bal if bal >= 0 else Decimal('0.00'), abs(bal) if bal < 0 else Decimal('0.00'))
        if debit == 0 and credit == 0:
            continue
        opening_payload.append((
            row['code'],
            f'ยกยอดจากปี {fiscal_year.year_label}',
            debit,
            credit,
        ))

    opening_journal = None
    if opening_payload:
        opening_journal = post_journal(
            next_fiscal_year.start_date,
            f'ยกยอดต้นงวดจากปี {fiscal_year.year_label}',
            opening_payload,
            'year_end_opening',
            str(fiscal_year.id),
            fiscal_year=next_fiscal_year,
            tenant=tenant,
        )

    # Opening amounts live in the opening journal; clear chart opening balances to avoid double-count.
    Account.objects.filter(tenant=tenant).update(opening_balance=Decimal('0.00'))

    from django.utils import timezone
    FiscalYear.objects.filter(tenant=tenant).update(is_active=False)
    next_fiscal_year.is_active = True
    next_fiscal_year.save(update_fields=['is_active'])

    fiscal_year.is_closed = True
    fiscal_year.is_active = False
    fiscal_year.year_end_status = 'posted'
    fiscal_year.closing_journal = closing_journal
    fiscal_year.opening_journal = opening_journal
    fiscal_year.next_fiscal_year = next_fiscal_year
    fiscal_year.net_profit_carried = preview['net_profit']
    fiscal_year.closed_at = timezone.now()
    fiscal_year.closed_by = user
    fiscal_year.approved_at = timezone.now()
    fiscal_year.approved_by = user
    fiscal_year.save()

    return {
        'closing_journal': closing_journal,
        'opening_journal': opening_journal,
        'net_profit': preview['net_profit'],
        'next_fiscal_year': next_fiscal_year,
        'preview': preview,
    }


@transaction.atomic
def _post_journal_allowing_closed_year(jdate, description, lines, ref_type, ref_id, fiscal_year, tenant):
    """Internal helper used only while finalizing year-end before the year is marked closed."""
    from .models import Account, JobOrder
    entry_no = next_no('JV', Journal, 'entry_no', tenant)
    journal = Journal.objects.create(
        tenant=tenant,
        entry_no=entry_no,
        jdate=jdate,
        description=description,
        ref_type=ref_type,
        ref_id=ref_id,
        fiscal_year=fiscal_year,
        is_posted=True,
    )
    journal_lines = []
    missing = []
    for line in lines:
        if len(line) >= 5:
            account_code, line_desc, debit, credit, job_order_id = line[:5]
        else:
            account_code, line_desc, debit, credit = line
            job_order_id = None
        try:
            account = Account.objects.get(code=account_code, tenant=tenant)
        except Account.DoesNotExist:
            missing.append(account_code)
            continue
        job_order = None
        if job_order_id:
            job_order = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()
        journal_lines.append(
            JournalLine(
                journal=journal,
                account=account,
                description=line_desc or '',
                debit=Decimal(str(debit or 0)),
                credit=Decimal(str(credit or 0)),
                job_order=job_order,
            )
        )
    JournalLine.objects.bulk_create(journal_lines)
    if missing:
        raise ValueError(f'ไม่พบบัญชีรหัส: {", ".join(missing)} ใน Chart of Accounts — กรุณาเพิ่มบัญชีก่อนบันทึก')
    return journal
