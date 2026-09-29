import json
from decimal import Decimal

from django import template
from django.urls import reverse
from django.utils.html import escape
from django.utils.safestring import mark_safe

from accounting.date_display import get_format_meta, should_apply_tenant_date_format, get_active_django_date_format
from accounting.amount_words import amount_to_english_words
from accounting.ai_icons import get_ai_advisor_bootstrap_icon
from accounting.permissions import user_has_feature_permission, NAV_FEATURE_MAP
from accounting.ui_i18n import get_current_language, nav_icon_class, nav_label, translate, translate_phrase

register = template.Library()


@register.filter
def as_json_attr(value):
    """Serialize value to JSON for an HTML attribute (let template autoescape once)."""
    if value is None:
        return ''
    return json.dumps(value, ensure_ascii=False, default=str)


@register.simple_tag(takes_context=True)
def ui(context, key, default=''):
    lang = context.get('ui_language', get_current_language())
    return translate(key, lang, default or key)


class _UiTranslateNode(template.Node):
    def __init__(self, nodelist):
        self.nodelist = nodelist

    def render(self, context):
        text = self.nodelist.render(context)
        lang = context.get('ui_language', get_current_language())
        return translate_phrase(text, lang)


@register.tag('ui_t')
def do_ui_t(parser, token):
    """Wrap static Thai UI text: {% ui_t %}ยกเลิก{% endui_t %}."""
    nodelist = parser.parse(('endui_t',))
    parser.delete_first_token()
    return _UiTranslateNode(nodelist)


@register.filter(name='ui_t')
def ui_t_filter(value):
    """Filter form: {{ some_thai_literal|ui_t }} — for Thai chrome only, not business data."""
    return translate_phrase(value, get_current_language())


@register.simple_tag(takes_context=True)
def ui_nav_item(context, key):
    """Sidebar menu row: Bootstrap Icon + label (no emoji prefix)."""
    lang = context.get('ui_language', get_current_language())
    icon = nav_icon_class(key)
    label = nav_label(key, lang)
    html = (
        f'<i class="bi bi-{escape(icon)} nav-link-icon" aria-hidden="true"></i>'
        f'<span class="nav-link-text">{escape(label)}</span>'
    )
    return mark_safe(html)


@register.simple_tag
def ai_advisor_icon_html(icon_key, symbol_class='ai-chat-symbol'):
    """Render AI FAB icon — Bootstrap Icons or text AI."""
    key = (icon_key or 'ai').strip() or 'ai'
    bi = get_ai_advisor_bootstrap_icon(key)
    cls = escape(symbol_class or 'ai-chat-symbol')
    if bi:
        return mark_safe(
            f'<span class="{cls} icon-bi" role="img" aria-label="AI Accounting Advisor">'
            f'<i class="bi {escape(bi)}" aria-hidden="true"></i></span>'
        )
    return mark_safe(
        f'<span class="{cls} text-icon" aria-label="AI Accounting Advisor">AI</span>'
    )


@register.simple_tag(takes_context=True)
def can_feature(context, feature_key, action='view'):
    request = context.get('request')
    tenant = context.get('current_tenant')
    user = getattr(request, 'user', None) if request else None
    return user_has_feature_permission(user, tenant, feature_key, action)


@register.simple_tag(takes_context=True)
def can_nav(context, nav_key):
    feature_key = NAV_FEATURE_MAP.get(nav_key, nav_key)
    request = context.get('request')
    tenant = context.get('current_tenant')
    user = getattr(request, 'user', None) if request else None
    return user_has_feature_permission(user, tenant, feature_key, 'view')


@register.simple_tag(takes_context=True)
def tenant_url(context, url_name, *args, **kwargs):
    """Generate a URL with tenant slug prefix from current_tenant in context."""
    tenant = context.get('current_tenant')
    base_url = reverse(url_name, args=args, kwargs=kwargs)
    if tenant:
        return f'/{tenant.slug}{base_url}'
    return base_url


@register.filter
def dict_get(mapping, key):
    if not mapping:
        return None
    if key in mapping:
        return mapping[key]
    key_str = str(key)
    if key_str in mapping:
        return mapping[key_str]
    return None


@register.filter
def currency(value):
    amount = Decimal(str(value or '0.00'))
    unit = translate('unit.baht', get_current_language())
    return f'{amount:,.2f} {unit}'


@register.filter
def yoy_pct(value):
    """DBD-style % change; None → N.M. (Not Meaningful)."""
    if value is None:
        return 'N.M.'
    try:
        amount = Decimal(str(value))
    except Exception:
        return 'N.M.'
    return f'{amount:,.2f}%'


@register.filter
def ratio_value(value, unit='pct'):
    """Format financial ratio: pct → 12.34%, x → 1.234x, None → N/A."""
    if value is None:
        return 'N/A'
    try:
        amount = Decimal(str(value))
    except Exception:
        return 'N/A'
    if unit == 'x':
        return f'{amount:,.3f}x'
    if unit == 'days':
        return f'{amount:,.1f} วัน'
    return f'{amount:,.2f}%'


@register.filter
def signed_currency(value):
    amount = Decimal(str(value or '0.00'))
    unit = translate('unit.baht', get_current_language())
    if amount > 0:
        return f'+{amount:,.2f} {unit}'
    return f'{amount:,.2f} {unit}'


THAI_DIGITS = ['ศูนย์', 'หนึ่ง', 'สอง', 'สาม', 'สี่', 'ห้า', 'หก', 'เจ็ด', 'แปด', 'เก้า']
THAI_POSITIONS = ['', 'สิบ', 'ร้อย', 'พัน', 'หมื่น', 'แสน', 'ล้าน']


def _read_thai_number(number_text):
    if not number_text or int(number_text) == 0:
        return 'ศูนย์'
    if len(number_text) > 6:
        prefix = number_text[:-6]
        suffix = number_text[-6:]
        prefix_text = _read_thai_number(prefix)
        suffix_text = _read_thai_number(suffix) if int(suffix) else ''
        return f'{prefix_text}ล้าน{suffix_text}'
    result = []
    digits = [int(char) for char in number_text]
    total_digits = len(digits)
    for index, digit in enumerate(digits):
        if digit == 0:
            continue
        position = total_digits - index - 1
        if position == 0:
            if total_digits > 1 and digit == 1:
                result.append('เอ็ด')
            else:
                result.append(THAI_DIGITS[digit])
        elif position == 1:
            if digit == 1:
                result.append('สิบ')
            elif digit == 2:
                result.append('ยี่สิบ')
            else:
                result.append(f'{THAI_DIGITS[digit]}สิบ')
        else:
            result.append(f'{THAI_DIGITS[digit]}{THAI_POSITIONS[position]}')
    return ''.join(result)


@register.filter
def bahttext(value):
    amount = Decimal(value or '0.00').quantize(Decimal('0.01'))
    sign = 'ลบ' if amount < 0 else ''
    amount = abs(amount)
    integer_part, decimal_part = f'{amount:.2f}'.split('.')
    baht_text = _read_thai_number(integer_part)
    satang_value = int(decimal_part)
    if satang_value == 0:
        return f'{sign}{baht_text}บาทถ้วน'
    satang_text = _read_thai_number(str(satang_value))
    return f'{sign}{baht_text}บาท{satang_text}สตางค์'


@register.filter
def amounttext_en(value):
    return amount_to_english_words(value)


@register.filter(expects_localtime=True, is_safe=False)
def date(value, arg=None):
    """Tenant-aware override of Django's date filter for display formats."""
    from django.template.defaultfilters import date as django_date

    if should_apply_tenant_date_format(arg):
        return django_date(value, get_active_django_date_format())
    return django_date(value, arg)


@register.simple_tag(takes_context=True)
def tenant_date_example(context):
    from datetime import date as date_cls
    key = None
    cs = context.get('current_company_setting')
    if cs:
        key = getattr(cs, 'date_display_format', None)
    return get_format_meta(key)['example']


@register.filter
def tenant_date_label(value):
    return get_format_meta(value).get('label', value)
