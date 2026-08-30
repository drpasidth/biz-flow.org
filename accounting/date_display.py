"""Per-tenant date display format (thread-local via middleware)."""
from __future__ import annotations

import contextvars
from datetime import date, datetime

DEFAULT_DATE_DISPLAY_FORMAT = 'dmy_slash'

DATE_DISPLAY_FORMATS = {
    'dmy_slash': {
        'label': 'dd/mm/yyyy',
        'django': 'd/m/Y',
        'strftime': '%d/%m/%Y',
        'placeholder': 'dd/mm/yyyy',
        'example': '30/08/2026',
    },
    'mdy_slash': {
        'label': 'mm/dd/yyyy',
        'django': 'm/d/Y',
        'strftime': '%m/%d/%Y',
        'placeholder': 'mm/dd/yyyy',
        'example': '08/30/2026',
    },
    'ymd_dash': {
        'label': 'yyyy-mm-dd',
        'django': 'Y-m-d',
        'strftime': '%Y-%m-%d',
        'placeholder': 'yyyy-mm-dd',
        'example': '2026-08-30',
    },
}

DISPLAY_DATE_FILTER_ARGS = frozenset({
    'd/m/Y', 'd/m/y', 'd-m-Y', 'j/n/Y', 'D d M Y', 'd M Y', 'd F Y', 'DATE_FORMAT',
})

_tenant_date_format = contextvars.ContextVar(
    'tenant_date_format',
    default=DEFAULT_DATE_DISPLAY_FORMAT,
)


def normalize_date_display_format(key: str | None) -> str:
    if key and key in DATE_DISPLAY_FORMATS:
        return key
    return DEFAULT_DATE_DISPLAY_FORMAT


def get_date_format_key(company_setting=None, tenant=None) -> str:
    if company_setting is not None:
        return normalize_date_display_format(getattr(company_setting, 'date_display_format', None))
    if tenant is not None:
        from .models import CompanySetting
        cs = CompanySetting.objects.filter(tenant=tenant).only('date_display_format').first()
        if cs:
            return normalize_date_display_format(cs.date_display_format)
    return DEFAULT_DATE_DISPLAY_FORMAT


def activate_tenant_date_format(tenant) -> None:
    _tenant_date_format.set(get_date_format_key(tenant=tenant))


def deactivate_tenant_date_format() -> None:
    _tenant_date_format.set(DEFAULT_DATE_DISPLAY_FORMAT)


def get_active_date_format_key() -> str:
    return _tenant_date_format.get()


def get_active_django_date_format() -> str:
    return DATE_DISPLAY_FORMATS[get_active_date_format_key()]['django']


def get_active_strftime_date_format() -> str:
    return DATE_DISPLAY_FORMATS[get_active_date_format_key()]['strftime']


def get_format_meta(key: str | None = None) -> dict:
    return DATE_DISPLAY_FORMATS[normalize_date_display_format(key)]


def should_apply_tenant_date_format(arg) -> bool:
    if arg is None or arg == '':
        return True
    text = str(arg)
    if 'Y-m' in text or 'H:i' in text or 'U' in text or text in ('c', 'r'):
        return False
    if text in DISPLAY_DATE_FILTER_ARGS:
        return True
    compact = text.replace(' ', '')
    return compact in ('d/m/Y', 'd/m/y', 'd-m-Y', 'j/n/Y')


def format_tenant_date(value, *, tenant=None, company_setting=None) -> str:
    if value is None or value == '':
        return ''
    key = get_date_format_key(company_setting=company_setting, tenant=tenant)
    fmt = DATE_DISPLAY_FORMATS[key]['strftime']
    if isinstance(value, datetime):
        return value.strftime(fmt)
    if isinstance(value, date):
        return value.strftime(fmt)
    return str(value)
