from datetime import date
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render

from .cost_accounting import (
    assign_job_employees,
    attach_purchase_suppliers_to_costs,
    build_job_cost_detail_report,
    build_job_profitability_report,
    delete_job_cost,
    employee_hourly_rate,
    get_open_job_orders,
    issue_material_to_job,
    job_costing_links_gl,
    preview_overhead_allocation,
    record_employee_labor_hours,
    record_job_cost,
    record_job_overhead_from_pool,
    record_labor_job_cost,
    record_purchase_job_costs,
    run_overhead_allocation,
    seed_default_overhead_pool,
    get_job_overhead_allocation_line,
)
from .models import (
    Account,
    Customer,
    Employee,
    JobCost,
    JobOrder,
    JobOrderEmployee,
    Journal,
    Invoice,
    OverheadAllocationRun,
    OverheadPool,
    OverheadPoolAccount,
    Product,
    Purchase,
    StockMove,
)
from .exports import export_job_cost_detail_pdf, export_job_cost_summary_pdf
from .services import next_no, thb
from .views import _current_fiscal_year_for_request, _list_date_filter_params, file_response, get_company_setting_safe, get_tenant_queryset, tenant_redirect, tenant_redirect_with_query


def _require_tenant(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return None
    return request.tenant


def _purchase_amounts_for_job(purchase):
    product_subtotal = Decimal('0.00')
    service_subtotal = Decimal('0.00')
    for item in purchase.items.select_related('product'):
        if item.product and item.product.product_type == 'product':
            product_subtotal += item.amount
        else:
            service_subtotal += item.amount
    return product_subtotal, service_subtotal


def _parse_job_employee_rows(request, tenant):
    rows = []
    for employee_id in request.POST.getlist('employee_ids'):
        employee = Employee.objects.filter(pk=employee_id, tenant=tenant, is_active=True).first()
        if not employee:
            continue
        planned_hours = request.POST.get(f'planned_hours_{employee_id}', '0')
        labor_rate = request.POST.get(f'labor_rate_{employee_id}', '')
        rate_value = Decimal(labor_rate or '0')
        rows.append({
            'employee': employee,
            'planned_hours': planned_hours,
            'labor_rate': rate_value if rate_value > 0 else employee_hourly_rate(employee),
        })
    return rows


def _job_orders_redirect(request, extra_query=None):
    stored = request.session.get('job_orders_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:job_orders', params)
    return tenant_redirect(request, 'accounting:job_orders')


def job_orders_view(request):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    seed_default_overhead_pool(tenant)
    if request.method == 'POST' and request.POST.get('action') == 'create_job':
        customer = None
        customer_id = request.POST.get('customer_id')
        if customer_id:
            customer = get_object_or_404(Customer, pk=customer_id, tenant=tenant)
        product = None
        product_id = request.POST.get('product_id')
        if product_id:
            product = get_object_or_404(Product, pk=product_id, tenant=tenant)
        job = JobOrder.objects.create(
            tenant=tenant,
            job_no=next_no('JO', JobOrder, 'job_no', tenant),
            customer=customer,
            product=product,
            description=request.POST.get('description', ''),
            qty_ordered=Decimal(request.POST.get('qty_ordered', '1') or '1'),
            start_date=request.POST.get('start_date') or date.today(),
            due_date=request.POST.get('due_date') or None,
            status=request.POST.get('status', 'open'),
            budget_amount=Decimal(request.POST.get('budget_amount', '0') or '0'),
            note=request.POST.get('note', ''),
        )
        assign_job_employees(tenant, job, _parse_job_employee_rows(request, tenant))
        messages.success(request, 'สร้างใบสั่งงานแล้ว')
        return _job_orders_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'update_status':
        job = get_object_or_404(JobOrder, pk=request.POST.get('job_id'), tenant=tenant)
        job.status = request.POST.get('status', job.status)
        job.save(update_fields=['status'])
        messages.success(request, f'อัปเดตสถานะ {job.job_no} แล้ว')
        return tenant_redirect(request, 'accounting:job_order_detail', job.id)
    filter_params = _list_date_filter_params(request)
    request.session['job_orders_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }
    job_qs = JobOrder.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        job_qs = job_qs.filter(start_date__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        job_qs = job_qs.filter(start_date__lte=filter_params['filter_end'])
    jobs = job_qs.select_related('customer', 'product').prefetch_related(
        'employee_assignments__employee', 'invoices', 'costs',
    ).order_by('-start_date', '-id')
    employees = Employee.objects.filter(tenant=tenant, is_active=True).order_by('emp_no')
    employee_rate_map = {str(emp.id): str(employee_hourly_rate(emp)) for emp in employees}
    return render(request, 'accounting/job_orders.html', {
        'section': 'job_orders',
        'jobs': jobs,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'employees': employees,
        'employee_rate_map': employee_rate_map,
        'today': date.today(),
        'thb': thb,
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    })


@transaction.atomic
def delete_job_order_view(request, job_id):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    job = get_object_or_404(JobOrder, pk=job_id, tenant=tenant)
    if request.method != 'POST':
        return tenant_redirect(request, 'accounting:job_orders')
    if job.invoices.exists() or job.purchases.exists():
        messages.error(
            request,
            f'ไม่สามารถลบ {job.job_no} ได้ — มีใบกำกับขายหรือใบสั่งซื้อเชื่อมอยู่ กรุณาเปลี่ยนสถานะเป็น "ยกเลิก" แทน',
        )
        return tenant_redirect(request, 'accounting:job_order_detail', job.id)
    job_no = job.job_no
    journal_ids = set(
        job.costs.exclude(journal__isnull=True).values_list('journal_id', flat=True)
    )
    moves = list(StockMove.objects.filter(
        tenant=tenant, ref_type='job_issue', ref_id=job_no,
    ).select_related('product', 'warehouse'))
    from .warehouse_stock import reverse_stock_move
    for move in moves:
        reverse_stock_move(move)
    job.delete()
    if journal_ids:
        Journal.objects.filter(pk__in=journal_ids, tenant=tenant).delete()
    messages.success(request, f'ลบใบสั่งงาน {job_no} เรียบร้อยแล้ว')
    return _job_orders_redirect(request)


def job_order_detail_view(request, job_id):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    seed_default_overhead_pool(tenant)
    job = get_object_or_404(
        JobOrder.objects.select_related('customer', 'product').prefetch_related('employee_assignments__employee'),
        pk=job_id, tenant=tenant,
    )
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'issue_material':
            try:
                product = get_object_or_404(Product, pk=request.POST.get('product_id'), tenant=tenant)
                issue_material_to_job(
                    tenant, job, product,
                    request.POST.get('qty'),
                    request.POST.get('cdate') or date.today(),
                    note=request.POST.get('note', ''),
                )
                messages.success(request, 'เบิกวัตถุดิบให้งานแล้ว')
            except Exception as exc:
                messages.error(request, str(exc))
        elif action == 'add_labor':
            try:
                employee = get_object_or_404(Employee, pk=request.POST.get('employee_id'), tenant=tenant)
                record_employee_labor_hours(
                    tenant, job, employee,
                    request.POST.get('hours'),
                    request.POST.get('cdate') or date.today(),
                )
                messages.success(request, 'บันทึกค่าแรงงานตรงแล้ว')
            except Exception as exc:
                messages.error(request, str(exc))
        elif action == 'update_employees':
            assign_job_employees(tenant, job, _parse_job_employee_rows(request, tenant))
            messages.success(request, 'อัปเดตรายชื่อพนักงานแล้ว')
        elif action == 'add_other_cost':
            amount = Decimal(request.POST.get('amount', '0') or '0')
            if amount > 0:
                record_job_cost(
                    tenant, job, 'other',
                    request.POST.get('cdate') or date.today(),
                    amount,
                    description=request.POST.get('description', ''),
                    ref_type='manual',
                    ref_id=job.job_no,
                )
                messages.success(request, 'บันทึกต้นทุนแล้ว')
            else:
                messages.error(request, 'กรุณาระบุจำนวนเงิน')
        elif action == 'update_job':
            job.description = request.POST.get('description', job.description)
            job.status = request.POST.get('status', job.status)
            job.due_date = request.POST.get('due_date') or job.due_date
            job.budget_amount = Decimal(request.POST.get('budget_amount', job.budget_amount) or '0')
            job.note = request.POST.get('note', job.note)
            job.save()
            messages.success(request, 'บันทึกข้อมูลงานแล้ว')
        elif action == 'link_invoice':
            invoice = get_object_or_404(Invoice, pk=request.POST.get('invoice_id'), tenant=tenant)
            if invoice.job_order_id:
                messages.error(request, f'ใบกำกับ {invoice.inv_no} เชื่อมกับงานอื่นอยู่แล้ว')
            else:
                invoice.job_order = job
                invoice.save(update_fields=['job_order'])
                messages.success(request, f'เชื่อมใบกำกับขาย {invoice.inv_no} แล้ว')
        elif action == 'link_purchase':
            purchase = get_object_or_404(Purchase, pk=request.POST.get('purchase_id'), tenant=tenant)
            if purchase.job_order_id:
                messages.error(request, f'ใบสั่งซื้อ {purchase.pur_no} เชื่อมกับงานอื่นอยู่แล้ว')
            else:
                purchase.job_order = job
                purchase.save(update_fields=['job_order'])
                if not job.costs.filter(ref_type='purchase', ref_id=purchase.pur_no).exists():
                    product_subtotal, service_subtotal = _purchase_amounts_for_job(purchase)
                    record_purchase_job_costs(
                        tenant, purchase, job,
                        product_subtotal, service_subtotal, purchase.pdate,
                    )
                messages.success(request, f'เชื่อมใบสั่งซื้อ {purchase.pur_no} แล้ว')
        elif action == 'delete_cost':
            try:
                cost = get_object_or_404(JobCost, pk=request.POST.get('cost_id'), tenant=tenant, job_order=job)
                delete_job_cost(tenant, cost)
                messages.success(request, 'ลบรายการต้นทุนแล้ว')
            except Exception as exc:
                messages.error(request, f'ไม่สามารถลบรายการต้นทุนได้: {exc}')
        elif action == 'allocate_overhead':
            try:
                pool = get_object_or_404(OverheadPool, pk=request.POST.get('pool_id'), tenant=tenant, is_active=True)
                period_month = int(request.POST.get('period_month') or date.today().month)
                period_year = int(request.POST.get('period_year') or date.today().year)
                record_job_overhead_from_pool(
                    tenant,
                    job,
                    pool,
                    period_year,
                    period_month,
                    request.POST.get('allocation_date') or date.today(),
                    note=request.POST.get('note', ''),
                )
                messages.success(request, f'บันทึกค่าโสหุ้ย {pool.name} งวด {period_month}/{period_year} แล้ว')
            except Exception as exc:
                messages.error(request, str(exc))
        return tenant_redirect(request, 'accounting:job_order_detail', job.id)
    costs = attach_purchase_suppliers_to_costs(
        tenant, job.costs.select_related('employee').order_by('-cdate', '-id'),
    )
    employees = Employee.objects.filter(tenant=tenant, is_active=True).order_by('emp_no')
    employee_rate_map = {str(emp.id): str(employee_hourly_rate(emp)) for emp in employees}
    assignment_map = {row.employee_id: row for row in job.employee_assignments.all()}
    employee_edit_rows = []
    for emp in employees:
        assignment = assignment_map.get(emp.id)
        employee_edit_rows.append({
            'employee': emp,
            'selected': assignment is not None,
            'planned_hours': assignment.planned_hours if assignment else Decimal('0.00'),
            'labor_rate': assignment.labor_rate if assignment else employee_hourly_rate(emp),
        })
    available_invoices_qs = Invoice.objects.filter(tenant=tenant, job_order__isnull=True)
    if job.customer_id:
        available_invoices_qs = available_invoices_qs.filter(customer_id=job.customer_id)
    available_invoices = available_invoices_qs.select_related('customer').order_by('-idate')[:200]
    overhead_period_month = int(request.GET.get('oh_month') or date.today().month)
    overhead_period_year = int(request.GET.get('oh_year') or date.today().year)
    overhead_pools = OverheadPool.objects.filter(tenant=tenant, is_active=True).order_by('code')
    overhead_pool_previews = []
    for pool in overhead_pools:
        ref_id = f'{pool.code}-{overhead_period_year}{overhead_period_month:02d}'
        line, preview = get_job_overhead_allocation_line(tenant, job, pool, overhead_period_year, overhead_period_month)
        overhead_pool_previews.append({
            'pool': pool,
            'base_amount': line['base_amount'] if line else Decimal('0.00'),
            'allocation_rate': line['allocation_rate'] if line else Decimal('0.0000'),
            'amount': line['amount'] if line else Decimal('0.00'),
            'pool_total': preview['pool_total'],
            'already_recorded': job.costs.filter(
                cost_type='overhead', ref_type='job_overhead', ref_id=ref_id,
            ).exists(),
        })
    overhead_costs = job.costs.filter(cost_type='overhead').order_by('-cdate', '-id')
    return render(request, 'accounting/job_order_detail.html', {
        'section': 'job_orders',
        'job': job,
        'costs': costs,
        'employee_assignments': job.employee_assignments.all(),
        'employee_edit_rows': employee_edit_rows,
        'employees': employees,
        'employee_rate_map': employee_rate_map,
        'invoices': job.invoices.select_related('customer').order_by('-idate'),
        'purchases': job.purchases.select_related('supplier').order_by('-pdate'),
        'payment_vouchers': job.payment_vouchers.select_related('supplier').order_by('-vdate', '-id')[:50],
        'available_invoices': available_invoices,
        'available_purchases': Purchase.objects.filter(
            tenant=tenant,
            job_order__isnull=True,
        ).select_related('supplier').order_by('-pdate')[:200],
        'overhead_costs': overhead_costs,
        'overhead_pools': overhead_pools,
        'overhead_pool_previews': overhead_pool_previews,
        'overhead_period_month': overhead_period_month,
        'overhead_period_year': overhead_period_year,
        'job_costing_link_gl': job_costing_links_gl(tenant),
        'products': Product.objects.filter(tenant=tenant, is_active=True, product_type='product').order_by('code'),
        'today': date.today(),
        'thb': thb,
    })


def overhead_pools_view(request):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    seed_default_overhead_pool(tenant)
    if request.method == 'POST' and request.POST.get('action') == 'create_pool':
        pool = OverheadPool.objects.create(
            tenant=tenant,
            code=request.POST.get('code', '').strip(),
            name=request.POST.get('name', '').strip(),
            allocation_base=request.POST.get('allocation_base', 'direct_labor'),
            note=request.POST.get('note', ''),
        )
        for account_id in request.POST.getlist('account_ids'):
            account = Account.objects.filter(pk=account_id, tenant=tenant).first()
            if account:
                OverheadPoolAccount.objects.get_or_create(pool=pool, account=account)
        messages.success(request, f'สร้างค่าโสหุ้ย {pool.code} แล้ว')
        return tenant_redirect(request, 'accounting:overhead_pools')
    if request.method == 'POST' and request.POST.get('action') == 'update_pool':
        pool = get_object_or_404(OverheadPool, pk=request.POST.get('pool_id'), tenant=tenant)
        pool.name = request.POST.get('name', pool.name)
        pool.allocation_base = request.POST.get('allocation_base', pool.allocation_base)
        pool.is_active = request.POST.get('is_active') == 'on'
        pool.note = request.POST.get('note', pool.note)
        pool.save()
        pool.accounts.all().delete()
        for account_id in request.POST.getlist('account_ids'):
            account = Account.objects.filter(pk=account_id, tenant=tenant).first()
            if account:
                OverheadPoolAccount.objects.create(pool=pool, account=account)
        messages.success(request, f'อัปเดตค่าโสหุ้ย {pool.code} แล้ว')
        return tenant_redirect(request, 'accounting:overhead_pools')
    if request.method == 'POST' and request.POST.get('action') == 'delete_pool':
        pool = get_object_or_404(OverheadPool, pk=request.POST.get('pool_id'), tenant=tenant)
        code = pool.code
        run_count = pool.runs.count()
        pool.delete()
        if run_count:
            messages.success(request, f'ลบค่าโสหุ้ย {code} และประวัติจัดสรร {run_count} รายการแล้ว')
        else:
            messages.success(request, f'ลบค่าโสหุ้ย {code} แล้ว')
        return tenant_redirect(request, 'accounting:overhead_pools')
    pools = OverheadPool.objects.filter(tenant=tenant).prefetch_related('accounts__account')
    expense_accounts = Account.objects.filter(tenant=tenant, type='expense', is_active=True).order_by('code')
    pool_rows = [
        {
            'pool': pool,
            'selected_ids': set(pool.accounts.values_list('account_id', flat=True)),
        }
        for pool in pools
    ]
    return render(request, 'accounting/overhead_pools.html', {
        'section': 'overhead_pools',
        'pools': pools,
        'pool_rows': pool_rows,
        'expense_accounts': expense_accounts,
        'thb': thb,
    })


def overhead_allocate_view(request):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    seed_default_overhead_pool(tenant)
    pools = OverheadPool.objects.filter(tenant=tenant, is_active=True).order_by('code')
    preview = None
    selected_pool = None
    period_month = int(request.GET.get('month') or request.POST.get('period_month') or date.today().month)
    period_year = int(request.GET.get('year') or request.POST.get('period_year') or date.today().year)
    pool_id = request.GET.get('pool_id') or request.POST.get('pool_id')
    if pool_id:
        selected_pool = get_object_or_404(OverheadPool, pk=pool_id, tenant=tenant)
        preview = preview_overhead_allocation(tenant, selected_pool, period_year, period_month)
    if request.method == 'POST' and request.POST.get('action') == 'run_allocation':
        pool = get_object_or_404(OverheadPool, pk=request.POST.get('pool_id'), tenant=tenant)
        try:
            run_overhead_allocation(
                tenant,
                pool,
                int(request.POST.get('period_year')),
                int(request.POST.get('period_month')),
                request.POST.get('allocation_date') or date.today(),
                note=request.POST.get('note', ''),
            )
            messages.success(request, f'จัดสรรค่าใช้จ่ายทางอ้อม {pool.name} สำเร็จ')
            return tenant_redirect(request, 'accounting:overhead_allocate')
        except Exception as exc:
            messages.error(request, str(exc))
    runs = OverheadAllocationRun.objects.filter(tenant=tenant).select_related('pool').order_by('-allocation_date')[:20]
    return render(request, 'accounting/overhead_allocate.html', {
        'section': 'overhead_allocate',
        'pools': pools,
        'selected_pool': selected_pool,
        'preview': preview,
        'period_month': period_month,
        'period_year': period_year,
        'runs': runs,
        'today': date.today(),
        'thb': thb,
        'job_costing_link_gl': job_costing_links_gl(tenant),
    })


def _parse_report_dates(request, fiscal_year):
    start_date = None
    end_date = None
    start_raw = request.GET.get('start_date', '')
    end_raw = request.GET.get('end_date', '')
    try:
        if start_raw:
            start_date = date.fromisoformat(start_raw)
        if end_raw:
            end_date = date.fromisoformat(end_raw)
    except ValueError:
        pass
    if not start_date and not end_date and fiscal_year:
        start_date = fiscal_year.start_date
        end_date = fiscal_year.end_date
    return start_date, end_date


def _format_report_period_label(start_date, end_date, fiscal_year):
    if start_date and end_date:
        return f"ช่วงวันที่ {start_date.strftime('%d/%m/%Y')} – {end_date.strftime('%d/%m/%Y')}"
    if fiscal_year:
        return f"ปีงบประมาณ {fiscal_year.year_label}"
    return f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}"


def _build_job_cost_report_context(tenant, fiscal_year, report_mode, start_date, end_date, job_filter):
    if report_mode == 'detail':
        detail_rows = build_job_cost_detail_report(tenant, start_date, end_date, job_filter)
        detail_total = sum(row['cost'].amount for row in detail_rows)
        return {
            'rows': [],
            'detail_rows': detail_rows,
            'detail_total': detail_total,
            'totals': {},
        }
    detail_rows = []
    detail_total = Decimal('0.00')
    rows = build_job_profitability_report(tenant, fiscal_year=None, start_date=start_date, end_date=end_date)
    if job_filter:
        rows = [row for row in rows if str(row['job'].id) == str(job_filter)]
    totals = {
        'material': sum(r['material'] for r in rows),
        'labor': sum(r['labor'] for r in rows),
        'overhead': sum(r['overhead'] for r in rows),
        'other': sum(r['other'] for r in rows),
        'total_cost': sum(r['total_cost'] for r in rows),
        'revenue': sum(r['revenue'] for r in rows),
        'profit': sum(r['profit'] for r in rows),
    }
    return {
        'rows': rows,
        'detail_rows': detail_rows,
        'detail_total': detail_total,
        'totals': totals,
    }


def job_cost_report_view(request):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    fiscal_year = _current_fiscal_year_for_request(request)
    start_date, end_date = _parse_report_dates(request, fiscal_year)
    report_mode = request.GET.get('report_mode', 'summary')
    if report_mode not in ('summary', 'detail'):
        report_mode = 'summary'
    job_filter = request.GET.get('job_id') or None
    report_data = _build_job_cost_report_context(
        tenant, fiscal_year, report_mode, start_date, end_date, job_filter,
    )
    jobs = JobOrder.objects.filter(tenant=tenant).order_by('-start_date', '-id')
    return render(request, 'accounting/job_cost_report.html', {
        'section': 'job_cost_report',
        **report_data,
        'current_fy': fiscal_year,
        'start_date': start_date.isoformat() if start_date else '',
        'end_date': end_date.isoformat() if end_date else '',
        'report_mode': report_mode,
        'job_filter': job_filter or '',
        'jobs': jobs,
        'job_costing_link_gl': job_costing_links_gl(tenant),
        'thb': thb,
    })


def job_cost_report_pdf_view(request):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    fiscal_year = _current_fiscal_year_for_request(request)
    start_date, end_date = _parse_report_dates(request, fiscal_year)
    report_mode = request.GET.get('report_mode', 'summary')
    if report_mode not in ('summary', 'detail'):
        report_mode = 'summary'
    job_filter = request.GET.get('job_id') or None
    report_data = _build_job_cost_report_context(
        tenant, fiscal_year, report_mode, start_date, end_date, job_filter,
    )
    company = get_company_setting_safe(tenant)
    company_name = company.company_name if company else ''
    period_label = _format_report_period_label(start_date, end_date, fiscal_year)
    gl_linked = job_costing_links_gl(tenant)
    if report_mode == 'detail':
        content = export_job_cost_detail_pdf(
            report_data['detail_rows'],
            report_data['detail_total'],
            company_name=company_name,
            period_label=period_label,
            gl_linked=gl_linked,
        )
        filename = f'job_cost_detail_{date.today().strftime("%Y%m%d")}.pdf'
    else:
        content = export_job_cost_summary_pdf(
            report_data['rows'],
            report_data['totals'],
            company_name=company_name,
            period_label=period_label,
            gl_linked=gl_linked,
        )
        filename = f'job_cost_summary_{date.today().strftime("%Y%m%d")}.pdf'
    return file_response(content, 'application/pdf', filename)


def job_order_print_view(request, job_id):
    tenant = _require_tenant(request)
    if tenant is None:
        return HttpResponse('Tenant not found', status=404)
    job = get_object_or_404(
        JobOrder.objects.select_related('customer', 'product').prefetch_related(
            'employee_assignments__employee',
            'costs__employee',
            'invoices',
            'purchases__supplier',
        ),
        pk=job_id,
        tenant=tenant,
    )
    costs = attach_purchase_suppliers_to_costs(
        tenant, job.costs.select_related('employee').order_by('cdate', 'id'),
    )
    margin_pct = (
        (job.gross_profit / job.revenue * Decimal('100')).quantize(Decimal('0.01'))
        if job.revenue > 0 else Decimal('0.00')
    )
    back_url = f'/{tenant.slug}/job-orders/{job.id}/'
    return render(request, 'accounting/job_order_print.html', {
        'job': job,
        'costs': costs,
        'employee_assignments': job.employee_assignments.all(),
        'invoices': job.invoices.all(),
        'purchases': job.purchases.select_related('supplier'),
        'thb': thb,
        'back_url': back_url,
        'company_settings': get_company_setting_safe(tenant),
        'margin_pct': margin_pct,
        'printed_at': date.today(),
        'job_costing_link_gl': job_costing_links_gl(tenant),
    })
