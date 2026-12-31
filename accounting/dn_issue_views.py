"""เบิกสินค้าตามใบส่งของ (Stock issue against a Delivery Note) — เลือก Lot/Batch ที่มีในคลัง.

- ใบส่งของ (draft) แสดงรายการสินค้า จำนวนที่สั่ง/เบิกแล้ว/คงเหลือ และ Lot/Batch ที่มีในคลัง
- ผู้ดูแลสต็อคเลือก Lot + จำนวนต่อรายการ แล้วกด "บันทึกการเบิก" → ตัดสต็อกทันที (StockMove ref_type=dn_issue)
- ยืนยันใบส่งของภายหลัง จะตัดสต็อกเฉพาะส่วนที่ยังไม่ได้เบิก
"""
from __future__ import annotations

from collections import defaultdict
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from .models import DeliveryNote, StockMove
from .sales_order_views import _parse_date, tenant_redirect
from .warehouse_stock import ensure_default_warehouse, lot_balances, record_stock_move

DN_ISSUE_REF = 'dn_issue'
NO_LOT_TOKEN = '__none__'  # option value for stock that has no lot / batch number


def _to_dec(value) -> Decimal:
    try:
        return Decimal(str(value or '0').strip() or '0')
    except (InvalidOperation, ValueError):
        return Decimal('0')


def remaining_to_issue(item) -> Decimal:
    return max(Decimal(str(item.qty or 0)) - Decimal(str(item.qty_issued or 0)), Decimal('0'))


def _stock_items(dn):
    """DN lines that move stock (product lines only; service / free-text lines are skipped)."""
    return [i for i in dn.items.all() if i.product_id and i.product and i.product.product_type == 'product']


def _lot_options(tenant, product, warehouse):
    lots, untagged = lot_balances(tenant, product, warehouse)
    options = [{'value': row['lot'], 'label': row['lot'], 'qty': row['qty']} for row in lots]
    if untagged > 0:
        options.append({'value': NO_LOT_TOKEN, 'label': 'ไม่ระบุ Lot', 'qty': untagged})
    return options


def stock_issue_dn_list_view(request):
    tenant = request.tenant
    notes = list(
        DeliveryNote.objects.filter(tenant=tenant, status='draft')
        .select_related('customer', 'warehouse')
        .prefetch_related('items__product')
        .order_by('-dndate', '-id')[:200]
    )
    for dn in notes:
        items = _stock_items(dn)
        dn.stock_item_count = len(items)
        dn.pending_count = sum(1 for i in items if remaining_to_issue(i) > 0)
    return render(request, 'accounting/stock_issue_dn_list.html', {
        'section': 'stock_issue_receive',
        'notes': notes,
    })


def delivery_note_issue_view(request, dn_id):
    tenant = request.tenant
    dn = get_object_or_404(
        DeliveryNote.objects.select_related('customer', 'warehouse'), pk=dn_id, tenant=tenant,
    )
    if request.method == 'POST' and (request.POST.get('action') or '') == 'issue':
        return _post_issue(request, tenant, dn)

    wh = dn.warehouse or ensure_default_warehouse(tenant)
    rows = []
    for item in dn.items.select_related('product').order_by('id'):
        product = item.product
        if not product or product.product_type != 'product':
            continue
        rows.append({
            'item': item,
            'product': product,
            'unit': item.unit or product.unit or '',
            'ordered': item.qty,
            'issued': item.qty_issued,
            'remaining': remaining_to_issue(item),
            'options': _lot_options(tenant, product, wh),
        })
    return render(request, 'accounting/delivery_note_issue.html', {
        'section': 'stock_issue_receive',
        'dn': dn,
        'wh': wh,
        'rows': rows,
        'today': timezone.localdate(),
        'has_issue': StockMove.objects.filter(tenant=tenant, ref_type=DN_ISSUE_REF, ref_id=dn.dn_no).exists(),
        'no_lot_token': NO_LOT_TOKEN,
    })


def _post_issue(request, tenant, dn):
    back = ('accounting:delivery_note_issue', dn.id)
    if dn.status != 'draft':
        messages.error(request, 'ใบส่งของนี้ยืนยันหรือยกเลิกแล้ว ไม่สามารถเบิกเพิ่มได้')
        return tenant_redirect(request, *back)

    wh = dn.warehouse or ensure_default_warehouse(tenant)
    sdate = _parse_date(request.POST.get('sdate'))
    items = {i.id: i for i in dn.items.select_related('product')}

    # Collect picks: item -> [(lot, qty)]. Rows with qty 0 are ignored.
    picks = defaultdict(list)
    for raw_item_id, raw_lot, raw_qty in zip(
        request.POST.getlist('item_id'), request.POST.getlist('lot'), request.POST.getlist('qty'),
    ):
        qty = _to_dec(raw_qty)
        if qty <= 0:
            continue
        try:
            item = items.get(int(raw_item_id))
        except (TypeError, ValueError):
            item = None
        if not item or not item.product or item.product.product_type != 'product':
            messages.error(request, 'รายการที่เลือกไม่ถูกต้อง')
            return tenant_redirect(request, *back)
        lot = '' if raw_lot == NO_LOT_TOKEN else (raw_lot or '').strip()[:100]
        picks[item.id].append((lot, qty))

    if not picks:
        messages.error(request, 'กรุณาระบุจำนวนที่จะเบิก')
        return tenant_redirect(request, *back)

    # Validate quantities against what is left to issue on the DN.
    need_by_lot = defaultdict(Decimal)  # (product_id, lot) -> qty
    for item_id, plist in picks.items():
        item = items[item_id]
        total = sum((q for _, q in plist), Decimal('0'))
        left = remaining_to_issue(item)
        if total > left:
            messages.error(request, f'{item.product.code} เบิกเกินจำนวนที่ค้างเบิก (คงเหลือ {left} {item.product.unit})')
            return tenant_redirect(request, *back)
        for lot, qty in plist:
            need_by_lot[(item.product_id, lot)] += qty

    # Validate lot stock at the warehouse.
    available = {}
    for (product_id, lot), need in need_by_lot.items():
        if product_id not in available:
            product = next(i.product for i in items.values() if i.product_id == product_id)
            lots, untagged = lot_balances(tenant, product, wh)
            available[product_id] = ({row['lot']: row['qty'] for row in lots}, untagged)
        lot_map, untagged = available[product_id]
        have = untagged if lot == '' else lot_map.get(lot, Decimal('0'))
        if need > have:
            product = next(i.product for i in items.values() if i.product_id == product_id)
            label = lot or 'ไม่ระบุ Lot'
            messages.error(request, f'{product.code} Lot {label} ในคลัง {wh.code} มีไม่พอ (มี {have}, ต้องการ {need})')
            return tenant_redirect(request, *back)

    try:
        with transaction.atomic():
            for item_id, plist in picks.items():
                item = items[item_id]
                product = item.product
                issued_now = Decimal('0')
                for lot, qty in plist:
                    product.refresh_from_db(fields=['qty'])  # other lines may have changed the stock
                    record_stock_move(
                        tenant, product,
                        move_type='out', qty=qty, sdate=sdate,
                        cost=product.cost or Decimal('0.00'),
                        ref_type=DN_ISSUE_REF, ref_id=dn.dn_no,
                        lot_number=lot, warehouse=wh,
                        note=f'เบิกตามใบส่งของ {dn.dn_no}',
                    )
                    issued_now += qty
                item.qty_issued = (Decimal(str(item.qty_issued or 0)) + issued_now).quantize(Decimal('0.01'))
                item.save(update_fields=['qty_issued'])
    except ValueError as exc:
        messages.error(request, str(exc))
        return tenant_redirect(request, *back)

    total = sum((q for plist in picks.values() for _, q in plist), Decimal('0'))
    messages.success(request, f'เบิกสินค้าตามใบส่งของ {dn.dn_no} จำนวน {total} หน่วย จากคลัง {wh.code} แล้ว')
    return tenant_redirect(request, *back)


def delivery_note_issue_slip_view(request, dn_id):
    """ใบเบิกสินค้า — แสดง Lot/Batch ของทุกการเบิกตามใบส่งของนี้ (สำหรับพิมพ์)."""
    tenant = request.tenant
    dn = get_object_or_404(
        DeliveryNote.objects.select_related('customer', 'warehouse', 'sales_order'), pk=dn_id, tenant=tenant,
    )
    moves = list(
        StockMove.objects.filter(tenant=tenant, ref_type=DN_ISSUE_REF, ref_id=dn.dn_no)
        .select_related('product', 'warehouse')
        .order_by('sdate', 'id')
    )
    total = sum((Decimal(str(m.qty or 0)) for m in moves), Decimal('0'))
    return render(request, 'accounting/delivery_note_issue_slip.html', {
        'dn': dn,
        'moves': moves,
        'total_qty': total,
        'printed_at': timezone.localtime(),
    })
