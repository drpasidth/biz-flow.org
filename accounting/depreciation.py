"""บันทึกค่าเสื่อมราคาประจำเดือน (Fixed-asset depreciation journals)."""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum

from .models import Account, DepreciationRun, DepreciationRunLine, FixedAsset
from .services import post_journal


def resolve_depreciation_accounts(tenant):
    """หาบัญชีค่าเสื่อมราคา (expense) และค่าเสื่อมราคาสะสม (contra-asset)."""
    expense = (
        Account.objects.filter(tenant=tenant, is_active=True, type='expense')
        .filter(Q(code='6004') | Q(name__icontains='ค่าเสื่อมราคา'))
        .exclude(name__icontains='สะสม')
        .order_by('code')
        .first()
    )
    if expense is None:
        expense = (
            Account.objects.filter(tenant=tenant, is_active=True, type='expense')
            .filter(name__icontains='ค่าเสื่อม')
            .exclude(name__icontains='สะสม')
            .order_by('code')
            .first()
        )
    accum = (
        Account.objects.filter(tenant=tenant, is_active=True)
        .filter(Q(code='1502') | Q(name__icontains='ค่าเสื่อมราคาสะสม'))
        .order_by('code')
        .first()
    )
    if accum is None:
        accum = (
            Account.objects.filter(tenant=tenant, is_active=True)
            .filter(name__icontains='สะสม')
            .filter(name__icontains='ค่าเสื่อม')
            .order_by('code')
            .first()
        )
    return expense, accum


def _period_end(year: int, month: int) -> date:
    return date(year, month, monthrange(year, month)[1])


def _asset_period_index(asset: FixedAsset, year: int, month: int) -> int:
    """1 = เดือนซื้อ, 2 = เดือนถัดไป, ... คืน 0 ถ้ายังไม่ถึงเดือนซื้อ."""
    idx = (year - asset.purchase_date.year) * 12 + (month - asset.purchase_date.month) + 1
    return idx


def _posted_amount_for_asset(asset: FixedAsset) -> Decimal:
    total = (
        DepreciationRunLine.objects.filter(
            asset=asset,
            run__tenant=asset.tenant,
            run__status='posted',
        ).aggregate(s=Sum('amount'))['s']
    )
    return (total or Decimal('0.00')).quantize(Decimal('0.01'))


def preview_monthly_depreciation(tenant, year: int, month: int):
    """คำนวณรายการค่าเสื่อมที่ควรลงบัญชีสำหรับงวด (ยังไม่บันทึก)."""
    expense, accum = resolve_depreciation_accounts(tenant)
    existing = DepreciationRun.objects.filter(
        tenant=tenant, period_year=year, period_month=month, status='posted',
    ).select_related('journal').first()

    assets = list(
        FixedAsset.objects.filter(tenant=tenant, is_active=True)
        .order_by('asset_code')
    )
    lines = []
    total = Decimal('0.00')
    max_life_months_cache = {}

    for asset in assets:
        period_idx = _asset_period_index(asset, year, month)
        life_months = int(asset.useful_life_years or 0) * 12
        max_life_months_cache[asset.id] = life_months
        if period_idx < 1 or (life_months and period_idx > life_months):
            continue
        if asset.monthly_depreciation <= 0:
            continue
        posted = _posted_amount_for_asset(asset)
        remaining = max(asset.depreciable_amount - posted, Decimal('0.00'))
        if remaining <= 0:
            continue
        amount = min(asset.monthly_depreciation, remaining).quantize(Decimal('0.01'))
        if amount <= 0:
            continue
        book_after = max(
            asset.purchase_price - posted - amount,
            asset.salvage_value,
        ).quantize(Decimal('0.01'))
        lines.append({
            'asset': asset,
            'amount': amount,
            'posted_before': posted,
            'remaining_before': remaining,
            'book_value_after': book_after,
            'period_index': period_idx,
            'life_months': life_months,
        })
        total += amount

    return {
        'year': year,
        'month': month,
        'jdate': _period_end(year, month),
        'expense_account': expense,
        'accum_account': accum,
        'existing_run': existing,
        'lines': lines,
        'total_amount': total.quantize(Decimal('0.01')),
        'asset_count': len(lines),
        'can_post': (
            existing is None
            and total > 0
            and expense is not None
            and accum is not None
        ),
        'blocking_reason': (
            'บันทึกงวดนี้แล้ว' if existing
            else 'ไม่พบบัญชีค่าเสื่อมราคา / ค่าเสื่อมราคาสะสม ในผังบัญชี'
            if not expense or not accum
            else 'ไม่มีสินทรัพย์ที่ต้องตัดค่าเสื่อมในงวดนี้' if total <= 0
            else ''
        ),
    }


@transaction.atomic
def post_monthly_depreciation(tenant, year: int, month: int, *, jdate=None, note='', user=None):
    """สร้าง DepreciationRun + Journal (Dr ค่าเสื่อม / Cr ค่าเสื่อมสะสม)."""
    preview = preview_monthly_depreciation(tenant, year, month)
    if preview['existing_run']:
        raise ValueError(f'บันทึกค่าเสื่อมงวด {month:02d}/{year} แล้ว')
    if not preview['expense_account'] or not preview['accum_account']:
        raise ValueError(
            'ไม่พบบัญชีค่าเสื่อมราคา (เช่น 6004) หรือค่าเสื่อมราคาสะสม (เช่น 1502) ในผังบัญชี'
        )
    if not preview['lines']:
        raise ValueError('ไม่มีสินทรัพย์ที่ต้องตัดค่าเสื่อมในงวดนี้')

    jdate = jdate or preview['jdate']
    expense = preview['expense_account']
    accum = preview['accum_account']
    ref_id = f'{year:04d}-{month:02d}'

    journal_lines = []
    for row in preview['lines']:
        asset = row['asset']
        desc = f'ค่าเสื่อม {asset.asset_code} {asset.name}'[:255]
        amt = row['amount']
        journal_lines.append((expense.code, desc, amt, Decimal('0.00')))
        journal_lines.append((accum.code, desc, Decimal('0.00'), amt))

    journal = post_journal(
        jdate,
        f'ค่าเสื่อมราคา ประจำเดือน {month:02d}/{year}',
        journal_lines,
        ref_type='depreciation',
        ref_id=ref_id,
        tenant=tenant,
        user=user,
    )

    run = DepreciationRun.objects.create(
        tenant=tenant,
        period_year=year,
        period_month=month,
        jdate=jdate,
        status='posted',
        total_amount=preview['total_amount'],
        expense_account=expense,
        accum_account=accum,
        journal=journal,
        note=(note or '').strip(),
        created_by=user if getattr(user, 'is_authenticated', False) else None,
    )
    DepreciationRunLine.objects.bulk_create([
        DepreciationRunLine(
            run=run,
            asset=row['asset'],
            amount=row['amount'],
            book_value_after=row['book_value_after'],
        )
        for row in preview['lines']
    ])
    return run, preview
