"""Combined billing note (ใบวางบิลรวม) and combined receipt (ใบเสร็จรับเงินรวม)."""

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import (
    Account,
    CombinedBillingNote,
    CombinedBillingNoteLine,
    Invoice,
    Receipt,
    ReceiptAllocation,
)
from .services import next_no, post_journal, thb


def _invoice_outstanding(invoice):
    total = Decimal(str(invoice.total or 0))
    paid_direct = sum(
        (
            Decimal(str(r.amount or 0))
            for r in invoice.receipt_set.all()
            if not getattr(r, 'is_combined', False)
        ),
        Decimal('0.00'),
    )
    paid_alloc = sum(
        (Decimal(str(a.amount or 0)) for a in invoice.receipt_allocations.all()),
        Decimal('0.00'),
    )
    return (total - paid_direct - paid_alloc).quantize(Decimal('0.01'))


def invoice_paid_amount(invoice):
    total = Decimal(str(invoice.total or 0))
    outstanding = _invoice_outstanding(invoice)
    return (total - outstanding).quantize(Decimal('0.01'))


def _load_selected_invoices(tenant, invoice_ids):
    ids = []
    for raw in invoice_ids:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    if not ids:
        raise ValueError('กรุณาเลือกอย่างน้อย 1 ใบกำกับ')
    invoices = list(
        Invoice.objects.filter(tenant=tenant, pk__in=ids)
        .exclude(status='voided')
        .select_related('customer')
        .prefetch_related('receipt_set')
        .order_by('idate', 'id')
    )
    if len(invoices) != len(set(ids)):
        raise ValueError('พบใบกำกับที่ไม่ถูกต้องหรือไม่อยู่ในระบบ')
    customers = {inv.customer_id for inv in invoices if inv.customer_id}
    if len(customers) != 1:
        raise ValueError('ใบวางบิล/ใบเสร็จรวมต้องเป็นลูกค้าเดียวกันเท่านั้น')
    return invoices


def create_combined_billing_note(request):
    """POST: create CombinedBillingNote from selected invoices, redirect to print."""
    from .views import tenant_redirect, tenant_redirect_with_query

    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    try:
        invoices = _load_selected_invoices(tenant, request.POST.getlist('invoice_ids'))
        rows = []
        total = Decimal('0.00')
        for inv in invoices:
            outstanding = _invoice_outstanding(inv)
            if outstanding <= 0:
                raise ValueError(f'ใบกำกับ {inv.inv_no} ไม่มียอดค้างชำระ')
            rows.append((inv, outstanding))
            total += outstanding
        bdate_raw = (request.POST.get('bdate') or '').strip()
        bdate = date.fromisoformat(bdate_raw) if bdate_raw else timezone.localdate()
        due_raw = (request.POST.get('due_date') or '').strip()
        if due_raw:
            due_date = date.fromisoformat(due_raw)
        else:
            dues = [inv.due_date for inv, _ in rows if inv.due_date]
            due_date = max(dues) if dues else None
        note = (request.POST.get('note') or '').strip()
        with transaction.atomic():
            note_doc = CombinedBillingNote.objects.create(
                tenant=tenant,
                bn_no=next_no('BN', CombinedBillingNote, 'bn_no', tenant),
                bdate=bdate,
                due_date=due_date,
                customer=invoices[0].customer,
                total=total,
                note=note,
            )
            CombinedBillingNoteLine.objects.bulk_create([
                CombinedBillingNoteLine(
                    billing_note=note_doc,
                    invoice=inv,
                    amount=amount,
                    line_no=idx,
                )
                for idx, (inv, amount) in enumerate(rows, start=1)
            ])
        messages.success(request, f'สร้างใบวางบิลรวม {note_doc.bn_no} สำเร็จ')
        return tenant_redirect_with_query(
            request,
            'accounting:combined_billing_note_print',
            {'autoprint': '1'},
            note_doc.id,
        )
    except ValueError as exc:
        messages.error(request, str(exc))
    except Exception as exc:
        messages.error(request, f'สร้างใบวางบิลรวมไม่สำเร็จ: {exc}')
    return tenant_redirect(request, 'accounting:sales_receivables')


def create_combined_receipt(request):
    """POST: create one Receipt allocated across multiple invoices."""
    from .views import (
        _build_receipt_journal_lines,
        _resolve_cash_account,
        tenant_redirect,
        tenant_redirect_with_query,
    )

    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    try:
        invoices = _load_selected_invoices(tenant, request.POST.getlist('invoice_ids'))
        rows = []
        total = Decimal('0.00')
        for inv in invoices:
            outstanding = _invoice_outstanding(inv)
            if outstanding <= 0:
                raise ValueError(f'ใบกำกับ {inv.inv_no} ไม่มียอดค้างชำระ')
            rows.append((inv, outstanding))
            total += outstanding

        rdate_raw = (request.POST.get('rdate') or '').strip()
        rdate = date.fromisoformat(rdate_raw) if rdate_raw else timezone.localdate()
        method = (request.POST.get('method') or 'โอนเงิน').strip() or 'โอนเงิน'
        note = (request.POST.get('note') or '').strip()
        inv_nos = ', '.join(inv.inv_no for inv, _ in rows)
        note_full = f'รับชำระรวม: {inv_nos}'
        if note:
            note_full = f'{note_full}. {note}'

        cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(method, tenant)
        if not Account.objects.filter(tenant=tenant, code=cash_account, is_active=True).exists():
            raise ValueError('กรุณาเลือกบัญชีธนาคาร/เงินสดที่รับเงิน')

        with transaction.atomic():
            receipt = Receipt.objects.create(
                tenant=tenant,
                rec_no=next_no('REC', Receipt, 'rec_no', tenant),
                rdate=rdate,
                invoice=None,
                customer=invoices[0].customer,
                amount=total,
                withholding_tax=Decimal('0.00'),
                other_fees=Decimal('0.00'),
                method=method,
                note=note_full,
                is_combined=True,
            )
            ReceiptAllocation.objects.bulk_create([
                ReceiptAllocation(
                    receipt=receipt,
                    invoice=inv,
                    amount=amount,
                    line_no=idx,
                )
                for idx, (inv, amount) in enumerate(rows, start=1)
            ])
            lines = _build_receipt_journal_lines(tenant, receipt, cash_account=cash_account)
            journal = post_journal(
                rdate,
                f'รับชำระรวม: {invoices[0].customer.name} | {receipt.rec_no}',
                lines,
                'receipt',
                receipt.rec_no,
                tenant=tenant,
            )
            receipt.journal = journal
            receipt.save(update_fields=['journal'])

            for inv, _amount in rows:
                inv.status = 'paid'
                inv.payment_date = rdate
                inv.save(update_fields=['status', 'payment_date'])

        messages.success(request, f'สร้างใบเสร็จรับเงินรวม {receipt.rec_no} สำเร็จ')
        return tenant_redirect_with_query(
            request,
            'accounting:receipt_print',
            {'autoprint': '1', 'back': 'sales_receivables'},
            receipt.id,
        )
    except (ValueError, InvalidOperation) as exc:
        messages.error(request, str(exc))
    except Exception as exc:
        messages.error(request, f'สร้างใบเสร็จรับเงินรวมไม่สำเร็จ: {exc}')
    return tenant_redirect(request, 'accounting:sales_receivables')


def combined_billing_note_print_view(request, note_id):
    from .print_i18n import company_print_names, doc_title
    from .views import _print_accent_color, get_company_setting_safe, tenant_path

    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    note_doc = get_object_or_404(
        CombinedBillingNote.objects.select_related('customer').prefetch_related(
            'lines__invoice',
        ),
        pk=note_id,
        tenant=tenant,
    )
    lines = list(note_doc.lines.select_related('invoice').order_by('line_no', 'id'))
    company_settings = get_company_setting_safe(tenant)
    return render(request, 'accounting/combined_billing_note_print.html', {
        'billing_note': note_doc,
        'lines': lines,
        'thb': thb,
        'back_url': tenant_path(request, 'accounting:sales_receivables'),
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'doc_title_th': doc_title('combined_billing_note', 'th'),
        'doc_title_en': doc_title('combined_billing_note', 'en'),
        'accent_color': _print_accent_color('billing_note', company_settings),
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
        'autoprint': request.GET.get('autoprint') == '1',
    })


def receivables_context_extras(tenant):
    from .views import _cash_bank_account_groups, _get_cash_bank_accounts

    cash_only, bank_deposit = _cash_bank_account_groups(tenant)
    return {
        'cash_accounts': _get_cash_bank_accounts(tenant),
        'cash_only_accounts': cash_only,
        'bank_deposit_accounts': bank_deposit,
        'recent_billing_notes': list(
            CombinedBillingNote.objects.filter(tenant=tenant)
            .select_related('customer')
            .order_by('-id')[:20]
        ),
        'recent_combined_receipts': list(
            Receipt.objects.filter(tenant=tenant, is_combined=True)
            .select_related('customer')
            .order_by('-id')[:20]
        ),
        'today': timezone.localdate(),
    }
