"""Installment billing plans — เรียกเก็บเงินลูกค้าเป็นงวด ๆ."""

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import (
    Customer,
    InstallmentLine,
    Invoice,
    InvoiceItem,
    Receipt,
    SalesContract,
)
from .services import next_no, post_journal, thb


def _q2(value):
    return Decimal(str(value or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _split_equal(total, count):
    """Split total into count parts; last line absorbs rounding."""
    total = _q2(total)
    count = int(count)
    if count < 1:
        raise ValueError('จำนวนงวดต้องอย่างน้อย 1')
    base = _q2(total / count)
    amounts = [base] * count
    amounts[-1] = _q2(total - sum(amounts[:-1]))
    return amounts


def _parse_money(raw):
    try:
        return _q2(raw)
    except (InvalidOperation, TypeError, ValueError):
        return Decimal('0.00')


def _refresh_contract_status(contract):
    lines = list(contract.installments.all())
    if not lines:
        return
    if all(line.status == InstallmentLine.STATUS_PAID for line in lines):
        contract.status = SalesContract.STATUS_COMPLETED
        contract.save(update_fields=['status', 'updated_at'])
    elif contract.status == SalesContract.STATUS_COMPLETED:
        contract.status = SalesContract.STATUS_ACTIVE
        contract.save(update_fields=['status', 'updated_at'])


def _issue_installment_invoice(request, tenant, contract, line, *, with_receipt=False, method='โอนเงิน', cash_account=None):
    """Create Invoice (+ optional Receipt) for one installment and post journals."""
    from .views import (
        _build_receipt_journal_lines,
        _build_sales_journal_lines,
        _resolve_cash_account,
        get_tenant_vat_rate,
    )

    if line.invoice_id:
        raise ValueError(f'{line.display_label()} ออกเอกสารแล้ว ({line.invoice.inv_no})')
    if line.status == InstallmentLine.STATUS_SKIPPED:
        raise ValueError('งวดนี้ถูกข้ามแล้ว')

    amount = _q2(line.amount)
    if amount <= 0:
        raise ValueError('ยอดงวดต้องมากกว่า 0')

    vat_rate = get_tenant_vat_rate(tenant) if contract.use_vat else Decimal('0.00')
    if contract.use_vat and vat_rate > 0:
        # amount = รวม VAT (ยอดเรียกเก็บจริง)
        subtotal = _q2(amount / (Decimal('1') + vat_rate))
        vat = _q2(amount - subtotal)
        total = amount
    else:
        subtotal = amount
        vat = Decimal('0.00')
        total = amount

    issue_date = timezone.localdate()
    due_date = line.due_date or issue_date
    label = line.display_label()
    desc = f'{contract.title} — {label}'
    if line.note:
        desc = f'{desc}: {line.note}'

    invoice = Invoice.objects.create(
        tenant=tenant,
        inv_no=next_no('INV', Invoice, 'inv_no', tenant),
        delivery_note_no=next_no('DN', Invoice, 'delivery_note_no', tenant),
        idate=issue_date,
        due_date=due_date,
        customer=contract.customer,
        subtotal=subtotal,
        discount=Decimal('0.00'),
        vat=vat,
        total=total,
        withholding_tax=Decimal('0.00'),
        other_fees=Decimal('0.00'),
        status='paid' if with_receipt else 'issued',
        payment_date=issue_date if with_receipt else None,
        project_name=contract.project_name or contract.title,
        reference_doc=contract.reference_doc or contract.contract_no,
        note=f'เรียกเก็บตามแผน {contract.contract_no} | {label}',
    )
    InvoiceItem.objects.create(
        invoice=invoice,
        product=None,
        description=desc,
        unit='งวด',
        qty=Decimal('1.00'),
        price=subtotal,
        amount=subtotal,
    )
    journal = post_journal(
        issue_date,
        f'ขายงวด: {contract.customer.name} | {invoice.inv_no} | {label}',
        _build_sales_journal_lines(
            tenant, invoice, subtotal,
            withholding_tax=Decimal('0.00'),
            other_fees=Decimal('0.00'),
            sale_mode='credit' if not with_receipt else 'transfer',
        ),
        'sale',
        invoice.inv_no,
        tenant=tenant,
    )
    invoice.journal = journal
    invoice.save(update_fields=['journal'])

    receipt = None
    if with_receipt:
        cash_account = cash_account or _resolve_cash_account(method, tenant)
        receipt = Receipt.objects.create(
            tenant=tenant,
            rec_no=next_no('REC', Receipt, 'rec_no', tenant),
            rdate=issue_date,
            invoice=invoice,
            customer=contract.customer,
            amount=total,
            withholding_tax=Decimal('0.00'),
            other_fees=Decimal('0.00'),
            method=method,
            note=f'รับชำระงวด {label} ตามแผน {contract.contract_no}',
        )
        # Separate receipt journal clearing AR (sale already booked AR)
        r_lines = _build_receipt_journal_lines(tenant, receipt, cash_account=cash_account)
        r_journal = post_journal(
            issue_date,
            f'รับชำระงวด: {contract.customer.name} | {receipt.rec_no}',
            r_lines,
            'receipt',
            receipt.rec_no,
            tenant=tenant,
        )
        receipt.journal = r_journal
        receipt.save(update_fields=['journal'])
        # Sale was posted as credit AR; receipt clears it — invoice already paid status
        # But sale_mode transfer would have hit bank on sale journal — we used credit then receipt.
        pass

    line.invoice = invoice
    line.receipt = receipt
    line.issued_at = issue_date
    line.status = InstallmentLine.STATUS_PAID if with_receipt else InstallmentLine.STATUS_BILLED
    line.save(update_fields=['invoice', 'receipt', 'issued_at', 'status'])
    _refresh_contract_status(contract)
    return invoice, receipt


def installment_plans_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    if request.method == 'POST':
        action = request.POST.get('action')
        try:
            if action == 'create_plan':
                return _create_plan(request, tenant)
            if action == 'issue_installment':
                return _issue_line_action(request, tenant)
            if action == 'cancel_plan':
                plan = get_object_or_404(SalesContract, pk=request.POST.get('plan_id'), tenant=tenant)
                if plan.installments.filter(status__in=['billed', 'paid']).exists():
                    raise ValueError('มีงวดที่ออกเอกสารแล้ว — ยกเลิกไม่ได้')
                plan.status = SalesContract.STATUS_CANCELLED
                plan.save(update_fields=['status', 'updated_at'])
                messages.success(request, f'ยกเลิกแผน {plan.contract_no} แล้ว')
        except ValueError as exc:
            messages.error(request, str(exc))
        except Exception as exc:
            messages.error(request, f'ดำเนินการไม่สำเร็จ: {exc}')
        from .views import tenant_redirect
        plan_id = request.POST.get('plan_id')
        if plan_id and action == 'issue_installment':
            return tenant_redirect(request, 'accounting:installment_plan_detail', int(plan_id))
        return tenant_redirect(request, 'accounting:installment_plans')

    plans = (
        SalesContract.objects.filter(tenant=tenant)
        .exclude(status=SalesContract.STATUS_CANCELLED)
        .select_related('customer')
        .prefetch_related('installments')
        .order_by('-id')[:100]
    )
    customers = Customer.objects.filter(tenant=tenant).order_by('code', 'name')
    return render(request, 'accounting/installment_plans.html', {
        'section': 'installment_plans',
        'plans': plans,
        'customers': customers,
        'doc_modes': SalesContract.DOC_MODE_CHOICES,
        'today': timezone.localdate(),
        'thb': thb,
    })


def _create_plan(request, tenant):
    from .views import tenant_redirect

    customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'), tenant=tenant)
    title = (request.POST.get('title') or '').strip() or f'แผนเรียกเก็บ — {customer.name}'
    total = _parse_money(request.POST.get('total'))
    if total <= 0:
        raise ValueError('กรุณาระบุยอดรวมทั้งสัญญา')
    use_vat = request.POST.get('use_vat') == 'on'
    doc_mode = request.POST.get('doc_mode') or SalesContract.DOC_TAX_INVOICE
    if doc_mode not in dict(SalesContract.DOC_MODE_CHOICES):
        doc_mode = SalesContract.DOC_TAX_INVOICE
    contract_date_raw = (request.POST.get('contract_date') or '').strip()
    contract_date = date.fromisoformat(contract_date_raw) if contract_date_raw else timezone.localdate()
    first_due_raw = (request.POST.get('first_due_date') or '').strip()
    first_due = date.fromisoformat(first_due_raw) if first_due_raw else contract_date
    interval_days = int(request.POST.get('interval_days') or 30)
    if interval_days < 1:
        interval_days = 30

    # Custom amounts if provided; else equal split
    custom_amounts = request.POST.getlist('installment_amount')
    custom_dues = request.POST.getlist('installment_due')
    custom_labels = request.POST.getlist('installment_label')
    count = int(request.POST.get('installment_count') or 0)

    rows = []
    if custom_amounts and any(a.strip() for a in custom_amounts):
        for idx, raw in enumerate(custom_amounts):
            amt = _parse_money(raw)
            if amt <= 0:
                continue
            due_raw = (custom_dues[idx] if idx < len(custom_dues) else '') or ''
            due = date.fromisoformat(due_raw) if due_raw else first_due + timedelta(days=interval_days * len(rows))
            label = (custom_labels[idx] if idx < len(custom_labels) else '') or ''
            rows.append((amt, due, label.strip()))
        if not rows:
            raise ValueError('กรุณาระบุยอดงวดอย่างน้อย 1 งวด')
        sum_amt = sum((r[0] for r in rows), Decimal('0.00'))
        if abs(sum_amt - total) > Decimal('0.05'):
            raise ValueError(f'ยอดงวดรวม {sum_amt:,.2f} ไม่ตรงยอดสัญญา {total:,.2f}')
        # normalize last to exact total
        diff = total - sum((r[0] for r in rows[:-1]), Decimal('0.00'))
        rows[-1] = (_q2(diff), rows[-1][1], rows[-1][2])
    else:
        if count < 1:
            count = 2
        if count > 60:
            raise ValueError('จำนวนงวดสูงสุด 60 งวด')
        amounts = _split_equal(total, count)
        for idx, amt in enumerate(amounts):
            due = first_due + timedelta(days=interval_days * idx)
            rows.append((amt, due, f'งวดที่ {idx + 1}/{count}'))

    with transaction.atomic():
        plan = SalesContract.objects.create(
            tenant=tenant,
            contract_no=next_no('SC', SalesContract, 'contract_no', tenant),
            customer=customer,
            title=title,
            contract_date=contract_date,
            total=total,
            use_vat=use_vat,
            doc_mode=doc_mode,
            status=SalesContract.STATUS_ACTIVE,
            project_name=(request.POST.get('project_name') or '').strip(),
            reference_doc=(request.POST.get('reference_doc') or '').strip(),
            note=(request.POST.get('note') or '').strip(),
        )
        InstallmentLine.objects.bulk_create([
            InstallmentLine(
                contract=plan,
                seq=idx,
                label=label,
                due_date=due,
                amount=amt,
                status=InstallmentLine.STATUS_PLANNED,
            )
            for idx, (amt, due, label) in enumerate(rows, start=1)
        ])
    messages.success(request, f'สร้างแผน {plan.contract_no} จำนวน {len(rows)} งวดสำเร็จ')
    return tenant_redirect(request, 'accounting:installment_plan_detail', plan.id)


def _issue_line_action(request, tenant):
    from .views import tenant_redirect, tenant_redirect_with_query

    plan = get_object_or_404(SalesContract, pk=request.POST.get('plan_id'), tenant=tenant)
    if plan.status == SalesContract.STATUS_CANCELLED:
        raise ValueError('แผนถูกยกเลิกแล้ว')
    line = get_object_or_404(InstallmentLine, pk=request.POST.get('line_id'), contract=plan)
    mode = (request.POST.get('doc_mode') or line.effective_doc_mode()).strip()
    method = (request.POST.get('method') or 'โอนเงิน').strip() or 'โอนเงิน'
    cash_account = (request.POST.get('cash_account_code') or '').strip() or None

    with transaction.atomic():
        if mode == SalesContract.DOC_INVOICE_RECEIPT:
            invoice, receipt = _issue_installment_invoice(
                request, tenant, plan, line,
                with_receipt=True, method=method, cash_account=cash_account,
            )
            messages.success(request, f'ออกใบกำกับ+ใบเสร็จงวด {line.display_label()} → {invoice.inv_no} / {receipt.rec_no}')
            return tenant_redirect_with_query(
                request, 'accounting:receipt_print',
                {'autoprint': '1', 'back': 'installments'},
                receipt.id,
            )
        invoice, _receipt = _issue_installment_invoice(
            request, tenant, plan, line, with_receipt=False,
        )
        if mode == SalesContract.DOC_BILLING_NOTE:
            messages.success(request, f'ออกใบวางบิลงวด {line.display_label()} → {invoice.inv_no}')
            return tenant_redirect_with_query(
                request, 'accounting:billing_note_print',
                {'autoprint': '1'},
                invoice.id,
            )
        messages.success(request, f'ออกใบกำกับภาษีงวด {line.display_label()} → {invoice.inv_no}')
        return tenant_redirect_with_query(
            request, 'accounting:invoice_print',
            {'autoprint': '1'},
            invoice.id,
        )


def installment_plan_detail_view(request, plan_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    if request.method == 'POST':
        from .views import tenant_redirect
        action = request.POST.get('action')
        try:
            if action == 'issue_installment':
                # Ensure plan_id present
                if not request.POST.get('plan_id'):
                    mutable = request.POST.copy()
                    mutable['plan_id'] = str(plan_id)
                    request.POST = mutable
                return _issue_line_action(request, tenant)
            if action == 'cancel_plan':
                plan = get_object_or_404(SalesContract, pk=plan_id, tenant=tenant)
                if plan.installments.filter(status__in=['billed', 'paid']).exists():
                    raise ValueError('มีงวดที่ออกเอกสารแล้ว — ยกเลิกไม่ได้')
                plan.status = SalesContract.STATUS_CANCELLED
                plan.save(update_fields=['status', 'updated_at'])
                messages.success(request, f'ยกเลิกแผน {plan.contract_no} แล้ว')
                return tenant_redirect(request, 'accounting:installment_plans')
        except ValueError as exc:
            messages.error(request, str(exc))
        except Exception as exc:
            messages.error(request, f'ดำเนินการไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:installment_plan_detail', plan_id)

    plan = get_object_or_404(
        SalesContract.objects.select_related('customer').prefetch_related(
            'installments__invoice', 'installments__receipt',
        ),
        pk=plan_id,
        tenant=tenant,
    )
    from .views import _cash_bank_account_groups, _get_cash_bank_accounts
    from .models import PAYMENT_METHODS

    cash_only, bank_deposit = _cash_bank_account_groups(tenant)
    lines = list(plan.installments.all())
    billed = sum((l.amount for l in lines if l.status in ('billed', 'paid')), Decimal('0.00'))
    paid = sum((l.amount for l in lines if l.status == 'paid'), Decimal('0.00'))
    remaining = _q2(plan.total - billed)

    return render(request, 'accounting/installment_plan_detail.html', {
        'section': 'installment_plans',
        'plan': plan,
        'lines': lines,
        'billed_total': billed,
        'paid_total': paid,
        'remaining_total': remaining,
        'doc_modes': SalesContract.DOC_MODE_CHOICES,
        'payment_methods': PAYMENT_METHODS,
        'cash_accounts': _get_cash_bank_accounts(tenant),
        'cash_only_accounts': cash_only,
        'bank_deposit_accounts': bank_deposit,
        'today': timezone.localdate(),
        'thb': thb,
    })
