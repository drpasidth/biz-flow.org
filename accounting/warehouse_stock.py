"""Multi-warehouse stock helpers: balances, moves, and transfers."""

from __future__ import annotations

from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from .models import Product, StockBalance, StockMove, Warehouse


def ensure_default_warehouse(tenant) -> Warehouse:
    """Return the tenant default warehouse, creating MAIN if needed."""
    if not tenant:
        raise ValueError('Tenant is required')
    warehouse = (
        Warehouse.objects.filter(tenant=tenant, is_default=True, is_active=True).order_by('sort_order', 'id').first()
        or Warehouse.objects.filter(tenant=tenant, is_active=True).order_by('sort_order', 'id').first()
    )
    if warehouse:
        return warehouse
    return Warehouse.objects.create(
        tenant=tenant,
        code='MAIN',
        name='คลังหลัก',
        address='',
        is_default=True,
        is_active=True,
        sort_order=0,
    )


def list_active_warehouses(tenant):
    ensure_default_warehouse(tenant)
    return Warehouse.objects.filter(tenant=tenant, is_active=True).order_by('sort_order', 'code')


def get_warehouse_for_tenant(tenant, warehouse_id=None) -> Warehouse:
    if warehouse_id:
        warehouse = Warehouse.objects.filter(pk=warehouse_id, tenant=tenant, is_active=True).first()
        if not warehouse:
            raise ValueError('ไม่พบคลังสินค้าที่เลือก')
        return warehouse
    return ensure_default_warehouse(tenant)


def get_or_create_balance(tenant, product, warehouse) -> StockBalance:
    balance, _ = StockBalance.objects.get_or_create(
        tenant=tenant,
        product=product,
        warehouse=warehouse,
        defaults={'qty': Decimal('0.00')},
    )
    return balance


def warehouse_qty(tenant, product, warehouse=None) -> Decimal:
    warehouse = warehouse or ensure_default_warehouse(tenant)
    balance = StockBalance.objects.filter(tenant=tenant, product=product, warehouse=warehouse).first()
    return balance.qty if balance else Decimal('0.00')


def sync_product_qty_from_balances(product) -> Decimal:
    total = (
        StockBalance.objects.filter(product=product).aggregate(t=Sum('qty'))['t']
        or Decimal('0.00')
    )
    product.qty = total
    product.save(update_fields=['qty'])
    return total


@transaction.atomic
def record_stock_move(
    tenant,
    product,
    *,
    move_type,
    qty,
    sdate,
    cost=None,
    ref_type='',
    ref_id='',
    note='',
    lot_number='',
    warehouse=None,
    transfer_warehouse=None,
    update_product_cost=False,
    allow_negative=False,
) -> StockMove:
    """Apply in/out to one warehouse, keep Product.qty in sync, create StockMove.

    move_type should be 'in' or 'out' (also accepts 'adjust' as alias of the caller's in/out).
    """
    qty = Decimal(str(qty or 0))
    if qty <= 0:
        raise ValueError('จำนวนต้องมากกว่า 0')
    if move_type not in ('in', 'out', 'adjust'):
        raise ValueError(f'ไม่รองรับ move_type={move_type} ใน record_stock_move')
    if getattr(product, 'product_type', 'product') == 'service':
        raise ValueError('รายการสต็อคใช้ได้เฉพาะสินค้า (ไม่ใช่บริการ)')

    warehouse = warehouse or ensure_default_warehouse(tenant)
    if warehouse.tenant_id != tenant.id:
        raise ValueError('คลังสินค้าไม่ตรงกับบริษัท')

    direction = 'out' if move_type == 'out' else 'in'
    unit_cost = Decimal(str(cost if cost is not None else (product.cost or 0)))
    if unit_cost < 0:
        raise ValueError('ต้นทุนต้องไม่ติดลบ')

    balance = get_or_create_balance(tenant, product, warehouse)
    if direction == 'out':
        if not allow_negative and (balance.qty or Decimal('0')) < qty:
            raise ValueError(
                f'สต็อกไม่พอในคลัง {warehouse.code} — คงเหลือ {balance.qty} {product.unit}'
            )
        balance.qty = (balance.qty or Decimal('0.00')) - qty
    else:
        balance.qty = (balance.qty or Decimal('0.00')) + qty
    balance.save(update_fields=['qty', 'updated_at'])

    update_fields = ['qty']
    product.qty = (product.qty or Decimal('0.00')) + (qty if direction == 'in' else -qty)
    if update_product_cost and unit_cost > 0 and direction == 'in':
        product.cost = unit_cost
        update_fields.append('cost')
    product.save(update_fields=update_fields)

    stored_type = move_type if move_type in ('in', 'out', 'adjust') else direction
    return StockMove.objects.create(
        tenant=tenant,
        sdate=sdate,
        product=product,
        warehouse=warehouse,
        transfer_warehouse=transfer_warehouse,
        move_type=stored_type,
        qty=qty,
        cost=unit_cost,
        ref_type=ref_type or '',
        ref_id=ref_id or '',
        lot_number=(lot_number or '').strip()[:100],
        note=note or '',
    )


def lot_balances(tenant, product, warehouse):
    """Lot / batch on hand of one product at one warehouse, rebuilt from the stock moves.

    Returns (lots, untagged):
      lots     = [{'lot': name, 'qty': Decimal}] (qty > 0), in order of first receipt
      untagged = Decimal qty received without a lot number
    Stock issued without a lot is taken from untagged stock first, then from the oldest lot (FIFO).
    Lot-tagged issues are taken from that lot only.
    """
    lots = {}
    untagged = Decimal('0')
    moves = StockMove.objects.filter(
        tenant=tenant, product=product, warehouse=warehouse,
    ).order_by('sdate', 'id')
    for m in moves:
        qty = Decimal(str(m.qty or 0))
        lot = (m.lot_number or '').strip()
        if m.move_type != 'out':
            if lot:
                lots[lot] = lots.get(lot, Decimal('0')) + qty
            else:
                untagged += qty
            continue
        if lot:
            lots[lot] = lots.get(lot, Decimal('0')) - qty
            continue
        take = min(untagged, qty) if untagged > 0 else Decimal('0')
        untagged -= take
        rest = qty - take
        for name in lots:
            if rest <= 0:
                break
            t = min(max(lots[name], Decimal('0')), rest)
            lots[name] -= t
            rest -= t
    rows = [{'lot': name, 'qty': qty} for name, qty in lots.items() if qty > 0]
    return rows, max(untagged, Decimal('0'))


@transaction.atomic
def reverse_stock_move(move: StockMove):
    """Undo a stock move against its warehouse (or default) and delete the move."""
    if not move:
        return
    tenant = move.tenant
    product = move.product
    warehouse = move.warehouse or (ensure_default_warehouse(tenant) if tenant else None)
    qty = move.qty or Decimal('0.00')
    if warehouse and product and qty:
        balance = get_or_create_balance(tenant, product, warehouse)
        if move.move_type == 'out':
            balance.qty = (balance.qty or Decimal('0.00')) + qty
            product.qty = (product.qty or Decimal('0.00')) + qty
        else:
            # in / adjust / transfer-in style
            balance.qty = (balance.qty or Decimal('0.00')) - qty
            product.qty = (product.qty or Decimal('0.00')) - qty
        balance.save(update_fields=['qty', 'updated_at'])
        product.save(update_fields=['qty'])
    move.delete()


@transaction.atomic
def transfer_stock(tenant, product, qty, sdate, from_warehouse, to_warehouse, note='') -> tuple[StockMove, StockMove]:
    """Move qty between warehouses without changing Product.qty total."""
    qty = Decimal(str(qty or 0))
    if qty <= 0:
        raise ValueError('จำนวนต้องมากกว่า 0')
    if getattr(product, 'product_type', 'product') != 'product':
        raise ValueError('ย้ายคลังได้เฉพาะสินค้าที่ผูกสต็อค')
    if not from_warehouse or not to_warehouse:
        raise ValueError('กรุณาเลือกคลังต้นทางและปลายทาง')
    if from_warehouse.pk == to_warehouse.pk:
        raise ValueError('คลังต้นทางและปลายทางต้องต่างกัน')
    if from_warehouse.tenant_id != tenant.id or to_warehouse.tenant_id != tenant.id:
        raise ValueError('คลังสินค้าไม่ตรงกับบริษัท')

    from_bal = get_or_create_balance(tenant, product, from_warehouse)
    if (from_bal.qty or Decimal('0')) < qty:
        raise ValueError(
            f'สต็อกไม่พอในคลัง {from_warehouse.code} — คงเหลือ {from_bal.qty} {product.unit}'
        )
    to_bal = get_or_create_balance(tenant, product, to_warehouse)
    from_bal.qty = (from_bal.qty or Decimal('0.00')) - qty
    to_bal.qty = (to_bal.qty or Decimal('0.00')) + qty
    from_bal.save(update_fields=['qty', 'updated_at'])
    to_bal.save(update_fields=['qty', 'updated_at'])

    unit_cost = product.cost or Decimal('0.00')
    transfer_no = next_transfer_ref(tenant)
    note_text = note or f'ย้าย {product.code} จาก {from_warehouse.code} → {to_warehouse.code}'
    out_move = StockMove.objects.create(
        tenant=tenant,
        sdate=sdate,
        product=product,
        warehouse=from_warehouse,
        transfer_warehouse=to_warehouse,
        move_type='out',
        qty=qty,
        cost=unit_cost,
        ref_type='transfer',
        ref_id=transfer_no,
        note=f'{note_text} (ออก)',
    )
    in_move = StockMove.objects.create(
        tenant=tenant,
        sdate=sdate,
        product=product,
        warehouse=to_warehouse,
        transfer_warehouse=from_warehouse,
        move_type='in',
        qty=qty,
        cost=unit_cost,
        ref_type='transfer',
        ref_id=transfer_no,
        note=f'{note_text} (เข้า)',
    )
    return out_move, in_move


def next_transfer_ref(tenant) -> str:
    count = StockMove.objects.filter(tenant=tenant, ref_type='transfer').values('ref_id').distinct().count()
    return f'TF{count + 1:05d}'
