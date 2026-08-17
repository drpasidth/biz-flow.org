"""เงินสดย่อย (Petty Cash) — ระบบ Imprest"""
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import (
    Account,
    PettyCashCount,
    PettyCashFund,
    PettyCashReplenishment,
    PettyCashVoucher,
    PettyCashVoucherAttachment,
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


def ensure_petty_cash_account(tenant):
    """สร้างบัญชี 1103 เงินสดย่อย ถ้ายังไม่มี"""
    account = Account.objects.filter(tenant=tenant, code='1103').first()
    if account:
        if not account.is_active:
            account.is_active = True
            account.save(update_fields=['is_active'])
        return account
    # หาชื่อที่คล้ายเงินสดย่อยอยู่แล้ว
    existing = Account.objects.filter(
        tenant=tenant, type='asset', is_active=True, name__icontains='เงินสดย่อย',
    ).first()
    if existing:
        return existing
    parent = '1100' if Account.objects.filter(tenant=tenant, code='1100').exists() else ''
    return Account.objects.create(
        tenant=tenant,
        code='1103',
        name='เงินสดย่อย',
        type='asset',
        normal='debit',
        parent=parent,
        is_active=True,
    )


def _active_fund(tenant, fund_id=None):
    qs = PettyCashFund.objects.filter(tenant=tenant).select_related(
        'petty_cash_account', 'source_account',
    )
    if fund_id:
        return get_object_or_404(qs, pk=fund_id)
    fund = qs.filter(status='active').order_by('-id').first()
    return fund or qs.order_by('-id').first()


def petty_cash_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    today = timezone.localdate()

    try:
        petty_account = ensure_petty_cash_account(tenant)
    except Exception as exc:
        messages.error(request, f'ไม่สามารถเตรียมบัญชีเงินสดย่อยได้: {exc}')
        petty_account = None

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        try:
            if action == 'create_fund':
                _action_create_fund(request, tenant, petty_account)
            elif action == 'adjust_float':
                _action_adjust_float(request, tenant)
            elif action == 'create_voucher':
                _action_create_voucher(request, tenant)
            elif action == 'update_voucher':
                _action_update_voucher(request, tenant)
            elif action == 'void_voucher':
                _action_void_voucher(request, tenant)
            elif action == 'replenish':
                _action_replenish(request, tenant)
            elif action == 'cash_count':
                _action_cash_count(request, tenant)
            else:
                messages.error(request, 'ไม่รู้จักคำสั่งที่ส่งมา')
        except Exception as exc:
            messages.error(request, str(exc))
        return tenant_redirect(request, 'accounting:petty_cash')

    fund = _active_fund(tenant, request.GET.get('fund_id'))
    funds = list(
        PettyCashFund.objects.filter(tenant=tenant)
        .select_related('petty_cash_account', 'source_account')
        .order_by('-id')
    )

    open_vouchers = []
    all_vouchers = []
    replenishments = []
    counts = []
    open_total = Decimal('0.00')
    cash_est = Decimal('0.00')
    if fund:
        open_vouchers = list(
            fund.vouchers.filter(status='open')
            .select_related('expense_account')
            .order_by('vdate', 'id')
        )
        all_vouchers = list(
            fund.vouchers.select_related('expense_account', 'replenishment')
            .prefetch_related('attachments')
            .order_by('-vdate', '-id')[:200]
        )
        replenishments = list(
            fund.replenishments.select_related('source_account', 'journal')
            .order_by('-rdate', '-id')[:50]
        )
        counts = list(fund.counts.order_by('-count_date', '-id')[:30])
        open_total = fund.open_vouchers_total()
        cash_est = fund.estimated_cash_on_hand()

    # รายงานประจำเดือน
    report_year = int(request.GET.get('ry') or today.year)
    report_month = int(request.GET.get('rm') or today.month)
    month_report = _build_month_report(tenant, fund, report_year, report_month) if fund else None

    cash_bank_accounts = _get_cash_bank_accounts(tenant)
    expense_accounts = list(_get_postable_accounts(tenant, 'expense', 'cogs'))

    company_settings = None
    try:
        from .views import get_company_setting_safe
        company_settings = get_company_setting_safe(tenant)
    except Exception:
        company_settings = None
    from django.conf import settings as dj_settings
    mobile_base = getattr(dj_settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    mobile_page_url = f'{mobile_base}{tenant_path(request, "accounting:petty_cash")}'
    return render(request, 'accounting/petty_cash.html', {
        'section': 'petty_cash',
        'fund': fund,
        'funds': funds,
        'open_vouchers': open_vouchers,
        'all_vouchers': all_vouchers,
        'replenishments': replenishments,
        'counts': counts,
        'open_total': open_total,
        'cash_est': cash_est,
        'cash_bank_accounts': cash_bank_accounts,
        'expense_accounts': expense_accounts,
        'petty_account': petty_account,
        'today': today,
        'month_report': month_report,
        'report_year': report_year,
        'report_month': report_month,
        'company_settings': company_settings,
        'mobile_page_url': mobile_page_url,
    })


def _action_create_fund(request, tenant, petty_account):
    if not petty_account:
        raise ValueError('ยังไม่มีบัญชีเงินสดย่อย')
    name = (request.POST.get('name') or 'เงินสดย่อยสำนักงาน').strip()
    float_amount = _dec(request.POST.get('float_amount'))
    max_per = _dec(request.POST.get('max_per_voucher'), '3000')
    source_code = (request.POST.get('source_account_code') or '').strip()
    custodian = (request.POST.get('custodian_name') or '').strip()
    note = (request.POST.get('note') or '').strip()
    jdate = _parse_date(request.POST.get('jdate'))
    if float_amount <= 0:
        raise ValueError('วงเงินต้องมากกว่า 0')
    source = Account.objects.filter(tenant=tenant, code=source_code, is_active=True).first()
    if not source:
        raise ValueError('กรุณาเลือกบัญชีเงินสด/ธนาคารสำหรับตั้งวงเงิน')
    if source.code == petty_account.code:
        raise ValueError('บัญชีตั้งวงเงินต้องไม่ใช่บัญชีเงินสดย่อย')

    with transaction.atomic():
        fund = PettyCashFund.objects.create(
            tenant=tenant,
            name=name,
            float_amount=float_amount,
            max_per_voucher=max_per,
            petty_cash_account=petty_account,
            source_account=source,
            custodian_name=custodian,
            note=note,
            created_by=request.user if request.user.is_authenticated else None,
        )
        fund.setup_journal = post_journal(
            jdate,
            f'ตั้งวงเงินสดย่อย: {fund.name}',
            [
                (petty_account.code, fund.name, float_amount, Decimal('0.00')),
                (source.code, fund.name, Decimal('0.00'), float_amount),
            ],
            'petty_cash_setup',
            str(fund.id),
            tenant=tenant,
            user=request.user,
        )
        fund.save(update_fields=['setup_journal'])
    messages.success(
        request,
        f'ตั้งวงเงิน "{fund.name}" {float_amount:,.2f} บาท สำเร็จ '
        f'(Dr {petty_account.code} / Cr {source.code})',
    )


def _action_adjust_float(request, tenant):
    fund = _active_fund(tenant, request.POST.get('fund_id'))
    if not fund or fund.status != 'active':
        raise ValueError('ไม่พบวงเงินที่ใช้งานอยู่')
    new_float = _dec(request.POST.get('new_float_amount'))
    source_code = (request.POST.get('source_account_code') or fund.source_account.code).strip()
    jdate = _parse_date(request.POST.get('jdate'))
    note = (request.POST.get('note') or '').strip()
    if new_float <= 0:
        raise ValueError('วงเงินใหม่ต้องมากกว่า 0')
    delta = (new_float - fund.float_amount).quantize(Decimal('0.01'))
    if delta == 0:
        raise ValueError('วงเงินไม่เปลี่ยนแปลง')
    if fund.open_vouchers_total() > new_float:
        raise ValueError('วงเงินใหม่ต่ำกว่าใบสำคัญที่รอเคลียร์ — เบิกชดเชยก่อนปรับลด')
    source = Account.objects.filter(tenant=tenant, code=source_code, is_active=True).first()
    if not source:
        raise ValueError('ไม่พบบัญชีเงินสด/ธนาคาร')

    with transaction.atomic():
        if delta > 0:
            lines = [
                (fund.petty_cash_account.code, 'เพิ่มวงเงินสดย่อย', delta, Decimal('0.00')),
                (source.code, 'เพิ่มวงเงินสดย่อย', Decimal('0.00'), delta),
            ]
            desc = f'เพิ่มวงเงินสดย่อย: {fund.name} +{delta}'
        else:
            amt = abs(delta)
            lines = [
                (source.code, 'ลดวงเงินสดย่อย', amt, Decimal('0.00')),
                (fund.petty_cash_account.code, 'ลดวงเงินสดย่อย', Decimal('0.00'), amt),
            ]
            desc = f'ลดวงเงินสดย่อย: {fund.name} {delta}'
        post_journal(
            jdate, desc, lines, 'petty_cash_adjust', str(fund.id),
            tenant=tenant, user=request.user,
        )
        fund.float_amount = new_float
        if note:
            fund.note = ((fund.note or '') + f'\n[ปรับวงเงิน {jdate}] {note}').strip()
        fund.source_account = source
        fund.save(update_fields=['float_amount', 'note', 'source_account'])
    messages.success(request, f'ปรับวงเงินเป็น {new_float:,.2f} บาทแล้ว')


def _action_create_voucher(request, tenant):
    fund = _active_fund(tenant, request.POST.get('fund_id'))
    if not fund or fund.status != 'active':
        raise ValueError('ไม่พบวงเงินที่ใช้งานอยู่')
    amount = _dec(request.POST.get('amount'))
    expense_code = (request.POST.get('expense_account_code') or '').strip()
    description = (request.POST.get('description') or '').strip()
    requester = (request.POST.get('requester_name') or '').strip()
    approved = (request.POST.get('approved_by_name') or '').strip()
    note = (request.POST.get('note') or '').strip()
    vdate = _parse_date(request.POST.get('vdate'))
    has_receipt = request.POST.get('has_receipt') == 'on'
    has_tax_invoice = request.POST.get('has_tax_invoice') == 'on'

    if amount <= 0:
        raise ValueError('จำนวนเงินต้องมากกว่า 0')
    if amount > fund.max_per_voucher:
        raise ValueError(
            f'จำนวนเงินเกินวงเงินสูงสุดต่อใบ ({fund.max_per_voucher:,.2f} บาท) '
            '— รายการนี้ควรจ่ายผ่านเช็ค/โอน'
        )
    cash_left = fund.estimated_cash_on_hand()
    if amount > cash_left:
        raise ValueError(
            f'เงินสดย่อยคงเหลือประมาณ {cash_left:,.2f} บาท ไม่พอจ่าย '
            '— ควรเบิกชดเชยคืนก่อน'
        )
    if not description:
        raise ValueError('กรุณาระบุรายการ')
    if not requester:
        raise ValueError('กรุณาระบุผู้ขอเบิก')
    expense = Account.objects.filter(tenant=tenant, code=expense_code, is_active=True).first()
    if not expense:
        raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่าย')

    with transaction.atomic():
        voucher = PettyCashVoucher.objects.create(
            tenant=tenant,
            fund=fund,
            voucher_no=next_no('PCV', PettyCashVoucher, 'voucher_no', tenant),
            vdate=vdate,
            requester_name=requester,
            amount=amount,
            expense_account=expense,
            description=description,
            has_receipt=has_receipt,
            has_tax_invoice=has_tax_invoice,
            approved_by_name=approved,
            note=note,
            created_by=request.user if request.user.is_authenticated else None,
        )
        for uploaded in request.FILES.getlist('attachments'):
            PettyCashVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
    warn = ''
    if not has_receipt:
        warn = ' (ไม่มีใบเสร็จ — ระวังรายจ่ายต้องห้ามทางภาษี)'
    messages.success(
        request,
        f'บันทึกใบสำคัญ {voucher.voucher_no} สำเร็จ — ยังไม่ลงบัญชีจนกว่าจะเบิกชดเชย'
        f' · กดแก้ไขเพื่อสแกน QR ถ่ายเอกสารแนบ{warn}',
    )


def _action_update_voucher(request, tenant):
    voucher = get_object_or_404(
        PettyCashVoucher.objects.select_related('replenishment__journal'),
        pk=request.POST.get('voucher_id'),
        tenant=tenant,
    )
    if voucher.status == 'void':
        raise ValueError('ใบสำคัญถูกยกเลิกแล้ว')

    vdate = _parse_date(request.POST.get('vdate'), fallback=voucher.vdate)
    requester = (request.POST.get('requester_name') or voucher.requester_name or '').strip()
    approved = (request.POST.get('approved_by_name') or '').strip()
    description = (request.POST.get('description') or voucher.description or '').strip()
    note = (request.POST.get('note') or '').strip()
    has_receipt = request.POST.get('has_receipt') == 'on'
    has_tax_invoice = request.POST.get('has_tax_invoice') == 'on'
    if not description:
        raise ValueError('กรุณาระบุรายการ')
    if not requester:
        raise ValueError('กรุณาระบุผู้ขอเบิก')

    can_edit_amounts = voucher.status == 'open'
    update_fields = [
        'vdate', 'requester_name', 'approved_by_name', 'description',
        'note', 'has_receipt', 'has_tax_invoice',
    ]

    with transaction.atomic():
        voucher.vdate = vdate
        voucher.requester_name = requester
        voucher.approved_by_name = approved
        voucher.description = description
        voucher.note = note
        voucher.has_receipt = has_receipt
        voucher.has_tax_invoice = has_tax_invoice

        if can_edit_amounts:
            amount = _dec(request.POST.get('amount') or voucher.amount)
            expense_code = (request.POST.get('expense_account_code') or '').strip()
            expense = Account.objects.filter(tenant=tenant, code=expense_code, is_active=True).first()
            if not expense:
                expense = voucher.expense_account
            if not expense:
                raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่าย')
            if amount <= 0:
                raise ValueError('จำนวนเงินต้องมากกว่า 0')
            fund = voucher.fund
            if amount > fund.max_per_voucher:
                raise ValueError(f'เกินวงเงินสูงสุดต่อใบ {fund.max_per_voucher:,.2f} บาท')
            voucher.amount = amount
            voucher.expense_account = expense
            update_fields.extend(['amount', 'expense_account'])

        new_files = 0
        for uploaded in request.FILES.getlist('attachments'):
            PettyCashVoucherAttachment.objects.create(
                voucher=voucher,
                file=uploaded,
                original_name=getattr(uploaded, 'name', '')[:255],
            )
            new_files += 1

        voucher.save(update_fields=list(dict.fromkeys(update_fields)))
        copied_files = 0
        if new_files and voucher.replenishment_id:
            from .services import copy_petty_cash_attachments_to_journal
            copied_files = copy_petty_cash_attachments_to_journal(voucher)

    hint = ''
    if not can_edit_amounts:
        hint = ' (เบิกชดเชยแล้ว — แก้ได้เฉพาะข้อมูลทั่วไป / แนบไฟล์)'
    if new_files:
        hint += f' · แนบไฟล์ {new_files} รายการ'
        if copied_files:
            hint += f' (ส่งเข้าสมุดรายวัน {copied_files} ไฟล์)'
    messages.success(request, f'แก้ไข {voucher.voucher_no} แล้ว{hint}')


def _action_void_voucher(request, tenant):
    voucher = get_object_or_404(
        PettyCashVoucher, pk=request.POST.get('voucher_id'), tenant=tenant,
    )
    if voucher.status != 'open':
        raise ValueError('ยกเลิกได้เฉพาะใบสำคัญที่รอเบิกชดเชย')
    voucher.status = 'void'
    voucher.save(update_fields=['status'])
    messages.success(request, f'ยกเลิก {voucher.voucher_no} แล้ว')


def _action_replenish(request, tenant):
    fund = _active_fund(tenant, request.POST.get('fund_id'))
    if not fund or fund.status != 'active':
        raise ValueError('ไม่พบวงเงินที่ใช้งานอยู่')
    selected_ids = [int(x) for x in request.POST.getlist('voucher_ids') if str(x).isdigit()]
    if not selected_ids:
        raise ValueError('กรุณาเลือกใบสำคัญที่ต้องการเบิกชดเชย')
    source_code = (request.POST.get('source_account_code') or fund.source_account.code).strip()
    rdate = _parse_date(request.POST.get('rdate'))
    note = (request.POST.get('note') or '').strip()
    source = Account.objects.filter(tenant=tenant, code=source_code, is_active=True).first()
    if not source:
        raise ValueError('กรุณาเลือกบัญชีที่จ่ายชดเชย')

    vouchers = list(
        PettyCashVoucher.objects.filter(
            tenant=tenant, fund=fund, status='open', id__in=selected_ids,
        ).select_related('expense_account').order_by('id')
    )
    if not vouchers:
        raise ValueError('ไม่พบใบสำคัญที่เลือก')
    if len(vouchers) != len(set(selected_ids)):
        raise ValueError('บางรายการไม่ใช่สถานะรอเบิกชดเชย')

    # รวมตามบัญชีค่าใช้จ่าย
    by_account = {}
    total = Decimal('0.00')
    for v in vouchers:
        by_account.setdefault(v.expense_account.code, Decimal('0.00'))
        by_account[v.expense_account.code] += v.amount
        total += v.amount
    total = total.quantize(Decimal('0.01'))
    if total <= 0:
        raise ValueError('ยอดเบิกชดเชยต้องมากกว่า 0')

    lines = [
        (code, f'เบิกชดเชยเงินสดย่อย', amt, Decimal('0.00'))
        for code, amt in sorted(by_account.items())
    ]
    lines.append((source.code, f'เบิกชดเชยเงินสดย่อย', Decimal('0.00'), total))

    with transaction.atomic():
        rep = PettyCashReplenishment.objects.create(
            tenant=tenant,
            fund=fund,
            rep_no=next_no('PCR', PettyCashReplenishment, 'rep_no', tenant),
            rdate=rdate,
            total_amount=total,
            source_account=source,
            note=note,
            created_by=request.user if request.user.is_authenticated else None,
        )
        # ผูกใบสำคัญก่อน post เพื่อให้ copy_related_attachments ดึงไฟล์แนบได้
        PettyCashVoucher.objects.filter(id__in=[v.id for v in vouchers]).update(
            status='replenished', replenishment=rep,
        )
        rep.journal = post_journal(
            rdate,
            f'เบิกชดเชยเงินสดย่อย: {fund.name} | {rep.rep_no}',
            lines,
            'petty_cash_replenish',
            rep.rep_no,
            tenant=tenant,
            user=request.user,
        )
        rep.save(update_fields=['journal'])
    messages.success(
        request,
        f'เบิกชดเชย {rep.rep_no} สำเร็จ {total:,.2f} บาท '
        f'({len(vouchers)} ใบ) — บัญชีเงินสดย่อยไม่เปลี่ยนยอด',
    )


def _action_cash_count(request, tenant):
    fund = _active_fund(tenant, request.POST.get('fund_id'))
    if not fund:
        raise ValueError('ไม่พบวงเงิน')
    cash_on_hand = _dec(request.POST.get('cash_on_hand'))
    count_date = _parse_date(request.POST.get('count_date'))
    counted_by = (request.POST.get('counted_by') or '').strip()
    note = (request.POST.get('note') or '').strip()
    vouchers_open = fund.open_vouchers_total()
    difference = (cash_on_hand + vouchers_open - fund.float_amount).quantize(Decimal('0.01'))
    PettyCashCount.objects.create(
        tenant=tenant,
        fund=fund,
        count_date=count_date,
        cash_on_hand=cash_on_hand,
        vouchers_open_total=vouchers_open,
        float_amount=fund.float_amount,
        difference=difference,
        counted_by=counted_by,
        note=note,
        created_by=request.user if request.user.is_authenticated else None,
    )
    if difference == 0:
        messages.success(request, 'นับเงินสดกระทบยอดครบถ้วน — ตรงกับวงเงินคงที่')
    else:
        messages.warning(
            request,
            f'บันทึกการนับแล้ว แต่มีผลต่าง {difference:,.2f} บาท '
            f'(เงินสด {cash_on_hand:,.2f} + ใบสำคัญ {vouchers_open:,.2f} ≠ วงเงิน {fund.float_amount:,.2f})',
        )


def _build_month_report(tenant, fund, year, month):
    vouchers = list(
        fund.vouchers.filter(vdate__year=year, vdate__month=month)
        .exclude(status='void')
        .select_related('expense_account')
        .order_by('vdate', 'id')
    )
    reps = list(
        fund.replenishments.filter(rdate__year=year, rdate__month=month)
        .order_by('rdate', 'id')
    )
    paid = sum((v.amount for v in vouchers), Decimal('0.00')).quantize(Decimal('0.01'))
    replenished = sum((r.total_amount for r in reps), Decimal('0.00')).quantize(Decimal('0.01'))
    by_expense = {}
    for v in vouchers:
        key = f'{v.expense_account.code} — {v.expense_account.name}'
        by_expense[key] = by_expense.get(key, Decimal('0.00')) + v.amount
    return {
        'year': year,
        'month': month,
        'vouchers': vouchers,
        'replenishments': reps,
        'paid': paid,
        'replenished': replenished,
        'by_expense': sorted(
            ((k, v.quantize(Decimal('0.01'))) for k, v in by_expense.items()),
            key=lambda x: x[0],
        ),
        'open_total': fund.open_vouchers_total(),
        'cash_est': fund.estimated_cash_on_hand(),
        'float_amount': fund.float_amount,
    }


def petty_cash_voucher_print_view(request, voucher_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    voucher = get_object_or_404(
        PettyCashVoucher.objects.select_related(
            'fund', 'expense_account', 'fund__petty_cash_account',
        ).prefetch_related('attachments'),
        pk=voucher_id, tenant=tenant,
    )
    company_settings = None
    accent = '#0d6efd'
    try:
        from .views import get_company_setting_safe, _print_accent_color
        company_settings = get_company_setting_safe(tenant)
        accent = _print_accent_color('payment', company_settings)
    except Exception:
        pass
    return render(request, 'accounting/petty_cash_voucher_print.html', {
        'voucher': voucher,
        'fund': voucher.fund,
        'company_settings': company_settings,
        'accent_color': accent,
        'back_url': tenant_path(request, 'accounting:petty_cash'),
        'doc_title_th': 'ใบสำคัญจ่ายเงินสดย่อย',
        'doc_title_en': 'Petty Cash Voucher',
    })


def petty_cash_voucher_edit_qr_view(request, voucher_id):
    """PNG QR linking the phone to edit this petty-cash voucher (for camera attach)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    voucher = get_object_or_404(PettyCashVoucher, pk=voucher_id, tenant=request.tenant)
    from django.conf import settings as dj_settings
    from io import BytesIO
    mobile_base_url = getattr(dj_settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    page_url = (
        f'{mobile_base_url}{tenant_path(request, "accounting:petty_cash")}'
        f'?open=edit&voucher_id={voucher.id}'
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
