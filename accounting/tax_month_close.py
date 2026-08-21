"""Monthly tax period close: summarize VAT/WHT into GL and filing pack."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from .models import Account, TaxMonthClose
from .services import post_journal


ZERO = Decimal('0.00')


def previous_tax_year_month(year, month):
    if month <= 1:
        return year - 1, 12
    return year, month - 1


def compute_vat_settlement(sales_vat, purchase_vat, excess_brought_forward):
    """
    ภ.พ.30 style settlement:
    - month net = sales - purchase
    - apply ภาษีชำระเกินยกมา against ภาษีต้องชำระ
    - remainder / current excess becomes ภาษีชำระเกินยกไป
    """
    sales_vat = Decimal(str(sales_vat or 0)).quantize(Decimal('0.01'))
    purchase_vat = Decimal(str(purchase_vat or 0)).quantize(Decimal('0.01'))
    excess_bf = Decimal(str(excess_brought_forward or 0)).quantize(Decimal('0.01'))
    if excess_bf < 0:
        excess_bf = ZERO

    net = (sales_vat - purchase_vat).quantize(Decimal('0.01'))
    if net >= 0:
        payable_before_bf = net
        excess_this_month = ZERO
    else:
        payable_before_bf = ZERO
        excess_this_month = abs(net)

    credit_used = min(payable_before_bf, excess_bf)
    amount_to_pay = (payable_before_bf - credit_used).quantize(Decimal('0.01'))
    excess_carry = (excess_bf - credit_used + excess_this_month).quantize(Decimal('0.01'))

    return {
        'net_vat_payable': net,
        'vat_payable_before_bf': payable_before_bf,
        'vat_excess_this_month': excess_this_month,
        'vat_excess_brought_forward': excess_bf,
        'vat_credit_used': credit_used,
        'vat_amount_to_pay': amount_to_pay,
        'vat_excess_carry_forward': excess_carry,
        'net_vat_is_payable': amount_to_pay > ZERO,
        'has_vat_excess': excess_carry > ZERO or excess_this_month > ZERO,
    }


def resolve_vat_excess_brought_forward(tenant, year, month, *, month_close=None):
    """Resolve ภาษีชำระเกินยกมา for the month (manual override or prior carry)."""
    close = month_close or get_or_init_month_close(tenant, year, month)
    if close.vat_excess_bf_manual:
        return Decimal(str(close.vat_excess_brought_forward or 0)).quantize(Decimal('0.01'))

    py, pm = previous_tax_year_month(year, month)
    prev = TaxMonthClose.objects.filter(tenant=tenant, year=py, month=pm).first()
    if prev is None:
        return ZERO

    prev_carry = Decimal(str(prev.vat_excess_carry_forward or 0)).quantize(Decimal('0.01'))
    if prev_carry > 0:
        return prev_carry

    if prev.sales_vat or prev.purchase_vat or prev.vat_excess_brought_forward:
        return compute_vat_settlement(
            prev.sales_vat, prev.purchase_vat, prev.vat_excess_brought_forward,
        )['vat_excess_carry_forward']

    prev_net = Decimal(str(prev.net_vat or 0)).quantize(Decimal('0.01'))
    if prev_net < 0:
        return abs(prev_net)
    return ZERO


def apply_and_persist_vat_settlement(tenant, year, month, sales_vat, purchase_vat, *, month_close=None):
    """Compute settlement, persist BF/carry/amount_to_pay on TaxMonthClose, return dict."""
    close = month_close or get_or_init_month_close(tenant, year, month)
    excess_bf = resolve_vat_excess_brought_forward(tenant, year, month, month_close=close)
    settlement = compute_vat_settlement(sales_vat, purchase_vat, excess_bf)

    update_fields = ['vat_excess_carry_forward', 'vat_amount_to_pay', 'updated_at']
    if not close.vat_excess_bf_manual:
        close.vat_excess_brought_forward = settlement['vat_excess_brought_forward']
        update_fields.append('vat_excess_brought_forward')
    close.vat_excess_carry_forward = settlement['vat_excess_carry_forward']
    close.vat_amount_to_pay = settlement['vat_amount_to_pay']
    close.save(update_fields=update_fields)
    settlement['vat_excess_bf_manual'] = close.vat_excess_bf_manual
    return settlement


def save_vat_excess_brought_forward(tenant, year, month, amount, *, manual=True):
    """Save ภาษีชำระเกินยกมา (user edit) and recompute carry / amount to pay."""
    close = get_or_init_month_close(tenant, year, month)
    amount = Decimal(str(amount or 0)).quantize(Decimal('0.01'))
    if amount < 0:
        amount = ZERO
    close.vat_excess_brought_forward = amount
    close.vat_excess_bf_manual = bool(manual)
    close.save(update_fields=['vat_excess_brought_forward', 'vat_excess_bf_manual', 'updated_at'])
    return close


def _ensure_account(tenant, *, preferred_codes, keywords, account_type, normal, default_name, parent_hint=''):
    accounts = Account.objects.filter(tenant=tenant, is_active=True, type=account_type)
    for code in preferred_codes:
        hit = accounts.filter(code=code).first()
        if hit:
            return hit.code
    for kw in keywords:
        hit = accounts.filter(name__icontains=kw).order_by('code').first()
        if hit:
            return hit.code
    base = preferred_codes[0] if preferred_codes else '2299'
    code = base
    if Account.objects.filter(tenant=tenant, code=code).exists():
        for i in range(1, 50):
            candidate = f'{base[:-1]}{i}' if len(base) >= 2 else f'{base}{i}'
            if not Account.objects.filter(tenant=tenant, code=candidate).exists():
                code = candidate
                break
    parent = parent_hint or (f'{code[0]}000' if code else '')
    Account.objects.create(
        tenant=tenant,
        code=code,
        name=default_name,
        type=account_type,
        normal=normal,
        parent=parent,
        is_active=True,
    )
    return code


def resolve_vat_output_account(tenant):
    return _ensure_account(
        tenant,
        preferred_codes=['2201', '2200'],
        keywords=['ภาษีมูลค่าเพิ่มขาย', 'ภาษีขาย', 'vat output', 'output vat'],
        account_type='liability',
        normal='credit',
        default_name='ภาษีมูลค่าเพิ่มขายรอนำส่ง',
        parent_hint='2200',
    )


def resolve_vat_input_account(tenant):
    return _ensure_account(
        tenant,
        preferred_codes=['1401', '1600'],
        keywords=['ภาษีมูลค่าเพิ่มซื้อ', 'ภาษีซื้อ', 'vat input', 'input vat'],
        account_type='asset',
        normal='debit',
        default_name='ภาษีมูลค่าเพิ่มซื้อรอเครดิต',
        parent_hint='1400',
    )


def resolve_vat_payable_account(tenant):
    return _ensure_account(
        tenant,
        preferred_codes=['2210', '2203', '2290'],
        keywords=['ภาษีมูลค่าเพิ่มค้าง', 'ภาษีมูลค่าเพิ่มรอนำส่ง', 'vat payable'],
        account_type='liability',
        normal='credit',
        default_name='ภาษีมูลค่าเพิ่มค้างนำส่ง',
        parent_hint='2200',
    )


def resolve_vat_receivable_account(tenant):
    return _ensure_account(
        tenant,
        preferred_codes=['1403', '1410'],
        keywords=['ภาษีมูลค่าเพิ่มรอคืน', 'vat receivable', 'VAT รอคืน'],
        account_type='asset',
        normal='debit',
        default_name='ภาษีมูลค่าเพิ่มรอคืน',
        parent_hint='1400',
    )


def resolve_wht_payable_account(tenant):
    return _ensure_account(
        tenant,
        preferred_codes=['2202', '2211'],
        keywords=['ภาษีหัก ณ ที่จ่าย', 'หัก ณ ที่จ่ายค้าง', 'ภงด'],
        account_type='liability',
        normal='credit',
        default_name='ภาษีหัก ณ ที่จ่ายรอนำส่ง',
        parent_hint='2200',
    )


def resolve_cash_account(tenant):
    return _ensure_account(
        tenant,
        preferred_codes=['1110', '1100', '1120'],
        keywords=['ธนาคาร', 'เงินฝาก', 'bank', 'เงินสด'],
        account_type='asset',
        normal='debit',
        default_name='เงินฝากธนาคาร',
        parent_hint='1100',
    )


def get_or_init_month_close(tenant, year, month):
    obj, _ = TaxMonthClose.objects.get_or_create(
        tenant=tenant, year=year, month=month,
        defaults={'status': TaxMonthClose.STATUS_OPEN},
    )
    return obj


def build_vat_settlement_lines(tenant, sales_vat, purchase_vat):
    """Clear monthly VAT control accounts into payable/receivable."""
    sales_vat = Decimal(str(sales_vat or 0)).quantize(Decimal('0.01'))
    purchase_vat = Decimal(str(purchase_vat or 0)).quantize(Decimal('0.01'))
    net = (sales_vat - purchase_vat).quantize(Decimal('0.01'))
    if sales_vat == 0 and purchase_vat == 0:
        return [], net

    output_code = resolve_vat_output_account(tenant)
    input_code = resolve_vat_input_account(tenant)
    lines = []
    # Debit VAT output (clear credit balance)
    if sales_vat > 0:
        lines.append((output_code, 'สรุปภาษีขายรอนำส่งประจำเดือน', sales_vat, Decimal('0.00')))
    # Credit VAT input (clear debit balance)
    if purchase_vat > 0:
        lines.append((input_code, 'สรุปภาษีซื้อรอเครดิตประจำเดือน', Decimal('0.00'), purchase_vat))

    if net > 0:
        payable = resolve_vat_payable_account(tenant)
        lines.append((payable, 'ภาษีมูลค่าเพิ่มค้างนำส่งประจำเดือน', Decimal('0.00'), net))
    elif net < 0:
        receivable = resolve_vat_receivable_account(tenant)
        lines.append((receivable, 'ภาษีมูลค่าเพิ่มรอคืนประจำเดือน', abs(net), Decimal('0.00')))
    return lines, net


def build_wht_remit_lines(tenant, wht_total):
    wht_total = Decimal(str(wht_total or 0)).quantize(Decimal('0.01'))
    if wht_total <= 0:
        return []
    wht_code = resolve_wht_payable_account(tenant)
    cash_code = resolve_cash_account(tenant)
    return [
        (wht_code, 'นำส่งภาษีหัก ณ ที่จ่ายประจำเดือน', wht_total, Decimal('0.00')),
        (cash_code, 'นำส่งภาษีหัก ณ ที่จ่ายประจำเดือน', Decimal('0.00'), wht_total),
    ]


@transaction.atomic
def close_tax_month(
    *,
    tenant,
    year,
    month,
    user=None,
    note='',
    remit_wht=True,
    post_vat=True,
    vat_report=None,
    wht_report=None,
):
    """Close a tax month: snapshot totals, post GL, mark closed."""
    close = get_or_init_month_close(tenant, year, month)
    if close.status == TaxMonthClose.STATUS_CLOSED:
        raise ValueError(f'งวด {close.period_label} ถูกปิดแล้ว')

    sales_vat = Decimal(str((vat_report or {}).get('sales_vat_total') or 0))
    purchase_vat = Decimal(str((vat_report or {}).get('purchase_vat_total') or 0))
    net_vat = (sales_vat - purchase_vat).quantize(Decimal('0.01'))

    wht = wht_report or {}
    wht_pnd1 = Decimal(str(wht.get('pnd1_withheld_total') or 0))
    wht_pnd1k = Decimal(str(wht.get('pnd1k_withheld_total') or 0))
    wht_pnd2 = Decimal(str(wht.get('pnd2_withheld_total') or 0))
    wht_pnd3 = Decimal(str(wht.get('pnd3_withheld_total') or 0))
    wht_pnd53 = Decimal(str(wht.get('pnd53_withheld_total') or 0))
    wht_pnd54 = Decimal(str(wht.get('pnd54_withheld_total') or 0))
    # Monthly remittance excludes annual 1ก (already counted in monthly PND1)
    wht_monthly_total = (wht_pnd1 + wht_pnd2 + wht_pnd3 + wht_pnd53 + wht_pnd54).quantize(Decimal('0.01'))

    import calendar
    last_day = calendar.monthrange(year, month)[1]
    close_date = date(year, month, last_day)

    vat_journal = None
    if post_vat:
        lines, _ = build_vat_settlement_lines(tenant, sales_vat, purchase_vat)
        if lines:
            vat_journal = post_journal(
                close_date,
                f'ปิดงวดภาษีมูลค่าเพิ่ม {month:02d}/{year}',
                lines,
                'tax_month_vat',
                f'{year}-{month:02d}',
                tenant=tenant,
            )

    wht_journal = None
    if remit_wht and wht_monthly_total > 0:
        wht_lines = build_wht_remit_lines(tenant, wht_monthly_total)
        if wht_lines:
            wht_journal = post_journal(
                close_date,
                f'ปิดงวดนำส่งภาษีหัก ณ ที่จ่าย {month:02d}/{year}',
                wht_lines,
                'tax_month_wht',
                f'{year}-{month:02d}',
                tenant=tenant,
            )

    close.sales_vat = sales_vat
    close.purchase_vat = purchase_vat
    close.net_vat = net_vat
    if vat_report:
        close.vat_excess_brought_forward = Decimal(
            str(vat_report.get('vat_excess_brought_forward') or close.vat_excess_brought_forward or 0)
        )
        close.vat_excess_carry_forward = Decimal(
            str(vat_report.get('vat_excess_carry_forward') or 0)
        )
        close.vat_amount_to_pay = Decimal(
            str(vat_report.get('vat_amount_to_pay') or 0)
        )
    close.wht_pnd1 = wht_pnd1
    close.wht_pnd1k = wht_pnd1k
    close.wht_pnd2 = wht_pnd2
    close.wht_pnd3 = wht_pnd3
    close.wht_pnd53 = wht_pnd53
    close.wht_pnd54 = wht_pnd54
    close.wht_total = wht_monthly_total
    close.vat_journal = vat_journal
    close.wht_journal = wht_journal
    close.note = (note or '')[:2000]
    close.status = TaxMonthClose.STATUS_CLOSED
    close.closed_at = timezone.now()
    close.closed_by = user if getattr(user, 'pk', None) else None
    close.save()
    return close
