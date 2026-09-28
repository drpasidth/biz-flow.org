"""Thai Revenue Department (กรมสรรพากร) helpers for tax ID / branch codes."""

from __future__ import annotations

import re
from decimal import Decimal

from django.core.exceptions import ValidationError


def digits_only(value: str) -> str:
    return re.sub(r'\D', '', value or '')


def normalize_branch_code(value: str, *, length: int = 5, default: str = '00000') -> str:
    digits = digits_only(value)
    if not digits:
        return default
    if len(digits) > length:
        digits = digits[-length:]
    return digits.zfill(length)


def resolve_contact_branch_code(branch_kind: str = '', branch_code: str = '', *, length: int = 5) -> str:
    """
    Map UI branch kind to stored branch_code:
    - head_office -> 00000
    - branch -> normalized code (empty if not provided)
    - none / blank -> ''
    """
    kind = (branch_kind or '').strip().lower()
    if kind in ('none', ''):
        # Fallback: if only branch_code posted (legacy), keep normalizing it.
        if not kind and (branch_code or '').strip():
            return normalize_branch_code(branch_code, length=length, default='')
        return ''
    if kind in ('head_office', 'hq', 'headoffice'):
        return '0' * length
    digits = digits_only(branch_code)
    if not digits:
        return ''
    if len(digits) > length:
        digits = digits[-length:]
    return digits.zfill(length)


def branch_display_label(branch_code: str, *, length: int = 5) -> str:
    code = normalize_branch_code(branch_code, length=length, default='0' * length)
    if code == '0' * length:
        return f'สำนักงานใหญ่ ({code})'
    return f'สาขา {code}'


def party_branch_code(party, *, default: str = '00000') -> str:
    """Branch code for customer/supplier used in VAT / RD Prep reports."""
    if party is None:
        return default
    raw = getattr(party, 'branch_code', None) or ''
    if not str(raw).strip():
        return default
    return normalize_branch_code(raw, default=default)


def resolve_document_use_vat(tenant, requested_use_vat: bool, *, kind: str = 'sale') -> bool:
    """
    RD89 ข้อ 13: เมื่อจดทะเบียน VAT แล้ว ห้ามปิด VAT บนเอกสารขายในประเทศ

    เอกสารซื้อ (kind='purchase') อนุญาตให้ปิด VAT ได้เสมอ — เช่น ซื้อจาก
    supplier ต่างชาติที่ไม่มีใบกำกับภาษีไทย / ไม่มีภาษีซื้อ
    """
    try:
        from .models import CompanySetting
        qs = CompanySetting.objects
        if tenant:
            qs = qs.filter(tenant=tenant)
        cs = qs.first()
    except Exception:
        cs = None
    doc_kind = (kind or 'sale').strip().lower()
    if doc_kind in ('purchase', 'purchase_order', 'po', 'ap'):
        return bool(requested_use_vat)
    if cs and getattr(cs, 'is_vat_registered', False):
        return True
    return bool(requested_use_vat)


def validate_thai_tax_id(value: str, *, required: bool = False, field_label: str = 'เลขประจำตัวผู้เสียภาษี') -> str:
    """
    Soft RD rule: tax ID must be 13 digits when provided.
    Optional MOD-11 checksum warning is enforced as error for completeness.
    Returns digits-only string (or empty).
    """
    digits = digits_only(value)
    if not digits:
        if required:
            raise ValidationError(f'กรุณากรอก{field_label}')
        return ''
    if len(digits) != 13:
        raise ValidationError(f'{field_label}ต้องเป็น 13 หลัก ตามกรมสรรพากร (กรอกมา {len(digits)} หลัก)')
    if not _thai_tax_id_checksum_ok(digits):
        raise ValidationError(f'{field_label}ไม่ผ่านการตรวจสอบเลขตรวจสอบ (checksum) ของกรมสรรพากร')
    return digits


def soft_validate_thai_tax_id(value: str) -> tuple[str, str]:
    """
    Soft validation for UI: returns (digits, error_message).
    Empty is allowed; invalid length/checksum returns error string.
    """
    digits = digits_only(value)
    if not digits:
        return '', ''
    try:
        return validate_thai_tax_id(digits), ''
    except ValidationError as exc:
        return digits, '; '.join(exc.messages)


def _thai_tax_id_checksum_ok(digits: str) -> bool:
    if len(digits) != 13 or not digits.isdigit():
        return False
    total = 0
    for i in range(12):
        total += int(digits[i]) * (13 - i)
    check = (11 - (total % 11)) % 10
    return check == int(digits[12])


def build_goods_materials_report(tenant, month_value=None):
    """
    รายงานสินค้าและวัตถุดิบตามแนวทางประกาศฯ ฉบับที่ 89 ข้อ 3/9
    — ยอดยกมา / รับเข้า / จ่ายออก / คงเหลือ ตามช่วงเดือน
    """
    from datetime import date, timedelta

    from django.db.models import Sum

    from .models import Product, StockMove

    if month_value:
        year_s, month_s = str(month_value).split('-')[:2]
        year, month = int(year_s), int(month_s)
    else:
        today = date.today()
        year, month = today.year, today.month
    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)

    products = list(
        Product.objects.filter(tenant=tenant, product_type='product').order_by('code')
    )
    rows = []
    for product in products:
        before_qs = StockMove.objects.filter(tenant=tenant, product=product, sdate__lt=start_date)
        period_qs = StockMove.objects.filter(
            tenant=tenant, product=product, sdate__gte=start_date, sdate__lt=end_date,
        )

        def _signed_qty(qs):
            total = Decimal('0.00')
            for move in qs.only('move_type', 'qty'):
                qty = move.qty or Decimal('0.00')
                if move.move_type == 'in':
                    total += qty
                elif move.move_type == 'out':
                    total -= qty
                elif move.move_type == 'adjust':
                    total += qty
            return total

        opening_qty = _signed_qty(before_qs)
        qty_in = period_qs.filter(move_type='in').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty_out = period_qs.filter(move_type='out').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty_adjust = period_qs.filter(move_type='adjust').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        closing_qty = opening_qty + qty_in - qty_out + qty_adjust

        value_in = period_qs.filter(move_type='in').aggregate(s=Sum('cost'))['s'] or Decimal('0.00')
        value_out = period_qs.filter(move_type='out').aggregate(s=Sum('cost'))['s'] or Decimal('0.00')
        unit_cost = product.cost or Decimal('0.00')
        opening_value = (opening_qty * unit_cost).quantize(Decimal('0.01'))
        closing_value = (closing_qty * unit_cost).quantize(Decimal('0.01'))

        if opening_qty == 0 and qty_in == 0 and qty_out == 0 and qty_adjust == 0 and (product.qty or Decimal('0')) == 0:
            continue
        rows.append({
            'product': product,
            'code': product.code,
            'name': product.name,
            'unit': product.unit or '',
            'opening_qty': opening_qty,
            'qty_in': qty_in,
            'qty_out': qty_out,
            'qty_adjust': qty_adjust,
            'closing_qty': closing_qty,
            'opening_value': opening_value,
            'value_in': value_in,
            'value_out': value_out,
            'closing_value': closing_value,
        })

    return {
        'goods_month_value': f'{year:04d}-{month:02d}',
        'goods_month_label': start_date.strftime('%m/%Y'),
        'goods_period_start': start_date,
        'goods_period_end': end_date - timedelta(days=1),
        'goods_materials_rows': rows,
    }
