from calendar import monthrange
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.db.models import Sum

from .models import (
    Account,
    CompanySetting,
    JobCost,
    JobOrder,
    JobOrderEmployee,
    Journal,
    JournalLine,
    OverheadAllocationLine,
    OverheadAllocationRun,
    OverheadPool,
    Purchase,
    StockMove,
)
from .services import (
    post_journal,
    resolve_cogs_account,
    resolve_inventory_account,
    resolve_labor_expense_account,
)


def job_costing_links_gl(tenant):
    settings = CompanySetting.objects.filter(tenant=tenant).first()
    return bool(settings and settings.job_costing_link_gl)


def get_open_job_orders(tenant):
    return JobOrder.objects.filter(
        tenant=tenant,
        status__in=['open', 'in_progress'],
    ).order_by('job_no')


def record_job_cost(
    tenant,
    job_order,
    cost_type,
    cdate,
    amount,
    description='',
    ref_type='',
    ref_id='',
    journal=None,
    employee=None,
):
    amount = Decimal(str(amount or 0)).quantize(Decimal('0.01'))
    if amount <= 0:
        return None
    return JobCost.objects.create(
        tenant=tenant,
        job_order=job_order,
        employee=employee,
        cost_type=cost_type,
        cdate=cdate,
        description=description,
        amount=amount,
        ref_type=ref_type,
        ref_id=ref_id,
        journal=journal,
    )


def employee_hourly_rate(employee):
    salary = employee.salary or Decimal('0.00')
    if employee.employment_type == 'daily':
        return (salary / Decimal('8')).quantize(Decimal('0.01'))
    return (salary / Decimal('176')).quantize(Decimal('0.01'))


def assign_job_employees(tenant, job_order, employee_rows):
    existing = {
        row.employee_id: row
        for row in job_order.employee_assignments.all()
    }
    job_order.employee_assignments.all().delete()
    for row in employee_rows:
        employee = row['employee']
        previous = existing.get(employee.id)
        labor_rate = row.get('labor_rate')
        if labor_rate is None or labor_rate <= 0:
            labor_rate = employee_hourly_rate(employee)
        JobOrderEmployee.objects.create(
            tenant=tenant,
            job_order=job_order,
            employee=employee,
            labor_rate=Decimal(str(labor_rate)).quantize(Decimal('0.01')),
            planned_hours=Decimal(str(row.get('planned_hours') or 0)).quantize(Decimal('0.01')),
            actual_hours=previous.actual_hours if previous else Decimal('0.00'),
        )


def record_employee_labor_hours(tenant, job_order, employee, hours, cdate):
    hours = Decimal(str(hours or 0))
    if hours <= 0:
        raise ValueError('ชั่วโมงทำงานต้องมากกว่า 0')
    assignment = JobOrderEmployee.objects.filter(job_order=job_order, employee=employee, tenant=tenant).first()
    if assignment is None:
        raise ValueError('พนักงานนี้ไม่ได้อยู่ในรายชื่องาน — กรุณาเพิ่มในใบสั่งงานก่อน')
    amount = (hours * assignment.labor_rate).quantize(Decimal('0.01'))
    assignment.actual_hours += hours
    assignment.save(update_fields=['actual_hours'])
    journal = None
    if job_costing_links_gl(tenant):
        journal = post_journal(
            cdate,
            f'ค่าแรงงาน: {job_order.job_no} — {employee.name}',
            [
                (resolve_cogs_account(tenant), '', amount, Decimal('0.00'), job_order.id),
                (resolve_labor_expense_account(tenant), '', Decimal('0.00'), amount),
            ],
            'job_labor',
            job_order.job_no,
            tenant=tenant,
        )
    return record_job_cost(
        tenant,
        job_order,
        'labor',
        cdate,
        amount,
        description=f'{employee.name} {hours} ชม. @ {assignment.labor_rate}/ชม.',
        ref_type='labor_hours',
        ref_id=employee.emp_no,
        employee=employee,
        journal=journal,
    )


@transaction.atomic
def delete_job_cost(tenant, cost):
    job_order = cost.job_order
    ref_type = cost.ref_type
    journal = cost.journal

    if ref_type == 'job_issue':
        candidates = StockMove.objects.filter(
            tenant=tenant,
            ref_type='job_issue',
            ref_id=job_order.job_no,
            sdate=cost.cdate,
        ).select_related('product')
        matched_move = None
        for move in candidates:
            move_total = (move.qty * (move.cost or Decimal('0.00'))).quantize(Decimal('0.01'))
            if move_total != cost.amount:
                continue
            if cost.description and not cost.description.startswith(move.product.name):
                continue
            matched_move = move
            break
        if matched_move is None:
            for move in candidates:
                move_total = (move.qty * (move.cost or Decimal('0.00'))).quantize(Decimal('0.01'))
                if move_total == cost.amount:
                    matched_move = move
                    break
        if matched_move:
            from .warehouse_stock import reverse_stock_move
            reverse_stock_move(matched_move)

    elif ref_type == 'labor_hours' and cost.employee_id:
        assignment = JobOrderEmployee.objects.filter(
            job_order=job_order,
            employee_id=cost.employee_id,
            tenant=tenant,
        ).first()
        if assignment and assignment.labor_rate > 0:
            hours = (cost.amount / assignment.labor_rate).quantize(Decimal('0.01'))
            assignment.actual_hours = max(
                Decimal('0.00'),
                (assignment.actual_hours - hours).quantize(Decimal('0.01')),
            )
            assignment.save(update_fields=['actual_hours'])

    OverheadAllocationLine.objects.filter(job_cost=cost).delete()
    cost.delete()

    if journal and ref_type not in ('purchase', 'overhead_allocation'):
        if not JobCost.objects.filter(journal_id=journal.id).exists():
            Journal.objects.filter(pk=journal.id, tenant=tenant).delete()


def issue_material_to_job(tenant, job_order, product, qty, cdate, note='', warehouse=None):
    from .warehouse_stock import record_stock_move

    qty = Decimal(str(qty or 0))
    if qty <= 0:
        raise ValueError('จำนวนต้องมากกว่า 0')
    unit_cost = product.cost or Decimal('0.00')
    total_cost = (unit_cost * qty).quantize(Decimal('0.01'))
    record_stock_move(
        tenant,
        product,
        move_type='out',
        qty=qty,
        sdate=cdate,
        cost=unit_cost,
        ref_type='job_issue',
        ref_id=job_order.job_no,
        note=note or f'เบิกวัตถุดิบให้งาน {job_order.job_no}',
        warehouse=warehouse,
    )
    journal = None
    if job_costing_links_gl(tenant):
        journal = post_journal(
            cdate,
            f'เบิกวัตถุดิบ: {job_order.job_no} — {product.name}',
            [
                (resolve_cogs_account(tenant), '', total_cost, Decimal('0.00'), job_order.id),
                (resolve_inventory_account(tenant), '', Decimal('0.00'), total_cost, job_order.id),
            ],
            'job_material',
            job_order.job_no,
            tenant=tenant,
        )
    return record_job_cost(
        tenant,
        job_order,
        'material',
        cdate,
        total_cost,
        description=f'{product.name} x {qty} {product.unit}',
        ref_type='job_issue',
        ref_id=job_order.job_no,
        journal=journal,
    )


def receive_stock(tenant, product, qty, cdate, cost=None, note='', update_product_cost=True, warehouse=None):
    """Standalone stock receive (Stock In). Returns the StockMove (no GL)."""
    from .warehouse_stock import record_stock_move

    return record_stock_move(
        tenant,
        product,
        move_type='in',
        qty=qty,
        sdate=cdate,
        cost=cost,
        ref_type='stock_receive',
        note=note or f'รับสินค้า: {product.code}',
        warehouse=warehouse,
        update_product_cost=update_product_cost,
    )


def issue_stock(tenant, product, qty, cdate, note='', job_order=None, warehouse=None):
    """Standalone stock issue (Stock Out). Link to Job Order when provided.

    When job_order is set, delegates to issue_material_to_job (stock + JobCost + optional GL).
    Otherwise returns a StockMove with ref_type='stock_issue' (caller may post GL).
    """
    from .warehouse_stock import record_stock_move

    if job_order is not None:
        return issue_material_to_job(
            tenant, job_order, product, qty, cdate, note=note, warehouse=warehouse,
        )
    return record_stock_move(
        tenant,
        product,
        move_type='out',
        qty=qty,
        sdate=cdate,
        cost=product.cost or Decimal('0.00'),
        ref_type='stock_issue',
        note=note or f'เบิกสินค้า: {product.code}',
        warehouse=warehouse,
    )


def record_purchase_job_costs(tenant, purchase, job_order, product_subtotal, service_subtotal, pdate):
    if not job_order:
        return
    supplier_name = ''
    if getattr(purchase, 'supplier_id', None):
        supplier_name = getattr(purchase.supplier, 'name', '') or ''
    supplier_suffix = f' — {supplier_name}' if supplier_name else ''
    if product_subtotal > 0:
        record_job_cost(
            tenant,
            job_order,
            'material',
            pdate,
            product_subtotal,
            description=f'ซื้อวัตถุดิบ: {purchase.pur_no}{supplier_suffix}',
            ref_type='purchase',
            ref_id=purchase.pur_no,
            journal=purchase.journal,
        )
    if service_subtotal > 0:
        record_job_cost(
            tenant,
            job_order,
            'other',
            pdate,
            service_subtotal,
            description=f'ซื้อบริการ: {purchase.pur_no}{supplier_suffix}',
            ref_type='purchase',
            ref_id=purchase.pur_no,
            journal=purchase.journal,
        )


def clear_purchase_job_costs(tenant, purchase):
    """Remove JobCost rows tied to a purchase document."""
    if not purchase or not purchase.pur_no:
        return 0
    deleted, _ = JobCost.objects.filter(
        tenant=tenant,
        ref_type='purchase',
        ref_id=purchase.pur_no,
    ).delete()
    return deleted


def sync_purchase_job_costs(tenant, purchase):
    """Keep JobCost rows aligned with Purchase.job_order (idempotent)."""
    clear_purchase_job_costs(tenant, purchase)
    if not purchase or not purchase.job_order_id:
        return
    if getattr(purchase, 'status', '') == 'voided':
        return
    job_order = purchase.job_order
    if not job_order:
        job_order = JobOrder.objects.filter(pk=purchase.job_order_id, tenant=tenant).first()
    if not job_order:
        return
    from .views import _purchase_amounts
    product_subtotal, service_subtotal = _purchase_amounts(purchase)
    cdate = purchase.pdate
    record_purchase_job_costs(
        tenant, purchase, job_order,
        product_subtotal, service_subtotal, cdate,
    )


def payment_voucher_job_cost_amount(voucher):
    """ยอดต้นทุนเข้างานจากใบสำคัญจ่าย (ใช้มูลค่าก่อน VAT ถ้ามี)"""
    from decimal import Decimal
    sub = Decimal(str(getattr(voucher, 'subtotal', 0) or 0)).quantize(Decimal('0.01'))
    if sub > 0:
        return sub
    return Decimal(str(getattr(voucher, 'total_amount', 0) or 0)).quantize(Decimal('0.01'))


def clear_payment_voucher_job_costs(tenant, voucher):
    """ลบต้นทุนงานที่ผูกกับใบสำคัญจ่ายนี้"""
    if not voucher or not voucher.voucher_no:
        return 0
    from .models import JobCost
    deleted, _ = JobCost.objects.filter(
        tenant=tenant,
        ref_type='payment_voucher',
        ref_id=voucher.voucher_no,
    ).delete()
    return deleted


def sync_payment_voucher_job_cost(tenant, voucher, journal=None):
    """
    บันทึก/อัปเดตต้นทุนเข้าใบสั่งงานจากใบสำคัญจ่าย (ค่าใช้จ่าย)
    — เหมือนใบซื้อที่เลือกงานแล้วบันทึก JobCost
    กรณีจ่ายเจ้าหนี้ (ap) ไม่บันทึกซ้ำ เพราะต้นทุนถูกบันทึกตอนใบซื้อแล้ว
    """
    if not voucher:
        return None
    # เคลียร์ของเดิมก่อน แล้วสร้างใหม่ตามสถานะปัจจุบัน
    clear_payment_voucher_job_costs(tenant, voucher)

    if voucher.status == 'void':
        return None
    if voucher.kind != 'expense':
        return None
    job_order = getattr(voucher, 'job_order', None)
    if not job_order:
        return None

    amount = payment_voucher_job_cost_amount(voucher)
    if amount <= 0:
        return None

    payee = (voucher.payee_name or '').strip()
    if not payee and getattr(voucher, 'supplier_id', None):
        payee = getattr(voucher.supplier, 'name', '') or ''
    payee_suffix = f' — {payee}' if payee else ''
    desc = (voucher.description or 'ค่าใช้จ่าย').strip()
    description = f'ใบสำคัญจ่าย {voucher.voucher_no}: {desc}{payee_suffix}'[:255]

    if journal is None:
        # ใช้ journal จากรายการจ่ายล่าสุด (ถ้ามี)
        last_pay = (
            voucher.settlements.filter(is_void=False, journal__isnull=False)
            .order_by('-pdate', '-id')
            .select_related('journal')
            .first()
        )
        if last_pay:
            journal = last_pay.journal

    return record_job_cost(
        tenant,
        job_order,
        'other',
        voucher.vdate,
        amount,
        description=description,
        ref_type='payment_voucher',
        ref_id=voucher.voucher_no,
        journal=journal,
    )


def attach_payment_voucher_journal_to_job_cost(tenant, voucher, journal):
    """ผูก journal จากรายการจ่ายเข้า JobCost ของใบสำคัญ (ถ้ามี)"""
    if not voucher or not journal:
        return
    from .models import JobCost
    JobCost.objects.filter(
        tenant=tenant,
        ref_type='payment_voucher',
        ref_id=voucher.voucher_no,
        journal__isnull=True,
    ).update(journal=journal)


def attach_purchase_suppliers_to_costs(tenant, costs):
    """Annotate JobCost rows with supplier_name when linked to a purchase or payment voucher."""
    cost_list = list(costs)
    pur_nos = {c.ref_id for c in cost_list if c.ref_type == 'purchase' and c.ref_id}
    pv_nos = {c.ref_id for c in cost_list if c.ref_type == 'payment_voucher' and c.ref_id}
    supplier_by_pur = {}
    supplier_by_pv = {}
    if pur_nos:
        for pur_no, name in (
            Purchase.objects.filter(tenant=tenant, pur_no__in=pur_nos)
            .values_list('pur_no', 'supplier__name')
        ):
            supplier_by_pur[pur_no] = name or ''
    if pv_nos:
        from .models import PaymentVoucher
        for vno, payee, sname in (
            PaymentVoucher.objects.filter(tenant=tenant, voucher_no__in=pv_nos)
            .values_list('voucher_no', 'payee_name', 'supplier__name')
        ):
            supplier_by_pv[vno] = (payee or sname or '')
    for cost in cost_list:
        if cost.ref_type == 'purchase' and cost.ref_id:
            cost.supplier_name = supplier_by_pur.get(cost.ref_id, '')
        elif cost.ref_type == 'payment_voucher' and cost.ref_id:
            cost.supplier_name = supplier_by_pv.get(cost.ref_id, '')
        else:
            cost.supplier_name = ''
    return cost_list


def record_labor_job_cost(tenant, job_order, cdate, amount, description='', ref_type='', ref_id='', journal=None):
    if not job_order:
        return None
    amount = Decimal(str(amount or 0)).quantize(Decimal('0.01'))
    if amount <= 0:
        return None
    if journal is None and job_costing_links_gl(tenant):
        journal = post_journal(
            cdate,
            description or f'ค่าแรงงาน: {job_order.job_no}',
            [
                (resolve_cogs_account(tenant), description or '', amount, Decimal('0.00'), job_order.id),
                (resolve_labor_expense_account(tenant), description or '', Decimal('0.00'), amount),
            ],
            ref_type or 'job_labor',
            ref_id or job_order.job_no,
            tenant=tenant,
        )
    return record_job_cost(
        tenant,
        job_order,
        'labor',
        cdate,
        amount,
        description=description,
        ref_type=ref_type,
        ref_id=ref_id,
        journal=journal,
    )


def _period_date_range(year, month):
    last_day = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _account_period_debits(tenant, account_codes, start_date, end_date):
    if not account_codes:
        return Decimal('0.00')
    totals = JournalLine.objects.filter(
        journal__tenant=tenant,
        journal__is_posted=True,
        journal__jdate__gte=start_date,
        journal__jdate__lte=end_date,
        account__code__in=account_codes,
    ).aggregate(total=Sum('debit'))
    return totals['total'] or Decimal('0.00')


def _job_allocation_base(job_order, allocation_base, start_date, end_date):
    costs = job_order.costs.filter(cdate__gte=start_date, cdate__lte=end_date)
    if allocation_base == 'direct_material':
        return costs.filter(cost_type='material').aggregate(t=Sum('amount'))['t'] or Decimal('0.00')
    if allocation_base == 'direct_labor':
        return costs.filter(cost_type='labor').aggregate(t=Sum('amount'))['t'] or Decimal('0.00')
    return Decimal('1.00')


def preview_overhead_allocation(tenant, pool, year, month, job_statuses=None):
    start_date, end_date = _period_date_range(year, month)
    account_codes = list(pool.accounts.values_list('account__code', flat=True))
    pool_total = _account_period_debits(tenant, account_codes, start_date, end_date)
    if job_statuses is None:
        job_statuses = ['open', 'in_progress', 'completed']
    jobs = list(JobOrder.objects.filter(tenant=tenant, status__in=job_statuses))
    lines = []
    total_base = Decimal('0.00')
    for job in jobs:
        if pool.allocation_base == 'equal':
            base = Decimal('1.00')
        else:
            base = _job_allocation_base(job, pool.allocation_base, start_date, end_date)
        lines.append({'job': job, 'base_amount': base})
        total_base += base
    preview_lines = []
    allocated_total = Decimal('0.00')
    for index, row in enumerate(lines):
        job = row['job']
        base = row['base_amount']
        if pool_total <= 0 or total_base <= 0:
            amount = Decimal('0.00')
            rate = Decimal('0.0000')
        elif pool.allocation_base == 'equal':
            rate = (Decimal('1.00') / Decimal(len(lines))).quantize(Decimal('0.0001'))
            amount = (pool_total * rate).quantize(Decimal('0.01'))
        else:
            rate = (base / total_base).quantize(Decimal('0.0001'))
            amount = (pool_total * rate).quantize(Decimal('0.01'))
        if index == len(lines) - 1 and pool_total > 0:
            amount = (pool_total - allocated_total).quantize(Decimal('0.01'))
        allocated_total += amount
        preview_lines.append({
            'job_order': job,
            'base_amount': base,
            'allocation_rate': rate,
            'amount': amount,
        })
    return {
        'pool_total': pool_total,
        'start_date': start_date,
        'end_date': end_date,
        'lines': preview_lines,
        'account_codes': account_codes,
    }


@transaction.atomic
def run_overhead_allocation(tenant, pool, year, month, allocation_date, note='', post_gl=None):
    if post_gl is None:
        post_gl = job_costing_links_gl(tenant)
    if OverheadAllocationRun.objects.filter(
        tenant=tenant, pool=pool, period_year=year, period_month=month,
    ).exists():
        raise ValueError(f'จัดสรรค่าใช้จ่ายทางอ้อมของ {pool.name} ในเดือน {month}/{year} แล้ว')
    preview = preview_overhead_allocation(tenant, pool, year, month)
    if preview['pool_total'] <= 0:
        raise ValueError('ไม่มียอดค่าใช้จ่ายทางอ้อมในบัญชีที่เลือกสำหรับงวดนี้')
    allocatable = [line for line in preview['lines'] if line['amount'] > 0]
    if not allocatable:
        raise ValueError('ไม่มีงานที่สามารถจัดสรรค่าใช้จ่ายได้')
    journal = None
    if post_gl:
        cogs_code = resolve_cogs_account(tenant)
        journal_lines = []
        for line in allocatable:
            journal_lines.append((
                cogs_code,
                f'OH {pool.code} → {line["job_order"].job_no}',
                line['amount'],
                Decimal('0.00'),
                line['job_order'].id,
            ))
        remaining = preview['pool_total']
        for account_code in preview['account_codes']:
            if remaining <= 0:
                break
            account_total = _account_period_debits(tenant, [account_code], preview['start_date'], preview['end_date'])
            if account_total <= 0:
                continue
            credit_amount = min(account_total, remaining)
            journal_lines.append((account_code, f'จัดสรร OH {pool.code} {month}/{year}', Decimal('0.00'), credit_amount))
            remaining -= credit_amount
        journal = post_journal(
            allocation_date,
            f'จัดสรรค่าใช้จ่ายทางอ้อม: {pool.name} ({month}/{year})',
            journal_lines,
            'overhead_allocation',
            f'{pool.code}-{year}{month:02d}',
            tenant=tenant,
        )
    run = OverheadAllocationRun.objects.create(
        tenant=tenant,
        pool=pool,
        period_month=month,
        period_year=year,
        allocation_date=allocation_date,
        total_amount=preview['pool_total'],
        note=note,
        journal=journal,
    )
    for line in allocatable:
        job_cost = record_job_cost(
            tenant,
            line['job_order'],
            'overhead',
            allocation_date,
            line['amount'],
            description=f'จัดสรร {pool.name} ({month}/{year})',
            ref_type='overhead_allocation',
            ref_id=f'{pool.code}-{year}{month:02d}',
            journal=journal,
        )
        OverheadAllocationLine.objects.create(
            run=run,
            job_order=line['job_order'],
            base_amount=line['base_amount'],
            allocation_rate=line['allocation_rate'],
            amount=line['amount'],
            job_cost=job_cost,
        )
    return run


def get_job_overhead_allocation_line(tenant, job_order, pool, year, month):
    preview = preview_overhead_allocation(tenant, pool, year, month)
    for line in preview['lines']:
        if line['job_order'].id == job_order.id:
            return line, preview
    return None, preview


@transaction.atomic
def record_job_overhead_from_pool(tenant, job_order, pool, year, month, allocation_date, note=''):
    ref_id = f'{pool.code}-{year}{month:02d}'
    if job_order.costs.filter(cost_type='overhead', ref_type='job_overhead', ref_id=ref_id).exists():
        raise ValueError(f'บันทึกค่าโสหุ้ย {pool.name} งวด {month}/{year} สำหรับงานนี้แล้ว')
    line, preview = get_job_overhead_allocation_line(tenant, job_order, pool, year, month)
    if line is None or line['amount'] <= 0:
        raise ValueError('ไม่มียอดค่าโสหุ้ยที่คำนวณได้สำหรับงานนี้ในงวดที่เลือก')
    amount = line['amount']
    journal = None
    if job_costing_links_gl(tenant):
        cogs_code = resolve_cogs_account(tenant)
        journal_lines = [(
            cogs_code,
            f'OH {pool.code} → {job_order.job_no}',
            amount,
            Decimal('0.00'),
            job_order.id,
        )]
        if preview['pool_total'] > 0:
            remaining = amount
            for account_code in preview['account_codes']:
                if remaining <= 0:
                    break
                account_total = _account_period_debits(
                    tenant, [account_code], preview['start_date'], preview['end_date'],
                )
                if account_total <= 0:
                    continue
                credit = min(
                    (account_total * amount / preview['pool_total']).quantize(Decimal('0.01')),
                    remaining,
                )
                if credit > 0:
                    journal_lines.append((
                        account_code,
                        f'OH {pool.code} → {job_order.job_no}',
                        Decimal('0.00'),
                        credit,
                    ))
                    remaining -= credit
            if remaining > 0 and preview['account_codes']:
                journal_lines.append((
                    preview['account_codes'][0],
                    f'OH {pool.code} → {job_order.job_no}',
                    Decimal('0.00'),
                    remaining,
                ))
        journal = post_journal(
            allocation_date,
            note or f'ค่าโสหุ้ย {pool.name} → {job_order.job_no} ({month}/{year})',
            journal_lines,
            'job_overhead',
            ref_id,
            tenant=tenant,
        )
    return record_job_cost(
        tenant,
        job_order,
        'overhead',
        allocation_date,
        amount,
        description=f'จัดสรร {pool.name} ({month}/{year}) — {pool.get_allocation_base_display()}',
        ref_type='job_overhead',
        ref_id=ref_id,
        journal=journal,
    )


def _filtered_cost_total(job, cost_type, start_date=None, end_date=None):
    qs = job.costs.filter(cost_type=cost_type)
    if start_date:
        qs = qs.filter(cdate__gte=start_date)
    if end_date:
        qs = qs.filter(cdate__lte=end_date)
    return qs.aggregate(t=Sum('amount'))['t'] or Decimal('0.00')


def _filtered_revenue_total(job, start_date=None, end_date=None):
    qs = job.invoices.all()
    if start_date:
        qs = qs.filter(idate__gte=start_date)
    if end_date:
        qs = qs.filter(idate__lte=end_date)
    return qs.aggregate(t=Sum('total'))['t'] or Decimal('0.00')


def _job_display_revenue(job, start_date=None, end_date=None):
    """Invoice totals when linked; otherwise estimated revenue (budget_amount)."""
    if job.invoices.exists():
        return _filtered_revenue_total(job, start_date, end_date), False
    return job.budget_amount or Decimal('0.00'), True


def build_job_profitability_report(tenant, fiscal_year=None, start_date=None, end_date=None):
    jobs = JobOrder.objects.filter(tenant=tenant).prefetch_related('costs', 'invoices')
    if fiscal_year and not start_date and not end_date:
        jobs = jobs.filter(start_date__gte=fiscal_year.start_date, start_date__lte=fiscal_year.end_date)
    rows = []
    for job in jobs.order_by('-start_date', '-id'):
        material = _filtered_cost_total(job, 'material', start_date, end_date)
        labor = _filtered_cost_total(job, 'labor', start_date, end_date)
        overhead = _filtered_cost_total(job, 'overhead', start_date, end_date)
        other = _filtered_cost_total(job, 'other', start_date, end_date)
        total_cost = material + labor + overhead + other
        revenue, revenue_is_estimated = _job_display_revenue(job, start_date, end_date)
        profit = revenue - total_cost
        if start_date or end_date:
            if total_cost <= 0 and revenue <= 0:
                continue
        rows.append({
            'job': job,
            'material': material,
            'labor': labor,
            'overhead': overhead,
            'other': other,
            'total_cost': total_cost,
            'revenue': revenue,
            'revenue_is_estimated': revenue_is_estimated,
            'revenue_label': 'ประมาณการรายได้' if revenue_is_estimated else 'รายได้',
            'profit': profit,
            'margin_pct': (
                (profit / revenue * Decimal('100')).quantize(Decimal('0.01'))
                if revenue > 0 else Decimal('0.00')
            ),
        })
    return rows


def build_job_cost_detail_report(tenant, start_date=None, end_date=None, job_id=None):
    qs = JobCost.objects.filter(tenant=tenant).select_related('job_order', 'employee', 'journal')
    if start_date:
        qs = qs.filter(cdate__gte=start_date)
    if end_date:
        qs = qs.filter(cdate__lte=end_date)
    if job_id:
        qs = qs.filter(job_order_id=job_id)
    costs = attach_purchase_suppliers_to_costs(tenant, qs.order_by('cdate', 'job_order__job_no', 'id'))
    rows = []
    for cost in costs:
        rows.append({
            'cost': cost,
            'job': cost.job_order,
            'posted_gl': cost.journal_id is not None,
            'supplier_name': getattr(cost, 'supplier_name', '') or '',
        })
    return rows


def seed_default_overhead_pool(tenant):
    if OverheadPool.objects.filter(tenant=tenant).exists():
        return
    pool = OverheadPool.objects.create(
        tenant=tenant,
        code='OH01',
        name='ค่าโสหุ้ย',
        allocation_base='direct_labor',
    )
    for code in ['6002', '6003', '6004', '6008']:
        account = Account.objects.filter(tenant=tenant, code=code, is_active=True).first()
        if account:
            pool.accounts.create(account=account)
