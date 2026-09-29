"""Multi-currency helpers — base currency + exchange rates.

Convention: ``rate_to_base`` = units of base currency per 1 unit of foreign currency.
Example: USD→THB rate 35.50 means 1 USD = 35.50 THB.
GL / Invoice.total / Purchase.total always store **base currency** amounts.
Default base currency is Thai Baht (THB).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.utils import timezone


def _q2(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _q6(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.000001'), rounding=ROUND_HALF_UP)


DEFAULT_CURRENCIES = [
    ('THB', 'Thai Baht', '฿', True),
    ('USD', 'US Dollar', '$', True),
    ('EUR', 'Euro', '€', True),
    ('CNY', 'Chinese Yuan', '¥', True),
    ('JPY', 'Japanese Yen', '¥', True),
    ('GBP', 'British Pound', '£', True),
    ('SGD', 'Singapore Dollar', 'S$', True),
    ('MYR', 'Malaysian Ringgit', 'RM', True),
]


def ensure_default_currencies():
    from .models import Currency
    for code, name, symbol, active in DEFAULT_CURRENCIES:
        Currency.objects.get_or_create(
            code=code,
            defaults={'name': name, 'symbol': symbol, 'is_active': active},
        )
    return Currency.objects.get(code='THB')


def ensure_tenant_base_currency(tenant):
    """Ensure CompanySetting.base_currency is set (default THB)."""
    from .models import CompanySetting
    thb = ensure_default_currencies()
    if not tenant:
        return thb
    settings_obj, _ = CompanySetting.objects.get_or_create(tenant=tenant)
    if not settings_obj.base_currency_id:
        settings_obj.base_currency = thb
        settings_obj.save(update_fields=['base_currency'])
    return settings_obj.base_currency or thb


def get_base_currency(tenant=None):
    """Return base Currency for tenant (default THB)."""
    from .models import CompanySetting, Currency
    ensure_default_currencies()
    thb = Currency.objects.filter(code='THB').first()
    if not tenant:
        return thb
    settings_obj = CompanySetting.objects.filter(tenant=tenant).select_related('base_currency').first()
    if settings_obj and settings_obj.base_currency_id:
        return settings_obj.base_currency
    return ensure_tenant_base_currency(tenant)


def get_exchange_rate(tenant, currency, on_date=None, *, missing_ok=True):
    """Latest rate_to_base for currency on/before on_date. Base currency → 1.

    When ``missing_ok`` is False and no rate exists, returns None (do not invent 1.0).
    """
    from .models import ExchangeRate
    base = get_base_currency(tenant)
    if not currency or (base and currency.code == base.code):
        return Decimal('1.000000')
    on_date = on_date or timezone.localdate()
    row = (
        ExchangeRate.objects.filter(
            tenant=tenant, currency=currency, rate_date__lte=on_date,
        )
        .order_by('-rate_date', '-id')
        .first()
    )
    if row:
        return _q6(row.rate_to_base)
    row = (
        ExchangeRate.objects.filter(tenant=tenant, currency=currency)
        .order_by('-rate_date', '-id')
        .first()
    )
    if row:
        return _q6(row.rate_to_base)
    if missing_ok:
        return Decimal('1.000000')
    return None


def to_base(amount_foreign, rate_to_base):
    return _q2(Decimal(str(amount_foreign or 0)) * Decimal(str(rate_to_base or 1)))


def from_base(amount_base, rate_to_base):
    rate = Decimal(str(rate_to_base or 1))
    if rate == 0:
        return Decimal('0.00')
    return _q2(Decimal(str(amount_base or 0)) / rate)


def resolve_document_fx(tenant, *, currency_code=None, exchange_rate=None, doc_date=None):
    """
    Resolve currency + rate for a document.
    Returns (currency, rate, is_foreign).
    Raises ValueError if foreign currency has no usable exchange rate.
    """
    from .models import Currency
    base = get_base_currency(tenant)
    code = (currency_code or '').strip().upper()
    if not code or (base and code == base.code):
        return base, Decimal('1.000000'), False
    currency = Currency.objects.filter(code=code, is_active=True).first()
    if not currency:
        raise ValueError(f'ไม่พบสกุลเงิน {code}')
    explicit = exchange_rate not in (None, '')
    if explicit:
        rate = _q6(exchange_rate)
    else:
        rate = get_exchange_rate(tenant, currency, on_date=doc_date or date.today(), missing_ok=False)
        if rate is None:
            raise ValueError(
                f'ไม่พบอัตราแลกเปลี่ยนสำหรับ {currency.code} — '
                f'ตั้งค่าที่เมนูสกุลเงิน หรือกรอกอัตราในฟอร์ม'
            )
    if rate <= 0:
        raise ValueError('อัตราแลกเปลี่ยนต้องมากกว่า 0')
    is_foreign = bool(base and currency.code != base.code)
    return currency, rate, is_foreign


def apply_fx_to_amounts(*, foreign_subtotal, foreign_vat, foreign_total, rate, is_foreign):
    """Return base (subtotal, vat, total) and foreign copies."""
    if not is_foreign:
        s, v, t = _q2(foreign_subtotal), _q2(foreign_vat), _q2(foreign_total)
        return s, v, t, s, v, t
    fs, fv, ft = _q2(foreign_subtotal), _q2(foreign_vat), _q2(foreign_total)
    return to_base(fs, rate), to_base(fv, rate), to_base(ft, rate), fs, fv, ft


def fx_journal_note(currency, rate, foreign_total, base_total):
    if not currency:
        return ''
    return (
        f'{currency.code} {foreign_total:,.2f} @ {rate} = '
        f'base {base_total:,.2f}'
    )


def list_currencies_for_forms(tenant):
    """Currencies for sale/purchase selects, each with ``latest_rate`` (may be None)."""
    from .models import Currency
    ensure_default_currencies()
    base = get_base_currency(tenant)
    rows = []
    for c in Currency.objects.filter(is_active=True).order_by('code'):
        if base and c.code == base.code:
            rate = Decimal('1.000000')
        else:
            rate = get_exchange_rate(tenant, c, missing_ok=False)
        c.latest_rate = rate if rate is not None else ''
        rows.append(c)
    return base, rows
