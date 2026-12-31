"""ใบสั่งขาย (Sales Order) + ใบส่งของ (Delivery Note)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import (
    Customer,
    DeliveryNote,
    DeliveryNoteItem,
    Employee,
    Invoice,
    InvoiceItem,
    Product,
    Quotation,
    SalesOrder,
    SalesOrderItem,
    VAT_RATE,
)
from .services import next_configured_no, next_no, post_journal


def tenant_redirect(request, url_name, *args, **kwargs):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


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


def _calc_totals(subtotal, discount_type, discount_input, use_vat, vat_type):
    subtotal = _dec(subtotal)
    discount_input = _dec(discount_input)
    if discount_type == 'percent':
        discount_percent = discount_input
        discount = (subtotal * discount_percent / Decimal('100')).quantize(Decimal('0.01'))
    else:
        discount_percent = Decimal('0.00')
        discount = discount_input
    discount = max(min(discount, subtotal), Decimal('0.00'))
    vat_rate = VAT_RATE if use_vat else Decimal('0')
    if use_vat and vat_type == 'inclusive':
        offered = subtotal - discount
        vat = (offered * vat_rate / (1 + vat_rate)).quantize(Decimal('0.01'))
        total = offered
    elif use_vat:
        after = subtotal - discount
        vat = (after * vat_rate).quantize(Decimal('0.01'))
        total = after + vat
    else:
        vat = Decimal('0.00')
        total = subtotal - discount
    return subtotal, discount, discount_percent, vat, total


def _parse_so_items(request, tenant):
    product_ids = request.POST.getlist('product_id')
    line_nos = request.POST.getlist('line_no')
    descriptions = request.POST.getlist('item_description')
    qtys = request.POST.getlist('qty')
    prices = request.POST.getlist('unit_price')
    units = request.POST.getlist('unit')
    subtotal = Decimal('0.00')
    rows = []
    for pid, line_no, desc, qty, price, unit in zip(
        product_ids, line_nos, descriptions, qtys, prices, units,
    ):
        qty_v = _dec(qty)
        price_v = _dec(price)
        amount = (qty_v * price_v).quantize(Decimal('0.01'))
        product = None
        if pid:
            product = Product.objects.filter(pk=pid, tenant=tenant).first()
            if product and not (desc or '').strip():
                desc = product.name
        unit_val = (unit or '').strip() or (product.unit if product else '')
        line_no_val = (line_no or '').strip()
        desc = (desc or '').strip()
        if not desc and not product and qty_v == 0 and price_v == 0 and not line_no_val:
            continue
        subtotal += amount
        rows.append((product, line_no_val, desc, qty_v, price_v, amount, unit_val))
    return subtotal, rows


def _refresh_so_delivery_status(so):
    if so.status in ('cancelled', 'invoiced'):
        return
    items = list(so.items.all())
    if not items:
        return
    total_qty = sum((Decimal(str(i.qty or 0)) for i in items), Decimal('0'))
    delivered = sum((Decimal(str(i.qty_delivered or 0)) for i in items), Decimal('0'))
    if delivered <= 0:
        if so.status not in ('draft', 'confirmed'):
            so.status = 'confirmed'
            so.save(update_fields=['status', 'updated_at'])
        return
    if delivered >= total_qty:
        so.status = 'delivered'
    else:
        so.status = 'partial'
    so.save(update_fields=['status', 'updated_at'])


def sales_orders_view(request):
    tenant = request.tenant
    from .warehouse_stock import ensure_default_warehouse

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'create_sales_order':
            customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'), tenant=tenant)
            sodate = _parse_date(request.POST.get('sodate'))
            expected = request.POST.get('expected_date')
            expected_date = _parse_date(expected, None) if (expected or '').strip() else None
            discount_type = request.POST.get('discount_type') or 'amount'
            use_vat = request.POST.get('use_vat') == '1'
            vat_type = request.POST.get('vat_type') or 'exclusive'
            subtotal, rows = _parse_so_items(request, tenant)
            if not rows:
                messages.error(request, 'กรุณาเพิ่มรายการสินค้าอย่างน้อย 1 รายการ')
                return tenant_redirect(request, 'accounting:sales_orders')
            subtotal, discount, discount_percent, vat, total = _calc_totals(
                subtotal, discount_type, request.POST.get('discount'), use_vat, vat_type,
            )
            salesperson = None
            if request.POST.get('salesperson_id'):
                salesperson = get_object_or_404(
                    Employee, pk=request.POST.get('salesperson_id'), tenant=tenant,
                )
            wh = ensure_default_warehouse(tenant)
            if request.POST.get('warehouse_id'):
                from .models import Warehouse
                wh = get_object_or_404(Warehouse, pk=request.POST.get('warehouse_id'), tenant=tenant)
            so = SalesOrder.objects.create(
                tenant=tenant,
                so_no=next_no('SO', SalesOrder, 'so_no', tenant),
                sodate=sodate,
                expected_date=expected_date,
                customer=customer,
                warehouse=wh,
                subtotal=subtotal,
                discount=discount,
                discount_type=discount_type,
                discount_percent=discount_percent,
                vat=vat,
                total=total,
                vat_type=vat_type,
                project_name=(request.POST.get('project_name') or '').strip(),
                reference_doc=(request.POST.get('reference_doc') or '').strip(),
                payment_terms=(request.POST.get('payment_terms') or '').strip(),
                salesperson=salesperson,
                note=(request.POST.get('note') or '').strip(),
                status='confirmed',
            )
            for product, line_no_val, desc, qty_v, price_v, amount, unit_val in rows:
                SalesOrderItem.objects.create(
                    sales_order=so, product=product, line_no=line_no_val,
                    description=desc, unit=unit_val, qty=qty_v,
                    unit_price=price_v, amount=amount,
                )
            messages.success(request, f'สร้างใบสั่งขาย {so.so_no} แล้ว')
            return tenant_redirect(request, 'accounting:sales_order_detail', so.id)

        if action == 'update_status':
            so = get_object_or_404(SalesOrder, pk=request.POST.get('so_id'), tenant=tenant)
            new_status = request.POST.get('status') or so.status
            if new_status in dict(SalesOrder.STATUS_CHOICES):
                so.status = new_status
                so.save(update_fields=['status', 'updated_at'])
                messages.success(request, f'อัปเดตสถานะ {so.so_no} แล้ว')
            return tenant_redirect(request, 'accounting:sales_orders')

        if action == 'delete_sales_order':
            so = get_object_or_404(SalesOrder, pk=request.POST.get('so_id'), tenant=tenant)
            if so.status == 'invoiced' or so.delivery_notes.filter(status='confirmed').exists():
                messages.error(request, 'ไม่สามารถลบใบสั่งขายที่มีการส่งของหรือออกใบกำกับแล้ว')
                return tenant_redirect(request, 'accounting:sales_orders')
            so_no = so.so_no
            so.delete()
            messages.success(request, f'ลบใบสั่งขาย {so_no} แล้ว')
            return tenant_redirect(request, 'accounting:sales_orders')

    orders = (
        SalesOrder.objects.filter(tenant=tenant)
        .select_related('customer', 'salesperson', 'quotation')
        .order_by('-sodate', '-id')[:200]
    )
    return render(request, 'accounting/sales_orders.html', {
        'section': 'sales_orders',
        'orders': orders,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'employees': Employee.objects.filter(tenant=tenant, is_active=True).order_by('name'),
        'today': date.today(),
        'line_count': range(3),
    })


def sales_order_detail_view(request, so_id):
    tenant = request.tenant
    so = get_object_or_404(
        SalesOrder.objects.select_related('customer', 'warehouse', 'quotation', 'invoice')
        .prefetch_related('items__product', 'delivery_notes'),
        pk=so_id, tenant=tenant,
    )
    return render(request, 'accounting/sales_order_detail.html', {
        'section': 'sales_orders',
        'so': so,
        'items': list(so.items.all()),
        'delivery_notes': list(so.delivery_notes.exclude(status='void').order_by('-dndate', '-id')),
    })


def convert_quotation_to_sales_order_view(request, quot_id):
    tenant = request.tenant
    quotation = get_object_or_404(
        Quotation.objects.prefetch_related('items__product'), pk=quot_id, tenant=tenant,
    )
    from .warehouse_stock import ensure_default_warehouse
    with transaction.atomic():
        so = SalesOrder.objects.create(
            tenant=tenant,
            so_no=next_no('SO', SalesOrder, 'so_no', tenant),
            sodate=date.today(),
            customer=quotation.customer,
            quotation=quotation,
            warehouse=ensure_default_warehouse(tenant),
            subtotal=quotation.subtotal,
            discount=quotation.discount,
            discount_type=quotation.discount_type or 'amount',
            discount_percent=quotation.discount_percent or Decimal('0.00'),
            vat=quotation.vat,
            total=quotation.total,
            vat_type=quotation.vat_type or 'exclusive',
            project_name=quotation.project_name or '',
            reference_doc=quotation.reference_doc or '',
            payment_terms=quotation.payment_terms or '',
            salesperson=quotation.salesperson,
            note=f'จากใบเสนอราคา {quotation.quot_no}. {quotation.note}'.strip(),
            status='confirmed',
        )
        for item in quotation.items.all():
            SalesOrderItem.objects.create(
                sales_order=so,
                product=item.product,
                line_no=item.line_no or '',
                description=item.description,
                unit=item.unit or '',
                qty=item.qty,
                unit_price=item.unit_price,
                amount=item.amount,
            )
        quotation.status = 'accepted'
        quotation.save(update_fields=['status'])
    messages.success(request, f'แปลงใบเสนอราคา {quotation.quot_no} → ใบสั่งขาย {so.so_no}')
    return tenant_redirect(request, 'accounting:sales_order_detail', so.id)


def create_delivery_note_from_so_view(request, so_id):
    tenant = request.tenant
    so = get_object_or_404(
        SalesOrder.objects.prefetch_related('items__product'), pk=so_id, tenant=tenant,
    )
    if so.status in ('cancelled', 'invoiced'):
        messages.error(request, 'ใบสั่งขายนี้ไม่สามารถสร้างใบส่งของได้')
        return tenant_redirect(request, 'accounting:sales_order_detail', so.id)

    remaining_items = [i for i in so.items.all() if i.qty_remaining > 0]
    if not remaining_items:
        messages.error(request, 'ส่งของครบแล้ว — ไม่มีจำนวนค้างส่ง')
        return tenant_redirect(request, 'accounting:sales_order_detail', so.id)

    dn = DeliveryNote.objects.create(
        tenant=tenant,
        dn_no=next_configured_no(tenant, 'delivery_note', DeliveryNote, 'dn_no'),
        dndate=date.today(),
        customer=so.customer,
        sales_order=so,
        warehouse=so.warehouse,
        project_name=so.project_name or '',
        reference_doc=so.so_no,
        note=f'จากใบสั่งขาย {so.so_no}',
        status='draft',
    )
    for item in remaining_items:
        DeliveryNoteItem.objects.create(
            delivery_note=dn,
            sales_order_item=item,
            product=item.product,
            line_no=item.line_no or '',
            description=item.description,
            unit=item.unit or '',
            qty=item.qty_remaining,
        )
    messages.success(request, f'สร้างใบส่งของร่าง {dn.dn_no} จาก {so.so_no}')
    return tenant_redirect(request, 'accounting:delivery_note_detail', dn.id)


def delivery_notes_view(request):
    tenant = request.tenant
    notes = (
        DeliveryNote.objects.filter(tenant=tenant)
        .select_related('customer', 'sales_order', 'warehouse')
        .order_by('-dndate', '-id')[:200]
    )
    return render(request, 'accounting/delivery_notes.html', {
        'section': 'delivery_notes',
        'notes': notes,
    })


def delivery_note_detail_view(request, dn_id):
    from .views import _stock_out

    tenant = request.tenant
    dn = get_object_or_404(
        DeliveryNote.objects.select_related('customer', 'sales_order', 'warehouse', 'invoice')
        .prefetch_related('items__product', 'items__sales_order_item'),
        pk=dn_id, tenant=tenant,
    )

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'confirm' and dn.status == 'draft':
            try:
                with transaction.atomic():
                    wh = dn.warehouse
                    if not wh:
                        from .warehouse_stock import ensure_default_warehouse
                        wh = ensure_default_warehouse(tenant)
                        dn.warehouse = wh
                    for item in dn.items.select_related('product', 'sales_order_item'):
                        # Stock already issued against this DN (เบิกตามใบส่งของ) is not deducted again.
                        to_deduct = Decimal(str(item.qty or 0)) - Decimal(str(item.qty_issued or 0))
                        if item.product and item.product.product_type == 'product' and to_deduct > 0:
                            item.product.refresh_from_db(fields=['qty'])
                            cost = item.product.cost or Decimal('0.00')
                            _stock_out(
                                tenant, item.product, to_deduct, dn.dndate,
                                cost=cost,
                                ref_type='delivery_note',
                                ref_id=dn.dn_no,
                                warehouse=wh,
                                note=f'ใบส่งของ {dn.dn_no}',
                            )
                        if item.sales_order_item_id:
                            soi = item.sales_order_item
                            soi.qty_delivered = (
                                Decimal(str(soi.qty_delivered or 0)) + Decimal(str(item.qty or 0))
                            ).quantize(Decimal('0.01'))
                            soi.save(update_fields=['qty_delivered'])
                    dn.status = 'confirmed'
                    dn.confirmed_at = timezone.now()
                    dn.save(update_fields=['status', 'confirmed_at', 'warehouse', 'updated_at'])
                    if dn.sales_order_id:
                        _refresh_so_delivery_status(dn.sales_order)
                messages.success(request, f'ยืนยันใบส่งของ {dn.dn_no} และตัดสต็อกแล้ว')
            except ValueError as exc:
                messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:delivery_note_detail', dn.id)

        if action == 'void' and dn.status == 'draft':
            from .models import StockMove
            from .warehouse_stock import reverse_stock_move
            with transaction.atomic():
                # Put back any stock that was issued against this DN (เบิกตามใบส่งของ).
                issued = StockMove.objects.filter(tenant=tenant, ref_type='dn_issue', ref_id=dn.dn_no).select_related('product')
                for move in issued:
                    move.product.refresh_from_db(fields=['qty'])
                    reverse_stock_move(move)
                dn.items.update(qty_issued=Decimal('0.00'))
                dn.status = 'void'
                dn.save(update_fields=['status', 'updated_at'])
            messages.warning(request, f'ยกเลิกใบส่งของ {dn.dn_no}')
            return tenant_redirect(request, 'accounting:delivery_notes')

    return render(request, 'accounting/delivery_note_detail.html', {
        'section': 'delivery_notes',
        'dn': dn,
        'items': list(dn.items.all()),
    })


def sales_order_print_view(request, so_id):
    """พิมพ์ใบสั่งขาย — รูปแบบ Peak-style ตาม SalesOrder.pdf."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    so = get_object_or_404(
        SalesOrder.objects.select_related('customer', 'salesperson', 'quotation')
        .prefetch_related('items__product'),
        pk=so_id, tenant=tenant,
    )
    from .print_i18n import company_print_names
    from .views import get_company_setting_safe

    company_settings = get_company_setting_safe(tenant)
    accent = '#7c3aed'
    if company_settings and getattr(company_settings, 'billing_note_color', None):
        # Prefer a strong purple when company still has the old pale yellow default
        color = (company_settings.billing_note_color or '').strip()
        if color and color.upper() not in ('#FFFACD', '#FFFF00', '#FFFFFF'):
            accent = color
    return render(request, 'accounting/sales_order_print.html', {
        'so': so,
        'items': list(so.items.all()),
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'accent_color': accent,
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
        'section': 'sales_orders',
    })


def delivery_note_print_standalone_view(request, dn_id):
    tenant = request.tenant
    dn = get_object_or_404(
        DeliveryNote.objects.select_related('customer', 'warehouse', 'sales_order')
        .prefetch_related('items__product'),
        pk=dn_id, tenant=tenant,
    )
    from .print_i18n import company_print_names, doc_title
    from .views import _print_accent_color, get_company_setting_safe, tenant_path

    company_settings = get_company_setting_safe(tenant)
    return render(request, 'accounting/delivery_note_standalone_print.html', {
        'dn': dn,
        'items': list(dn.items.all()),
        'company': company_settings,
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'doc_type': 'delivery_note',
        'doc_title_th': doc_title('delivery_note', 'th'),
        'doc_title_en': doc_title('delivery_note', 'en'),
        'accent_color': _print_accent_color('delivery_note', company_settings),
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
        'back_url': tenant_path(request, 'accounting:delivery_note_detail', dn.id),
    })


def convert_sales_order_to_invoice_view(request, so_id):
    """ออกใบกำกับจากใบสั่งขาย — ตัดสต็อกเฉพาะส่วนที่ยังไม่ส่งผ่านใบส่งของ."""
    from .views import (
        _build_sales_journal_lines,
        _resolve_cogs_account,
        _resolve_inventory_account,
        _stock_out,
    )
    from .activity_log import log_document_tax_audit
    from .warehouse_stock import ensure_default_warehouse

    tenant = request.tenant
    so = get_object_or_404(
        SalesOrder.objects.prefetch_related('items__product'), pk=so_id, tenant=tenant,
    )
    if so.status == 'cancelled':
        messages.error(request, 'ใบสั่งขายถูกยกเลิกแล้ว')
        return tenant_redirect(request, 'accounting:sales_order_detail', so.id)
    if so.invoice_id:
        messages.info(request, f'ออกใบกำกับ {so.invoice.inv_no} ไปแล้ว')
        return tenant_redirect(request, 'accounting:sales_history')

    try:
        with transaction.atomic():
            sale_wh = so.warehouse or ensure_default_warehouse(tenant)
            linked_dn = (
                so.delivery_notes.filter(status='confirmed').order_by('id').first()
            )
            dn_no = linked_dn.dn_no if linked_dn else next_configured_no(
                tenant, 'delivery_note', Invoice, 'delivery_note_no',
            )
            invoice = Invoice.objects.create(
                tenant=tenant,
                inv_no=next_no('INV', Invoice, 'inv_no', tenant),
                delivery_note_no=dn_no,
                idate=date.today(),
                due_date=date.today(),
                customer=so.customer,
                warehouse=sale_wh,
                subtotal=so.subtotal,
                discount=so.discount,
                discount_type=so.discount_type or 'amount',
                discount_percent=so.discount_percent or Decimal('0.00'),
                vat=so.vat,
                total=so.total,
                project_name=so.project_name or '',
                reference_doc=so.reference_doc or so.so_no,
                salesperson=so.salesperson,
                note=f'จากใบสั่งขาย {so.so_no}. {so.note}'.strip(),
                status='issued',
            )
            for item in so.items.all():
                InvoiceItem.objects.create(
                    invoice=invoice,
                    product=item.product,
                    warehouse=sale_wh,
                    line_no=item.line_no or '',
                    description=item.description,
                    unit=item.unit or '',
                    qty=item.qty,
                    price=item.unit_price,
                    amount=item.amount,
                )
                remain = item.qty_remaining
                if (
                    item.product
                    and item.product.product_type == 'product'
                    and remain > 0
                ):
                    cost = item.product.cost or Decimal('0.00')
                    _stock_out(
                        tenant, item.product, remain, date.today(),
                        cost=cost,
                        ref_type='sale',
                        ref_id=invoice.inv_no,
                        warehouse=sale_wh,
                        note=f'ขายจากใบสั่งขาย {so.so_no} (ส่วนที่ยังไม่ส่ง)',
                    )
                    item.qty_delivered = item.qty
                    item.save(update_fields=['qty_delivered'])

            revenue_amount = (invoice.subtotal or Decimal('0.00')) - (invoice.discount or Decimal('0.00'))
            lines = _build_sales_journal_lines(tenant, invoice, revenue_amount)
            journal = post_journal(
                date.today(),
                f'ขาย: {so.customer.name} | {invoice.inv_no}',
                lines,
                'invoice',
                invoice.inv_no,
                tenant=tenant,
            )
            invoice.journal = journal
            invoice.save(update_fields=['journal'])

            cogs_total = sum(
                (item.product.cost or Decimal('0.00')) * item.qty
                for item in so.items.all()
                if item.product and item.product.product_type == 'product' and (item.qty or 0) > 0
            )
            if cogs_total > 0:
                post_journal(
                    date.today(),
                    f'ต้นทุนขาย: {invoice.inv_no}',
                    [
                        (_resolve_cogs_account(tenant), '', cogs_total, Decimal('0.00')),
                        (_resolve_inventory_account(tenant), '', Decimal('0.00'), cogs_total),
                    ],
                    'cogs',
                    invoice.inv_no,
                    tenant=tenant,
                )

            so.invoice = invoice
            so.status = 'invoiced'
            so.save(update_fields=['invoice', 'status', 'updated_at'])
            if linked_dn and not linked_dn.invoice_id:
                linked_dn.invoice = invoice
                linked_dn.save(update_fields=['invoice', 'updated_at'])

            try:
                from .audit_trail import snapshot_invoice
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='sales_order.convert',
                    obj=invoice,
                    object_type='Invoice',
                    after_data=snapshot_invoice(invoice),
                    request=request,
                    summary=f'แปลงใบสั่งขาย {so.so_no} → ใบกำกับ {invoice.inv_no}',
                )
            except Exception:
                pass
    except ValueError as exc:
        messages.error(request, str(exc))
        return tenant_redirect(request, 'accounting:sales_order_detail', so.id)

    messages.success(request, f'ออกใบกำกับ {invoice.inv_no} จากใบสั่งขาย {so.so_no} สำเร็จ')
    return tenant_redirect(request, 'accounting:sales_history')
