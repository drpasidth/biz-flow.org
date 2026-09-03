"""ใบสำคัญจ่าย — จ่ายจากบัญชีเงินสด/ธนาคารใดก็ได้ พร้อมประวัติทยอยจ่ายเจ้าหนี้"""
from io import BytesIO
import calendar
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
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
    PAYMENT_VOUCHER_METHODS,
    Payment,
    PaymentVoucher,
    PaymentVoucherAttachment,
    PaymentVoucherPayment,
    Purchase,
    Supplier,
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
    """First day of the calendar month N months before d (inclusive span)."""
    y, m = d.year, d.month - (months_back - 1)
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _payment_voucher_month_choices(tenant, today, selected_month=''):
    """Month dropdown options from first voucher month through today (+2 future months)."""
    thai_months = (
        '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
        'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
    )
    earliest = (
        PaymentVoucher.objects.filter(tenant=tenant)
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


def _payment_voucher_date_filter_params(request, today=None):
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
            filter_start = None
            filter_end = None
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
            filter_start = None
            filter_end = None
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


def _payment_vouchers_redirect(request):
    from django.shortcuts import redirect
    stored = request.session.get('pv_list_filter') or {}
    params = {}
    for key in ('date_filter', 'start_date', 'end_date', 'month'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val:
            params[key] = val
    if params.get('date_filter') and params.get('date_filter') != 'all':
        url = tenant_path(request, 'accounting:payment_vouchers')
        return redirect(f'{url}?{urlencode(params)}')
    return tenant_redirect(request, 'accounting:payment_vouchers')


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


def _resolve_ap_account(tenant):
    for code in ('2101', '2100'):
        acc = Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
        if acc:
            return acc
    qs = _get_postable_accounts(tenant, 'liability')
    for acc in qs:
        name = (acc.name or '').lower()
        if any(k in name for k in ('เจ้าหนี้', 'accounts payable', 'payable')):
            if not any(x in name for x in ('ภาษี', 'เงินเดือน', 'มัดจำ', 'หัก ณ ที่จ่าย')):
                return acc
    return qs.first()


def _resolve_vat_input_account(tenant):
    from .views import _resolve_vat_input_account as resolve
    try:
        code = resolve(tenant)
    except Exception:
        code = None
    if code:
        return Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
    return None


def _resolve_wht_payable_account(tenant):
    from .views import _resolve_wht_payable_account as resolve
    try:
        code = resolve(tenant)
    except Exception:
        code = None
    if code:
        return Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
    return None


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


def _calc_expense_amounts(*, base_amount, vat_type, vat_amount=None, wht_rate=None, wht_amount=None, vat_rate=None):
    """คำนวณ subtotal/vat/wht/net จากยอดฐานที่ผู้ใช้กรอก"""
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
        raise ValueError('ยอดสุทธิที่ต้องจ่ายต้องมากกว่า 0')
    return {
        'vat_type': vat_type,
        'subtotal': subtotal,
        'vat': vat,
        'gross': gross,
        'withholding_tax': wht,
        'wht_rate_percent': wht_rate_pct,
        'net': net,
    }


def _expense_allocated_so_far(voucher):
    """ยอด subtotal/vat/wht ที่ลงบัญชีไปแล้วจาก settlements ที่ยังไม่ยกเลิก"""
    settlements = list(voucher.settlements.filter(is_void=False).order_by('id'))
    net_total = Decimal(str(voucher.total_amount or 0))
    subtotal = Decimal(str(voucher.subtotal or 0))
    vat = Decimal(str(voucher.vat or 0))
    wht = Decimal(str(voucher.withholding_tax or 0))
    if subtotal <= 0 and vat <= 0 and wht <= 0:
        return {
            'paid': sum((s.amount for s in settlements), Decimal('0.00')).quantize(Decimal('0.01')),
            'subtotal': Decimal('0.00'),
            'vat': Decimal('0.00'),
            'wht': Decimal('0.00'),
            'legacy': True,
        }
    paid = Decimal('0.00')
    alloc_sub = alloc_vat = alloc_wht = Decimal('0.00')
    for i, s in enumerate(settlements):
        rem_cash = (net_total - paid).quantize(Decimal('0.01'))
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
        paid += s.amount
    return {
        'paid': paid.quantize(Decimal('0.01')),
        'subtotal': alloc_sub.quantize(Decimal('0.01')),
        'vat': alloc_vat.quantize(Decimal('0.01')),
        'wht': alloc_wht.quantize(Decimal('0.01')),
        'legacy': False,
    }


def _build_expense_settlement_lines(voucher, cash_amount, source_code):
    """สร้างบรรทัดบัญชีสำหรับจ่ายค่าใช้จ่าย (รองรับ VAT + WHT)"""
    cash_amount = Decimal(cash_amount).quantize(Decimal('0.01'))
    expense = voucher.expense_account
    if not expense:
        raise ValueError('ไม่พบบัญชีค่าใช้จ่าย')
    desc = (voucher.description or voucher.voucher_no)[:80]
    subtotal = Decimal(str(voucher.subtotal or 0))
    vat = Decimal(str(voucher.vat or 0))
    wht = Decimal(str(voucher.withholding_tax or 0))
    net_total = Decimal(str(voucher.total_amount or 0))

    # เอกสารเก่าไม่มี VAT/WHT
    if subtotal <= 0 and vat <= 0 and wht <= 0:
        return [
            (expense.code, desc, cash_amount, Decimal('0.00')),
            (source_code, voucher.voucher_no, Decimal('0.00'), cash_amount),
        ]

    already = _expense_allocated_so_far(voucher)
    rem_cash = (net_total - already['paid']).quantize(Decimal('0.01'))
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
        # ปรับส่วนต่างจาก rounding ให้ Dr = Cr
        expected_dr = (cash_amount + part_wht).quantize(Decimal('0.01'))
        actual_dr = (part_sub + part_vat).quantize(Decimal('0.01'))
        diff = (expected_dr - actual_dr).quantize(Decimal('0.01'))
        if diff:
            part_sub = (part_sub + diff).quantize(Decimal('0.01'))

    lines = []
    claim_vat = getattr(voucher, 'claim_vat', True)
    if part_vat > 0 and not claim_vat:
        part_sub = (part_sub + part_vat).quantize(Decimal('0.01'))
        part_vat = Decimal('0.00')

    if part_sub > 0:
        lines.append((expense.code, desc, part_sub, Decimal('0.00')))
    if part_vat > 0:
        vat_acc = _resolve_vat_input_account(voucher.tenant)
        if not vat_acc:
            raise ValueError('ไม่พบบัญชีภาษีซื้อ — กรุณาเพิ่มในผังบัญชี')
        lines.append((vat_acc.code, f'VAT {voucher.voucher_no}', part_vat, Decimal('0.00')))
    lines.append((source_code, voucher.voucher_no, Decimal('0.00'), cash_amount))
    if part_wht > 0:
        wht_acc = _resolve_wht_payable_account(voucher.tenant)
        if not wht_acc:
            raise ValueError('ไม่พบบัญชีภาษีหัก ณ ที่จ่ายค้างจ่าย — กรุณาเพิ่มในผังบัญชี')
        lines.append((wht_acc.code, f'WHT {voucher.voucher_no}', Decimal('0.00'), part_wht))

    total_dr = sum((Decimal(str(x[2] or 0)) for x in lines), Decimal('0.00'))
    total_cr = sum((Decimal(str(x[3] or 0)) for x in lines), Decimal('0.00'))
    if total_dr != total_cr:
        raise ValueError(f'ยอดเดบิต/เครดิตไม่เท่ากัน (Dr {total_dr} / Cr {total_cr}) — ตรวจ VAT และหัก ณ ที่จ่าย')
    return lines


def _rebalance_pv_vat_claim_journals(voucher):
    """
    หลังเปลี่ยน claim_vat: ย้ายยอดภาษีซื้อในสมุดรายวันให้ตรงกับสถานะ
    - claim_vat=False → รวม VAT เข้าค่าใช้จ่าย (ไม่เหลือ Dr ภาษีซื้อ)
    - claim_vat=True  → แยก VAT จากค่าใช้จ่ายกลับเข้าบัญชีภาษีซื้อ (ถ้ายังไม่มีบรรทัด VAT)
    """
    from .models import JournalLine

    if voucher.kind != 'expense':
        return 0
    expense = voucher.expense_account
    vat_acc = _resolve_vat_input_account(voucher.tenant)
    if not expense or not vat_acc:
        return 0
    claim = bool(getattr(voucher, 'claim_vat', True))
    changed = 0
    settlements = (
        voucher.settlements.filter(is_void=False)
        .exclude(journal__isnull=True)
        .select_related('journal')
    )
    for settlement in settlements:
        lines = list(
            JournalLine.objects.filter(journal_id=settlement.journal_id).select_related('account')
        )
        vat_debit_lines = [
            ln for ln in lines
            if ln.account_id == vat_acc.id and Decimal(str(ln.debit or 0)) > 0
        ]
        exp_lines = [ln for ln in lines if ln.account_id == expense.id]
        if not claim:
            for vl in vat_debit_lines:
                amt = Decimal(str(vl.debit or 0)).quantize(Decimal('0.01'))
                if amt <= 0:
                    continue
                if exp_lines:
                    el = exp_lines[0]
                    el.debit = (Decimal(str(el.debit or 0)) + amt).quantize(Decimal('0.01'))
                    el.save(update_fields=['debit'])
                else:
                    JournalLine.objects.create(
                        journal_id=settlement.journal_id,
                        account=expense,
                        description=(voucher.description or voucher.voucher_no)[:80],
                        debit=amt,
                        credit=Decimal('0.00'),
                    )
                vl.delete()
                changed += 1
        else:
            if vat_debit_lines:
                continue
            want_vat = Decimal(str(voucher.vat or 0)).quantize(Decimal('0.01'))
            if want_vat <= 0 or not exp_lines:
                continue
            el = exp_lines[0]
            exp_dr = Decimal(str(el.debit or 0)).quantize(Decimal('0.01'))
            if exp_dr < want_vat:
                continue
            el.debit = (exp_dr - want_vat).quantize(Decimal('0.01'))
            el.save(update_fields=['debit'])
            JournalLine.objects.create(
                journal_id=settlement.journal_id,
                account=vat_acc,
                description=f'VAT {voucher.voucher_no}',
                debit=want_vat,
                credit=Decimal('0.00'),
            )
            changed += 1
    return changed


def _resolve_job_order(tenant, job_order_id):
    job_order_id = (job_order_id or '').strip()
    if not job_order_id:
        return None
    from .models import JobOrder
    job = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()
    if not job:
        raise ValueError('ไม่พบใบสั่งงานที่เลือก')
    return job


def _tag_lines_with_job(lines, job_order_id):
    """ติด job_order_id บนบรรทัดเดบิต (ค่าใช้จ่าย/เจ้าหนี้) เพื่อวิเคราะห์ต้นทุนงานใน GL"""
    if not job_order_id:
        return lines
    out = []
    for line in lines:
        if len(line) >= 5:
            out.append(line)
            continue
        code, desc, dr, cr = line[0], line[1], line[2], line[3]
        if Decimal(str(dr or 0)) > 0:
            out.append((code, desc, dr, cr, job_order_id))
        else:
            out.append((code, desc, dr, cr))
    return out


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


def _purchase_already_paid(tenant, purchase):
    """ยอดที่จ่ายไปแล้วจาก Payment เดิม + ใบสำคัญจ่าย (ที่ไม่ยกเลิก)"""
    pay_sum = (
        Payment.objects.filter(tenant=tenant, purchase=purchase)
        .aggregate(t=Sum('amount'))['t']
        or Decimal('0.00')
    )
    pv_sum = (
        PaymentVoucherPayment.objects.filter(
            tenant=tenant,
            voucher__purchase=purchase,
            voucher__status__in=('open', 'partial', 'paid'),
            is_void=False,
        ).aggregate(t=Sum('amount'))['t']
        or Decimal('0.00')
    )
    return (Decimal(pay_sum) + Decimal(pv_sum)).quantize(Decimal('0.01'))


def _purchase_remaining(tenant, purchase):
    return (purchase.net_payable - _purchase_already_paid(tenant, purchase)).quantize(Decimal('0.01'))


def _sync_purchase_paid_status(tenant, purchase, last_pdate=None):
    if not purchase or purchase.status == 'voided':
        return
    remaining = _purchase_remaining(tenant, purchase)
    if remaining <= 0:
        purchase.status = 'paid'
        if last_pdate:
            purchase.payment_date = last_pdate
        elif not purchase.payment_date:
            purchase.payment_date = timezone.localdate()
        purchase.save(update_fields=['status', 'payment_date'])
    elif purchase.status == 'paid':
        # ถ้าเคย mark paid แต่ยังมียอดค้าง (เช่นยกเลิกการจ่าย) คืนสถานะ
        purchase.status = 'issued'
        purchase.payment_date = None
        purchase.save(update_fields=['status', 'payment_date'])


def payment_vouchers_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    today = timezone.localdate()

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        try:
            if action == 'create_voucher':
                _action_create_voucher(request, tenant)
            elif action == 'update_voucher':
                _action_update_voucher(request, tenant)
            elif action == 'attach_voucher_files':
                _action_attach_voucher_files(request, tenant)
            elif action == 'record_payment':
                _action_record_payment(request, tenant)
            elif action == 'void_voucher':
                _action_void_voucher(request, tenant)
            elif action == 'void_payment':
                _action_void_payment(request, tenant)
            elif action == 'delete_voucher':
                _action_delete_voucher(request, tenant)
            else:
                messages.error(request, 'ไม่รู้จักคำสั่งที่ส่งมา')
        except Exception as exc:
            messages.error(request, str(exc))
        return _payment_vouchers_redirect(request)

    filter_params = _payment_voucher_date_filter_params(request, today)
    request.session['pv_list_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'month': filter_params['selected_month'],
    }

    voucher_qs = PaymentVoucher.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        voucher_qs = voucher_qs.filter(vdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        voucher_qs = voucher_qs.filter(vdate__lte=filter_params['filter_end'])

    vouchers = list(
        voucher_qs
        .select_related('expense_account', 'ap_account', 'supplier', 'purchase', 'job_order')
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

    wht_cert_voucher_ids = set()
    try:
        from .models import WithholdingTaxCertificate
        from .views import withholding_tax_certificate_ready
        if withholding_tax_certificate_ready(tenant):
            wht_cert_voucher_ids = set(
                WithholdingTaxCertificate.objects.filter(
                    tenant=tenant,
                    payment_voucher_id__in=[v.id for v in vouchers if Decimal(str(v.withholding_tax or 0)) > 0],
                ).values_list('payment_voucher_id', flat=True)
            )
    except Exception:
        wht_cert_voucher_ids = set()
    for v in vouchers:
        v.has_wht_certificate = v.id in wht_cert_voucher_ids
        v.can_print_wht = Decimal(str(v.withholding_tax or 0)) > 0 and v.status != 'void'
    settlement_qs = PaymentVoucherPayment.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        settlement_qs = settlement_qs.filter(pdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        settlement_qs = settlement_qs.filter(pdate__lte=filter_params['filter_end'])
    settlements = list(
        settlement_qs
        .select_related('voucher', 'source_account', 'journal')
        .order_by('-pdate', '-id')[:200]
    )

    open_purchases = []
    for purchase in (
        Purchase.objects.filter(tenant=tenant, status='issued')
        .select_related('supplier')
        .order_by('-pdate', '-id')[:100]
    ):
        remaining = _purchase_remaining(tenant, purchase)
        if remaining > 0:
            purchase.pv_remaining = remaining
            purchase.pv_paid = _purchase_already_paid(tenant, purchase)
            open_purchases.append(purchase)

    cash_bank_accounts = _get_cash_bank_accounts(tenant)
    expense_accounts = list(_get_postable_accounts(tenant, 'expense', 'cogs'))
    ap_accounts = list(_get_postable_accounts(tenant, 'liability'))
    default_ap = _resolve_ap_account(tenant)
    suppliers = list(Supplier.objects.filter(tenant=tenant).order_by('name')[:500])
    vat_rate_pct = (_tenant_vat_rate(tenant) * Decimal('100')).quantize(Decimal('0.01'))

    open_job_orders = []
    try:
        from .cost_accounting import get_open_job_orders
        open_job_orders = list(get_open_job_orders(tenant).select_related('product')[:300])
        # รวมงานที่ผูกกับใบสำคัญแล้ว แม้สถานะไม่เปิด
        linked_ids = {v.job_order_id for v in vouchers if v.job_order_id}
        open_ids = {j.id for j in open_job_orders}
        missing = linked_ids - open_ids
        if missing:
            from .models import JobOrder
            for j in JobOrder.objects.filter(tenant=tenant, id__in=missing).select_related('product'):
                open_job_orders.insert(0, j)
    except Exception:
        open_job_orders = []

    open_total = sum(
        (
            (Decimal(str(row['total_amount'] or 0)) - Decimal(str(row['paid_amount'] or 0)))
            for row in PaymentVoucher.objects.filter(
                tenant=tenant, status__in=('open', 'partial'),
            ).values('total_amount', 'paid_amount')
        ),
        Decimal('0.00'),
    ).quantize(Decimal('0.01'))
    if filter_params['date_filter'] == 'all':
        paid_in_period = (
            PaymentVoucherPayment.objects.filter(
                tenant=tenant,
                is_void=False,
                pdate__year=today.year,
                pdate__month=today.month,
            ).aggregate(total=Sum('amount'))['total'] or Decimal('0.00')
        ).quantize(Decimal('0.01'))
        paid_period_label = 'จ่ายแล้วเดือนนี้'
    else:
        paid_in_period = sum(
            (s.amount for s in settlements if not s.is_void),
            Decimal('0.00'),
        ).quantize(Decimal('0.01'))
        paid_period_label = 'จ่ายแล้วในช่วงที่เลือก'

    company_settings = None
    try:
        from .views import get_company_setting_safe
        company_settings = get_company_setting_safe(tenant)
    except Exception:
        company_settings = None

    mobile_base_url = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    payment_vouchers_path = tenant_path(request, 'accounting:payment_vouchers')
    mobile_page_url = f'{mobile_base_url}{payment_vouchers_path}'

    pv_prefill = None
    ocr_attachment = None
    if (request.GET.get('from_ocr') or '').strip() == '1':
        from .ai_ocr_views import OCR_PV_PREFILL_SESSION, peek_ocr_payment_voucher_attachment
        pv_prefill = request.session.pop(OCR_PV_PREFILL_SESSION, None)
        ocr_attachment = peek_ocr_payment_voucher_attachment(request, tenant)

    return render(request, 'accounting/payment_vouchers.html', {
        'section': 'payment_vouchers',
        'vouchers': vouchers,
        'settlements': settlements,
        'open_purchases': open_purchases,
        'cash_bank_accounts': cash_bank_accounts,
        'expense_accounts': expense_accounts,
        'ap_accounts': ap_accounts,
        'default_ap': default_ap,
        'suppliers': suppliers,
        'open_job_orders': open_job_orders,
        'methods': PAYMENT_VOUCHER_METHODS,
        'open_total': open_total,
        'paid_in_period': paid_in_period,
        'paid_period_label': paid_period_label,
        'today': today,
        'date_filter': filter_params['date_filter'],
        'selected_month': filter_params['selected_month'],
        'month_choices': _payment_voucher_month_choices(
            tenant, today, filter_params['selected_month'],
        ),
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
        'vat_rate_pct': vat_rate_pct,
        'company_settings': company_settings,
        'mobile_page_url': mobile_page_url,
        'pv_prefill': pv_prefill,
        'ocr_attachment': ocr_attachment,
    })



def _action_create_voucher(request, tenant):
    kind = (request.POST.get('kind') or 'expense').strip()
    if kind not in ('expense', 'ap'):
        kind = 'expense'
    vdate = _parse_date(request.POST.get('vdate'))
    description = (request.POST.get('description') or '').strip()
    payee_name = (request.POST.get('payee_name') or '').strip()
    requester = (request.POST.get('requester_name') or '').strip()
    approved = (request.POST.get('approved_by_name') or '').strip()
    note = (request.POST.get('note') or '').strip()
    has_receipt = request.POST.get('has_receipt') == 'on'
    pay_now = request.POST.get('pay_now') == 'on'
    method = (request.POST.get('method') or 'เงินสด').strip()
    # Cash is paid at create time — always settle so the entry hits virtual journal.
    if method == 'เงินสด':
        pay_now = True
    source_code = (request.POST.get('source_account_code') or '').strip()
    expense_code = (request.POST.get('expense_account_code') or '').strip()
    ap_code = (request.POST.get('ap_account_code') or '').strip()
    purchase_id = (request.POST.get('purchase_id') or '').strip()
    supplier_id = (request.POST.get('supplier_id') or '').strip()
    job_order = _resolve_job_order(tenant, request.POST.get('job_order_id'))

    purchase = None
    supplier = None
    expense = None
    ap_account = None
    subtotal = Decimal('0.00')
    vat = Decimal('0.00')
    vat_type = 'none'
    withholding_tax = Decimal('0.00')
    wht_rate_percent = Decimal('0.00')
    tax_invoice_no = ''
    tax_invoice_date = None
    claim_vat = True

    if kind == 'ap':
        amount = _dec(request.POST.get('total_amount') or request.POST.get('amount'))
        if amount <= 0:
            raise ValueError('จำนวนเงินต้องมากกว่า 0')
        if not description:
            raise ValueError('กรุณาระบุรายการ')
        if purchase_id:
            purchase = get_object_or_404(Purchase, pk=purchase_id, tenant=tenant)
            if purchase.status == 'voided':
                raise ValueError(f'{purchase.pur_no} ถูกยกเลิกแล้ว')
            remaining = _purchase_remaining(tenant, purchase)
            if remaining <= 0:
                raise ValueError(f'{purchase.pur_no} ชำระครบแล้ว')
            if amount > remaining:
                amount = remaining
            supplier = purchase.supplier
            payee_name = payee_name or (supplier.name if supplier else '')
            if not description or description == 'จ่ายเจ้าหนี้':
                description = f'จ่ายเจ้าหนี้ {purchase.pur_no}'
        elif supplier_id:
            supplier = get_object_or_404(Supplier, pk=supplier_id, tenant=tenant)
            payee_name = payee_name or supplier.name
        ap_account = Account.objects.filter(tenant=tenant, code=ap_code, is_active=True).first()
        if not ap_account:
            ap_account = _resolve_ap_account(tenant)
        if not ap_account:
            raise ValueError('กรุณาเลือกบัญชีเจ้าหนี้')
        subtotal = amount
        pay_amount = _dec(request.POST.get('pay_amount') or amount)
    else:
        if not description:
            raise ValueError('กรุณาระบุรายการ')
        expense = Account.objects.filter(tenant=tenant, code=expense_code, is_active=True).first()
        if not expense:
            raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่าย')
        if supplier_id:
            supplier = Supplier.objects.filter(pk=supplier_id, tenant=tenant).first()
            if supplier and not payee_name:
                payee_name = supplier.name
        base_amount = _dec(request.POST.get('base_amount') or request.POST.get('total_amount') or request.POST.get('amount'))
        vat_type_raw = (request.POST.get('vat_type') or 'none').strip()
        if request.POST.get('has_vat') == 'on' and vat_type_raw == 'none':
            vat_type_raw = 'exclusive'
        calc = _calc_expense_amounts(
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
        pay_amount = _dec(request.POST.get('pay_amount') or amount)
        tax_invoice_no = (request.POST.get('tax_invoice_no') or '').strip()
        tax_invoice_date = None
        raw_tax_date = (request.POST.get('tax_invoice_date') or '').strip()
        if raw_tax_date:
            tax_invoice_date = _parse_date(raw_tax_date, fallback=None)
        claim_vat = request.POST.get('claim_vat') == 'on'
        if vat > 0 and claim_vat and not _resolve_vat_input_account(tenant):
            raise ValueError('มี VAT แต่ไม่พบบัญชีภาษีซื้อในผังบัญชี')
        if withholding_tax > 0 and not _resolve_wht_payable_account(tenant):
            raise ValueError('มีหัก ณ ที่จ่าย แต่ไม่พบบัญชีภาษีหัก ณ ที่จ่ายค้างจ่ายในผังบัญชี')

    with transaction.atomic():
        voucher = PaymentVoucher.objects.create(
            tenant=tenant,
            voucher_no=next_no('PV', PaymentVoucher, 'voucher_no', tenant),
            vdate=vdate,
            kind=kind,
            supplier=supplier,
            purchase=purchase,
            job_order=job_order,
            payee_name=payee_name,
            requester_name=requester,
            approved_by_name=approved,
            total_amount=amount,
            paid_amount=Decimal('0.00'),
            status='open',
            description=description,
            expense_account=expense,
            ap_account=ap_account,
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
            PaymentVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
        ocr_attached = False
        from .ai_ocr_views import attach_stashed_ocr_to_payment_voucher
        if attach_stashed_ocr_to_payment_voucher(request, tenant, voucher):
            ocr_attached = True
        if pay_now:
            if pay_amount <= 0:
                pay_amount = amount
            _record_settlement(
                request, tenant, voucher,
                amount=pay_amount,
                pdate=vdate,
                method=method,
                source_code=source_code,
                note=note,
                proof=request.FILES.get('payment_proof'),
            )
            if ocr_attached or request.FILES.getlist('attachments'):
                from .services import copy_payment_voucher_attachments_to_journals
                copy_payment_voucher_attachments_to_journals(voucher)
        else:
            from .cost_accounting import sync_payment_voucher_job_cost
            sync_payment_voucher_job_cost(tenant, voucher)
    msg = f'สร้างใบสำคัญ {voucher.voucher_no} สำเร็จ'
    if kind == 'expense':
        bits = [f'สุทธิจ่าย {amount:,.2f}']
        if vat > 0:
            bits.append(f'VAT {vat:,.2f}')
        if withholding_tax > 0:
            bits.append(f'หัก ณ ที่จ่าย {withholding_tax:,.2f}')
        msg += ' (' + ' · '.join(bits) + ')'
    if job_order:
        msg += f' · ต้นทุนเข้างาน {job_order.job_no}'
    if pay_now:
        msg += ' และบันทึกการจ่ายแล้ว'
    if ocr_attached:
        msg += ' · แนบไฟล์จาก AI-OCR แล้ว'
    if not has_receipt and kind == 'expense':
        msg += ' (ไม่มีใบเสร็จ — ระวังรายจ่ายต้องห้ามทางภาษี)'
    messages.success(request, msg)


def _record_settlement(request, tenant, voucher, *, amount, pdate, method, source_code, note='', proof=None):
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญถูกยกเลิกแล้ว')
    balance = voucher.balance
    if balance <= 0:
        raise ValueError('ใบสำคัญนี้จ่ายครบแล้ว')
    amount = Decimal(amount).quantize(Decimal('0.01'))
    if amount <= 0:
        raise ValueError('จำนวนเงินที่จ่ายต้องมากกว่า 0')
    if amount > balance:
        raise ValueError(f'จ่ายเกินยอดคงเหลือ {balance:,.2f} บาท')
    if method not in dict(PAYMENT_VOUCHER_METHODS):
        method = 'เงินสด'
    source = Account.objects.filter(tenant=tenant, code=source_code, is_active=True).first()
    if not source:
        raise ValueError('กรุณาเลือกบัญชีเงินสด/ธนาคารที่จ่าย')

    if voucher.kind == 'ap':
        debit_account = voucher.ap_account or _resolve_ap_account(tenant)
        if not debit_account:
            raise ValueError('ไม่พบบัญชีเจ้าหนี้')
        line_desc = voucher.purchase.pur_no if voucher.purchase_id else voucher.voucher_no
        lines = [
            (debit_account.code, line_desc, amount, Decimal('0.00')),
            (source.code, voucher.voucher_no, Decimal('0.00'), amount),
        ]
    else:
        lines = _build_expense_settlement_lines(voucher, amount, source.code)

    lines = _tag_lines_with_job(lines, voucher.job_order_id)

    settlement = PaymentVoucherPayment.objects.create(
        tenant=tenant,
        voucher=voucher,
        pay_no=next_no('PVP', PaymentVoucherPayment, 'pay_no', tenant),
        pdate=pdate,
        amount=amount,
        method=method,
        source_account=source,
        note=note,
        created_by=request.user if request.user.is_authenticated else None,
    )
    if proof:
        settlement.attachment = proof
        settlement.attachment_name = getattr(proof, 'name', '')[:255]
        settlement.save(update_fields=['attachment', 'attachment_name'])

    journal = post_journal(
        pdate,
        f'ใบสำคัญจ่าย {voucher.voucher_no} | {settlement.pay_no}',
        lines,
        'payment_voucher',
        settlement.pay_no,
        tenant=tenant,
        user=request.user,
    )
    settlement.journal = journal
    settlement.save(update_fields=['journal'])

    if voucher.job_order_id:
        from .cost_accounting import (
            attach_payment_voucher_journal_to_job_cost,
            sync_payment_voucher_job_cost,
        )
        # สร้าง/อัปเดต JobCost และผูก journal
        sync_payment_voucher_job_cost(tenant, voucher, journal=journal)
        attach_payment_voucher_journal_to_job_cost(tenant, voucher, journal)

    voucher.paid_amount = (voucher.paid_amount + amount).quantize(Decimal('0.01'))
    voucher.refresh_status(save=True)

    if voucher.kind == 'ap' and voucher.purchase_id:
        _sync_purchase_paid_status(tenant, voucher.purchase, last_pdate=pdate)

    return settlement


def _action_record_payment(request, tenant):
    voucher = get_object_or_404(
        PaymentVoucher, pk=request.POST.get('voucher_id'), tenant=tenant,
    )
    amount = _dec(request.POST.get('amount') or request.POST.get('pay_amount'))
    pdate = _parse_date(request.POST.get('pdate'))
    method = (request.POST.get('method') or 'เงินสด').strip()
    source_code = (request.POST.get('source_account_code') or '').strip()
    note = (request.POST.get('note') or '').strip()
    proof = request.FILES.get('payment_proof') or request.FILES.get('attachment')
    with transaction.atomic():
        settlement = _record_settlement(
            request, tenant, voucher,
            amount=amount, pdate=pdate, method=method,
            source_code=source_code, note=note, proof=proof,
        )
    messages.success(
        request,
        f'บันทึกการจ่าย {settlement.pay_no} จำนวน {settlement.amount:,.2f} บาท '
        f'({settlement.method} จาก {settlement.source_account.code}) — '
        f'คงเหลือ {voucher.balance:,.2f} บาท',
    )


def _void_one_settlement(tenant, settlement, voucher=None):
    """ยกเลิกรายการจ่ายหนึ่งรายการ (กลับรายการบัญชี) และปรับยอดใบสำคัญ"""
    if settlement.is_void:
        return False
    voucher = voucher or settlement.voucher
    if settlement.journal_id:
        from .views import _void_journal_with_reverse
        _void_journal_with_reverse(tenant, settlement.journal, reverse_date=timezone.localdate())
    settlement.is_void = True
    settlement.save(update_fields=['is_void'])
    voucher.paid_amount = max(
        Decimal('0.00'),
        (Decimal(str(voucher.paid_amount or 0)) - Decimal(str(settlement.amount or 0))).quantize(Decimal('0.01')),
    )
    voucher.refresh_status(save=True)
    if voucher.kind == 'ap' and voucher.purchase_id:
        _sync_purchase_paid_status(tenant, voucher.purchase)
    return True


def _action_update_voucher(request, tenant):
    voucher = get_object_or_404(
        PaymentVoucher.objects.select_related('expense_account', 'ap_account', 'supplier', 'purchase'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญถูกยกเลิกแล้ว แก้ไขไม่ได้')

    active_pays = voucher.settlements.filter(is_void=False).count()
    can_edit_amounts = active_pays == 0

    vdate = _parse_date(request.POST.get('vdate'), fallback=voucher.vdate)
    description = (request.POST.get('description') or '').strip() or voucher.description
    payee_name = (request.POST.get('payee_name') or '').strip()
    requester = (request.POST.get('requester_name') or '').strip()
    approved = (request.POST.get('approved_by_name') or '').strip()
    note = (request.POST.get('note') or '').strip()
    has_receipt = request.POST.get('has_receipt') == 'on'
    supplier_id = (request.POST.get('supplier_id') or '').strip()
    job_order = _resolve_job_order(tenant, request.POST.get('job_order_id'))
    # ถ้าไม่ได้ส่ง job_order_id มาเลย ให้คงค่าเดิม; ถ้าส่งว่าง = เคลียร์
    if 'job_order_id' not in request.POST:
        job_order = voucher.job_order

    supplier = voucher.supplier
    if supplier_id:
        supplier = Supplier.objects.filter(pk=supplier_id, tenant=tenant).first() or supplier
        if supplier and not payee_name:
            payee_name = supplier.name
    elif 'supplier_id' in request.POST and not supplier_id:
        # เคลียร์คู่ค้าเมื่อส่งค่าว่างมาชัดเจน
        supplier = None

    tax_invoice_no = (request.POST.get('tax_invoice_no') or voucher.tax_invoice_no or '').strip()
    tax_invoice_date = voucher.tax_invoice_date
    raw_tax_date = (request.POST.get('tax_invoice_date') or '').strip()
    if raw_tax_date:
        tax_invoice_date = _parse_date(raw_tax_date, fallback=None)
    elif 'tax_invoice_date' in request.POST:
        tax_invoice_date = None

    update_fields = [
        'vdate', 'description', 'payee_name', 'requester_name', 'approved_by_name',
        'note', 'has_receipt', 'supplier', 'tax_invoice_no', 'tax_invoice_date', 'job_order',
    ]

    with transaction.atomic():
        voucher.vdate = vdate
        voucher.description = description
        voucher.payee_name = payee_name
        voucher.requester_name = requester
        voucher.approved_by_name = approved
        voucher.note = note
        voucher.has_receipt = has_receipt
        voucher.supplier = supplier
        voucher.tax_invoice_no = tax_invoice_no
        voucher.tax_invoice_date = tax_invoice_date
        voucher.job_order = job_order

        rebalanced = 0
        new_files = 0
        copied_files = 0

        if can_edit_amounts:
            if voucher.kind == 'ap':
                amount = _dec(request.POST.get('total_amount') or request.POST.get('amount') or voucher.total_amount)
                if amount <= 0:
                    raise ValueError('จำนวนเงินต้องมากกว่า 0')
                if voucher.purchase_id:
                    remaining = _purchase_remaining(tenant, voucher.purchase)
                    if amount > remaining:
                        amount = remaining
                ap_code = (request.POST.get('ap_account_code') or '').strip()
                ap_account = Account.objects.filter(tenant=tenant, code=ap_code, is_active=True).first()
                if not ap_account:
                    ap_account = voucher.ap_account or _resolve_ap_account(tenant)
                if not ap_account:
                    raise ValueError('กรุณาเลือกบัญชีเจ้าหนี้')
                voucher.total_amount = amount
                voucher.subtotal = amount
                voucher.vat = Decimal('0.00')
                voucher.vat_type = 'none'
                voucher.withholding_tax = Decimal('0.00')
                voucher.wht_rate_percent = Decimal('0.00')
                voucher.ap_account = ap_account
                update_fields.extend([
                    'total_amount', 'subtotal', 'vat', 'vat_type',
                    'withholding_tax', 'wht_rate_percent', 'ap_account',
                ])
            else:
                expense_code = (request.POST.get('expense_account_code') or '').strip()
                expense = Account.objects.filter(tenant=tenant, code=expense_code, is_active=True).first()
                if not expense:
                    expense = voucher.expense_account
                if not expense:
                    raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่าย')
                # ยอดฐานสำหรับแสดง/แก้: exclusive=subtotal, inclusive=subtotal+vat, none=subtotal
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
                calc = _calc_expense_amounts(
                    base_amount=base_amount,
                    vat_type=vat_type_raw,
                    vat_amount=request.POST.get('vat_amount'),
                    wht_rate=request.POST.get('wht_rate_percent'),
                    wht_amount=request.POST.get('withholding_tax'),
                    vat_rate=_tenant_vat_rate(tenant),
                )
                if calc['vat'] > 0 and request.POST.get('claim_vat') == 'on' and not _resolve_vat_input_account(tenant):
                    raise ValueError('มี VAT แต่ไม่พบบัญชีภาษีซื้อในผังบัญชี')
                if calc['withholding_tax'] > 0 and not _resolve_wht_payable_account(tenant):
                    raise ValueError('มีหัก ณ ที่จ่าย แต่ไม่พบบัญชีภาษีหัก ณ ที่จ่ายค้างจ่ายในผังบัญชี')
                voucher.expense_account = expense
                voucher.subtotal = calc['subtotal']
                voucher.vat = calc['vat']
                voucher.vat_type = calc['vat_type']
                voucher.withholding_tax = calc['withholding_tax']
                voucher.wht_rate_percent = calc['wht_rate_percent']
                voucher.total_amount = calc['net']
                update_fields.extend([
                    'expense_account', 'subtotal', 'vat', 'vat_type',
                    'withholding_tax', 'wht_rate_percent', 'total_amount',
                ])
            voucher.refresh_status(save=False)
            update_fields.append('status')

        # claim_vat แก้ได้แม้มีประวัติจ่ายแล้ว (ไม่ใช่การแก้ยอด) — แล้วจัดสมุดรายวันให้ตรง
        if voucher.kind == 'expense':
            old_claim = bool(voucher.claim_vat)
            voucher.claim_vat = request.POST.get('claim_vat') == 'on'
            update_fields.append('claim_vat')
            if old_claim != voucher.claim_vat:
                rebalanced = _rebalance_pv_vat_claim_journals(voucher)

        for uploaded in request.FILES.getlist('attachments'):
            PaymentVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
            new_files += 1

        voucher.save(update_fields=list(dict.fromkeys(update_fields)))
        from .cost_accounting import sync_payment_voucher_job_cost
        sync_payment_voucher_job_cost(tenant, voucher)
        if new_files:
            from .services import copy_payment_voucher_attachments_to_journals
            copied_files = copy_payment_voucher_attachments_to_journals(voucher)

    hint = ''
    if not can_edit_amounts:
        hint = ' (มีประวัติการจ่ายแล้ว — แก้ได้เฉพาะข้อมูลทั่วไป/เครดิตภาษีซื้อ ไม่แก้ยอด/บัญชี)'
    if job_order:
        hint += f' · ต้นทุนเข้างาน {job_order.job_no}'
    if rebalanced:
        hint += ' · ปรับบัญชีภาษีซื้อในสมุดรายวันแล้ว'
    if new_files:
        hint += f' · แนบไฟล์ {new_files} รายการ'
        if copied_files:
            hint += f' (ส่งเข้าสมุดรายวัน {copied_files} ไฟล์)'
    messages.success(request, f'แก้ไข {voucher.voucher_no} แล้ว{hint}')


def _action_void_voucher(request, tenant):
    voucher = get_object_or_404(
        PaymentVoucher.objects.select_related('purchase'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญนี้ยกเลิกแล้ว')
    with transaction.atomic():
        voided_n = 0
        for settlement in voucher.settlements.filter(is_void=False).select_related('journal'):
            if _void_one_settlement(tenant, settlement, voucher=voucher):
                voided_n += 1
        voucher.status = 'void'
        voucher.paid_amount = Decimal('0.00')
        voucher.save(update_fields=['status', 'paid_amount'])
        from .cost_accounting import clear_payment_voucher_job_costs
        clear_payment_voucher_job_costs(tenant, voucher)
        if voucher.kind == 'ap' and voucher.purchase_id:
            _sync_purchase_paid_status(tenant, voucher.purchase)
    msg = f'ยกเลิก {voucher.voucher_no} แล้ว'
    if voided_n:
        msg += f' (กลับรายการจ่าย {voided_n} รายการ)'
    messages.success(request, msg)


def _action_delete_voucher(request, tenant):
    voucher = get_object_or_404(
        PaymentVoucher.objects.select_related('purchase'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    active_pays = voucher.settlements.filter(is_void=False).count()
    if active_pays:
        raise ValueError('มีประวัติการจ่ายที่ยังไม่ยกเลิก — ยกเลิกใบสำคัญหรือยกเลิกการจ่ายก่อน แล้วค่อยลบ')
    voucher_no = voucher.voucher_no
    purchase = voucher.purchase if voucher.kind == 'ap' else None
    with transaction.atomic():
        # ลบไฟล์แนบ + รายการจ่ายที่ยกเลิกแล้ว (CASCADE) + ใบสำคัญ
        for att in voucher.attachments.all():
            if att.file:
                try:
                    att.file.delete(save=False)
                except Exception:
                    pass
        for settlement in voucher.settlements.all():
            if settlement.attachment:
                try:
                    settlement.attachment.delete(save=False)
                except Exception:
                    pass
        from .cost_accounting import clear_payment_voucher_job_costs
        clear_payment_voucher_job_costs(tenant, voucher)
        voucher.delete()
        if purchase:
            _sync_purchase_paid_status(tenant, purchase)
    messages.success(request, f'ลบใบสำคัญ {voucher_no} แล้ว')


def _action_void_payment(request, tenant):
    settlement = get_object_or_404(
        PaymentVoucherPayment.objects.select_related('voucher', 'journal'),
        pk=request.POST.get('payment_id'),
        tenant=tenant,
    )
    if settlement.is_void:
        raise ValueError('รายการนี้ยกเลิกแล้ว')
    with transaction.atomic():
        _void_one_settlement(tenant, settlement)
    messages.success(request, f'ยกเลิกการจ่าย {settlement.pay_no} แล้ว')


def _payment_voucher_qr_png(request, voucher, open_mode):
    """PNG QR that opens payment-vouchers with ?open=<mode>&voucher_id=…"""
    mobile_base_url = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    page_url = (
        f'{mobile_base_url}{tenant_path(request, "accounting:payment_vouchers")}'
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


def payment_voucher_edit_qr_view(request, voucher_id):
    """PNG QR linking the phone to edit this voucher (for camera attach)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    voucher = get_object_or_404(PaymentVoucher, pk=voucher_id, tenant=request.tenant)
    return _payment_voucher_qr_png(request, voucher, 'edit')


def payment_voucher_attach_qr_view(request, voucher_id):
    """PNG QR linking the phone to the attach-files modal for this voucher."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    voucher = get_object_or_404(PaymentVoucher, pk=voucher_id, tenant=request.tenant)
    return _payment_voucher_qr_png(request, voucher, 'attach')


def _action_attach_voucher_files(request, tenant):
    """แนบไฟล์เข้าใบสำคัญจ่าย (จากป๊อปอัป QR / มือถือ) โดยไม่แก้ข้อมูลอื่น"""
    voucher = get_object_or_404(
        PaymentVoucher.objects.prefetch_related('attachments'),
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
            PaymentVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
            new_files += 1
        if not voucher.has_receipt:
            voucher.has_receipt = True
            voucher.save(update_fields=['has_receipt'])
        from .services import copy_payment_voucher_attachments_to_journals
        copied_files = copy_payment_voucher_attachments_to_journals(voucher)

    msg = f'แนบไฟล์เข้า {voucher.voucher_no} สำเร็จ ({new_files} ไฟล์)'
    if copied_files:
        msg += f' · ส่งต่อไปสมุดรายวัน {copied_files} ไฟล์'
    messages.success(request, msg)


def payment_voucher_print_view(request, voucher_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    voucher = get_object_or_404(
        PaymentVoucher.objects.select_related(
            'expense_account', 'ap_account', 'supplier', 'purchase', 'job_order',
        ).prefetch_related('attachments', 'settlements__source_account'),
        pk=voucher_id, tenant=tenant,
    )
    settlements = list(voucher.settlements.filter(is_void=False).order_by('pdate', 'id'))
    company_settings = None
    accent = '#0d6efd'
    company_print = None
    try:
        from .views import get_company_setting_safe, _print_accent_color
        from .print_i18n import company_print_names, doc_title
        company_settings = get_company_setting_safe(tenant)
        company_print = company_print_names(company_settings)
        accent = _print_accent_color('payment_voucher', company_settings)
    except Exception:
        from .print_i18n import company_print_names, doc_title
        company_print = company_print_names(company_settings)
    return render(request, 'accounting/payment_voucher_print.html', {
        'voucher': voucher,
        'settlements': settlements,
        'company_settings': company_settings,
        'company_print': company_print,
        'accent_color': accent,
        'back_url': tenant_path(request, 'accounting:payment_vouchers'),
        'doc_title_th': doc_title('payment_voucher', 'th'),
        'doc_title_en': doc_title('payment_voucher', 'en'),
        'show_doc_signature': bool(
            company_settings and getattr(company_settings, 'signature_image', None)
        ),
        'show_doc_stamp': bool(
            company_settings and getattr(company_settings, 'stamp_image', None)
        ),
    })


def payment_voucher_withholding_tax_view(request, voucher_id):
    """ออก/แก้ไข/พิมพ์หนังสือรับรองหัก ณ ที่จ่าย จากใบสำคัญจ่าย"""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    from .forms import WithholdingTaxCertificateForm
    from .models import WithholdingTaxCertificate
    from .activity_log import log_document_tax_audit
    from .services import next_wht_certificate_no
    from .views import (
        _guess_wht_form_type_for_supplier,
        _wht_suppliers_form_context,
        get_company_setting_safe,
        withholding_tax_certificate_ready,
    )

    if not withholding_tax_certificate_ready(tenant):
        messages.error(request, 'กรุณารัน migrate ก่อนใช้งานใบหัก ณ ที่จ่าย')
        return _payment_vouchers_redirect(request)

    voucher = get_object_or_404(
        PaymentVoucher.objects.select_related('supplier'),
        pk=voucher_id,
        tenant=tenant,
    )
    if Decimal(str(voucher.withholding_tax or 0)) <= 0:
        messages.error(request, f'{voucher.voucher_no} ไม่มีภาษีหัก ณ ที่จ่าย')
        return _payment_vouchers_redirect(request)
    if voucher.status == 'void':
        messages.error(request, 'ใบสำคัญถูกยกเลิกแล้ว')
        return _payment_vouchers_redirect(request)

    certificate = WithholdingTaxCertificate.objects.filter(
        payment_voucher=voucher, tenant=tenant,
    ).first()

    # วันที่จ่ายเงิน: ใช้รายการจ่ายล่าสุด ถ้ายังไม่จ่ายใช้วันที่ใบสำคัญ
    pay_date = voucher.vdate
    last_pay = (
        voucher.settlements.filter(is_void=False)
        .order_by('-pdate', '-id')
        .only('pdate')
        .first()
    )
    if last_pay and last_pay.pdate:
        pay_date = last_pay.pdate

    if request.method == 'POST':
        from .audit_trail import snapshot_wht
        before = snapshot_wht(certificate) if certificate else None
        is_edit = certificate is not None
        form = WithholdingTaxCertificateForm(request.POST, instance=certificate, tenant=tenant)
        if form.is_valid():
            try:
                cert = form.save(commit=False)
                cert.tenant = tenant
                cert.payment_voucher = voucher
                cert.purchase = None
                cert.receipt = None
                if not cert.certificate_no:
                    cert.certificate_no = next_wht_certificate_no(tenant, cert.certificate_date)
                cert.save()
                try:
                    log_document_tax_audit(
                        tenant=tenant,
                        user=request.user,
                        action='wht.edit' if is_edit else 'wht.create',
                        obj=cert,
                        object_type='WithholdingTaxCertificate',
                        before_data=before,
                        after_data=snapshot_wht(cert),
                        request=request,
                        summary=(
                            f'{"แก้ไข" if is_edit else "สร้าง"}หนังสือรับรองหัก ณ ที่จ่าย '
                            f'{cert.certificate_no} (ใบสำคัญ {voucher.voucher_no})'
                        ),
                    )
                except Exception:
                    pass
                messages.success(request, f'บันทึกใบหัก ณ ที่จ่าย {cert.certificate_no} สำเร็จ')
                if request.POST.get('save_and_print') == '1':
                    from django.shortcuts import redirect as dj_redirect
                    print_path = tenant_path(
                        request, 'accounting:withholding_tax_certificate_print', cert.id,
                    )
                    return dj_redirect(f'{print_path}?download=1')
                return _payment_vouchers_redirect(request)
            except Exception as exc:
                messages.error(request, f'บันทึกไม่สำเร็จ: {exc}')
        else:
            reasons = form.error_summary()
            messages.error(
                request,
                'บันทึกไม่สำเร็จ — กรุณาแก้ไข: ' + (' · '.join(reasons) if reasons else 'ข้อมูลไม่ถูกต้อง'),
            )
    else:
        cs = get_company_setting_safe(tenant)
        supplier = voucher.supplier
        payee_name = (voucher.payee_name or '').strip() or (supplier.name if supplier else '')
        payee_tax_id = supplier.tax_id if supplier and supplier.tax_id else ''
        payee_address = supplier.address if supplier and supplier.address else ''
        gross = voucher.gross_amount
        if gross <= 0:
            gross = (
                Decimal(str(voucher.total_amount or 0))
                + Decimal(str(voucher.withholding_tax or 0))
            ).quantize(Decimal('0.01'))
        tax_rate = Decimal(str(voucher.wht_rate_percent or 0)).quantize(Decimal('0.01'))
        if tax_rate <= 0 and gross > 0 and voucher.withholding_tax:
            tax_rate = (
                Decimal(str(voucher.withholding_tax)) * Decimal('100') / gross
            ).quantize(Decimal('0.01'))
        initial = {
            'certificate_date': pay_date,
            'payment_date': pay_date,
            'form_type': 'pnd3',
            'certificate_no': (
                certificate.certificate_no if certificate
                else next_wht_certificate_no(tenant, pay_date)
            ),
            'gross_amount': gross,
            'withheld_amount': Decimal(str(voucher.withholding_tax or 0)).quantize(Decimal('0.01')),
            'payer_name': cs.company_name if cs else '',
            'payer_tax_id': cs.tax_id if cs else '',
            'payer_address': cs.address if cs else '',
            'payee_name': payee_name,
            'payee_tax_id': payee_tax_id,
            'payee_address': payee_address,
            'tax_rate': tax_rate or Decimal('3.00'),
            'payer_condition': 'withhold',
            'income_description': voucher.description or '',
            'show_signature': bool(cs and cs.show_signature_on_docs),
            'show_stamp': bool(cs and cs.show_stamp_on_docs),
        }
        if not certificate and supplier:
            initial['form_type'] = _guess_wht_form_type_for_supplier(supplier)
            if getattr(supplier, 'branch_code', None):
                initial['payee_branch_code'] = supplier.branch_code
        form = WithholdingTaxCertificateForm(
            instance=certificate,
            initial=initial if not certificate else None,
            tenant=tenant,
        )
        if certificate:
            form.fields['certificate_no'].initial = certificate.certificate_no

    return render(request, 'accounting/withholding_tax_certificate_form.html', {
        'section': 'payment_vouchers',
        'payment_voucher': voucher,
        'certificate': certificate,
        'form': form,
        'company_settings': get_company_setting_safe(tenant),
        'suggested_wht_no': next_wht_certificate_no(tenant, pay_date),
        **_wht_suppliers_form_context(tenant, voucher.supplier_id),
    })
