"""ใบรับสินค้า (Goods Receipt Note / GRN)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import GoodsReceiptItem, GoodsReceiptNote, Product, Purchase, Supplier
from .services import next_no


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


def goods_receipts_view(request):
    tenant = request.tenant
    receipts = (
        GoodsReceiptNote.objects.filter(tenant=tenant)
        .select_related('supplier', 'purchase', 'warehouse')
        .order_by('-grndate', '-id')[:200]
    )
    open_pos = (
        Purchase.objects.filter(tenant=tenant, doc_kind='purchase', stock_received=False)
        .exclude(status='voided')
        .select_related('supplier')
        .order_by('-pdate', '-id')[:100]
    )
    return render(request, 'accounting/goods_receipts.html', {
        'section': 'goods_receipts',
        'receipts': receipts,
        'open_pos': open_pos,
    })


def create_grn_from_purchase_view(request, purchase_id):
    tenant = request.tenant
    purchase = get_object_or_404(
        Purchase.objects.prefetch_related('items__product').select_related('supplier', 'warehouse'),
        pk=purchase_id, tenant=tenant,
    )
    if purchase.doc_kind != 'purchase':
        messages.error(request, 'สร้างใบรับสินค้าได้เฉพาะใบสั่งซื้อสินค้า')
        return tenant_redirect(request, 'accounting:goods_receipts')
    if purchase.stock_received:
        messages.error(request, f'{purchase.pur_no} รับสินค้าแล้ว')
        return tenant_redirect(request, 'accounting:goods_receipts')

    from .warehouse_stock import ensure_default_warehouse
    grn = GoodsReceiptNote.objects.create(
        tenant=tenant,
        grn_no=next_no('GRN', GoodsReceiptNote, 'grn_no', tenant),
        grndate=date.today(),
        supplier=purchase.supplier,
        purchase=purchase,
        warehouse=purchase.warehouse or ensure_default_warehouse(tenant),
        supplier_tax_invoice_no=purchase.supplier_tax_invoice_no or '',
        supplier_tax_invoice_date=purchase.supplier_tax_invoice_date,
        note=f'จากใบสั่งซื้อ {purchase.pur_no}',
        status='draft',
    )
    for item in purchase.items.all():
        GoodsReceiptItem.objects.create(
            goods_receipt=grn,
            purchase_item=item,
            product=item.product,
            description=item.description or (item.product.name if item.product else ''),
            unit=getattr(item, 'unit', '') or (item.product.unit if item.product else ''),
            qty=item.qty,
            unit_cost=item.cost or Decimal('0.00'),
            lot_number='',
        )
    messages.success(request, f'สร้างใบรับสินค้าร่าง {grn.grn_no} จาก {purchase.pur_no}')
    return tenant_redirect(request, 'accounting:goods_receipt_detail', grn.id)


def goods_receipt_detail_view(request, grn_id):
    from .views import _stock_in

    tenant = request.tenant
    grn = get_object_or_404(
        GoodsReceiptNote.objects.select_related('supplier', 'purchase', 'warehouse')
        .prefetch_related('items__product'),
        pk=grn_id, tenant=tenant,
    )

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'confirm' and grn.status == 'draft':
            tax_no = (request.POST.get('supplier_tax_invoice_no') or grn.supplier_tax_invoice_no or '').strip()
            tax_date_raw = (request.POST.get('supplier_tax_invoice_date') or '').strip()
            tax_date = _parse_date(tax_date_raw, None) if tax_date_raw else grn.supplier_tax_invoice_date
            try:
                with transaction.atomic():
                    from .warehouse_stock import get_warehouse_for_tenant
                    wh = get_warehouse_for_tenant(
                        tenant,
                        request.POST.get('warehouse_id') or (grn.warehouse_id if grn.warehouse_id else None),
                    )
                    grn.warehouse = wh
                    grn.supplier_tax_invoice_no = tax_no
                    grn.supplier_tax_invoice_date = tax_date
                    grn.grndate = _parse_date(request.POST.get('grndate'), grn.grndate)

                    for item in grn.items.select_related('product'):
                        if item.product and getattr(item.product, 'product_type', 'product') == 'product' and (item.qty or 0) > 0:
                            cost = Decimal(str(item.unit_cost or item.product.cost or 0))
                            _stock_in(
                                tenant, item.product, item.qty, grn.grndate,
                                cost=cost,
                                ref_type='grn',
                                ref_id=grn.grn_no,
                                warehouse=wh,
                                lot_number=item.lot_number or '',
                                note=f'ใบรับสินค้า {grn.grn_no}',
                            )

                    # If linked PO: mark received + post purchase journal via existing helper pieces
                    purchase = grn.purchase
                    if purchase and not purchase.stock_received:
                        purchase.supplier_tax_invoice_no = tax_no or purchase.supplier_tax_invoice_no
                        purchase.supplier_tax_invoice_date = tax_date or purchase.supplier_tax_invoice_date
                        purchase.warehouse = wh
                        purchase.stock_received = True
                        purchase.received_at = timezone.now()
                        purchase.save(update_fields=[
                            'supplier_tax_invoice_no', 'supplier_tax_invoice_date',
                            'warehouse', 'stock_received', 'received_at',
                        ])
                        if not purchase.journal_id:
                            from .views import _post_purchase_journal
                            journal_result = _post_purchase_journal(
                                tenant, purchase,
                                post_data=request.POST,
                                journal_date=tax_date or grn.grndate,
                            )
                            if not journal_result.get('ok'):
                                err = journal_result.get('error') or 'ลงบัญชีซื้อไม่สำเร็จ — ตรวจสอบผังบัญชี'
                                raise ValueError(err)

                    grn.status = 'confirmed'
                    grn.confirmed_at = timezone.now()
                    grn.save(update_fields=[
                        'status', 'confirmed_at', 'warehouse', 'grndate',
                        'supplier_tax_invoice_no', 'supplier_tax_invoice_date', 'updated_at',
                    ])
                messages.success(request, f'ยืนยันใบรับสินค้า {grn.grn_no} และรับเข้าคลังแล้ว')
            except ValueError as exc:
                messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:goods_receipt_detail', grn.id)

        if action == 'void' and grn.status == 'draft':
            grn.status = 'void'
            grn.save(update_fields=['status', 'updated_at'])
            messages.warning(request, f'ยกเลิกใบรับสินค้า {grn.grn_no}')
            return tenant_redirect(request, 'accounting:goods_receipts')

    from .models import Warehouse
    return render(request, 'accounting/goods_receipt_detail.html', {
        'section': 'goods_receipts',
        'grn': grn,
        'items': list(grn.items.all()),
        'warehouses': Warehouse.objects.filter(tenant=tenant, is_active=True).order_by('code'),
    })


def goods_receipt_print_view(request, grn_id):
    tenant = request.tenant
    grn = get_object_or_404(
        GoodsReceiptNote.objects.select_related('supplier', 'purchase', 'warehouse')
        .prefetch_related('items__product'),
        pk=grn_id, tenant=tenant,
    )
    from .models import CompanySetting
    company = CompanySetting.objects.filter(tenant=tenant).first()
    return render(request, 'accounting/goods_receipt_print.html', {
        'grn': grn,
        'items': list(grn.items.all()),
        'company': company,
    })
