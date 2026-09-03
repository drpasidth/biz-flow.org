"""ใบสำคัญรับ — รับเงินเข้าบัญชีเงินสด/ธนาคาร พร้อมประวัติทยอยรับลูกหนี้"""
import calendar
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import (
    Account,
    Customer,
    Invoice,
    RECEIPT_VOUCHER_METHODS,
    ReceiptVoucher,
    ReceiptVoucherAttachment,
    ReceiptVoucherCollection,
)
from .services import next_no, post_journal


def tenant_redirect(request, url_name, *args, **kwargs):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def tenant_path(request, url_name, *args, **kwargs):
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return f'/{request.tenant.slug}{url}'
    return url


def _first_day_months_ago(d, months_back):
    y, m = d.year, d.month - (months_back - 1)
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _receipt_voucher_month_choices(tenant, today, selected_month=''):
    thai_months = (
        '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
        'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
    )
    earliest = (
        ReceiptVoucher.objects.filter(tenant=tenant)
        .order_by('vdate')
        .values_list('vdate', flat=True)
        .first()
    )
    cursor = (earliest.replace(day=1) if earliest else today.replace(day=1))
    end_cursor = today.replace(day=1)
    for _ in range(2):
        if end_cursor.month == 12:
            end_cursor = date(end_cursor.year + 1, 1, 1)
        else:
            end_cursor = date(end_cursor.year, end_cursor.month + 1, 1)
    months_asc = []
    guard = 0
    while cursor <= end_cursor and guard < 240:
        months_asc.append(cursor)
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
        guard += 1
    month_choices = []
    for mdate in reversed(months_asc):
        value = mdate.strftime('%Y-%m')
        month_choices.append({
            'value': value,
            'label': f'{thai_months[mdate.month]} {mdate.year + 543}',
        })
    if selected_month and not any(c['value'] == selected_month for c in month_choices):
        try:
            y, m = [int(x) for x in selected_month.split('-')[:2]]
            month_choices.insert(0, {
                'value': selected_month,
                'label': f'{thai_months[m]} {y + 543}',
            })
        except (TypeError, ValueError, IndexError):
            pass
    return month_choices


def _receipt_voucher_date_filter_params(request, today=None):
    today = today or timezone.localdate()
    date_filter = (request.GET.get('date_filter') or 'all').strip()
    start_date = (request.GET.get('start_date') or '').strip()
    end_date = (request.GET.get('end_date') or '').strip()
    selected_month = (request.GET.get('month') or '').strip()
    filter_start = None
    filter_end = None

    if date_filter == 'today':
        filter_start = today
        filter_end = today
    elif date_filter == 'week':
        filter_start = today - timedelta(days=today.weekday())
        filter_end = today
    elif date_filter == 'month':
        filter_start = today.replace(day=1)
        filter_end = today
        selected_month = today.strftime('%Y-%m')
    elif date_filter == 'pick_month':
        if not selected_month:
            selected_month = today.strftime('%Y-%m')
        try:
            year_text, month_text = selected_month.split('-', 1)
            year_i, month_i = int(year_text), int(month_text)
            if not (1 <= month_i <= 12):
                raise ValueError('invalid month')
            filter_start = date(year_i, month_i, 1)
            filter_end = date(year_i, month_i, calendar.monthrange(year_i, month_i)[1])
            selected_month = f'{year_i:04d}-{month_i:02d}'
        except (TypeError, ValueError):
            date_filter = 'all'
            selected_month = ''
    elif date_filter == '3months':
        filter_start = _first_day_months_ago(today, 3)
        filter_end = today
    elif date_filter == 'custom':
        try:
            if start_date:
                filter_start = date.fromisoformat(start_date)
            if end_date:
                filter_end = date.fromisoformat(end_date)
            if filter_start and filter_end and filter_start > filter_end:
                filter_start, filter_end = filter_end, filter_start
                start_date, end_date = end_date, start_date
        except ValueError:
            date_filter = 'all'
            start_date = ''
            end_date = ''
    else:
        date_filter = 'all'

    return {
        'date_filter': date_filter,
        'selected_month': selected_month,
        'start_date': start_date or (filter_start.isoformat() if filter_start and date_filter == 'custom' else ''),
        'end_date': end_date or (filter_end.isoformat() if filter_end and date_filter == 'custom' else ''),
        'filter_start': filter_start,
        'filter_end': filter_end,
    }


def _receipt_vouchers_redirect(request, extra_query=None):
    from django.shortcuts import redirect
    stored = request.session.get('rv_list_filter') or {}
    params = {}
    for key in ('date_filter', 'start_date', 'end_date', 'month'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val:
            params[key] = val
    if extra_query:
        params.update({k: v for k, v in extra_query.items() if v})
    if params:
        url = tenant_path(request, 'accounting:receipt_vouchers')
        return redirect(f'{url}?{urlencode(params)}')
    return tenant_redirect(request, 'accounting:receipt_vouchers')


def _get_postable_accounts(tenant, *account_types):
    active_accounts = Account.objects.filter(
        tenant=tenant, type__in=account_types, is_active=True,
    ).order_by('code')
    parent_codes = active_accounts.exclude(parent='').values_list('parent', flat=True).distinct()
    return active_accounts.exclude(code__in=parent_codes)


def _is_cash_or_bank(acc):
    name = (acc.name or '').lower()
    return any(k in name for k in ('เงินสด', 'cash', 'ธนาคาร', 'bank', 'เงินฝาก'))


def _get_cash_bank_accounts(tenant):
    accounts = list(_get_postable_accounts(tenant, 'asset'))
    cash_bank = [acc for acc in accounts if _is_cash_or_bank(acc)]
    return cash_bank or accounts


def _resolve_ar_account(tenant):
    from .views import _resolve_ar_account as resolve
    code = resolve(tenant)
    if code:
        return Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
    qs = _get_postable_accounts(tenant, 'asset')
    for acc in qs:
        name = (acc.name or '').lower()
        if any(k in name for k in ('ลูกหนี้', 'receivable', 'accounts receivable')):
            return acc
    return qs.first()


def _resolve_vat_output_account(tenant):
    from .views import _resolve_vat_output_account as resolve
    code = resolve(tenant)
    if code:
        return Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
    return None


def _resolve_wht_receivable_account(tenant):
    from .views import _resolve_wht_receivable_account as resolve
    code = resolve(tenant)
    if code:
        return Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
    return None


def _resolve_equity_account(tenant):
    qs = _get_postable_accounts(tenant, 'equity')
    for acc in qs:
        name = (acc.name or '').lower()
        code = (acc.code or '')
        if any(k in name for k in ('ทุนจด', 'ทุนเรือน', 'share capital', 'paid-in')) or code in ('3001', '3010'):
            return acc
    for code in ('3001', '3010', '3000'):
        acc = Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
        if acc:
            return acc
    return qs.first()


def _resolve_deposit_account(tenant):
    from .views import _ensure_deposit_account
    code = _ensure_deposit_account(tenant)
    if code:
        acc = Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
        if acc:
            return acc
    qs = _get_postable_accounts(tenant, 'liability')
    for acc in qs:
        name = (acc.name or '').lower()
        if any(k in name for k in ('มัดจำ', 'deposit', 'ค้ำประกัน')):
            return acc
    for code in ('2205', '2200'):
        acc = Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
        if acc:
            return acc
    return qs.first()


def _deposit_liability_accounts(tenant):
    accounts = list(_get_postable_accounts(tenant, 'liability'))
    filtered = [
        acc for acc in accounts
        if any(k in (acc.name or '').lower() for k in ('มัดจำ', 'deposit', 'ค้ำประกัน'))
        or (acc.code or '').startswith('220')
    ]
    default = _resolve_deposit_account(tenant)
    if default and all(acc.code != default.code for acc in filtered):
        filtered.insert(0, default)
    return filtered or accounts


def _tenant_vat_rate(tenant):
    try:
        from .views import get_company_setting_safe
        cs = get_company_setting_safe(tenant)
        if cs and cs.vat_rate is not None:
            return (Decimal(str(cs.vat_rate)) / Decimal('100')).quantize(Decimal('0.0001'))
    except Exception:
        pass
    from .models import VAT_RATE
    return Decimal(VAT_RATE)


def _dec(value, default='0'):
    try:
        return Decimal(str(value or default)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0.00')


def _parse_date(raw, fallback=None):
    raw = (raw or '').strip()
    if not raw:
        return fallback or timezone.localdate()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return fallback or timezone.localdate()


def _calc_income_amounts(*, base_amount, vat_type, vat_amount=None, wht_rate=None, wht_amount=None, vat_rate=None):
    base = Decimal(base_amount).quantize(Decimal('0.01'))
    if base <= 0:
        raise ValueError('จำนวนเงินต้องมากกว่า 0')
    vat_type = (vat_type or 'none').strip()
    if vat_type not in ('none', 'exclusive', 'inclusive'):
        vat_type = 'none'
    rate = vat_rate if vat_rate is not None else Decimal('0.07')

    if vat_amount is not None and str(vat_amount).strip() != '':
        vat = _dec(vat_amount)
        if vat_type == 'none' and vat > 0:
            vat_type = 'exclusive'
        if vat_type == 'inclusive':
            gross = base
            subtotal = (gross - vat).quantize(Decimal('0.01'))
        elif vat_type == 'exclusive':
            subtotal = base
            gross = (subtotal + vat).quantize(Decimal('0.01'))
        else:
            subtotal = base
            vat = Decimal('0.00')
            gross = base
    else:
        if vat_type == 'exclusive':
            subtotal = base
            vat = (subtotal * rate).quantize(Decimal('0.01'))
            gross = (subtotal + vat).quantize(Decimal('0.01'))
        elif vat_type == 'inclusive':
            gross = base
            subtotal = (gross / (Decimal('1') + rate)).quantize(Decimal('0.01'))
            vat = (gross - subtotal).quantize(Decimal('0.01'))
        else:
            subtotal = base
            vat = Decimal('0.00')
            gross = base

    wht_rate_pct = _dec(wht_rate, '0')
    if wht_amount is not None and str(wht_amount).strip() != '':
        wht = _dec(wht_amount)
    elif wht_rate_pct > 0:
        wht = (subtotal * wht_rate_pct / Decimal('100')).quantize(Decimal('0.01'))
    else:
        wht = Decimal('0.00')
    if wht < 0:
        wht = Decimal('0.00')
    if wht > gross:
        raise ValueError('ภาษีหัก ณ ที่จ่ายต้องไม่เกินยอดรวม')
    net = (gross - wht).quantize(Decimal('0.01'))
    if net <= 0:
        raise ValueError('ยอดสุทธิที่ต้องรับต้องมากกว่า 0')
    return {
        'vat_type': vat_type,
        'subtotal': subtotal,
        'vat': vat,
        'gross': gross,
        'withholding_tax': wht,
        'wht_rate_percent': wht_rate_pct,
        'net': net,
    }


def _income_allocated_so_far(voucher):
    settlements = list(voucher.settlements.filter(is_void=False).order_by('id'))
    net_total = Decimal(str(voucher.total_amount or 0))
    subtotal = Decimal(str(voucher.subtotal or 0))
    vat = Decimal(str(voucher.vat or 0))
    wht = Decimal(str(voucher.withholding_tax or 0))
    if subtotal <= 0 and vat <= 0 and wht <= 0:
        return {
            'received': sum((s.amount for s in settlements), Decimal('0.00')).quantize(Decimal('0.01')),
            'subtotal': Decimal('0.00'),
            'vat': Decimal('0.00'),
            'wht': Decimal('0.00'),
            'legacy': True,
        }
    received = Decimal('0.00')
    alloc_sub = alloc_vat = alloc_wht = Decimal('0.00')
    for i, s in enumerate(settlements):
        rem_cash = (net_total - received).quantize(Decimal('0.01'))
        rem_sub = (subtotal - alloc_sub).quantize(Decimal('0.01'))
        rem_vat = (vat - alloc_vat).quantize(Decimal('0.01'))
        rem_wht = (wht - alloc_wht).quantize(Decimal('0.01'))
        if rem_cash <= 0:
            break
        if s.amount >= rem_cash or i == len(settlements) - 1:
            part_sub, part_vat, part_wht = rem_sub, rem_vat, rem_wht
        else:
            ratio = s.amount / net_total if net_total else Decimal('0')
            part_sub = (subtotal * ratio).quantize(Decimal('0.01'))
            part_vat = (vat * ratio).quantize(Decimal('0.01'))
            part_wht = (wht * ratio).quantize(Decimal('0.01'))
        alloc_sub += part_sub
        alloc_vat += part_vat
        alloc_wht += part_wht
        received += s.amount
    return {
        'received': received.quantize(Decimal('0.01')),
        'subtotal': alloc_sub.quantize(Decimal('0.01')),
        'vat': alloc_vat.quantize(Decimal('0.01')),
        'wht': alloc_wht.quantize(Decimal('0.01')),
        'legacy': False,
    }


def _build_income_collection_lines(voucher, cash_amount, dest_code):
    """Dr เงินสด/ธนาคาร (+ WHT ค้างรับ) / Cr รายได้ (+ VAT ขาย)"""
    cash_amount = Decimal(cash_amount).quantize(Decimal('0.01'))
    revenue = voucher.revenue_account
    if not revenue:
        raise ValueError('ไม่พบบัญชีรายได้')
    desc = (voucher.description or voucher.voucher_no)[:80]
    subtotal = Decimal(str(voucher.subtotal or 0))
    vat = Decimal(str(voucher.vat or 0))
    wht = Decimal(str(voucher.withholding_tax or 0))
    net_total = Decimal(str(voucher.total_amount or 0))

    if subtotal <= 0 and vat <= 0 and wht <= 0:
        return [
            (dest_code, voucher.voucher_no, cash_amount, Decimal('0.00')),
            (revenue.code, desc, Decimal('0.00'), cash_amount),
        ]

    already = _income_allocated_so_far(voucher)
    rem_cash = (net_total - already['received']).quantize(Decimal('0.01'))
    rem_sub = (subtotal - already['subtotal']).quantize(Decimal('0.01'))
    rem_vat = (vat - already['vat']).quantize(Decimal('0.01'))
    rem_wht = (wht - already['wht']).quantize(Decimal('0.01'))

    if cash_amount >= rem_cash:
        part_sub, part_vat, part_wht = rem_sub, rem_vat, rem_wht
        cash_amount = rem_cash
    else:
        ratio = cash_amount / net_total if net_total else Decimal('0')
        part_sub = (subtotal * ratio).quantize(Decimal('0.01'))
        part_vat = (vat * ratio).quantize(Decimal('0.01'))
        part_wht = (wht * ratio).quantize(Decimal('0.01'))
        expected_cr = (part_sub + part_vat).quantize(Decimal('0.01'))
        actual_cr = (cash_amount + part_wht).quantize(Decimal('0.01'))
        diff = (expected_cr - actual_cr).quantize(Decimal('0.01'))
        if diff:
            part_sub = (part_sub + diff).quantize(Decimal('0.01'))

    claim_vat = getattr(voucher, 'claim_vat', True)
    if part_vat > 0 and not claim_vat:
        part_sub = (part_sub + part_vat).quantize(Decimal('0.01'))
        part_vat = Decimal('0.00')

    lines = [(dest_code, voucher.voucher_no, cash_amount, Decimal('0.00'))]
    if part_wht > 0:
        wht_acc = _resolve_wht_receivable_account(voucher.tenant)
        if not wht_acc:
            raise ValueError('ไม่พบบัญชีภาษีหัก ณ ที่จ่ายค้างรับ — กรุณาเพิ่มในผังบัญชี')
        lines.append((wht_acc.code, f'WHT {voucher.voucher_no}', part_wht, Decimal('0.00')))
    if part_sub > 0:
        lines.append((revenue.code, desc, Decimal('0.00'), part_sub))
    if part_vat > 0:
        vat_acc = _resolve_vat_output_account(voucher.tenant)
        if not vat_acc:
            raise ValueError('ไม่พบบัญชีภาษีขาย — กรุณาเพิ่มในผังบัญชี')
        lines.append((vat_acc.code, f'VAT {voucher.voucher_no}', Decimal('0.00'), part_vat))

    total_dr = sum((Decimal(str(x[2] or 0)) for x in lines), Decimal('0.00'))
    total_cr = sum((Decimal(str(x[3] or 0)) for x in lines), Decimal('0.00'))
    if total_dr != total_cr:
        raise ValueError(f'ยอดเดบิต/เครดิตไม่เท่ากัน (Dr {total_dr} / Cr {total_cr})')
    return lines


def _invoice_already_received(tenant, invoice):
    from .combined_docs_views import invoice_paid_amount
    base = invoice_paid_amount(invoice)
    rv_sum = (
        ReceiptVoucherCollection.objects.filter(
            tenant=tenant,
            voucher__invoice=invoice,
            voucher__status__in=('open', 'partial', 'received'),
            is_void=False,
        ).aggregate(t=Sum('amount'))['t']
        or Decimal('0.00')
    )
    return (Decimal(base) + Decimal(rv_sum)).quantize(Decimal('0.01'))


def _invoice_remaining(tenant, invoice):
    return (invoice.net_receivable - _invoice_already_received(tenant, invoice)).quantize(Decimal('0.01'))


def _sync_invoice_paid_status(tenant, invoice, last_pdate=None):
    if not invoice or invoice.status == 'voided':
        return
    remaining = _invoice_remaining(tenant, invoice)
    if remaining <= 0:
        invoice.status = 'paid'
        if last_pdate:
            invoice.payment_date = last_pdate
        elif not invoice.payment_date:
            invoice.payment_date = timezone.localdate()
        invoice.save(update_fields=['status', 'payment_date'])
    elif invoice.status == 'paid':
        invoice.status = 'issued'
        invoice.payment_date = None
        invoice.save(update_fields=['status', 'payment_date'])


def _parse_collection_fees(request, tenant, amount):
    from .views import _parse_receipt_transfer_fee
    return _parse_receipt_transfer_fee(request.POST, tenant, max_amount=amount)


def _record_collection(request, tenant, voucher, *, amount, pdate, method, dest_code, note='', proof=None,
                       other_fees=None, other_fee_label='', fee_account_code=None):
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญถูกยกเลิกแล้ว')
    balance = voucher.balance
    if balance <= 0:
        raise ValueError('ใบสำคัญนี้รับครบแล้ว')
    amount = Decimal(amount).quantize(Decimal('0.01'))
    if amount <= 0:
        raise ValueError('จำนวนเงินที่รับต้องมากกว่า 0')
    if amount > balance:
        raise ValueError(f'รับเกินยอดคงเหลือ {balance:,.2f} บาท')
    if method not in dict(RECEIPT_VOUCHER_METHODS):
        method = 'เงินสด'
    dest = Account.objects.filter(tenant=tenant, code=dest_code, is_active=True).first()
    if not dest:
        raise ValueError('กรุณาเลือกบัญชีเงินสด/ธนาคารที่รับเงิน')

    if voucher.kind == 'ar':
        ar_account = voucher.ar_account or _resolve_ar_account(tenant)
        if not ar_account:
            raise ValueError('ไม่พบบัญชีลูกหนี้')
        line_desc = voucher.invoice.inv_no if voucher.invoice_id else voucher.voucher_no
        lines = [
            (dest.code, voucher.voucher_no, amount, Decimal('0.00')),
            (ar_account.code, line_desc, Decimal('0.00'), amount),
        ]
    elif voucher.kind == 'capital':
        equity_account = voucher.equity_account or _resolve_equity_account(tenant)
        if not equity_account:
            raise ValueError('ไม่พบบัญชีทุน — กรุณาเพิ่มบัญชีส่วนของผู้ถือหุ้นในผังบัญชี')
        line_desc = (voucher.description or voucher.voucher_no)[:80]
        lines = [
            (dest.code, voucher.voucher_no, amount, Decimal('0.00')),
            (equity_account.code, line_desc, Decimal('0.00'), amount),
        ]
    elif voucher.kind == 'deposit':
        deposit_account = voucher.deposit_account or _resolve_deposit_account(tenant)
        if not deposit_account:
            raise ValueError('ไม่พบบัญชีเงินมัดจำ — กรุณาเพิ่มบัญชี 2205 ในผังบัญชี')
        line_desc = (voucher.description or voucher.voucher_no)[:80]
        lines = [
            (dest.code, voucher.voucher_no, amount, Decimal('0.00')),
            (deposit_account.code, line_desc, Decimal('0.00'), amount),
        ]
    else:
        lines = _build_income_collection_lines(voucher, amount, dest.code)

    from .views import _apply_transfer_fee_to_lines
    rec_no_preview = next_no('RVC', ReceiptVoucherCollection, 'rec_no', tenant)
    lines = _apply_transfer_fee_to_lines(
        lines,
        other_fees or Decimal('0.00'),
        fee_account_code,
        other_fee_label or 'ค่าธรรมเนียมโอนเงิน',
        rec_no_preview,
    )

    collection = ReceiptVoucherCollection.objects.create(
        tenant=tenant,
        voucher=voucher,
        rec_no=rec_no_preview,
        pdate=pdate,
        amount=amount,
        method=method,
        other_fees=Decimal(str(other_fees or 0)).quantize(Decimal('0.01')),
        other_fee_label=(other_fee_label or '').strip(),
        dest_account=dest,
        note=note,
        created_by=request.user if request.user.is_authenticated else None,
    )
    if other_fees and Decimal(str(other_fees)) > 0 and fee_account_code:
        fee_acc = Account.objects.filter(tenant=tenant, code=fee_account_code, is_active=True).first()
        if fee_acc:
            collection.fee_account = fee_acc
            collection.save(update_fields=['fee_account'])
    if proof:
        collection.attachment = proof
        collection.attachment_name = getattr(proof, 'name', '')[:255]
        collection.save(update_fields=['attachment', 'attachment_name'])

    journal = post_journal(
        pdate,
        f'ใบสำคัญรับ {voucher.voucher_no} | {collection.rec_no}',
        lines,
        'receipt_voucher',
        collection.rec_no,
        tenant=tenant,
        user=request.user,
    )
    collection.journal = journal
    collection.save(update_fields=['journal'])

    voucher.received_amount = (voucher.received_amount + amount).quantize(Decimal('0.01'))
    voucher.refresh_status(save=True)

    if voucher.kind == 'ar' and voucher.invoice_id:
        _sync_invoice_paid_status(tenant, voucher.invoice, last_pdate=pdate)

    return collection


def _void_one_collection(tenant, collection, voucher=None):
    if collection.is_void:
        return False
    voucher = voucher or collection.voucher
    if collection.journal_id:
        from .views import _void_journal_with_reverse
        _void_journal_with_reverse(tenant, collection.journal, reverse_date=timezone.localdate())
    collection.is_void = True
    collection.save(update_fields=['is_void'])
    voucher.received_amount = max(
        Decimal('0.00'),
        (Decimal(str(voucher.received_amount or 0)) - Decimal(str(collection.amount or 0))).quantize(Decimal('0.01')),
    )
    voucher.refresh_status(save=True)
    if voucher.kind == 'ar' and voucher.invoice_id:
        _sync_invoice_paid_status(tenant, voucher.invoice)
    return True


def receipt_vouchers_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    today = timezone.localdate()

    if request.method == 'POST' and request.POST.get('action') == 'create_bank_account':
        from .views import _create_bank_deposit_account_from_post
        try:
            account, status = _create_bank_deposit_account_from_post(request, tenant)
            if status == 'exists':
                messages.warning(request, f'มีบัญชี "{account.name}" อยู่แล้ว')
            else:
                messages.success(request, f'เพิ่มบัญชี {account.code} — {account.name} แล้ว')
            return _receipt_vouchers_redirect(request, {'cash_account': account.code})
        except ValueError as exc:
            messages.error(request, str(exc))
            return _receipt_vouchers_redirect(request)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        try:
            if action == 'create_voucher':
                _action_create_voucher(request, tenant)
            elif action == 'update_voucher':
                _action_update_voucher(request, tenant)
            elif action == 'attach_voucher_files':
                _action_attach_voucher_files(request, tenant)
            elif action == 'record_collection':
                _action_record_collection(request, tenant)
            elif action == 'void_voucher':
                _action_void_voucher(request, tenant)
            elif action == 'void_collection':
                _action_void_collection(request, tenant)
            elif action == 'delete_voucher':
                _action_delete_voucher(request, tenant)
            else:
                messages.error(request, 'ไม่รู้จักคำสั่งที่ส่งมา')
        except Exception as exc:
            messages.error(request, str(exc))
        return _receipt_vouchers_redirect(request)

    filter_params = _receipt_voucher_date_filter_params(request, today)
    request.session['rv_list_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'month': filter_params['selected_month'],
    }

    voucher_qs = ReceiptVoucher.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        voucher_qs = voucher_qs.filter(vdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        voucher_qs = voucher_qs.filter(vdate__lte=filter_params['filter_end'])

    vouchers = list(
        voucher_qs
        .select_related('revenue_account', 'ar_account', 'equity_account', 'deposit_account', 'customer', 'invoice')
        .prefetch_related('settlements', 'attachments')
        .order_by('-vdate', '-id')[:200]
    )
    for v in vouchers:
        active_n = sum(1 for s in v.settlements.all() if not s.is_void)
        v.active_settlement_count = active_n
        v.can_edit = v.status != 'void'
        v.can_attach = v.status != 'void'
        v.can_edit_amounts = v.status != 'void' and active_n == 0
        v.can_void = v.status != 'void'
        v.can_delete = active_n == 0
        v.attachment_list = list(v.attachments.all())
        if v.vat_type == 'inclusive':
            v.edit_base_amount = (Decimal(str(v.subtotal or 0)) + Decimal(str(v.vat or 0))).quantize(Decimal('0.01'))
        else:
            v.edit_base_amount = Decimal(str(v.subtotal or v.total_amount or 0)).quantize(Decimal('0.01'))

    collection_qs = ReceiptVoucherCollection.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        collection_qs = collection_qs.filter(pdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        collection_qs = collection_qs.filter(pdate__lte=filter_params['filter_end'])
    collections = list(
        collection_qs
        .select_related('voucher', 'dest_account', 'journal', 'fee_account')
        .order_by('-pdate', '-id')[:200]
    )

    open_invoices = []
    for invoice in (
        Invoice.objects.filter(tenant=tenant, status='issued')
        .select_related('customer')
        .order_by('-idate', '-id')[:100]
    ):
        remaining = _invoice_remaining(tenant, invoice)
        if remaining > 0:
            invoice.rv_remaining = remaining
            invoice.rv_received = _invoice_already_received(tenant, invoice)
            open_invoices.append(invoice)

    cash_bank_accounts = _get_cash_bank_accounts(tenant)
    from .views import _cash_bank_account_groups, THAI_BANK_CHOICES
    cash_only_accounts, bank_deposit_accounts = _cash_bank_account_groups(tenant)
    selected_cash_account = (request.GET.get('cash_account') or '').strip()
    revenue_accounts = list(_get_postable_accounts(tenant, 'revenue', 'income'))
    ar_accounts = list(_get_postable_accounts(tenant, 'asset'))
    default_ar = _resolve_ar_account(tenant)
    equity_accounts = list(_get_postable_accounts(tenant, 'equity'))
    default_equity = _resolve_equity_account(tenant)
    deposit_accounts = _deposit_liability_accounts(tenant)
    default_deposit = _resolve_deposit_account(tenant)
    customers = list(Customer.objects.filter(tenant=tenant).order_by('name')[:500])
    vat_rate_pct = (_tenant_vat_rate(tenant) * Decimal('100')).quantize(Decimal('0.01'))

    open_total = sum(
        (
            (Decimal(str(row['total_amount'] or 0)) - Decimal(str(row['received_amount'] or 0)))
            for row in ReceiptVoucher.objects.filter(
                tenant=tenant, status__in=('open', 'partial'),
            ).values('total_amount', 'received_amount')
        ),
        Decimal('0.00'),
    ).quantize(Decimal('0.01'))

    if filter_params['date_filter'] == 'all':
        received_in_period = (
            ReceiptVoucherCollection.objects.filter(
                tenant=tenant,
                is_void=False,
                pdate__year=today.year,
                pdate__month=today.month,
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        ).quantize(Decimal('0.01'))
        received_period_label = 'รับแล้วเดือนนี้'
    else:
        received_in_period = sum(
            (c.amount for c in collections if not c.is_void),
            Decimal('0.00'),
        ).quantize(Decimal('0.01'))
        received_period_label = 'รับแล้วในช่วงที่เลือก'

    company_settings = None
    fee_account_field = None
    try:
        from .views import get_company_setting_safe, _payment_form_account_fields
        company_settings = get_company_setting_safe(tenant)
        fee_account_field = _payment_form_account_fields(tenant)['other_expense']
    except Exception:
        company_settings = None

    mobile_base_url = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    receipt_vouchers_path = tenant_path(request, 'accounting:receipt_vouchers')
    mobile_page_url = f'{mobile_base_url}{receipt_vouchers_path}'

    return render(request, 'accounting/receipt_vouchers.html', {
        'section': 'receipt_vouchers',
        'vouchers': vouchers,
        'collections': collections,
        'open_invoices': open_invoices,
        'cash_bank_accounts': cash_bank_accounts,
        'cash_only_accounts': cash_only_accounts,
        'bank_deposit_accounts': bank_deposit_accounts,
        'selected_cash_account': selected_cash_account,
        'thai_banks': THAI_BANK_CHOICES,
        'revenue_accounts': revenue_accounts,
        'ar_accounts': ar_accounts,
        'default_ar': default_ar,
        'equity_accounts': equity_accounts,
        'default_equity': default_equity,
        'deposit_accounts': deposit_accounts,
        'default_deposit': default_deposit,
        'customers': customers,
        'methods': RECEIPT_VOUCHER_METHODS,
        'open_total': open_total,
        'received_in_period': received_in_period,
        'received_period_label': received_period_label,
        'today': today,
        'date_filter': filter_params['date_filter'],
        'selected_month': filter_params['selected_month'],
        'month_choices': _receipt_voucher_month_choices(
            tenant, today, filter_params['selected_month'],
        ),
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
        'vat_rate_pct': vat_rate_pct,
        'company_settings': company_settings,
        'fee_account_field': fee_account_field,
        'mobile_page_url': mobile_page_url,
    })


def _action_create_voucher(request, tenant):
    kind = (request.POST.get('kind') or 'income').strip()
    if kind not in ('income', 'ar', 'capital', 'deposit'):
        kind = 'income'
    vdate = _parse_date(request.POST.get('vdate'))
    description = (request.POST.get('description') or '').strip()
    payer_name = (request.POST.get('payer_name') or '').strip()
    receiver = (request.POST.get('receiver_name') or '').strip()
    approved = (request.POST.get('approved_by_name') or '').strip()
    note = (request.POST.get('note') or '').strip()
    has_receipt = request.POST.get('has_receipt') == 'on'
    collect_now = request.POST.get('collect_now') == 'on'
    method = (request.POST.get('method') or 'เงินสด').strip()
    if method == 'เงินสด':
        collect_now = True
    dest_code = (request.POST.get('dest_account_code') or '').strip()
    revenue_code = (request.POST.get('revenue_account_code') or '').strip()
    ar_code = (request.POST.get('ar_account_code') or '').strip()
    equity_code = (request.POST.get('equity_account_code') or '').strip()
    deposit_code = (request.POST.get('deposit_account_code') or '').strip()
    invoice_id = (request.POST.get('invoice_id') or '').strip()
    customer_id = (request.POST.get('customer_id') or '').strip()

    invoice = None
    customer = None
    revenue = None
    ar_account = None
    equity_account = None
    deposit_account = None
    subtotal = Decimal('0.00')
    vat = Decimal('0.00')
    vat_type = 'none'
    withholding_tax = Decimal('0.00')
    wht_rate_percent = Decimal('0.00')
    tax_invoice_no = ''
    tax_invoice_date = None
    claim_vat = True

    if kind == 'ar':
        amount = _dec(request.POST.get('total_amount') or request.POST.get('amount'))
        if amount <= 0:
            raise ValueError('จำนวนเงินต้องมากกว่า 0')
        if not description:
            raise ValueError('กรุณาระบุรายการ')
        if invoice_id:
            invoice = get_object_or_404(Invoice, pk=invoice_id, tenant=tenant)
            if invoice.status == 'voided':
                raise ValueError(f'{invoice.inv_no} ถูกยกเลิกแล้ว')
            remaining = _invoice_remaining(tenant, invoice)
            if remaining <= 0:
                raise ValueError(f'{invoice.inv_no} รับชำระครบแล้ว')
            if amount > remaining:
                amount = remaining
            customer = invoice.customer
            payer_name = payer_name or (customer.name if customer else '')
            if not description or description == 'รับลูกหนี้':
                description = f'รับลูกหนี้ {invoice.inv_no}'
        elif customer_id:
            customer = get_object_or_404(Customer, pk=customer_id, tenant=tenant)
            payer_name = payer_name or customer.name
        ar_account = Account.objects.filter(tenant=tenant, code=ar_code, is_active=True).first()
        if not ar_account:
            ar_account = _resolve_ar_account(tenant)
        if not ar_account:
            raise ValueError('กรุณาเลือกบัญชีลูกหนี้')
        subtotal = amount
        collect_amount = _dec(request.POST.get('collect_amount') or request.POST.get('pay_amount') or amount)
    elif kind == 'capital':
        amount = _dec(request.POST.get('total_amount') or request.POST.get('amount'))
        if amount <= 0:
            raise ValueError('จำนวนเงินต้องมากกว่า 0')
        if not description:
            description = 'รับค่าหุ้น'
        if not payer_name:
            payer_name = (request.POST.get('shareholder_name') or '').strip()
        equity_account = Account.objects.filter(tenant=tenant, code=equity_code, is_active=True).first()
        if not equity_account:
            equity_account = _resolve_equity_account(tenant)
        if not equity_account:
            raise ValueError('กรุณาเลือกบัญชีทุน (เช่น ทุนจดทะเบียน)')
        subtotal = amount
        vat = Decimal('0.00')
        vat_type = 'none'
        withholding_tax = Decimal('0.00')
        wht_rate_percent = Decimal('0.00')
        claim_vat = False
        collect_amount = _dec(request.POST.get('collect_amount') or request.POST.get('pay_amount') or amount)
    elif kind == 'deposit':
        amount = _dec(request.POST.get('total_amount') or request.POST.get('amount'))
        if amount <= 0:
            raise ValueError('จำนวนเงินต้องมากกว่า 0')
        if not description:
            description = 'รับเงินค้ำประกัน'
        if not customer_id:
            raise ValueError('กรุณาเลือกลูกค้า')
        customer = get_object_or_404(Customer, pk=customer_id, tenant=tenant)
        payer_name = payer_name or customer.name
        deposit_account = Account.objects.filter(tenant=tenant, code=deposit_code, is_active=True).first()
        if not deposit_account:
            deposit_account = _resolve_deposit_account(tenant)
        if not deposit_account:
            raise ValueError('กรุณาเลือกบัญชีเงินมัดจำ (เช่น 2205 เงินมัดจำจากลูกค้า)')
        subtotal = amount
        vat = Decimal('0.00')
        vat_type = 'none'
        withholding_tax = Decimal('0.00')
        wht_rate_percent = Decimal('0.00')
        claim_vat = False
        collect_amount = _dec(request.POST.get('collect_amount') or request.POST.get('pay_amount') or amount)
    else:
        if not description:
            raise ValueError('กรุณาระบุรายการ')
        revenue = Account.objects.filter(tenant=tenant, code=revenue_code, is_active=True).first()
        if not revenue:
            raise ValueError('กรุณาเลือกบัญชีรายได้')
        if customer_id:
            customer = Customer.objects.filter(pk=customer_id, tenant=tenant).first()
            if customer and not payer_name:
                payer_name = customer.name
        base_amount = _dec(request.POST.get('base_amount') or request.POST.get('total_amount') or request.POST.get('amount'))
        vat_type_raw = (request.POST.get('vat_type') or 'none').strip()
        if request.POST.get('has_vat') == 'on' and vat_type_raw == 'none':
            vat_type_raw = 'exclusive'
        calc = _calc_income_amounts(
            base_amount=base_amount,
            vat_type=vat_type_raw,
            vat_amount=request.POST.get('vat_amount'),
            wht_rate=request.POST.get('wht_rate_percent'),
            wht_amount=request.POST.get('withholding_tax'),
            vat_rate=_tenant_vat_rate(tenant),
        )
        subtotal = calc['subtotal']
        vat = calc['vat']
        vat_type = calc['vat_type']
        withholding_tax = calc['withholding_tax']
        wht_rate_percent = calc['wht_rate_percent']
        amount = calc['net']
        collect_amount = _dec(request.POST.get('collect_amount') or amount)
        tax_invoice_no = (request.POST.get('tax_invoice_no') or '').strip()
        raw_tax_date = (request.POST.get('tax_invoice_date') or '').strip()
        if raw_tax_date:
            tax_invoice_date = _parse_date(raw_tax_date, fallback=None)
        claim_vat = request.POST.get('claim_vat') == 'on'
        if vat > 0 and claim_vat and not _resolve_vat_output_account(tenant):
            raise ValueError('มี VAT แต่ไม่พบบัญชีภาษีขายในผังบัญชี')
        if withholding_tax > 0 and not _resolve_wht_receivable_account(tenant):
            raise ValueError('มีหัก ณ ที่จ่าย แต่ไม่พบบัญชีภาษีหัก ณ ที่จ่ายค้างรับในผังบัญชี')

    with transaction.atomic():
        voucher = ReceiptVoucher.objects.create(
            tenant=tenant,
            voucher_no=next_no('RV', ReceiptVoucher, 'voucher_no', tenant),
            vdate=vdate,
            kind=kind,
            customer=customer,
            invoice=invoice,
            payer_name=payer_name,
            receiver_name=receiver,
            approved_by_name=approved,
            total_amount=amount,
            received_amount=Decimal('0.00'),
            status='open',
            description=description,
            revenue_account=revenue,
            ar_account=ar_account,
            equity_account=equity_account,
            deposit_account=deposit_account,
            subtotal=subtotal,
            vat=vat,
            vat_type=vat_type,
            withholding_tax=withholding_tax,
            wht_rate_percent=wht_rate_percent,
            tax_invoice_no=tax_invoice_no,
            tax_invoice_date=tax_invoice_date,
            has_receipt=has_receipt,
            claim_vat=claim_vat,
            note=note,
            created_by=request.user if request.user.is_authenticated else None,
        )
        for uploaded in request.FILES.getlist('attachments'):
            ReceiptVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
        if collect_now:
            if collect_amount <= 0:
                collect_amount = amount
            other_fees, fee_label, fee_account_code = _parse_collection_fees(request, tenant, collect_amount)
            _record_collection(
                request, tenant, voucher,
                amount=collect_amount,
                pdate=vdate,
                method=method,
                dest_code=dest_code,
                note=note,
                proof=request.FILES.get('collection_proof'),
                other_fees=other_fees,
                other_fee_label=fee_label,
                fee_account_code=fee_account_code,
            )
    msg = f'สร้างใบสำคัญรับ {voucher.voucher_no} สำเร็จ'
    if kind == 'income':
        bits = [f'สุทธิรับ {amount:,.2f}']
        if vat > 0:
            bits.append(f'VAT {vat:,.2f}')
        if withholding_tax > 0:
            bits.append(f'หัก ณ ที่จ่าย {withholding_tax:,.2f}')
        msg += ' (' + ' · '.join(bits) + ')'
    elif kind == 'capital':
        msg += f' (รับค่าหุ้น {amount:,.2f} → {equity_account.code})'
    elif kind == 'deposit':
        msg += f' (รับเงินค้ำประกัน {amount:,.2f} → {deposit_account.code})'
    if collect_now:
        msg += ' และบันทึกการรับแล้ว'
    messages.success(request, msg)


def _action_record_collection(request, tenant):
    voucher = get_object_or_404(
        ReceiptVoucher, pk=request.POST.get('voucher_id'), tenant=tenant,
    )
    amount = _dec(request.POST.get('amount') or request.POST.get('collect_amount'))
    pdate = _parse_date(request.POST.get('pdate'))
    method = (request.POST.get('method') or 'เงินสด').strip()
    dest_code = (request.POST.get('dest_account_code') or '').strip()
    note = (request.POST.get('note') or '').strip()
    proof = request.FILES.get('collection_proof') or request.FILES.get('attachment')
    other_fees, fee_label, fee_account_code = _parse_collection_fees(request, tenant, amount)
    with transaction.atomic():
        collection = _record_collection(
            request, tenant, voucher,
            amount=amount, pdate=pdate, method=method,
            dest_code=dest_code, note=note, proof=proof,
            other_fees=other_fees,
            other_fee_label=fee_label,
            fee_account_code=fee_account_code,
        )
    messages.success(
        request,
        f'บันทึกการรับ {collection.rec_no} จำนวน {collection.amount:,.2f} บาท '
        f'({collection.method} เข้า {collection.dest_account.code}) — '
        f'คงเหลือ {voucher.balance:,.2f} บาท',
    )


def _action_update_voucher(request, tenant):
    voucher = get_object_or_404(
        ReceiptVoucher.objects.select_related('revenue_account', 'ar_account', 'equity_account', 'deposit_account', 'customer', 'invoice'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญถูกยกเลิกแล้ว แก้ไขไม่ได้')

    active_cols = voucher.settlements.filter(is_void=False).count()
    can_edit_amounts = active_cols == 0

    vdate = _parse_date(request.POST.get('vdate'), fallback=voucher.vdate)
    description = (request.POST.get('description') or '').strip() or voucher.description
    payer_name = (request.POST.get('payer_name') or '').strip()
    receiver = (request.POST.get('receiver_name') or '').strip()
    approved = (request.POST.get('approved_by_name') or '').strip()
    note = (request.POST.get('note') or '').strip()
    has_receipt = request.POST.get('has_receipt') == 'on'
    customer_id = (request.POST.get('customer_id') or '').strip()

    customer = voucher.customer
    if customer_id:
        customer = Customer.objects.filter(pk=customer_id, tenant=tenant).first() or customer
        if customer and not payer_name:
            payer_name = customer.name
    elif 'customer_id' in request.POST and not customer_id:
        customer = None

    tax_invoice_no = (request.POST.get('tax_invoice_no') or voucher.tax_invoice_no or '').strip()
    tax_invoice_date = voucher.tax_invoice_date
    raw_tax_date = (request.POST.get('tax_invoice_date') or '').strip()
    if raw_tax_date:
        tax_invoice_date = _parse_date(raw_tax_date, fallback=None)
    elif 'tax_invoice_date' in request.POST:
        tax_invoice_date = None

    update_fields = [
        'vdate', 'description', 'payer_name', 'receiver_name', 'approved_by_name',
        'note', 'has_receipt', 'customer', 'tax_invoice_no', 'tax_invoice_date',
    ]

    with transaction.atomic():
        voucher.vdate = vdate
        voucher.description = description
        voucher.payer_name = payer_name
        voucher.receiver_name = receiver
        voucher.approved_by_name = approved
        voucher.note = note
        voucher.has_receipt = has_receipt
        voucher.customer = customer
        voucher.tax_invoice_no = tax_invoice_no
        voucher.tax_invoice_date = tax_invoice_date

        if can_edit_amounts:
            if voucher.kind == 'ar':
                amount = _dec(request.POST.get('total_amount') or request.POST.get('amount') or voucher.total_amount)
                if amount <= 0:
                    raise ValueError('จำนวนเงินต้องมากกว่า 0')
                if voucher.invoice_id:
                    remaining = _invoice_remaining(tenant, voucher.invoice)
                    if amount > remaining:
                        amount = remaining
                ar_code = (request.POST.get('ar_account_code') or '').strip()
                ar_account = Account.objects.filter(tenant=tenant, code=ar_code, is_active=True).first()
                if not ar_account:
                    ar_account = voucher.ar_account or _resolve_ar_account(tenant)
                if not ar_account:
                    raise ValueError('กรุณาเลือกบัญชีลูกหนี้')
                voucher.total_amount = amount
                voucher.subtotal = amount
                voucher.vat = Decimal('0.00')
                voucher.vat_type = 'none'
                voucher.withholding_tax = Decimal('0.00')
                voucher.wht_rate_percent = Decimal('0.00')
                voucher.ar_account = ar_account
                update_fields.extend([
                    'total_amount', 'subtotal', 'vat', 'vat_type',
                    'withholding_tax', 'wht_rate_percent', 'ar_account',
                ])
            elif voucher.kind == 'capital':
                amount = _dec(request.POST.get('total_amount') or request.POST.get('amount') or voucher.total_amount)
                if amount <= 0:
                    raise ValueError('จำนวนเงินต้องมากกว่า 0')
                eq_code = (request.POST.get('equity_account_code') or '').strip()
                equity_account = Account.objects.filter(tenant=tenant, code=eq_code, is_active=True).first()
                if not equity_account:
                    equity_account = voucher.equity_account or _resolve_equity_account(tenant)
                if not equity_account:
                    raise ValueError('กรุณาเลือกบัญชีทุน')
                voucher.total_amount = amount
                voucher.subtotal = amount
                voucher.vat = Decimal('0.00')
                voucher.vat_type = 'none'
                voucher.withholding_tax = Decimal('0.00')
                voucher.wht_rate_percent = Decimal('0.00')
                voucher.claim_vat = False
                voucher.equity_account = equity_account
                update_fields.extend([
                    'total_amount', 'subtotal', 'vat', 'vat_type',
                    'withholding_tax', 'wht_rate_percent', 'claim_vat', 'equity_account',
                ])
            elif voucher.kind == 'deposit':
                amount = _dec(request.POST.get('total_amount') or request.POST.get('amount') or voucher.total_amount)
                if amount <= 0:
                    raise ValueError('จำนวนเงินต้องมากกว่า 0')
                dep_code = (request.POST.get('deposit_account_code') or '').strip()
                deposit_account = Account.objects.filter(tenant=tenant, code=dep_code, is_active=True).first()
                if not deposit_account:
                    deposit_account = voucher.deposit_account or _resolve_deposit_account(tenant)
                if not deposit_account:
                    raise ValueError('กรุณาเลือกบัญชีเงินมัดจำ')
                if customer_id:
                    customer = Customer.objects.filter(pk=customer_id, tenant=tenant).first() or customer
                    voucher.customer = customer
                    if customer and not payer_name:
                        payer_name = customer.name
                voucher.total_amount = amount
                voucher.subtotal = amount
                voucher.vat = Decimal('0.00')
                voucher.vat_type = 'none'
                voucher.withholding_tax = Decimal('0.00')
                voucher.wht_rate_percent = Decimal('0.00')
                voucher.claim_vat = False
                voucher.deposit_account = deposit_account
                update_fields.extend([
                    'total_amount', 'subtotal', 'vat', 'vat_type',
                    'withholding_tax', 'wht_rate_percent', 'claim_vat', 'deposit_account',
                ])
            elif voucher.kind == 'income':
                revenue_code = (request.POST.get('revenue_account_code') or '').strip()
                revenue = Account.objects.filter(tenant=tenant, code=revenue_code, is_active=True).first()
                if not revenue:
                    revenue = voucher.revenue_account
                if not revenue:
                    raise ValueError('กรุณาเลือกบัญชีรายได้')
                if voucher.vat_type == 'inclusive':
                    default_base = (voucher.subtotal + voucher.vat).quantize(Decimal('0.01'))
                else:
                    default_base = voucher.subtotal or voucher.total_amount
                base_amount = _dec(
                    request.POST.get('base_amount')
                    or request.POST.get('total_amount')
                    or request.POST.get('amount')
                    or default_base
                )
                vat_type_raw = (request.POST.get('vat_type') or voucher.vat_type or 'none').strip()
                calc = _calc_income_amounts(
                    base_amount=base_amount,
                    vat_type=vat_type_raw,
                    vat_amount=request.POST.get('vat_amount'),
                    wht_rate=request.POST.get('wht_rate_percent'),
                    wht_amount=request.POST.get('withholding_tax'),
                    vat_rate=_tenant_vat_rate(tenant),
                )
                voucher.revenue_account = revenue
                voucher.subtotal = calc['subtotal']
                voucher.vat = calc['vat']
                voucher.vat_type = calc['vat_type']
                voucher.withholding_tax = calc['withholding_tax']
                voucher.wht_rate_percent = calc['wht_rate_percent']
                voucher.total_amount = calc['net']
                voucher.claim_vat = request.POST.get('claim_vat') == 'on'
                update_fields.extend([
                    'revenue_account', 'subtotal', 'vat', 'vat_type',
                    'withholding_tax', 'wht_rate_percent', 'total_amount', 'claim_vat',
                ])
            voucher.refresh_status(save=False)
            update_fields.append('status')

        for uploaded in request.FILES.getlist('attachments'):
            ReceiptVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )

        voucher.save(update_fields=list(dict.fromkeys(update_fields)))

    hint = ''
    if not can_edit_amounts:
        hint = ' (มีประวัติการรับแล้ว — แก้ได้เฉพาะข้อมูลทั่วไป ไม่แก้ยอด/บัญชี)'
    messages.success(request, f'แก้ไข {voucher.voucher_no} แล้ว{hint}')


def _action_void_voucher(request, tenant):
    voucher = get_object_or_404(
        ReceiptVoucher.objects.select_related('invoice'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญนี้ยกเลิกแล้ว')
    with transaction.atomic():
        voided_n = 0
        for collection in voucher.settlements.filter(is_void=False).select_related('journal'):
            if _void_one_collection(tenant, collection, voucher=voucher):
                voided_n += 1
        voucher.status = 'void'
        voucher.received_amount = Decimal('0.00')
        voucher.save(update_fields=['status', 'received_amount'])
        if voucher.kind == 'ar' and voucher.invoice_id:
            _sync_invoice_paid_status(tenant, voucher.invoice)
    msg = f'ยกเลิก {voucher.voucher_no} แล้ว'
    if voided_n:
        msg += f' (กลับรายการรับ {voided_n} รายการ)'
    messages.success(request, msg)


def _action_void_collection(request, tenant):
    collection = get_object_or_404(
        ReceiptVoucherCollection.objects.select_related('voucher', 'journal'),
        pk=request.POST.get('collection_id'),
        tenant=tenant,
    )
    if collection.is_void:
        raise ValueError('รายการนี้ยกเลิกแล้ว')
    with transaction.atomic():
        _void_one_collection(tenant, collection)
    messages.success(request, f'ยกเลิกการรับ {collection.rec_no} แล้ว')


def _action_delete_voucher(request, tenant):
    voucher = get_object_or_404(
        ReceiptVoucher.objects.select_related('invoice'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    active_cols = voucher.settlements.filter(is_void=False).count()
    if active_cols:
        raise ValueError('มีประวัติการรับที่ยังไม่ยกเลิก — ยกเลิกใบสำคัญหรือยกเลิกการรับก่อน แล้วค่อยลบ')
    voucher_no = voucher.voucher_no
    invoice = voucher.invoice if voucher.kind == 'ar' else None
    with transaction.atomic():
        for att in voucher.attachments.all():
            if att.file:
                try:
                    att.file.delete(save=False)
                except Exception:
                    pass
        for collection in voucher.settlements.all():
            if collection.attachment:
                try:
                    collection.attachment.delete(save=False)
                except Exception:
                    pass
        voucher.delete()
        if invoice:
            _sync_invoice_paid_status(tenant, invoice)
    messages.success(request, f'ลบใบสำคัญรับ {voucher_no} แล้ว')


def _action_attach_voucher_files(request, tenant):
    voucher = get_object_or_404(
        ReceiptVoucher.objects.prefetch_related('attachments'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญถูกยกเลิกแล้ว แนบไฟล์ไม่ได้')
    uploaded_files = list(request.FILES.getlist('attachments'))
    if not uploaded_files:
        raise ValueError('กรุณาเลือกหรือถ่ายไฟล์อย่างน้อย 1 ไฟล์')
    new_files = 0
    with transaction.atomic():
        for uploaded in uploaded_files:
            ReceiptVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
            new_files += 1
        if not voucher.has_receipt:
            voucher.has_receipt = True
            voucher.save(update_fields=['has_receipt'])
    messages.success(request, f'แนบไฟล์เข้า {voucher.voucher_no} สำเร็จ ({new_files} ไฟล์)')


def receipt_voucher_print_view(request, voucher_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    voucher = get_object_or_404(
        ReceiptVoucher.objects.select_related(
            'revenue_account', 'ar_account', 'equity_account', 'deposit_account', 'customer', 'invoice',
        ).prefetch_related('attachments', 'settlements__dest_account'),
        pk=voucher_id, tenant=tenant,
    )
    collections = list(voucher.settlements.filter(is_void=False).order_by('pdate', 'id'))
    company_settings = None
    accent = '#059669'
    company_print = None
    try:
        from .views import get_company_setting_safe, _print_accent_color
        from .print_i18n import company_print_names, doc_title
        company_settings = get_company_setting_safe(tenant)
        company_print = company_print_names(company_settings)
        accent = _print_accent_color('receipt_voucher', company_settings)
    except Exception:
        from .print_i18n import company_print_names, doc_title
        company_print = company_print_names(company_settings)
    return render(request, 'accounting/receipt_voucher_print.html', {
        'voucher': voucher,
        'collections': collections,
        'company_settings': company_settings,
        'company_print': company_print,
        'accent_color': accent,
        'back_url': tenant_path(request, 'accounting:receipt_vouchers'),
        'doc_title_th': doc_title('receipt_voucher', 'th'),
        'doc_title_en': doc_title('receipt_voucher', 'en'),
        'show_doc_signature': bool(
            company_settings
            and company_settings.signature_image
            and getattr(company_settings, 'show_signature_on_docs', True)
        ),
        'show_doc_stamp': bool(
            company_settings
            and company_settings.stamp_image
            and getattr(company_settings, 'show_stamp_on_docs', True)
        ),
    })


def _receipt_voucher_qr_png(request, voucher, open_mode):
    mobile_base_url = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    page_url = (
        f'{mobile_base_url}{tenant_path(request, "accounting:receipt_vouchers")}'
        f'?open={open_mode}&voucher_id={voucher.id}'
    )
    try:
        import qrcode

        image = qrcode.make(page_url)
        output = BytesIO()
        image.save(output, format='PNG')
        response = HttpResponse(output.getvalue(), content_type='image/png')
        response['Cache-Control'] = 'no-store'
        return response
    except Exception:
        return HttpResponse('QR unavailable', status=503)


def receipt_voucher_edit_qr_view(request, voucher_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    voucher = get_object_or_404(ReceiptVoucher, pk=voucher_id, tenant=request.tenant)
    return _receipt_voucher_qr_png(request, voucher, 'edit')


def receipt_voucher_attach_qr_view(request, voucher_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    voucher = get_object_or_404(ReceiptVoucher, pk=voucher_id, tenant=request.tenant)
    return _receipt_voucher_qr_png(request, voucher, 'attach')
