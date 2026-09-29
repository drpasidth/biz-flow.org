"""สกุลเงินและอัตราแลกเปลี่ยน."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .currency_fx import ensure_default_currencies, ensure_tenant_base_currency, get_base_currency, get_exchange_rate
from .models import CompanySetting, Currency, ExchangeRate


def tenant_redirect(request, url_name, *args, **kwargs):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def _dec6(value, default='1'):
    try:
        return Decimal(str(value or default)).quantize(Decimal('0.000001'))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('1.000000')


def _parse_date(raw, fallback=None):
    raw = (raw or '').strip()
    if not raw:
        return fallback or timezone.localdate()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return fallback or timezone.localdate()


def currencies_view(request):
    tenant = request.tenant
    ensure_default_currencies()
    base = ensure_tenant_base_currency(tenant)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()

        if action == 'set_base_currency':
            code = (request.POST.get('base_currency_code') or 'THB').strip().upper()
            currency = get_object_or_404(Currency, code=code, is_active=True)
            settings_obj, _ = CompanySetting.objects.get_or_create(tenant=tenant)
            settings_obj.base_currency = currency
            settings_obj.save(update_fields=['base_currency'])
            messages.success(request, f'ตั้งสกุลเงินหลักเป็น {currency.code} แล้ว')
            return tenant_redirect(request, 'accounting:currencies')

        if action == 'add_rate':
            code = (request.POST.get('currency_code') or '').strip().upper()
            currency = get_object_or_404(Currency, code=code, is_active=True)
            if base and currency.code == base.code:
                messages.error(request, 'ไม่ต้องตั้งอัตราสำหรับสกุลเงินหลัก (อัตรา = 1)')
                return tenant_redirect(request, 'accounting:currencies')
            rate_date = _parse_date(request.POST.get('rate_date'))
            rate = _dec6(request.POST.get('rate_to_base'))
            if rate <= 0:
                messages.error(request, 'อัตราต้องมากกว่า 0')
                return tenant_redirect(request, 'accounting:currencies')
            note = (request.POST.get('note') or '').strip()
            ExchangeRate.objects.update_or_create(
                tenant=tenant, currency=currency, rate_date=rate_date,
                defaults={
                    'rate_to_base': rate,
                    'note': note,
                    'created_by': request.user if request.user.is_authenticated else None,
                },
            )
            messages.success(
                request,
                f'บันทึกอัตรา {currency.code} ณ {rate_date.strftime("%d/%m/%Y")} = {rate}',
            )
            return tenant_redirect(request, 'accounting:currencies')

        if action == 'delete_rate':
            rate = get_object_or_404(
                ExchangeRate, pk=request.POST.get('rate_id'), tenant=tenant,
            )
            rate.delete()
            messages.success(request, 'ลบอัตราแลกเปลี่ยนแล้ว')
            return tenant_redirect(request, 'accounting:currencies')

    currencies = list(Currency.objects.filter(is_active=True).order_by('code'))
    rates = (
        ExchangeRate.objects.filter(tenant=tenant)
        .select_related('currency', 'created_by')
        .order_by('-rate_date', '-id')[:100]
    )
    currency_rows = []
    for cur in currencies:
        if base and cur.code == base.code:
            rate = Decimal('1.000000')
        else:
            rate = get_exchange_rate(tenant, cur)
        currency_rows.append({'currency': cur, 'rate': rate, 'is_base': bool(base and cur.code == base.code)})

    return render(request, 'accounting/currencies.html', {
        'section': 'currencies',
        'base_currency': base,
        'currencies': currencies,
        'currency_rows': currency_rows,
        'rates': rates,
        'today': timezone.localdate(),
    })
