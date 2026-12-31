import csv
import io
import json
import re
import urllib.error
import urllib.request
import calendar
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout
from django.db import IntegrityError, ProgrammingError, connection, transaction
from django.db.models import ProtectedError
from django.db.models import Case, IntegerField, Max, Q, Sum, Value, When
from django.db.models.functions import TruncMonth
from django.http import FileResponse, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.utils.text import get_valid_filename
from django.utils import timezone
from .models import Tenant


def get_tenant_queryset(model, request):
    """Filter queryset by current tenant from request."""
    if hasattr(request, 'tenant') and request.tenant:
        return model.objects.filter(tenant=request.tenant)
    return model.objects.none()


def tenant_redirect(request, url_name, *args, **kwargs):
    """Redirect to a URL with tenant slug prefix."""
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def tenant_path(request, url_name, *args, **kwargs):
    """Build a path with tenant slug prefix (same rules as tenant_redirect)."""
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return f'/{request.tenant.slug}{url}'
    return url


def tenant_redirect_with_query(request, url_name, query_params=None, *args, **kwargs):
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if query_params:
        url = f'{url}?{urlencode(query_params)}'
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def _first_day_months_ago(d, months_back):
    y, m = d.year, d.month - (months_back - 1)
    while m <= 0:
        m += 12
        y -= 1
    return date(y, m, 1)


def _list_date_filter_params(request, today=None):
    today = today or date.today()
    date_filter = (request.GET.get('date_filter') or 'all').strip()
    start_date = (request.GET.get('start_date') or '').strip()
    end_date = (request.GET.get('end_date') or '').strip()
    filter_start = None
    filter_end = None

    if date_filter == 'today':
        filter_start = today
        filter_end = today
    elif date_filter == 'week':
        filter_start = today - timedelta(days=today.weekday())
        filter_end = today
    elif date_filter == 'month':
        filter_start = today.replace(day=1)
        filter_end = today
    elif date_filter == '3months':
        filter_start = _first_day_months_ago(today, 3)
        filter_end = today
    elif date_filter == 'custom':
        try:
            if start_date:
                filter_start = date.fromisoformat(start_date)
            if end_date:
                filter_end = date.fromisoformat(end_date)
            if filter_start and filter_end and filter_start > filter_end:
                filter_start, filter_end = filter_end, filter_start
                start_date, end_date = end_date, start_date
        except ValueError:
            date_filter = 'all'
            start_date = ''
            end_date = ''
            filter_start = None
            filter_end = None
    else:
        date_filter = 'all'

    return {
        'date_filter': date_filter,
        'start_date': start_date or (filter_start.isoformat() if filter_start and date_filter == 'custom' else ''),
        'end_date': end_date or (filter_end.isoformat() if filter_end and date_filter == 'custom' else ''),
        'filter_start': filter_start,
        'filter_end': filter_end,
    }


def _sales_history_sort_params(request, stored=None):
    stored = stored or {}
    sort_map = {
        'inv_no': 'inv_no',
        'idate': 'idate',
        'customer': 'customer__name',
        'status': 'status',
        'total': 'total',
    }
    sort_by = (request.GET.get('sort_by') or stored.get('sort_by') or 'idate').strip()
    if sort_by not in sort_map:
        sort_by = 'idate'
    sort_dir = (request.GET.get('sort_dir') or stored.get('sort_dir') or 'desc').strip()
    if sort_dir not in {'asc', 'desc'}:
        sort_dir = 'desc'
    return sort_by, sort_dir, sort_map[sort_by]


def _sales_history_redirect(request, extra_query=None):
    stored = request.session.get('sales_history_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date', 'sort_by', 'sort_dir'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:sales_history', params)
    return tenant_redirect(request, 'accounting:sales_history')


def _purchases_redirect(request, extra_query=None):
    stored = request.session.get('purchases_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:purchases', params)
    return tenant_redirect(request, 'accounting:purchases')


def _payments_redirect(request, extra_query=None):
    stored = request.session.get('payments_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:payments', params)
    return tenant_redirect(request, 'accounting:payments')


INVENTORY_ACTIVE_FILTER_CHOICES = ('all', 'active', 'inactive')


def _inventory_active_filter_params(request):
    valid = INVENTORY_ACTIVE_FILTER_CHOICES
    raw = request.GET.get('active_filter')
    if raw is not None:
        raw = raw.strip()
        if raw in valid:
            request.session['inventory_active_filter'] = raw
    active_filter = request.session.get('inventory_active_filter', 'all')
    if active_filter not in valid:
        active_filter = 'all'
    return active_filter


def _inventory_redirect(request, extra_query=None):
    params = dict(extra_query or {})
    active_filter = _inventory_active_filter_params(request)
    if active_filter != 'all' and 'active_filter' not in params:
        params['active_filter'] = active_filter
    if params:
        return tenant_redirect_with_query(request, 'accounting:inventory', params)
    return tenant_redirect(request, 'accounting:inventory')


def _quotations_redirect(request, extra_query=None):
    stored = request.session.get('quotations_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:quotations', params)
    return tenant_redirect(request, 'accounting:quotations')


def _credit_debit_notes_redirect(request, extra_query=None):
    stored = request.session.get('credit_debit_notes_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:credit_debit_notes', params)
    return tenant_redirect(request, 'accounting:credit_debit_notes')


def _payroll_redirect(request, extra_query=None):
    stored = request.session.get('payroll_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:payroll', params)
    return tenant_redirect(request, 'accounting:payroll')


def _stock_issue_receive_redirect(request, extra_query=None):
    stored = request.session.get('stock_issue_receive_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:stock_issue_receive', params)
    return tenant_redirect(request, 'accounting:stock_issue_receive')


def _customer_deposits_redirect(request, extra_query=None):
    stored = request.session.get('customer_deposits_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:customer_deposits', params)
    return tenant_redirect(request, 'accounting:customer_deposits')


def _vendor_deposits_redirect(request, extra_query=None):
    stored = request.session.get('vendor_deposits_filter') or {}
    params = dict(extra_query or {})
    for key in ('date_filter', 'start_date', 'end_date'):
        val = (request.GET.get(key) or stored.get(key) or '').strip()
        if val and key not in params:
            params[key] = val
    if params:
        return tenant_redirect_with_query(request, 'accounting:vendor_deposits', params)
    return tenant_redirect(request, 'accounting:vendor_deposits')


def set_language_view(request):
    """Switch UI language (th/en) stored in session."""
    from .ui_i18n import SUPPORTED_LANGUAGES, SESSION_KEY
    if request.method == 'POST':
        lang = (request.POST.get('language') or '').strip().lower()
        if lang in SUPPORTED_LANGUAGES:
            request.session[SESSION_KEY] = lang
    next_url = request.POST.get('next') or request.META.get('HTTP_REFERER') or '/'
    if hasattr(request, 'tenant') and request.tenant:
        slug_prefix = f'/{request.tenant.slug}'
        if not next_url.startswith(slug_prefix):
            if next_url.startswith('/'):
                next_url = f'{slug_prefix}{next_url}'
            else:
                next_url = f'{slug_prefix}/{next_url}'
    return redirect(next_url)


def seed_default_accounts(tenant):
    """Create default chart of accounts for a new tenant."""
    from .models import Account
    DEFAULT_ACCOUNTS = [
        # Assets
        ('1000', 'สินทรัพย์',                          'asset',     'debit',  ''),
        ('1100', 'สินทรัพย์หมุนเวียน',                  'asset',     'debit',  '1000'),
        ('1101', 'เงินสด',                              'asset',     'debit',  '1100'),
        ('1102', 'เงินฝากธนาคาร',                       'asset',     'debit',  '1100'),
        ('1200', 'ลูกหนี้การค้า',                       'asset',     'debit',  '1100'),
        ('1201', 'ลูกหนี้การค้า',                       'asset',     'debit',  '1200'),
        ('1202', 'ค่าเผื่อหนี้สงสัยจะสูญ',               'asset',     'debit',  '1200'),
        ('1300', 'สินค้าคงเหลือ',                       'asset',     'debit',  '1100'),
        ('1301', 'สินค้าคงเหลือ',                       'asset',     'debit',  '1300'),
        ('1400', 'สินทรัพย์หมุนเวียนอื่น',               'asset',     'debit',  '1100'),
        ('1401', 'ภาษีมูลค่าเพิ่มซื้อรอเครดิต',          'asset',     'debit',  '1400'),
        ('1402', 'ภาษีหัก ณ ที่จ่ายรอเครดิต',            'asset',     'debit',  '1400'),
        ('1403', 'เงินมัดจำจ่าย',                       'asset',     'debit',  '1400'),
        ('1500', 'สินทรัพย์ไม่หมุนเวียน',                'asset',     'debit',  '1000'),
        ('1501', 'ที่ดิน อาคาร และอุปกรณ์',              'asset',     'debit',  '1500'),
        ('1502', 'ค่าเสื่อมราคาสะสม',                   'asset',     'debit',  '1500'),
        # Liabilities
        ('2000', 'หนี้สิน',                             'liability', 'credit', ''),
        ('2100', 'หนี้สินหมุนเวียน',                    'liability', 'credit', '2000'),
        ('2101', 'เจ้าหนี้การค้า',                      'liability', 'credit', '2100'),
        ('2200', 'ภาษีและค่าใช้จ่ายค้างจ่าย',            'liability', 'credit', '2100'),
        ('2201', 'ภาษีมูลค่าเพิ่มขายรอนำส่ง',            'liability', 'credit', '2200'),
        ('2202', 'ภาษีหัก ณ ที่จ่ายรอนำส่ง',             'liability', 'credit', '2200'),
        ('2203', 'เงินเดือนค้างจ่าย',                   'liability', 'credit', '2200'),
        ('2204', 'ประกันสังคมรอนำส่ง',                  'liability', 'credit', '2200'),
        ('2205', 'เงินมัดจำจากลูกค้า',                  'liability', 'credit', '2200'),
        # Equity
        ('3000', 'ส่วนของผู้ถือหุ้น',                   'equity',    'credit', ''),
        ('3001', 'ทุนจดทะเบียน',                        'equity',    'credit', '3000'),
        ('3002', 'กำไรสะสม',                            'equity',    'credit', '3000'),
        ('3003', 'กำไร (ขาดทุน) สุทธิ',                 'equity',    'credit', '3000'),
        # Revenue
        ('4000', 'รายได้',                              'revenue',   'credit', ''),
        ('4001', 'รายได้จากการขาย',                     'revenue',   'credit', '4000'),
        ('4002', 'รายได้อื่น',                          'revenue',   'credit', '4000'),
        # COGS
        ('5000', 'ต้นทุนขาย',                           'cogs',      'debit',  ''),
        ('5001', 'ต้นทุนขายสินค้า',                     'cogs',      'debit',  '5000'),
        # Expenses
        ('6000', 'ค่าใช้จ่าย',                          'expense',   'debit',  ''),
        ('6001', 'เงินเดือนและค่าแรง',                   'expense',   'debit',  '6000'),
        ('6002', 'ค่าเช่า',                             'expense',   'debit',  '6000'),
        ('6003', 'ค่าสาธารณูปโภค',                      'expense',   'debit',  '6000'),
        ('6004', 'ค่าเสื่อมราคา',                       'expense',   'debit',  '6000'),
        ('6005', 'ค่าใช้จ่ายในการขาย',                  'expense',   'debit',  '6000'),
        ('6006', 'ค่าใช้จ่ายในการบริหาร',               'expense',   'debit',  '6000'),
        ('6007', 'ค่าใช้จ่ายอื่น',                      'expense',   'debit',  '6000'),
        ('6008', 'ค่าไฟฟ้า',                            'expense',   'debit',  '6000'),
        ('6200', 'ค่าใช้จ่ายบุคคลากร',                  'expense',   'debit',  '6000'),
        ('6201', 'เงินเดือนผู้บริหารและพนักงาน',         'expense',   'debit',  '6200'),
        ('6100', 'ค่าโสหุ้ย',                             'expense',   'debit',  '6000'),
    ]
    Account.objects.bulk_create([
        Account(tenant=tenant, code=code, name=name, type=atype, normal=normal, parent=parent)
        for code, name, atype, normal, parent in DEFAULT_ACCOUNTS
    ])
    from .cost_accounting import seed_default_overhead_pool
    seed_default_overhead_pool(tenant)


@transaction.atomic
def wipe_tenant_business_data(tenant):
    """Delete all tenant business data (no re-seed). Order respects PROTECT FKs."""
    from .models import (
        JobCost, JobOrder, JobOrderEmployee, OverheadAllocationLine,
        OverheadAllocationRun, OverheadPool, OverheadPoolAccount,
        CompanySetting, UserFeaturePermission, UserProfile,
    )

    tenant_filter = {'tenant': tenant}
    CustomerDepositApplication.objects.filter(deposit__tenant=tenant).delete()
    CustomerDeposit.objects.filter(**tenant_filter).delete()
    VendorDepositApplication.objects.filter(deposit__tenant=tenant).delete()
    VendorDeposit.objects.filter(**tenant_filter).delete()
    WithholdingTaxCertificate.objects.filter(**tenant_filter).delete()
    CreditDebitNoteItem.objects.filter(note__tenant=tenant).delete()
    CreditDebitNote.objects.filter(**tenant_filter).delete()
    Receipt.objects.filter(**tenant_filter).delete()
    Payment.objects.filter(**tenant_filter).delete()
    InvoiceItem.objects.filter(invoice__tenant=tenant).delete()
    Invoice.objects.filter(**tenant_filter).delete()
    from .models import (
        DeliveryNoteItem, DeliveryNote, SalesOrderItem, SalesOrder,
        GoodsReceiptItem, GoodsReceiptNote,
    )
    DeliveryNoteItem.objects.filter(delivery_note__tenant=tenant).delete()
    DeliveryNote.objects.filter(**tenant_filter).delete()
    SalesOrderItem.objects.filter(sales_order__tenant=tenant).delete()
    SalesOrder.objects.filter(**tenant_filter).delete()
    GoodsReceiptItem.objects.filter(goods_receipt__tenant=tenant).delete()
    GoodsReceiptNote.objects.filter(**tenant_filter).delete()
    PurchaseItem.objects.filter(purchase__tenant=tenant).delete()
    Purchase.objects.filter(**tenant_filter).delete()
    QuotationItem.objects.filter(quotation__tenant=tenant).delete()
    Quotation.objects.filter(**tenant_filter).delete()
    PayrollPayment.objects.filter(**tenant_filter).delete()
    PayrollRecord.objects.filter(**tenant_filter).delete()
    PayrollPeriod.objects.filter(**tenant_filter).delete()
    Employee.objects.filter(**tenant_filter).delete()
    StockMove.objects.filter(**tenant_filter).delete()
    ElectricityBill.objects.filter(**tenant_filter).delete()
    from .models import DepreciationRunLine, DepreciationRun
    DepreciationRunLine.objects.filter(run__tenant=tenant).delete()
    DepreciationRun.objects.filter(**tenant_filter).delete()
    FixedAsset.objects.filter(**tenant_filter).delete()
    Budget.objects.filter(**tenant_filter).delete()
    FinancialStatementMapping.objects.filter(**tenant_filter).delete()
    # Journals (and lines) before accounts — JournalLine.account is PROTECT
    from .models import JournalAttachment, JournalLine
    from .models import BankClearedLine, BankReconciliationAdjustment, BankReconciliation
    BankClearedLine.objects.filter(reconciliation__tenant=tenant).delete()
    BankReconciliationAdjustment.objects.filter(reconciliation__tenant=tenant).delete()
    BankReconciliation.objects.filter(**tenant_filter).delete()
    JournalAttachment.objects.filter(journal__tenant=tenant).delete()
    JournalLine.objects.filter(journal__tenant=tenant).delete()
    Journal.objects.filter(**tenant_filter).delete()
    OverheadAllocationLine.objects.filter(run__tenant=tenant).delete()
    OverheadAllocationRun.objects.filter(**tenant_filter).delete()
    JobCost.objects.filter(**tenant_filter).delete()
    JobOrderEmployee.objects.filter(**tenant_filter).delete()
    JobOrder.objects.filter(**tenant_filter).delete()
    OverheadPoolAccount.objects.filter(pool__tenant=tenant).delete()
    OverheadPool.objects.filter(**tenant_filter).delete()
    Product.objects.filter(**tenant_filter).delete()
    Customer.objects.filter(**tenant_filter).delete()
    Supplier.objects.filter(**tenant_filter).delete()
    Account.objects.filter(**tenant_filter).delete()
    FiscalYear.objects.filter(**tenant_filter).delete()
    CompanySetting.objects.filter(**tenant_filter).delete()
    UserFeaturePermission.objects.filter(**tenant_filter).delete()
    UserProfile.objects.filter(**tenant_filter).delete()


def reset_tenant_fresh_data(tenant):
    """Delete all tenant business data and re-seed the default chart of accounts."""
    wipe_tenant_business_data(tenant)
    seed_default_accounts(tenant)


def purge_tenant_completely(tenant):
    """Wipe all tenant data then delete the tenant row."""
    wipe_tenant_business_data(tenant)
    tenant.delete()


def tenants_view(request):
    """Manage tenants (create, list, activate, assign users) - at root level, not tenant-scoped"""
    from django.contrib.auth.models import User
    from django.utils import timezone
    from .models import Package, UserProfile

    if not request.user.is_authenticated or not request.user.is_superuser:
        return redirect('login')

    packages = Package.objects.filter(is_active=True).order_by('sort_order', 'id')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            from .tenant_storage import TenantStorageError, apply_storage_from_post

            slug = (request.POST.get('slug') or '').strip()
            name = (request.POST.get('name') or '').strip()
            package_id = request.POST.get('package_id')
            if not slug or not name:
                messages.error(request, 'กรุณาระบุ slug และชื่อบริษัท')
            elif Tenant.objects.filter(slug=slug).exists():
                messages.error(request, f'Tenant slug "{slug}" already exists')
            else:
                tenant = Tenant(slug=slug, name=name)
                try:
                    storage_notes = apply_storage_from_post(tenant, request.POST)
                except TenantStorageError as exc:
                    messages.error(request, str(exc))
                    return redirect('tenants')
                package = None
                if package_id:
                    package = Package.objects.filter(pk=package_id).first()
                if package is None:
                    package = Package.objects.filter(code=Package.CODE_STARTER).first()
                if package:
                    tenant.apply_package(package, start_trial=True)
                tenant.save()
                seed_default_accounts(tenant)
                from .services import ensure_superusers_are_tenant_admins
                ensure_superusers_are_tenant_admins(tenants=[tenant])
                messages.success(
                    request,
                    f'สร้าง Tenant {tenant.name} แล้ว'
                    + (f' · แพ็กเกจ {package.name}' if package else '')
                    + (f' (ทดลองใช้ {package.trial_days} วัน)' if package and package.trial_days else '')
                    + ' (โหลดผังบัญชีเริ่มต้นแล้ว)'
                    + (f' · ที่เก็บ: {"; ".join(storage_notes)}' if storage_notes else ''),
                )
        elif action == 'update_storage':
            from .tenant_storage import TenantStorageError, apply_storage_from_post

            tenant = get_object_or_404(Tenant, pk=request.POST.get('tenant_id'))
            post = request.POST.copy()
            # Keep existing password when editing PG and the field is left blank
            if (
                (post.get('db_backend') or '').strip().lower() in ('postgresql', 'postgres', 'pgsql', 'pg')
                and not (post.get('db_password') or '').strip()
                and tenant.db_password
            ):
                post['db_password'] = tenant.db_password
            if (
                (post.get('db_backend') or '').strip().lower() in ('postgresql', 'postgres', 'pgsql', 'pg')
                and not (post.get('db_user') or '').strip()
                and tenant.db_user
            ):
                post['db_user'] = tenant.db_user
            try:
                notes = apply_storage_from_post(tenant, post)
                tenant.save(update_fields=[
                    'db_backend', 'db_url', 'db_user', 'db_password',
                    'db_host', 'db_port', 'db_name', 'db_sqlite_path',
                    'db_status', 'db_last_error',
                ])
                messages.success(
                    request,
                    f'อัปเดตที่เก็บข้อมูลของ {tenant.name} แล้ว · ' + '; '.join(notes),
                )
            except TenantStorageError as exc:
                tenant.db_status = 'error'
                tenant.db_last_error = str(exc)
                tenant.save(update_fields=['db_status', 'db_last_error'])
                messages.error(request, f'อัปเดตที่เก็บข้อมูลไม่สำเร็จ: {exc}')
        elif action == 'activate':
            tenant_id = request.POST.get('tenant_id')
            tenant = get_object_or_404(Tenant, pk=tenant_id)
            was_inactive = not tenant.is_active
            tenant.is_active = True
            tenant.save(update_fields=['is_active'])
            if was_inactive:
                from .mail_notify import notify_applicant_tenant_approved
                from .applicant_tracker import record_applicant_approved
                for profile in tenant.user_profiles.select_related('user').all():
                    if profile.role == 'tenant_admin' or tenant.user_profiles.count() == 1:
                        notify_applicant_tenant_approved(user=profile.user, tenant=tenant)
                        break
                record_applicant_approved(tenant=tenant, approved_by=request.user)
            messages.success(request, f'อนุมัติ / เปิดใช้งาน Tenant {tenant.name} แล้ว')
        elif action == 'deactivate':
            tenant_id = request.POST.get('tenant_id')
            tenant = get_object_or_404(Tenant, pk=tenant_id)
            tenant.is_active = False
            tenant.save(update_fields=['is_active'])
            messages.success(request, f'ปิดใช้งาน Tenant {tenant.name} แล้ว')
        elif action == 'delete':
            tenant_id = request.POST.get('tenant_id')
            tenant = get_object_or_404(Tenant, pk=tenant_id)
            tenant_name = tenant.name
            try:
                with transaction.atomic():
                    purge_tenant_completely(tenant)
                messages.success(request, f'ลบ Tenant {tenant_name} และข้อมูลที่เกี่ยวข้องทั้งหมดแล้ว')
            except ProtectedError as exc:
                blocked = sorted({obj.__class__.__name__ for obj in exc.protected_objects})
                messages.error(
                    request,
                    f'ไม่สามารถลบ Tenant {tenant_name} ได้ เนื่องจากยังมีข้อมูลที่ถูกป้องกันอยู่: '
                    + ', '.join(blocked[:12])
                    + (' …' if len(blocked) > 12 else '')
                    + ' — ลองปิดใช้งานแทน หรือล้างข้อมูลใน Tenant ก่อน',
                )
            except Exception as exc:
                messages.error(request, f'ลบ Tenant ไม่สำเร็จ: {exc}')
        elif action == 'assign_user':
            from .permissions import provision_user_package_permissions
            user_id = request.POST.get('user_id')
            tenant_id = request.POST.get('tenant_id')
            user = get_object_or_404(User, pk=user_id)
            tenant = get_object_or_404(Tenant, pk=tenant_id)
            profile, created = UserProfile.objects.get_or_create(
                user=user,
                tenant=tenant,
                defaults={'role': 'user', 'onboarding_completed': True},
            )
            if profile.role != 'tenant_admin':
                provision_user_package_permissions(tenant, user, overwrite_empty=True)
            messages.success(request, f'กำหนด Tenant {tenant.name} ให้ {user.username} แล้ว')
        elif action == 'remove_user':
            user_id = request.POST.get('user_id')
            tenant_id = request.POST.get('tenant_id')
            user = get_object_or_404(User, pk=user_id)
            if tenant_id:
                UserProfile.objects.filter(user=user, tenant_id=tenant_id).delete()
            else:
                UserProfile.objects.filter(user=user).delete()
            messages.success(request, f'ลบ Tenant ของ {user.username} แล้ว')
        elif action == 'set_package':
            from .permissions import invalidate_tenant_permissions, sync_tenant_package_permissions
            tenant = get_object_or_404(Tenant, pk=request.POST.get('tenant_id'))
            package = get_object_or_404(Package, pk=request.POST.get('package_id'))
            reset_trial = request.POST.get('reset_trial') == 'on'
            if reset_trial and package.trial_days:
                tenant.package = package
                tenant.package_started_at = timezone.now()
                tenant.trial_ends_at = timezone.now() + timedelta(days=package.trial_days)
            else:
                tenant.apply_package(package, start_trial=bool(package.trial_days and not tenant.trial_ends_at))
            tenant.save()
            sync_tenant_package_permissions(tenant)
            invalidate_tenant_permissions(tenant)
            messages.success(request, f'ตั้งแพ็กเกจ {package.name} ให้ {tenant.name} แล้ว')
        elif action == 'set_trial_end':
            tenant = get_object_or_404(Tenant, pk=request.POST.get('tenant_id'))
            if request.POST.get('clear_trial') == '1':
                raw = ''
            else:
                raw = (request.POST.get('trial_end_date') or '').strip()
            if not raw:
                tenant.set_trial_expiry_local_date(None)
                tenant.save(update_fields=[
                    'trial_ends_at',
                    'expiry_warn_14d_sent_for',
                    'expiry_warn_60d_sent_for',
                    'lock_warn_sent_for',
                ])
                messages.success(request, f'ล้างวันสิ้นสุดทดลองใช้ของ {tenant.name} แล้ว')
            else:
                try:
                    expiry_date = datetime.strptime(raw, '%Y-%m-%d').date()
                except ValueError:
                    messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง — ใช้ปี-เดือน-วัน')
                    return redirect('tenants')
                tenant.set_trial_expiry_local_date(expiry_date)
                tenant.save(update_fields=[
                    'trial_ends_at',
                    'expiry_warn_14d_sent_for',
                    'expiry_warn_60d_sent_for',
                    'lock_warn_sent_for',
                ])
                from .applicant_tracker import sync_applicant_from_tenant
                from .models import PackageApplicant
                applicant = PackageApplicant.objects.filter(tenant=tenant).first()
                if applicant:
                    sync_applicant_from_tenant(applicant, tenant, save=True)
                messages.success(
                    request,
                    f'ตั้งวันสิ้นสุดทดลองใช้ของ {tenant.name} เป็น {expiry_date.strftime("%d/%m/%Y")} แล้ว',
                )
        return redirect('tenants')

    tenants = Tenant.objects.select_related('package').prefetch_related('user_profiles__user').order_by('slug')
    from .services import ensure_superusers_are_tenant_admins
    ensure_superusers_are_tenant_admins(tenants=tenants)
    users = list(User.objects.prefetch_related('tenant_profiles__tenant').order_by('username'))
    from .models import PackageApplicant
    applicant_pw = {
        row['user_id']: row['login_password']
        for row in PackageApplicant.objects.exclude(login_password='').values('user_id', 'login_password')
        if row['user_id']
    }
    for user in users:
        stored = ''
        for profile in user.tenant_profiles.all():
            if profile.login_password:
                stored = profile.login_password
                break
        if not stored:
            stored = applicant_pw.get(user.id, '')
        user.stored_login_password = stored
    return render(request, 'accounting/tenants.html', {
        'tenants': tenants,
        'users': users,
        'packages': packages,
    })


def tenant_export_sql_view(request, tenant_id):
    """Download a full SQL backup for one tenant (superuser). Filename: {name}_backup.sql"""
    if not request.user.is_authenticated or not request.user.is_superuser:
        return redirect('login')
    tenant = get_object_or_404(Tenant, pk=tenant_id)
    from .tenant_sql_backup import (
        TenantBackupError, content_disposition_attachment, export_tenant_sql_response_bytes,
    )
    try:
        filename, payload = export_tenant_sql_response_bytes(tenant)
    except TenantBackupError as exc:
        messages.error(request, f'Export ไม่สำเร็จ: {exc}')
        return redirect('tenants')
    except Exception as exc:
        messages.error(request, f'Export ไม่สำเร็จ: {exc}')
        return redirect('tenants')
    try:
        from .security_monitor import note_sql_export
        note_sql_export(request=request, tenant=tenant, user=request.user, source='tenant_sql_export')
    except Exception:
        pass
    response = HttpResponse(payload, content_type='application/sql; charset=utf-8')
    response['Content-Disposition'] = content_disposition_attachment(filename)
    return response


def tenant_import_sql_view(request, tenant_id):
    """Upload and restore a tenant SQL backup into this tenant (superuser)."""
    if not request.user.is_authenticated or not request.user.is_superuser:
        return redirect('login')
    tenant = get_object_or_404(Tenant, pk=tenant_id)
    if request.method != 'POST':
        return redirect('tenants')

    upload = request.FILES.get('sql_file')
    if not upload:
        messages.error(request, 'กรุณาเลือกไฟล์ .sql')
        return redirect('tenants')
    name = (upload.name or '').lower()
    if not name.endswith('.sql'):
        messages.error(request, 'รองรับเฉพาะไฟล์ .sql')
        return redirect('tenants')

    from .tenant_sql_backup import TenantBackupError, import_tenant_sql
    try:
        raw = upload.read()
        try:
            sql_text = raw.decode('utf-8')
        except UnicodeDecodeError:
            sql_text = raw.decode('utf-8-sig')
        confirm = (request.POST.get('confirm_slug') or '').strip()
        if confirm != tenant.slug:
            messages.error(
                request,
                f'ยืนยันไม่ถูกต้อง — พิมพ์ slug "{tenant.slug}" เพื่อยืนยันการนำเข้า (ข้อมูลเดิมจะถูกลบก่อน)',
            )
            return redirect('tenants')
        result = import_tenant_sql(tenant, sql_text, wipe_first=True)
        messages.success(
            request,
            f'นำเข้า SQL เข้า Tenant {tenant.name} สำเร็จ '
            f'({result["inserted_rows"]} แถว จาก backup '
            f'{result.get("source_name") or result.get("source_slug") or result["source_tenant_id"]})',
        )
    except TenantBackupError as exc:
        messages.error(request, f'Import ไม่สำเร็จ: {exc}')
    except Exception as exc:
        messages.error(request, f'Import ไม่สำเร็จ: {exc}')
    return redirect('tenants')


def company_settings_export_sql_view(request):
    """Download SQL backup for current tenant (tenant admin/superuser)."""
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, tenant):
        return HttpResponseForbidden('เฉพาะ Tenant Admin เท่านั้น')
    from .tenant_sql_backup import (
        TenantBackupError, content_disposition_attachment, export_tenant_sql_response_bytes,
    )
    try:
        filename, payload = export_tenant_sql_response_bytes(tenant)
    except TenantBackupError as exc:
        messages.error(request, f'Export ไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:company_settings')
    except Exception as exc:
        messages.error(request, f'Export ไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:company_settings')
    try:
        from .security_monitor import note_sql_export
        note_sql_export(request=request, tenant=tenant, user=request.user, source='company_settings_sql_export')
    except Exception:
        pass
    response = HttpResponse(payload, content_type='application/sql; charset=utf-8')
    response['Content-Disposition'] = content_disposition_attachment(filename)
    return response


def company_settings_import_sql_view(request):
    """Upload and restore current tenant SQL backup (tenant admin/superuser)."""
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, tenant):
        return HttpResponseForbidden('เฉพาะ Tenant Admin เท่านั้น')
    if request.method != 'POST':
        return tenant_redirect(request, 'accounting:company_settings')
    upload = request.FILES.get('sql_file')
    if not upload:
        messages.error(request, 'กรุณาเลือกไฟล์ .sql')
        return tenant_redirect(request, 'accounting:company_settings')
    name = (upload.name or '').lower()
    if not name.endswith('.sql'):
        messages.error(request, 'รองรับเฉพาะไฟล์ .sql')
        return tenant_redirect(request, 'accounting:company_settings')
    from .tenant_sql_backup import TenantBackupError, import_tenant_sql
    try:
        raw = upload.read()
        try:
            sql_text = raw.decode('utf-8')
        except UnicodeDecodeError:
            sql_text = raw.decode('utf-8-sig')
        confirm = (request.POST.get('confirm_slug') or '').strip()
        if confirm != tenant.slug:
            messages.error(request, f'ยืนยันไม่ถูกต้อง — พิมพ์ slug "{tenant.slug}" เพื่อยืนยันการนำเข้า')
            return tenant_redirect(request, 'accounting:company_settings')
        result = import_tenant_sql(tenant, sql_text, wipe_first=True)
        messages.success(
            request,
            f'นำเข้า SQL สำเร็จ ({result["inserted_rows"]} แถว จาก backup '
            f'{result.get("source_name") or result.get("source_slug") or result["source_tenant_id"]})',
        )
    except TenantBackupError as exc:
        messages.error(request, f'Import ไม่สำเร็จ: {exc}')
    except Exception as exc:
        messages.error(request, f'Import ไม่สำเร็จ: {exc}')
    return tenant_redirect(request, 'accounting:company_settings')


from .account_picker import account_field, pick_account_code
from .exports import VAT_FORM_LAYOUTS, export_account_ledger_excel, export_account_ledger_pdf, export_account_ledgers_excel, export_account_ledgers_pdf, export_balance_sheet_excel, export_proforma_balance_sheet_excel, export_cash_flow_excel, export_electricity_bill_pdf, export_electricity_bills_pdf, export_financial_ratios_excel, export_financial_ratios_pdf, export_income_statement_excel, export_journal_entries_excel, export_journal_entries_pdf, export_journal_entry_excel, export_journal_entry_pdf, export_monthly_vat_excel, export_product_detail_pdf, export_rd_prep_vat_csv, export_rd_prep_vat_summary_txt, export_rd_prep_vat_txt, export_rd_prep_vat_zip, export_simple_statement_pdf, export_stock_moves_excel, export_trial_balance_excel, export_trial_balance_pdf, export_vat_form_pdf
from .wht_exports import (
    INCOME_TYPE_RD_LABELS,
    export_rd_prep_combined_zip,
    export_rd_prep_pnd1_txt,
    export_rd_prep_pnd1k_txt,
    export_rd_prep_pnd2_txt,
    export_rd_prep_pnd3_txt,
    export_rd_prep_pnd53_txt,
    export_rd_prep_pnd54_txt,
    export_rd_prep_wht_zip,
)
from .activity_log import CAT_ACCOUNT, CAT_DOCUMENT, CAT_USER, log_activity, log_document_tax_audit
from .forms import AccountForm, AppSettingForm, ApplyCustomerDepositForm, ApplyVendorDepositForm, CancelCustomerDepositForm, CancelVendorDepositForm, CompanySettingForm, CustomerDepositForm, CustomerForm, EcommerceSettingForm, FixedAssetForm, JournalHeaderForm, PaymentForm, ProductForm, QuickCashEntryForm, ReceiptForm, RefundCustomerDepositForm, RefundVendorDepositForm, StockAdjustmentForm, SupplierForm, VendorDepositForm, WithholdingTaxCertificateForm
from .models import Account, AIChatQAEntry, AIChatSetting, AppVersion, Budget, CompanySetting, CreditDebitNote, CreditDebitNoteItem, Customer, CustomerDeposit, CustomerDepositApplication, DEFAULT_PRODUCT_UNITS, DepreciationRun, DepreciationRunLine, EcommerceProductCategory, EcommerceSetting, ElectricityBill, Employee, FinancialStatementMapping, FiscalYear, FiscalMonthClose, FixedAsset, FIXED_ASSET_DEFAULT_LIFE_YEARS, Invoice, InvoiceItem, JobOrder, Journal, JournalAttachment, JournalLine, OnlineOrder, OnlineOrderItem, PAYMENT_METHODS, Payment, PayrollPayment, PayrollPeriod, PayrollRecord, Product, ProductImage, ProductUnit, Purchase, PurchaseItem, Quotation, QuotationItem, Receipt, StockBalance, StockMove, Supplier, VAT_RATE, VendorDeposit, VendorDepositApplication, Warehouse, WITHHOLDING_FORM_TYPES, WithholdingTaxCertificate
from .promptpay import promptpay_qr_data_uri
from .services import (
    _fy_filter, account_balance, dashboard_metrics, get_balances, next_no,
    get_numbering_mode, resolve_doc_no,
    next_wht_certificate_no, normalize_wht_certificate_no, wht_certificate_no_is_unique,
    open_invoices, open_purchases, post_journal, thb,
    is_tenant_admin_user, prepare_year_end_close, post_year_end_close, build_year_end_checklist,
    build_proforma_closed_balance_sheet,
    VIRTUAL_JOURNAL_STALE_DAYS,
)


def _stock_in(tenant, product, qty, sdate, cost=None, ref_type='', ref_id='', note='', update_product_cost=False, warehouse=None, lot_number=''):
    from .warehouse_stock import record_stock_move
    return record_stock_move(
        tenant, product, move_type='in', qty=qty, sdate=sdate, cost=cost,
        ref_type=ref_type, ref_id=ref_id, note=note, lot_number=lot_number,
        update_product_cost=update_product_cost,
        warehouse=warehouse,
    )


def _stock_out(tenant, product, qty, sdate, cost=None, ref_type='', ref_id='', note='', allow_negative=True, warehouse=None, lot_number=''):
    from .warehouse_stock import record_stock_move
    return record_stock_move(
        tenant, product, move_type='out', qty=qty, sdate=sdate, cost=cost,
        ref_type=ref_type, ref_id=ref_id, note=note, lot_number=lot_number,
        allow_negative=allow_negative,
        warehouse=warehouse,
    )


def _reverse_ref_stock_moves(tenant, ref_type, ref_id):
    from .warehouse_stock import reverse_stock_move
    moves = list(
        StockMove.objects.filter(tenant=tenant, ref_type=ref_type, ref_id=str(ref_id))
        .select_related('product', 'warehouse')
    )
    for move in moves:
        reverse_stock_move(move)


def _get_cart_session_key():
    return 'online_cart'


def _load_online_cart(request):
    return request.session.get(_get_cart_session_key(), {})


def _save_online_cart(request, cart):
    request.session[_get_cart_session_key()] = cart
    request.session.modified = True


def _clear_online_cart(request):
    if _get_cart_session_key() in request.session:
        del request.session[_get_cart_session_key()]
        request.session.modified = True


def _online_cart_count(request):
    cart = _load_online_cart(request)
    total = Decimal('0')
    for qty_text in cart.values():
        try:
            total += Decimal(str(qty_text or '0'))
        except Exception:
            continue
    if total <= 0:
        return 0
    if total == total.to_integral_value():
        return int(total)
    return total


def _online_storefront_context(request, tenant, **extra):
    lang = _storefront_lang(request)
    setting = get_ecommerce_setting_safe(tenant)
    if setting and hasattr(setting, 'localized'):
        setting.display_store_name = setting.localized('store_name', lang)
        setting.display_announcement = setting.localized('announcement_text', lang)
        setting.display_hero_eyebrow = setting.localized('hero_eyebrow', lang)
        setting.display_hero_title = setting.localized('hero_title', lang)
        setting.display_hero_subtitle = setting.localized('hero_subtitle', lang)
        setting.display_hero_cta = setting.localized('hero_cta_label', lang)
        setting.display_world_title = setting.localized('world_title', lang)
        setting.display_world_subtitle = setting.localized('world_subtitle', lang)
        setting.display_world_cta = setting.localized('world_cta_label', lang)
        setting.display_about_title = setting.localized('about_title', lang)
        setting.display_about_text = setting.localized('about_text', lang)
        setting.display_contact_text = setting.localized('contact_text', lang)
        setting.display_newsletter_title = setting.localized('newsletter_title', lang)
        setting.display_newsletter_text = setting.localized('newsletter_text', lang)
        setting.display_footer_note = setting.localized('footer_note', lang)
        setting.display_copyright = setting.localized('copyright_text', lang)
        setting.display_nav_items = setting.get_nav_items(lang)
    elif setting:
        setting.display_store_name = setting.store_name or ''
        setting.display_announcement = getattr(setting, 'announcement_text', '') or ''
        setting.display_hero_eyebrow = getattr(setting, 'hero_eyebrow', '') or ''
        setting.display_hero_title = getattr(setting, 'hero_title', '') or ''
        setting.display_hero_subtitle = getattr(setting, 'hero_subtitle', '') or ''
        setting.display_hero_cta = getattr(setting, 'hero_cta_label', '') or ''
        setting.display_world_title = getattr(setting, 'world_title', '') or ''
        setting.display_world_subtitle = getattr(setting, 'world_subtitle', '') or ''
        setting.display_world_cta = getattr(setting, 'world_cta_label', '') or ''
        setting.display_about_title = getattr(setting, 'about_title', '') or ''
        setting.display_about_text = getattr(setting, 'about_text', '') or ''
        setting.display_contact_text = getattr(setting, 'contact_text', '') or ''
        setting.display_newsletter_title = getattr(setting, 'newsletter_title', '') or ''
        setting.display_newsletter_text = getattr(setting, 'newsletter_text', '') or ''
        setting.display_footer_note = getattr(setting, 'footer_note', '') or ''
        setting.display_copyright = getattr(setting, 'copyright_text', '') or ''
        setting.display_nav_items = setting.get_nav_items() if hasattr(setting, 'get_nav_items') else []
    ctx = {
        'ecommerce_setting': setting,
        'cart_count': _online_cart_count(request),
        'thb': thb,
        'ui_language': lang,
        'store_lang': lang,
    }
    style = getattr(setting, 'storefront_style', 'editorial') or 'editorial'
    ctx['storefront_style'] = style
    ctx['storefront_base_template'] = {
        'fresh_market': 'accounting/online_store_base_fresh.html',
        'software': 'accounting/online_store_base_software.html',
    }.get(style, 'accounting/online_store_base.html')
    if style in ('fresh_market', 'software'):
        drawer_rows, drawer_total = _build_cart_rows(
            tenant, _load_online_cart(request), request=request,
        )
        ctx['drawer_cart_rows'] = drawer_rows
        ctx['drawer_cart_total'] = drawer_total
    ctx.update(extra)
    return ctx


_TABLE_EXISTS_CACHE = {}
_TABLE_COLUMNS_CACHE = {}


def _db_table_exists(table_name):
    cached = _TABLE_EXISTS_CACHE.get(table_name)
    if cached is not None:
        return cached
    exists = table_name in connection.introspection.table_names()
    _TABLE_EXISTS_CACHE[table_name] = exists
    return exists


def _db_table_has_column(table_name, column_name):
    cache_key = (table_name, column_name)
    cached = _TABLE_COLUMNS_CACHE.get(cache_key)
    if cached is not None:
        return cached
    if not _db_table_exists(table_name):
        _TABLE_COLUMNS_CACHE[cache_key] = False
        return False
    with connection.cursor() as cursor:
        columns = {col.name for col in connection.introspection.get_table_description(cursor, table_name)}
    has_col = column_name in columns
    _TABLE_COLUMNS_CACHE[cache_key] = has_col
    return has_col


def _storefront_lang(request):
    from .ui_i18n import get_request_language
    return get_request_language(request)


def _localize_product(product, lang='th'):
    if hasattr(product, 'localized'):
        product.display_name = product.localized('name', lang) or product.name
        product.display_description = product.localized('description', lang)
        product.display_specs = product.localized('specs', lang)
        product.display_link_label = product.localized('online_link_label', lang)
    else:
        product.display_name = product.name
        product.display_description = getattr(product, 'description', '') or ''
        product.display_specs = getattr(product, 'specs', '') or ''
        product.display_link_label = getattr(product, 'online_link_label', '') or ''
    return product


def _online_feature_flags():
    product_table = Product._meta.db_table
    return {
        'has_promo_price': _db_table_has_column(product_table, 'promo_price'),
        'has_specs': _db_table_has_column(product_table, 'specs'),
        'has_online_visible': _db_table_has_column(product_table, 'online_visible'),
        'has_ecommerce_category': _db_table_has_column(product_table, 'ecommerce_category_id'),
        'has_online_sort_order': _db_table_has_column(product_table, 'online_sort_order'),
        'has_image_sort_order': _db_table_has_column(product_table, 'image_sort_order'),
        'has_online_link': _db_table_has_column(product_table, 'online_link_url'),
        'has_online_show_cart': _db_table_has_column(product_table, 'online_show_cart'),
        'has_gallery': _db_table_exists(ProductImage._meta.db_table),
    }


def _ensure_default_ecommerce_categories(tenant, ecommerce_setting=None):
    if not _db_table_exists(EcommerceProductCategory._meta.db_table):
        return []
    categories = list(
        EcommerceProductCategory.objects.filter(tenant=tenant, is_active=True).order_by('sort_order', 'id')
    )
    if categories:
        return categories
    setting = ecommerce_setting or get_ecommerce_setting_safe(tenant)
    name = (getattr(setting, 'featured_title', None) or '').strip() or 'Featured'
    eyebrow = (getattr(setting, 'featured_eyebrow', None) or '').strip() or 'Les Archives'
    category = EcommerceProductCategory.objects.create(
        tenant=tenant,
        name=name,
        eyebrow=eyebrow,
        sort_order=1,
        is_active=True,
    )
    return [category]


def _resolve_ecommerce_category(tenant, category_id):
    if not category_id:
        return None
    try:
        return EcommerceProductCategory.objects.get(pk=int(category_id), tenant=tenant, is_active=True)
    except (TypeError, ValueError, EcommerceProductCategory.DoesNotExist):
        return None


def _product_storefront_click_target(request, product):
    """Decide card/title click target: detail page (cart) vs detail link."""
    flags = _online_feature_flags()
    link_url = ''
    if flags.get('has_online_link'):
        link_url = (getattr(product, 'online_link_url', '') or '').strip()
    category = getattr(product, 'ecommerce_category', None) if flags.get('has_ecommerce_category') else None
    is_software = bool(category and getattr(category, 'is_software', False))
    show_cart = True
    if flags.get('has_online_show_cart'):
        show_cart = bool(getattr(product, 'online_show_cart', True))
    elif is_software:
        # Legacy behaviour before online_show_cart column existed.
        show_cart = False

    # When cart is enabled, open product detail so buyer can set qty.
    if show_cart:
        return {
            'href': tenant_path(request, 'accounting:online_product_detail', product.id),
            'external': False,
            'is_software': is_software,
            'show_cart': True,
        }

    # Link-only (no cart): open configured detail/program page.
    if link_url:
        return {
            'href': link_url,
            'external': link_url.lower().startswith('http'),
            'is_software': is_software,
            'show_cart': False,
        }
    if is_software and category is not None:
        return {
            'href': tenant_path(request, 'accounting:online_category', category.id),
            'external': False,
            'is_software': True,
            'show_cart': False,
        }
    return {
        'href': tenant_path(request, 'accounting:online_product_detail', product.id),
        'external': False,
        'is_software': is_software,
        'show_cart': False,
    }


def _annotate_storefront_product(request, product):
    lang = _storefront_lang(request)
    _localize_product(product, lang)
    target = _product_storefront_click_target(request, product)
    product.click_href = target['href']
    product.click_external = target['external']
    product.is_software_item = target['is_software']
    product.show_cart = target['show_cart']
    product.has_detail_link = bool((getattr(product, 'online_link_url', '') or '').strip())
    return product


def get_ecommerce_setting_safe(tenant):
    try:
        settings_qs = EcommerceSetting.objects.filter(tenant=tenant)
        return settings_qs.filter(is_active_style=True).first() or settings_qs.first()
    except ProgrammingError:
        return None


def _resolve_promptpay_for_online_payment(tenant):
    ecommerce_setting = get_ecommerce_setting_safe(tenant)
    if ecommerce_setting:
        mobile = (getattr(ecommerce_setting, 'promptpay_mobile', '') or '').strip()
        if mobile:
            return mobile, 'PromptPay Mobile'

    billing = get_company_setting_safe(tenant)
    promptpay_id = ''
    promptpay_account_name = ''
    if billing:
        promptpay_id = (getattr(billing, 'promptpay_id', '') or '').strip()
        promptpay_account_name = (getattr(billing, 'promptpay_account_name', '') or '').strip()
    if not promptpay_id:
        try:
            app = AppSetting.get_singleton()
            promptpay_id = (getattr(app, 'promptpay_id', '') or '').strip()
            promptpay_account_name = promptpay_account_name or (getattr(app, 'promptpay_account_name', '') or '').strip()
        except Exception:
            pass
    return promptpay_id, promptpay_account_name


def _get_ecommerce_vat_rate(tenant):
    setting = get_ecommerce_setting_safe(tenant)
    if setting and getattr(setting, 'ecommerce_vat_rate_percent', None) is not None:
        try:
            percent = Decimal(str(setting.ecommerce_vat_rate_percent or '0.00'))
            if percent < 0:
                percent = Decimal('0.00')
            return (percent / Decimal('100')).quantize(Decimal('0.0001'))
        except Exception:
            pass
    return get_tenant_vat_rate(tenant)


def _online_products_queryset(tenant, *, include_gallery=False):
    flags = _online_feature_flags()
    qs = Product.objects.filter(tenant=tenant, is_active=True, product_type='product')
    if flags['has_online_visible']:
        qs = qs.filter(online_visible=True)
    if flags['has_ecommerce_category']:
        qs = qs.select_related('ecommerce_category')
    else:
        only_fields = [
            'id', 'code', 'name', 'unit', 'cost', 'price', 'qty', 'description', 'image', 'product_type',
        ]
        if flags['has_promo_price']:
            only_fields.append('promo_price')
        if flags['has_specs']:
            only_fields.append('specs')
        qs = qs.only(*only_fields)
    if include_gallery and flags['has_gallery']:
        qs = qs.prefetch_related('gallery_images')
    return qs


def _inventory_product_queryset(tenant, *, include_gallery=False):
    qs = Product.objects.filter(tenant=tenant)
    if _online_feature_flags()['has_ecommerce_category']:
        qs = qs.select_related('ecommerce_category')
    if include_gallery and _online_feature_flags()['has_gallery']:
        qs = qs.prefetch_related('gallery_images')
    return qs


def _inventory_product_categories(tenant):
    if not _online_feature_flags()['has_ecommerce_category']:
        return []
    if not _db_table_exists(EcommerceProductCategory._meta.db_table):
        return []
    return list(
        EcommerceProductCategory.objects.filter(tenant=tenant, is_active=True)
        .order_by('sort_order', 'name', 'id')
    )


def _absolute_inventory_product_detail_url(request, product_id):
    from django.conf import settings

    base = (getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/')).rstrip('/')
    return f'{base}{tenant_path(request, "accounting:inventory_product_detail", product_id)}'


def _online_product_unit_price(product):
    flags = _online_feature_flags()
    if flags['has_promo_price']:
        return Decimal(product.online_price() or Decimal('0.00'))
    return Decimal(product.price or Decimal('0.00'))


def _get_ecommerce_vat_mode(tenant):
    setting = get_ecommerce_setting_safe(tenant)
    mode = (getattr(setting, 'ecommerce_vat_mode', '') or 'inclusive').strip().lower()
    return mode if mode in {'inclusive', 'exclusive'} else 'inclusive'


def _online_price_breakdown(unit_price, qty, vat_rate, vat_mode):
    unit_price = Decimal(str(unit_price or '0.00'))
    qty = Decimal(str(qty or '0'))
    vat_rate = Decimal(str(vat_rate or '0'))
    if qty <= 0:
        zero = Decimal('0.00')
        return {
            'unit_ex_vat': zero,
            'unit_vat': zero,
            'unit_total': zero,
            'line_ex_vat': zero,
            'line_vat': zero,
            'line_total': zero,
        }

    if vat_mode == 'exclusive':
        unit_ex_vat = unit_price.quantize(Decimal('0.01'))
        unit_vat = (unit_ex_vat * vat_rate).quantize(Decimal('0.01'))
        unit_total = (unit_ex_vat + unit_vat).quantize(Decimal('0.01'))
        line_ex_vat = (unit_ex_vat * qty).quantize(Decimal('0.01'))
        line_vat = (line_ex_vat * vat_rate).quantize(Decimal('0.01'))
        line_total = (line_ex_vat + line_vat).quantize(Decimal('0.01'))
    else:
        unit_total = unit_price.quantize(Decimal('0.01'))
        if vat_rate > 0:
            unit_ex_vat = (unit_total / (Decimal('1.00') + vat_rate)).quantize(Decimal('0.01'))
        else:
            unit_ex_vat = unit_total
        unit_vat = (unit_total - unit_ex_vat).quantize(Decimal('0.01'))
        line_total = (unit_total * qty).quantize(Decimal('0.01'))
        if vat_rate > 0:
            line_ex_vat = (line_total / (Decimal('1.00') + vat_rate)).quantize(Decimal('0.01'))
        else:
            line_ex_vat = line_total
        line_vat = (line_total - line_ex_vat).quantize(Decimal('0.01'))

    return {
        'unit_ex_vat': unit_ex_vat,
        'unit_vat': unit_vat,
        'unit_total': unit_total,
        'line_ex_vat': line_ex_vat,
        'line_vat': line_vat,
        'line_total': line_total,
    }


def _parse_positive_int(value, default=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _online_product_images(product):
    """Return product images sorted by order (main + gallery)."""
    flags = _online_feature_flags()
    items = []
    if product.image:
        main_order = 0
        if flags['has_image_sort_order']:
            main_order = int(getattr(product, 'image_sort_order', 0) or 0)
        items.append((main_order, 0, 'main', None, product.image))
    if flags['has_gallery']:
        for item in product.gallery_images.all():
            if not item.image:
                continue
            items.append((int(item.sort_order or 0), item.id or 0, 'gallery', item.id, item.image))
    items.sort(key=lambda row: (row[0], row[1]))
    return [
        {'order': order, 'kind': kind, 'id': img_id, 'image': image}
        for order, _sid, kind, img_id, image in items
    ][:5]


def _online_product_image_files(product):
    return [row['image'] for row in _online_product_images(product)]


def _apply_product_image_orders(product, post_data):
    flags = _online_feature_flags()
    if flags['has_image_sort_order'] and 'main_image_order' in post_data:
        product.image_sort_order = _parse_positive_int(post_data.get('main_image_order'), 0)
    if flags['has_gallery']:
        for item in product.gallery_images.all():
            key = f'gallery_order_{item.id}'
            if key in post_data:
                item.sort_order = _parse_positive_int(post_data.get(key), item.sort_order or 0)
                item.save(update_fields=['sort_order'])


def _build_cart_rows(tenant, cart, request=None):
    rows = []
    total = Decimal('0.00')
    if not cart:
        return rows, total
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    lang = _storefront_lang(request) if request is not None else 'th'
    product_map = {p.id: p for p in _online_products_queryset(tenant).filter(pk__in=cart.keys())}
    for product_id_text, qty_text in cart.items():
        try:
            product_id = int(product_id_text)
            qty = Decimal(str(qty_text or '0'))
        except (ValueError, ArithmeticError):
            continue
        if qty <= 0:
            continue
        product = product_map.get(product_id)
        if not product:
            continue
        _localize_product(product, lang)
        pricing = _online_price_breakdown(_online_product_unit_price(product), qty, vat_rate, vat_mode)
        unit_price = pricing['unit_total']
        amount = pricing['line_total']
        total += amount
        promo_price = Decimal('0.00')
        if _online_feature_flags()['has_promo_price']:
            promo_price = Decimal(product.promo_price or Decimal('0.00'))
        normal_pricing = _online_price_breakdown(Decimal(product.price or Decimal('0.00')), Decimal('1'), vat_rate, vat_mode)
        rows.append({
            'product': product,
            'qty': qty,
            'normal_price': normal_pricing['unit_total'],
            'promo_price': promo_price,
            'unit_price': unit_price,
            'unit_ex_vat': pricing['unit_ex_vat'],
            'unit_vat': pricing['unit_vat'],
            'line_ex_vat': pricing['line_ex_vat'],
            'line_vat': pricing['line_vat'],
            'amount': amount,
        })
    return rows, total.quantize(Decimal('0.01'))

def home_view(request):
    """Public marketing homepage (FlowAccount-style landing)."""
    if getattr(request, 'tenant', None):
        return dashboard_view(request)

    dashboard_url = None
    if request.user.is_authenticated:
        if request.user.is_superuser:
            dashboard_url = '/tenants/'
        else:
            from .services import get_user_profile
            profile = get_user_profile(request.user)
            if profile and profile.tenant and profile.tenant.is_active:
                dashboard_url = f'/{profile.tenant.slug}/'

    from .contact_views import _contact_context
    from .google_oauth import resolve_google_redirect_uri
    from .models import Package, AppSetting
    from .permissions import attach_public_feature_lines, build_package_compare_matrix
    from django.conf import settings as dj_settings
    packages = list(Package.objects.filter(is_active=True).order_by('sort_order', 'id'))
    attach_public_feature_lines(packages)
    compare = build_package_compare_matrix(packages)
    app_setting = AppSetting.get_singleton()
    rd_software_notice = ''
    try:
        rd_software_notice = (app_setting.rd_software_notice or '').strip()
    except Exception:
        pass

    response = render(request, 'accounting/home.html', {
        'dashboard_url': dashboard_url,
        'packages': packages,
        'google_client_id': getattr(dj_settings, 'GOOGLE_CLIENT_ID', '') or '',
        'google_redirect_uri': resolve_google_redirect_uri(request),
        'rd_software_notice': rd_software_notice,
        'trial_promo_enabled': bool(getattr(app_setting, 'trial_promo_enabled', False)),
        'trial_promo_months': int(getattr(app_setting, 'trial_promo_months', 6) or 6),
        **_contact_context(app_setting),
        **compare,
    })
    # Avoid stale consent/terms scroll-lock JS being served from browser/CDN cache
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    response['Pragma'] = 'no-cache'
    return response


def _safe_login_next(request):
    """Allow only same-site relative next URLs after login."""
    from django.utils.http import url_has_allowed_host_and_scheme
    nxt = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not nxt.startswith('/') or nxt.startswith('//'):
        return ''
    if nxt.startswith('/login') or nxt.startswith('/logout'):
        return ''
    if not url_has_allowed_host_and_scheme(
        nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure(),
    ):
        return ''
    return nxt


def session_keep_alive_view(request):
    """Touch the session while the user is still moving the mouse/keyboard."""
    if not request.user.is_authenticated:
        return JsonResponse({'ok': False, 'expired': True}, status=401)
    return JsonResponse({'ok': True})


def login_view(request):
    """Login page with username and password authentication"""
    from .security_utils import (
        clear_login_failures,
        login_is_rate_limited,
        record_login_failure,
        user_has_2fa_enabled,
        user_requires_2fa,
    )
    from .two_factor_views import (
        PRE_2FA_BACKEND_KEY,
        PRE_2FA_NEXT_KEY,
        PRE_2FA_USER_KEY,
    )

    next_url = _safe_login_next(request)
    if request.user.is_authenticated:
        if next_url:
            return redirect(next_url)
        if request.user.is_superuser:
            return redirect('tenants')
        from .services import get_user_profile
        profile = get_user_profile(request.user)
        if profile and profile.tenant and profile.tenant.is_active:
            return redirect(f'/{profile.tenant.slug}/')
    if request.method == 'POST':
        username = (request.POST.get('username') or '').strip()
        password = request.POST.get('password')
        if login_is_rate_limited(request, username):
            messages.error(
                request,
                'พยายามเข้าสู่ระบบผิดหลายครั้ง กรุณารอ 15 นาทีแล้วลองใหม่',
            )
            return render(request, 'accounting/login.html')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            clear_login_failures(request, username)
            # Superuser/staff with 2FA: hold session until TOTP verified
            if user_has_2fa_enabled(user):
                request.session[PRE_2FA_USER_KEY] = user.pk
                request.session[PRE_2FA_BACKEND_KEY] = getattr(
                    user, 'backend', 'django.contrib.auth.backends.ModelBackend',
                )
                request.session[PRE_2FA_NEXT_KEY] = next_url or ''
                return redirect('login_2fa')

            auth_login(request, user)
            request.session.set_expiry(int(getattr(settings, 'SESSION_IDLE_SECONDS', 15 * 60)))
            # RD89 ข้อ 14: บันทึกการใช้รหัสผ่าน / การเข้าใช้งาน
            try:
                from .security_monitor import record_successful_login
                record_successful_login(request=request, user=user)
            except Exception:
                pass

            if user_requires_2fa(user) and not user_has_2fa_enabled(user):
                from .services import ensure_superusers_are_tenant_admins
                ensure_superusers_are_tenant_admins()
                messages.warning(request, 'กรุณาเปิดใช้งาน 2FA สำหรับบัญชีสิทธิสูง')
                return redirect('two_factor_setup')

            if next_url:
                return redirect(next_url)
            if user.is_superuser:
                from .services import ensure_superusers_are_tenant_admins
                ensure_superusers_are_tenant_admins()
                return redirect('tenants')
            from .services import get_user_profile
            profile = get_user_profile(user)
            if profile and profile.tenant and profile.tenant.is_active:
                return redirect(f'/{profile.tenant.slug}/')
            if profile and profile.tenant and not profile.tenant.is_active:
                messages.error(
                    request,
                    'บัญชีของคุณรอแอดมินอนุมัติอยู่ กรุณารออีเมลแจ้งเมื่อเปิดใช้งานแล้ว',
                )
                auth_logout(request)
                return redirect('login')
            messages.error(request, 'Tenant ของคุณไม่ได้ใช้งานหรือยังไม่ได้กำหนด')
            auth_logout(request)
            return redirect('login')
        else:
            record_login_failure(request, username)
            messages.error(request, 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง')
    return render(request, 'accounting/login.html')


def logout_view(request):
    user = request.user if getattr(request, 'user', None) and request.user.is_authenticated else None
    if user and not user.is_superuser:
        try:
            from .services import get_user_profile
            profile = get_user_profile(user)
            if profile and profile.tenant:
                log_activity(
                    tenant=profile.tenant,
                    user=user,
                    category=CAT_USER,
                    action='user.logout',
                    summary=f'ออกจากระบบ: {user.username}',
                    object_type='User',
                    object_id=str(user.pk),
                    object_label=user.username,
                    request=request,
                    write_tax_audit=False,
                )
        except Exception:
            pass
    auth_logout(request)
    if request.GET.get('idle') == '1':
        messages.warning(
            request,
            'เซสชันหมดอายุเนื่องจากไม่มีการใช้งาน 15 นาที กรุณาเข้าสู่ระบบอีกครั้ง',
        )
        return redirect('login')
    return redirect('home')


def calc_monthly_wht(monthly_salary, annual_allowance=Decimal('60000')):
    """คำนวณภาษีเงินได้หัก ณ ที่จ่ายรายเดือน (อัตราก้าวหน้า พ.ร.บ. ภาษีเงินได้บุคคลธรรมดา)"""
    annual = monthly_salary * 12
    employment_deduction = min(annual * Decimal('0.50'), Decimal('100000'))
    taxable = max(annual - employment_deduction - annual_allowance, Decimal('0'))
    if taxable <= 0:
        return Decimal('0.00')
    brackets = [
        (Decimal('150000'), Decimal('0')),
        (Decimal('150000'), Decimal('0.05')),
        (Decimal('200000'), Decimal('0.10')),
        (Decimal('250000'), Decimal('0.15')),
        (Decimal('250000'), Decimal('0.20')),
        (Decimal('1000000'), Decimal('0.25')),
        (Decimal('3000000'), Decimal('0.30')),
    ]
    annual_tax = Decimal('0')
    remaining = taxable
    for size, rate in brackets:
        if remaining <= 0:
            break
        in_bracket = min(remaining, size)
        annual_tax += in_bracket * rate
        remaining -= in_bracket
    if remaining > 0:
        annual_tax += remaining * Decimal('0.35')
    return (annual_tax / 12).quantize(Decimal('0.01'))


def get_tenant_vat_rate(tenant=None):
    company_setting = get_company_setting_safe(tenant)
    if company_setting and company_setting.vat_rate is not None:
        return (company_setting.vat_rate / Decimal('100')).quantize(Decimal('0.0001'))
    return VAT_RATE


def _money2(value):
    """Round money to 2 decimal places (half up) for DecimalField(decimal_places=2)."""
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value or 0))
    except (InvalidOperation, ValueError, TypeError):
        amount = Decimal('0')
    return amount.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _parse_date_input(value, fallback=None):
    """Parse HTML/ISO date strings into datetime.date for model DateFields."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = (str(value or '')).strip()
    if not raw:
        return fallback or date.today()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        pass
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y'):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return fallback or date.today()


def get_tenant_social_security_rate(tenant=None):
    company_setting = get_company_setting_safe(tenant)
    if company_setting and company_setting.social_security_rate is not None:
        return company_setting.social_security_rate
    return Decimal('0.00')


def get_tenant_social_security_max(tenant=None):
    company_setting = get_company_setting_safe(tenant)
    if company_setting and company_setting.social_security_max is not None:
        return company_setting.social_security_max
    return Decimal('875.00')


def calc_social_security(amount, tenant=None):
    ssf_rate = get_tenant_social_security_rate(tenant)
    ssf_max = get_tenant_social_security_max(tenant)
    calculated = (amount * ssf_rate / Decimal('100')).quantize(Decimal('0.01'))
    return min(calculated, ssf_max)


def calc_employee_social_security(employee, amount, tenant=None):
    """SSF for an employee; 0 when deduct_social_security is off (e.g. executives)."""
    if employee is not None and not getattr(employee, 'deduct_social_security', True):
        return Decimal('0.00')
    return calc_social_security(amount, tenant)


REPORT_MAPPING_SECTIONS = [
    {'statement': 'income_statement', 'section': 'revenue', 'label': 'งบกำไร-ขาดทุน: รายได้', 'allowed_types': {'revenue'}},
    {'statement': 'income_statement', 'section': 'cogs', 'label': 'งบกำไร-ขาดทุน: ต้นทุนขาย', 'allowed_types': {'cogs'}},
    {'statement': 'income_statement', 'section': 'expense', 'label': 'งบกำไร-ขาดทุน: ค่าใช้จ่าย', 'allowed_types': {'expense'}},
    {'statement': 'balance_sheet', 'section': 'asset', 'label': 'งบดุล: สินทรัพย์', 'allowed_types': {'asset'}},
    {'statement': 'balance_sheet', 'section': 'liability', 'label': 'งบดุล: หนี้สิน', 'allowed_types': {'liability'}},
    {'statement': 'balance_sheet', 'section': 'equity', 'label': 'งบดุล: ส่วนของผู้ถือหุ้น', 'allowed_types': {'equity'}},
    {'statement': 'cash_flow', 'section': 'cash', 'label': 'งบกระแสเงินสด: เงินสด/ธนาคาร', 'allowed_types': {'asset'}},
    {'statement': 'cash_flow', 'section': 'operating', 'label': 'งบกระแสเงินสด: กิจกรรมดำเนินงาน', 'allowed_types': {'asset', 'liability', 'equity', 'revenue', 'cogs', 'expense'}},
    {'statement': 'cash_flow', 'section': 'investing', 'label': 'งบกระแสเงินสด: กิจกรรมลงทุน', 'allowed_types': {'asset'}},
    {'statement': 'cash_flow', 'section': 'financing', 'label': 'งบกระแสเงินสด: กิจกรรมจัดหาเงิน', 'allowed_types': {'liability', 'equity'}},
]


def _expand_account_codes_with_children(codes, tenant=None):
    if not codes or not tenant:
        return set(codes or [])

    accounts = Account.objects.filter(tenant=tenant, is_active=True).values('code', 'parent')
    children_by_parent = {}
    for account in accounts:
        if account['parent']:
            children_by_parent.setdefault(account['parent'], set()).add(account['code'])

    expanded = set(codes)
    pending = list(codes)
    while pending:
        code = pending.pop()
        for child_code in children_by_parent.get(code, set()):
            if child_code not in expanded:
                expanded.add(child_code)
                pending.append(child_code)
    return expanded


def _account_descendant_codes(code, children_by_parent):
    descendants = {code}
    pending = [code]
    while pending:
        current = pending.pop()
        for child_code in children_by_parent.get(current, set()):
            if child_code not in descendants:
                descendants.add(child_code)
                pending.append(child_code)
    return descendants


def _rollup_report_items_to_parent_accounts(items, tenant=None, selected_parent_codes=None):
    if not items or not tenant:
        return items

    accounts = list(Account.objects.filter(tenant=tenant, is_active=True).order_by('code'))
    account_by_code = {account.code: account for account in accounts}
    children_by_parent = {}
    for account in accounts:
        if account.parent:
            children_by_parent.setdefault(account.parent, set()).add(account.code)

    item_by_code = {item['code']: item for item in items}
    item_codes = set(item_by_code)
    rows = []

    if selected_parent_codes:
        selected_codes = set(selected_parent_codes)
        base_codes = []
        for code in sorted(selected_codes):
            account = account_by_code.get(code)
            has_selected_ancestor = False
            parent_code = account.parent if account else ''
            while parent_code:
                if parent_code in selected_codes:
                    has_selected_ancestor = True
                    break
                parent = account_by_code.get(parent_code)
                parent_code = parent.parent if parent else ''
            if account and not has_selected_ancestor:
                base_codes.append(code)
    else:
        # Without explicit mapping, summarize each balance into its immediate parent if available.
        grouped_codes = {}
        for code in item_codes:
            account = account_by_code.get(code)
            base_code = account.parent if account and account.parent else code
            grouped_codes.setdefault(base_code, set()).add(code)
        base_codes = sorted(grouped_codes)

    used_codes = set()
    for base_code in base_codes:
        if selected_parent_codes:
            descendant_codes = _account_descendant_codes(base_code, children_by_parent) & item_codes
        else:
            descendant_codes = grouped_codes.get(base_code, set())
        if not descendant_codes and base_code in item_by_code:
            descendant_codes = {base_code}
        if not descendant_codes:
            continue

        account = account_by_code.get(base_code)
        balance = sum(item_by_code[code]['balance'] for code in descendant_codes)
        debit = sum(item_by_code[code]['debit'] for code in descendant_codes)
        credit = sum(item_by_code[code]['credit'] for code in descendant_codes)
        if not balance and not selected_parent_codes:
            continue

        rows.append({
            'code': base_code,
            'name': account.name if account else item_by_code[next(iter(descendant_codes))]['name'],
            'type': account.type if account else item_by_code[next(iter(descendant_codes))]['type'],
            'normal': account.normal if account else item_by_code[next(iter(descendant_codes))]['normal'],
            'debit': debit,
            'credit': credit,
            'balance': balance,
            'rolled_up_codes': sorted(descendant_codes),
        })
        used_codes.update(descendant_codes)

    if selected_parent_codes:
        # Keep explicitly mapped leaf accounts that were not under a selected parent.
        for code in sorted(item_codes - used_codes):
            if code in selected_parent_codes:
                rows.append(item_by_code[code])

    return rows


def _is_investing_account(account):
    account_text = f'{account.code} {account.name}'.lower()
    investing_terms = (
        'fixed asset', 'equipment', 'vehicle', 'building', 'land',
        'สินทรัพย์ถาวร', 'ที่ดิน', 'อาคาร', 'อุปกรณ์', 'เครื่องจักร', 'ยานพาหนะ',
    )
    return account.type == 'asset' and (
        account.code.startswith('15') or any(term in account_text for term in investing_terms)
    )


def _is_financing_account(account):
    account_text = f'{account.code} {account.name}'.lower()
    financing_terms = (
        'loan', 'borrow', 'capital', 'share', 'dividend',
        'เงินกู้', 'เงินยืม', 'ทุน', 'หุ้น', 'ปันผล', 'เจ้าของ',
    )
    return account.type == 'equity' or (
        account.type == 'liability' and any(term in account_text for term in financing_terms)
    )


def _calculate_cash_flow_direct(fiscal_year, tenant, cash_accounts, mapping):
    cash_codes = {item['code'] for item in cash_accounts}
    if not cash_codes:
        return {
            'operating_cash_flow': Decimal('0.00'),
            'investing_cash_flow': Decimal('0.00'),
            'financing_cash_flow': Decimal('0.00'),
            'net_cash_flow': Decimal('0.00'),
        }

    investing_codes = set(mapping.get('investing') or [])
    financing_codes = set(mapping.get('financing') or [])
    cash_lines = (
        JournalLine.objects
        .select_related('journal', 'account')
        .filter(journal__tenant=tenant, account__code__in=cash_codes, journal__is_posted=True)
    )
    cash_lines = _fy_filter(cash_lines, fiscal_year)

    journal_cash_movements = {}
    for line in cash_lines:
        journal_cash_movements.setdefault(line.journal_id, Decimal('0.00'))
        journal_cash_movements[line.journal_id] += (line.debit or Decimal('0.00')) - (line.credit or Decimal('0.00'))

    if not journal_cash_movements:
        return {
            'operating_cash_flow': Decimal('0.00'),
            'investing_cash_flow': Decimal('0.00'),
            'financing_cash_flow': Decimal('0.00'),
            'net_cash_flow': Decimal('0.00'),
        }

    lines_by_journal = {}
    all_lines = (
        JournalLine.objects
        .select_related('account')
        .filter(journal_id__in=journal_cash_movements.keys())
    )
    for line in all_lines:
        lines_by_journal.setdefault(line.journal_id, []).append(line)

    totals = {
        'operating': Decimal('0.00'),
        'investing': Decimal('0.00'),
        'financing': Decimal('0.00'),
    }
    for journal_id, cash_movement in journal_cash_movements.items():
        if not cash_movement:
            continue
        non_cash_lines = [
            line for line in lines_by_journal.get(journal_id, [])
            if line.account.code not in cash_codes
        ]
        if not non_cash_lines:
            # Internal cash/bank transfer.
            continue

        categories = set()
        for line in non_cash_lines:
            account = line.account
            if account.code in investing_codes or _is_investing_account(account):
                categories.add('investing')
            elif account.code in financing_codes or _is_financing_account(account):
                categories.add('financing')
            else:
                categories.add('operating')

        if 'investing' in categories and 'operating' not in categories and 'financing' not in categories:
            bucket = 'investing'
        elif 'financing' in categories and 'operating' not in categories and 'investing' not in categories:
            bucket = 'financing'
        elif 'investing' in categories:
            bucket = 'investing'
        elif 'financing' in categories:
            bucket = 'financing'
        else:
            bucket = 'operating'
        totals[bucket] += cash_movement

    net_cash_flow = totals['operating'] + totals['investing'] + totals['financing']
    return {
        'operating_cash_flow': totals['operating'],
        'investing_cash_flow': totals['investing'],
        'financing_cash_flow': totals['financing'],
        'net_cash_flow': net_cash_flow,
    }


def report_mapping_codes(tenant=None, include_children=False):
    mapping = {}
    if not tenant:
        return mapping
    try:
        qs = FinancialStatementMapping.objects.filter(tenant=tenant).select_related('account')
        for row in qs:
            mapping.setdefault(row.section, set()).add(row.account.code)
        if include_children:
            mapping = {
                section: _expand_account_codes_with_children(codes, tenant)
                for section, codes in mapping.items()
            }
    except ProgrammingError:
        return {}
    return mapping


def filter_report_items(balances, mapping, section, fallback_types, *, include_opening=False):
    def _has_activity(item):
        if item.get('balance'):
            return True
        if include_opening and (item.get('opening_balance') or item.get('ending_balance')):
            return True
        return False

    mapped_codes = mapping.get(section)
    if mapped_codes:
        mapped_code_set = set(mapped_codes)
        mapped_items = [item for item in balances if item['code'] in mapped_code_set]
        # Include unmapped accounts of the same statement type that already have activity.
        additional_items = [
            item for item in balances
            if item['type'] in fallback_types
            and item['code'] not in mapped_code_set
            and _has_activity(item)
        ]
        return mapped_items + additional_items
    return [item for item in balances if item['type'] in fallback_types]


def _report_parent_codes(tenant):
    qs = Account.objects.filter(is_active=True).exclude(parent='')
    if tenant:
        qs = qs.filter(tenant=tenant)
    return set(qs.values_list('parent', flat=True))


def _with_closing_balance(items, parent_codes=None):
    """Balance-sheet amounts: opening + period movement (each account's own GL).

    Parent/header accounts are kept when they have their own opening or journals.
    ``get_balances`` does not roll children into parents, so summing both is not
    double-counting — dropping parents was dropping real header postings and
    making Assets ≠ Liabilities + Equity while the trial balance still balanced.
    """
    converted = []
    skip = parent_codes or set()
    for item in items:
        opening = Decimal(str(item.get('opening_balance') or 0))
        movement = Decimal(str(item.get('balance') or 0))
        ending = item.get('ending_balance')
        ending = Decimal(str(ending)) if ending is not None else (opening + movement)
        # Hide empty header rows only; keep a parent that actually has a balance.
        if item.get('code') in skip and not opening and not movement and not ending:
            continue
        converted.append({**item, 'balance': ending, 'period_movement': movement, 'ending_balance': ending})
    return converted


def _as_money(value):
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value or 0))


def dbd_yoy_change(current, prior):
    """
    DBD / horizontal-analysis style change metrics.

    change = current - prior
    % = (current - prior) / prior × 100
    When prior is 0 → pct is None (display as N.M. / ไม่มีความหมาย)
    """
    current = Decimal(str(current or 0))
    prior = Decimal(str(prior or 0))
    change = current - prior
    if prior == 0:
        return change, None
    pct = (change / prior * Decimal('100')).quantize(Decimal('0.01'))
    return change, pct


def resolve_compare_fiscal_year(tenant, current_fy, compare_fy_id=None):
    """Pick comparison FY: explicit id, else previous FY by end_date, else None."""
    qs = FiscalYear.objects.filter(tenant=tenant) if tenant else FiscalYear.objects.all()
    if compare_fy_id:
        compare = qs.filter(pk=compare_fy_id).first()
        if compare and (not current_fy or compare.pk != current_fy.pk):
            return compare
        return None
    if not current_fy:
        return None
    return (
        qs.filter(end_date__lt=current_fy.start_date)
        .order_by('-end_date')
        .first()
    )


def _prior_balance_map(balances):
    return {item['code']: item['balance'] for item in balances}


def _merge_compare_section(current_items, prior_items, include_zero=False):
    """Union line items by account code and attach DBD YoY fields."""
    prior_by_code = {item['code']: item for item in prior_items}
    current_by_code = {item['code']: item for item in current_items}
    codes = sorted(set(current_by_code) | set(prior_by_code))
    merged = []
    for code in codes:
        cur = current_by_code.get(code)
        pri = prior_by_code.get(code)
        if cur is None:
            cur = {
                'code': pri['code'],
                'name': pri['name'],
                'type': pri['type'],
                'normal': pri.get('normal'),
                'debit': Decimal('0.00'),
                'credit': Decimal('0.00'),
                'balance': Decimal('0.00'),
            }
        prior_bal = pri['balance'] if pri else Decimal('0.00')
        if not include_zero and not cur['balance'] and not prior_bal:
            continue
        change, pct = dbd_yoy_change(cur['balance'], prior_bal)
        merged.append({
            **cur,
            'prior_balance': prior_bal,
            'yoy_change': change,
            'yoy_pct': pct,
        })
    return merged


def _attach_yoy_totals(current, prior):
    change, pct = dbd_yoy_change(current, prior)
    return {
        'prior': prior,
        'change': change,
        'pct': pct,
    }


def report_mapping_form_sections(tenant=None):
    accounts = list(Account.objects.filter(tenant=tenant, is_active=True).order_by('code')) if tenant else []
    account_by_code = {account.code: account for account in accounts}
    parent_codes = {account.parent for account in accounts if account.parent}
    for account in accounts:
        parent = account_by_code.get(account.parent)
        account.parent_display = f"{parent.code} — {parent.name}" if parent else account.parent
        account.is_parent_account = account.code in parent_codes
    mapping = report_mapping_codes(tenant)
    sections = []
    for section in REPORT_MAPPING_SECTIONS:
        section_accounts = [account for account in accounts if account.type in section['allowed_types']]
        sections.append({
            **section,
            'field_name': f"mapping_{section['section']}",
            'selected_codes': mapping.get(section['section'], set()),
            'parent_accounts': [account for account in section_accounts if account.is_parent_account],
            'child_accounts': [account for account in section_accounts if not account.is_parent_account],
        })
    return accounts, sections


def build_report_context(fiscal_year=None, tenant=None, use_mapping=True, compare_fy=None):
    balances = get_balances(fiscal_year, tenant=tenant)
    prior_balances = get_balances(compare_fy, tenant=tenant) if compare_fy else []
    raw_mapping = report_mapping_codes(tenant) if use_mapping else {}
    mapping = report_mapping_codes(tenant, include_children=True) if use_mapping else {}

    revenue_base_items = filter_report_items(balances, mapping, 'revenue', {'revenue'})
    cogs_base_items = filter_report_items(balances, mapping, 'cogs', {'cogs'})
    expense_base_items = filter_report_items(balances, mapping, 'expense', {'expense'})
    prior_revenue_base = filter_report_items(prior_balances, mapping, 'revenue', {'revenue'}) if compare_fy else []
    prior_cogs_base = filter_report_items(prior_balances, mapping, 'cogs', {'cogs'}) if compare_fy else []
    prior_expense_base = filter_report_items(prior_balances, mapping, 'expense', {'expense'}) if compare_fy else []

    revenue = sum(item['balance'] for item in revenue_base_items)
    cogs = sum(item['balance'] for item in cogs_base_items)
    expenses = sum(item['balance'] for item in expense_base_items)
    gross_profit = revenue - cogs
    net_profit = gross_profit - expenses

    prior_revenue = sum(item['balance'] for item in prior_revenue_base)
    prior_cogs = sum(item['balance'] for item in prior_cogs_base)
    prior_expenses = sum(item['balance'] for item in prior_expense_base)
    prior_gross_profit = prior_revenue - prior_cogs
    prior_net_profit = prior_gross_profit - prior_expenses

    try:
        budget_qs = Budget.objects.filter(tenant=tenant, fiscal_year=fiscal_year)
        budget_map = {b.account.code: b.amount for b in budget_qs.select_related('account')}
    except ProgrammingError:
        budget_map = {}

    def _pct(amount):
        if revenue:
            return round(Decimal(str(amount)) / Decimal(str(revenue)) * 100, 2)
        return Decimal('0.00')

    if compare_fy:
        revenue_items = _merge_compare_section(
            [{**item, 'pct': _pct(item['balance']),
              'budget': budget_map.get(item['code'], Decimal('0.00')),
              'variance': item['balance'] - budget_map.get(item['code'], Decimal('0.00'))}
             for item in revenue_base_items],
            prior_revenue_base,
            include_zero=bool(raw_mapping.get('revenue')),
        )
        # re-attach budget on merged items that came only from prior
        for item in revenue_items:
            item.setdefault('budget', budget_map.get(item['code'], Decimal('0.00')))
            item.setdefault('variance', item['balance'] - item['budget'])
            item['pct'] = _pct(item['balance'])
        cogs_items = _merge_compare_section(
            [{**item, 'pct': _pct(item['balance']),
              'budget': budget_map.get(item['code'], Decimal('0.00')),
              'variance': item['balance'] - budget_map.get(item['code'], Decimal('0.00'))}
             for item in cogs_base_items],
            prior_cogs_base,
            include_zero=bool(raw_mapping.get('cogs')),
        )
        for item in cogs_items:
            item.setdefault('budget', budget_map.get(item['code'], Decimal('0.00')))
            item.setdefault('variance', item['balance'] - item['budget'])
            item['pct'] = _pct(item['balance'])
        expense_items = _merge_compare_section(
            [{**item, 'pct': _pct(item['balance']),
              'budget': budget_map.get(item['code'], Decimal('0.00')),
              'variance': item['balance'] - budget_map.get(item['code'], Decimal('0.00'))}
             for item in expense_base_items],
            prior_expense_base,
            include_zero=bool(raw_mapping.get('expense')),
        )
        for item in expense_items:
            item.setdefault('budget', budget_map.get(item['code'], Decimal('0.00')))
            item.setdefault('variance', item['balance'] - item['budget'])
            item['pct'] = _pct(item['balance'])
    else:
        revenue_items = [
            {**item, 'pct': _pct(item['balance']),
             'budget': budget_map.get(item['code'], Decimal('0.00')),
             'variance': item['balance'] - budget_map.get(item['code'], Decimal('0.00')),
             'prior_balance': Decimal('0.00'), 'yoy_change': Decimal('0.00'), 'yoy_pct': None}
            for item in revenue_base_items if item['balance'] or raw_mapping.get('revenue')
        ]
        cogs_items = [
            {**item, 'pct': _pct(item['balance']),
             'budget': budget_map.get(item['code'], Decimal('0.00')),
             'variance': item['balance'] - budget_map.get(item['code'], Decimal('0.00')),
             'prior_balance': Decimal('0.00'), 'yoy_change': Decimal('0.00'), 'yoy_pct': None}
            for item in cogs_base_items if item['balance'] or raw_mapping.get('cogs')
        ]
        expense_items = [
            {**item, 'pct': _pct(item['balance']),
             'budget': budget_map.get(item['code'], Decimal('0.00')),
             'variance': item['balance'] - budget_map.get(item['code'], Decimal('0.00')),
             'prior_balance': Decimal('0.00'), 'yoy_change': Decimal('0.00'), 'yoy_pct': None}
            for item in expense_base_items if item['balance'] or raw_mapping.get('expense')
        ]

    budget_revenue = sum(budget_map.get(item['code'], Decimal('0')) for item in revenue_base_items)
    budget_cogs = sum(budget_map.get(item['code'], Decimal('0')) for item in cogs_base_items)
    budget_expenses = sum(budget_map.get(item['code'], Decimal('0')) for item in expense_base_items)
    budget_gross_profit = budget_revenue - budget_cogs
    budget_net_profit = budget_gross_profit - budget_expenses

    parent_codes = _report_parent_codes(tenant)

    assets_base = _with_closing_balance(
        filter_report_items(balances, mapping, 'asset', {'asset'}, include_opening=True),
        parent_codes,
    )
    liabilities_base = _with_closing_balance(
        filter_report_items(balances, mapping, 'liability', {'liability'}, include_opening=True),
        parent_codes,
    )
    equity_base = _with_closing_balance(
        filter_report_items(balances, mapping, 'equity', {'equity'}, include_opening=True),
        parent_codes,
    )
    prior_assets_base = _with_closing_balance(
        filter_report_items(prior_balances, mapping, 'asset', {'asset'}, include_opening=True),
        parent_codes,
    ) if compare_fy else []
    prior_liabilities_base = _with_closing_balance(
        filter_report_items(prior_balances, mapping, 'liability', {'liability'}, include_opening=True),
        parent_codes,
    ) if compare_fy else []
    prior_equity_base = _with_closing_balance(
        filter_report_items(prior_balances, mapping, 'equity', {'equity'}, include_opening=True),
        parent_codes,
    ) if compare_fy else []

    if compare_fy:
        assets = _merge_compare_section(assets_base, prior_assets_base)
        liabilities = _merge_compare_section(liabilities_base, prior_liabilities_base)
        equity = _merge_compare_section(equity_base, prior_equity_base)
    else:
        assets = [{**item, 'prior_balance': Decimal('0.00'), 'yoy_change': Decimal('0.00'), 'yoy_pct': None} for item in assets_base]
        liabilities = [{**item, 'prior_balance': Decimal('0.00'), 'yoy_change': Decimal('0.00'), 'yoy_pct': None} for item in liabilities_base]
        equity = [{**item, 'prior_balance': Decimal('0.00'), 'yoy_change': Decimal('0.00'), 'yoy_pct': None} for item in equity_base]
    assets = [item for item in assets if item.get('balance') or item.get('prior_balance')]
    liabilities = [item for item in liabilities if item.get('balance') or item.get('prior_balance')]
    equity = [item for item in equity if item.get('balance') or item.get('prior_balance')]

    cash_accounts = filter_report_items(balances, mapping, 'cash', {'asset'}, include_opening=True)
    if not mapping.get('cash'):
        cash_accounts = [
            item for item in assets_base
            if item['code'].startswith('11') or 'cash' in item['name'].lower() or 'bank' in item['name'].lower()
        ]
    else:
        cash_accounts = _with_closing_balance(cash_accounts, parent_codes)
    prior_cash_accounts = []
    if compare_fy:
        prior_cash_accounts = filter_report_items(prior_balances, mapping, 'cash', {'asset'}, include_opening=True)
        if not mapping.get('cash'):
            prior_cash_accounts = [
                item for item in prior_assets_base
                if item['code'].startswith('11') or 'cash' in item['name'].lower() or 'bank' in item['name'].lower()
            ]
        else:
            prior_cash_accounts = _with_closing_balance(prior_cash_accounts, parent_codes)
        cash_accounts = _merge_compare_section(cash_accounts, prior_cash_accounts)

    operating_items = filter_report_items(balances, mapping, 'operating', set())
    investing_items = filter_report_items(balances, mapping, 'investing', set())
    financing_items = filter_report_items(balances, mapping, 'financing', set())
    cash_for_cf = filter_report_items(balances, mapping, 'cash', {'asset'})
    if not mapping.get('cash'):
        cash_for_cf = [item for item in assets_base if item['code'].startswith('11') or 'cash' in item['name'].lower() or 'bank' in item['name'].lower()]
    cash_flow = _calculate_cash_flow_direct(fiscal_year, tenant, cash_for_cf, mapping)
    operating_cash_flow = cash_flow['operating_cash_flow']
    investing_cash_flow = cash_flow['investing_cash_flow']
    financing_cash_flow = cash_flow['financing_cash_flow']
    net_cash_flow = cash_flow['net_cash_flow']

    prior_operating_cash_flow = prior_investing_cash_flow = prior_financing_cash_flow = prior_net_cash_flow = Decimal('0.00')
    if compare_fy:
        prior_cash_for_cf = filter_report_items(prior_balances, mapping, 'cash', {'asset'})
        if not mapping.get('cash'):
            prior_cash_for_cf = [
                item for item in prior_assets_base
                if item['code'].startswith('11') or 'cash' in item['name'].lower() or 'bank' in item['name'].lower()
            ]
        prior_cf = _calculate_cash_flow_direct(compare_fy, tenant, prior_cash_for_cf, mapping)
        prior_operating_cash_flow = prior_cf['operating_cash_flow']
        prior_investing_cash_flow = prior_cf['investing_cash_flow']
        prior_financing_cash_flow = prior_cf['financing_cash_flow']
        prior_net_cash_flow = prior_cf['net_cash_flow']

    total_cash = _as_money(sum((item['balance'] for item in cash_accounts), Decimal('0.00')))
    prior_total_cash = (
        _as_money(sum((item.get('prior_balance') or Decimal('0.00') for item in cash_accounts), Decimal('0.00')))
        if compare_fy else Decimal('0.00')
    )
    total_assets = _as_money(sum((item['balance'] for item in assets_base), Decimal('0.00')))
    total_liabilities = _as_money(sum((item['balance'] for item in liabilities_base), Decimal('0.00')))
    total_equity = _as_money(sum((item['balance'] for item in equity_base), Decimal('0.00'))) + _as_money(net_profit)
    prior_total_assets = _as_money(sum((item['balance'] for item in prior_assets_base), Decimal('0.00')))
    prior_total_liabilities = _as_money(sum((item['balance'] for item in prior_liabilities_base), Decimal('0.00')))
    prior_total_equity = _as_money(sum((item['balance'] for item in prior_equity_base), Decimal('0.00'))) + _as_money(prior_net_profit)
    total_dr = _as_money(sum((item['debit'] for item in balances), Decimal('0.00')))
    total_cr = _as_money(sum((item['credit'] for item in balances), Decimal('0.00')))
    total_opening = _as_money(sum((item.get('opening_balance') or Decimal('0.00') for item in balances), Decimal('0.00')))
    total_ending = _as_money(sum((item.get('ending_balance', item.get('balance') or Decimal('0.00')) for item in balances), Decimal('0.00')))
    bs_financing_total = total_liabilities + total_equity
    bs_difference = (total_assets - bs_financing_total).quantize(Decimal('0.01'))
    bs_is_balanced = bs_difference == Decimal('0.00')
    prior_bs_financing_total = prior_total_liabilities + prior_total_equity
    prior_bs_difference = (prior_total_assets - prior_bs_financing_total).quantize(Decimal('0.01'))
    bs_opening_assets = _as_money(sum((item.get('opening_balance') or Decimal('0.00') for item in assets_base), Decimal('0.00')))
    bs_opening_liabilities = _as_money(sum((item.get('opening_balance') or Decimal('0.00') for item in liabilities_base), Decimal('0.00')))
    bs_opening_equity = _as_money(sum((item.get('opening_balance') or Decimal('0.00') for item in equity_base), Decimal('0.00')))
    bs_opening_difference = (bs_opening_assets - bs_opening_liabilities - bs_opening_equity).quantize(Decimal('0.01'))

    yoy_revenue = _attach_yoy_totals(revenue, prior_revenue)
    yoy_cogs = _attach_yoy_totals(cogs, prior_cogs)
    yoy_expenses = _attach_yoy_totals(expenses, prior_expenses)
    yoy_gross_profit = _attach_yoy_totals(gross_profit, prior_gross_profit)
    yoy_net_profit = _attach_yoy_totals(net_profit, prior_net_profit)
    yoy_total_assets = _attach_yoy_totals(total_assets, prior_total_assets)
    yoy_total_liabilities = _attach_yoy_totals(total_liabilities, prior_total_liabilities)
    yoy_total_equity = _attach_yoy_totals(total_equity, prior_total_equity)
    yoy_operating_cf = _attach_yoy_totals(operating_cash_flow, prior_operating_cash_flow)
    yoy_investing_cf = _attach_yoy_totals(investing_cash_flow, prior_investing_cash_flow)
    yoy_financing_cf = _attach_yoy_totals(financing_cash_flow, prior_financing_cash_flow)
    yoy_net_cf = _attach_yoy_totals(net_cash_flow, prior_net_cash_flow)
    yoy_total_cash = _attach_yoy_totals(total_cash, prior_total_cash)

    proforma = build_proforma_closed_balance_sheet(
        assets, liabilities, equity, net_profit, tenant=tenant,
    )
    proforma['proforma_year_already_closed'] = bool(
        fiscal_year and (
            getattr(fiscal_year, 'is_closed', False)
            or getattr(fiscal_year, 'year_end_status', '') == 'posted'
        )
    )

    from .financial_ratios import build_financial_ratios
    ratios = build_financial_ratios(
        revenue=revenue,
        cogs=cogs,
        expenses=expenses,
        gross_profit=gross_profit,
        net_profit=net_profit,
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity,
        total_cash=total_cash,
        assets=assets,
        liabilities=liabilities,
        prior_revenue=prior_revenue,
        prior_cogs=prior_cogs,
        prior_expenses=prior_expenses,
        prior_gross_profit=prior_gross_profit,
        prior_net_profit=prior_net_profit,
        prior_total_assets=prior_total_assets,
        prior_total_liabilities=prior_total_liabilities,
        prior_total_equity=prior_total_equity,
        prior_total_cash=prior_total_cash,
        compare_enabled=bool(compare_fy),
    )

    return {
        'balances': balances,
        'revenue': revenue,
        'cogs': cogs,
        'expenses': expenses,
        'gross_profit': gross_profit,
        'net_profit': net_profit,
        'revenue_items': revenue_items,
        'cogs_items': cogs_items,
        'expense_items': expense_items,
        'assets': assets,
        'liabilities': liabilities,
        'equity': equity,
        'cash_accounts': cash_accounts,
        'operating_items': operating_items,
        'investing_items': investing_items,
        'financing_items': financing_items,
        'operating_cash_flow': operating_cash_flow,
        'investing_cash_flow': investing_cash_flow,
        'financing_cash_flow': financing_cash_flow,
        'net_cash_flow': net_cash_flow,
        'total_cash': total_cash,
        'total_assets': total_assets,
        'total_liabilities': total_liabilities,
        'total_equity': total_equity,
        'bs_financing_total': bs_financing_total,
        'bs_difference': bs_difference,
        'bs_is_balanced': bs_is_balanced,
        'prior_bs_financing_total': prior_bs_financing_total,
        'prior_bs_difference': prior_bs_difference,
        'bs_opening_assets': bs_opening_assets,
        'bs_opening_liabilities': bs_opening_liabilities,
        'bs_opening_equity': bs_opening_equity,
        'bs_opening_difference': bs_opening_difference,
        'total_dr': total_dr,
        'total_cr': total_cr,
        'total_opening': total_opening,
        'total_ending': total_ending,
        'budget_revenue': budget_revenue,
        'budget_cogs': budget_cogs,
        'budget_expenses': budget_expenses,
        'budget_gross_profit': budget_gross_profit,
        'budget_net_profit': budget_net_profit,
        'var_revenue': revenue - budget_revenue,
        'var_cogs': cogs - budget_cogs,
        'var_expenses': expenses - budget_expenses,
        'var_gross_profit': gross_profit - budget_gross_profit,
        'var_net_profit': net_profit - budget_net_profit,
        # Comparative (DBD)
        'compare_enabled': bool(compare_fy),
        'compare_fy': compare_fy,
        'current_fy_label': getattr(fiscal_year, 'year_label', None) or 'ปีปัจจุบัน',
        'prior_revenue': prior_revenue,
        'prior_cogs': prior_cogs,
        'prior_expenses': prior_expenses,
        'prior_gross_profit': prior_gross_profit,
        'prior_net_profit': prior_net_profit,
        'prior_total_assets': prior_total_assets,
        'prior_total_liabilities': prior_total_liabilities,
        'prior_total_equity': prior_total_equity,
        'prior_operating_cash_flow': prior_operating_cash_flow,
        'prior_investing_cash_flow': prior_investing_cash_flow,
        'prior_financing_cash_flow': prior_financing_cash_flow,
        'prior_net_cash_flow': prior_net_cash_flow,
        'prior_total_cash': prior_total_cash,
        'yoy_revenue': yoy_revenue,
        'yoy_cogs': yoy_cogs,
        'yoy_expenses': yoy_expenses,
        'yoy_gross_profit': yoy_gross_profit,
        'yoy_net_profit': yoy_net_profit,
        'yoy_total_assets': yoy_total_assets,
        'yoy_total_liabilities': yoy_total_liabilities,
        'yoy_total_equity': yoy_total_equity,
        'yoy_operating_cf': yoy_operating_cf,
        'yoy_investing_cf': yoy_investing_cf,
        'yoy_financing_cf': yoy_financing_cf,
        'yoy_net_cf': yoy_net_cf,
        'yoy_total_cash': yoy_total_cash,
        **proforma,
        **ratios,
    }


def parse_monthly_vat_period(month_value):
    today = date.today()
    try:
        year_text, month_text = (month_value or '').split('-', 1)
        year = int(year_text)
        month = int(month_text)
        if month < 1 or month > 12:
            raise ValueError
    except (TypeError, ValueError):
        year = today.year
        month = today.month

    start_date = date(year, month, 1)
    end_date = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start_date, end_date, f'{year:04d}-{month:02d}'


def parse_monthly_vat_period_range(month_from=None, month_to=None):
    """
    Inclusive month range → [start_date, end_date) plus labels.
    Returns: start, end_exclusive, month_from_value, month_to_value, label, value_key
    """
    start_a, end_a, val_a = parse_monthly_vat_period(month_from)
    start_b, end_b, val_b = parse_monthly_vat_period(month_to or month_from or val_a)
    if start_b < start_a:
        start_a, end_a, val_a, start_b, end_b, val_b = start_b, end_b, val_b, start_a, end_a, val_a
    if val_a == val_b:
        label = start_a.strftime('%m/%Y')
        value_key = val_a
    else:
        label = f'{start_a.strftime("%m/%Y")} - {start_b.strftime("%m/%Y")}'
        value_key = f'{val_a}_{val_b}'
    return start_a, end_b, val_a, val_b, label, value_key


def _vat_report_voided_doc_journal_ids(tenant, start_date, end_date):
    """
    Journal IDs for voided purchases/invoices/payment vouchers still dated in this VAT period.

    Cancel clears the document→journal FK (or marks settlements void), so those posted
    lines would otherwise reappear in the orphan-journal fallback of build_monthly_vat_report.
    Reverse entries of those journals are suppressed too (orphan path already skips
    ref_type=reverse_entry, but keep them out of linked sets consistently).
    """
    ids = set()
    period_journals = Journal.objects.filter(
        tenant=tenant,
        is_posted=True,
        jdate__gte=start_date,
        jdate__lt=end_date,
    )

    voided_pur_nos = list(
        Purchase.objects.filter(tenant=tenant, status='voided').values_list('pur_no', flat=True)
    )
    if voided_pur_nos:
        pur_ref_ids = [str(n) for n in voided_pur_nos]
        purchase_jids = set(
            period_journals.filter(ref_type='purchase', ref_id__in=pur_ref_ids).values_list('id', flat=True)
        )
        ids |= purchase_jids
        voided_pay_nos = list(
            Payment.objects.filter(tenant=tenant, purchase__status='voided')
            .exclude(pay_no='')
            .values_list('pay_no', flat=True)
        )
        if voided_pay_nos:
            ids |= set(
                period_journals.filter(
                    ref_type='payment',
                    ref_id__in=[str(n) for n in voided_pay_nos],
                ).values_list('id', flat=True)
            )

    voided_inv_nos = list(
        Invoice.objects.filter(tenant=tenant, status='voided').values_list('inv_no', flat=True)
    )
    if voided_inv_nos:
        inv_ref_ids = [str(n) for n in voided_inv_nos]
        ids |= set(
            period_journals.filter(ref_type__in=['invoice', 'sale'], ref_id__in=inv_ref_ids).values_list(
                'id', flat=True
            )
        )
        ids |= set(
            period_journals.filter(ref_type='cogs', ref_id__in=inv_ref_ids).values_list('id', flat=True)
        )

    # ใบสำคัญจ่ายที่ยกเลิก / การจ่ายที่ void แล้ว — journal ต้องไม่กลับมาใน orphan VAT
    from .models import PaymentVoucherPayment
    void_pv_settle_qs = PaymentVoucherPayment.objects.filter(
        tenant=tenant,
        is_void=True,
        journal_id__isnull=False,
        journal__is_posted=True,
        journal__jdate__gte=start_date,
        journal__jdate__lt=end_date,
    )
    ids |= set(void_pv_settle_qs.values_list('journal_id', flat=True))
    void_pvp_nos = list(
        PaymentVoucherPayment.objects.filter(tenant=tenant, is_void=True)
        .exclude(pay_no='')
        .values_list('pay_no', flat=True)
    )
    if void_pvp_nos:
        ids |= set(
            period_journals.filter(
                ref_type='payment_voucher',
                ref_id__in=[str(n) for n in void_pvp_nos],
            ).values_list('id', flat=True)
        )

    if ids:
        ids |= set(
            Journal.objects.filter(
                tenant=tenant,
                ref_type='reverse_entry',
                ref_id__in=[str(i) for i in ids],
            ).values_list('id', flat=True)
        )
    return ids


def _posted_gl_entry_no(journal) -> str:
    """Journal entry number once the row is on the real general ledger."""
    if journal is not None and getattr(journal, 'is_posted', False):
        return (getattr(journal, 'entry_no', None) or '').strip()
    return ''


def build_monthly_vat_report(tenant, month_value=None):
    from .tax_compliance import party_branch_code

    start_date, end_date, selected_month = parse_monthly_vat_period(month_value)
    vat_rate = get_tenant_vat_rate(tenant)

    sales_rows = []
    sales_qs = Invoice.objects.filter(
        tenant=tenant,
        idate__gte=start_date,
        idate__lt=end_date,
    ).exclude(status='voided').select_related('customer', 'journal').order_by('idate', 'inv_no')
    for invoice in sales_qs:
        taxable_amount = (invoice.subtotal or Decimal('0.00')) - (invoice.discount or Decimal('0.00'))
        sales_rows.append({
            'date': invoice.idate,
            'doc_no': invoice.inv_no,
            'party_name': invoice.customer.name,
            'tax_id': invoice.customer.tax_id,
            'branch_code': party_branch_code(invoice.customer),
            'taxable_amount': taxable_amount,
            'vat': invoice.vat or Decimal('0.00'),
            'total': invoice.total or Decimal('0.00'),
            'status': invoice.get_status_display(),
            'doc_kind': 'invoice',
            'gl_posted': bool(invoice.journal_id and invoice.journal.is_posted),
            'gl_entry_no': _posted_gl_entry_no(invoice.journal),
        })
    invoice_journal_ids = set(sales_qs.exclude(journal__isnull=True).values_list('journal_id', flat=True))

    # ใบเพิ่มหนี้ / ใบลดหนี้ (เครดิต–เดบิตโน้ต) — ประกาศ 89 ข้อ 7(10)
    cdn_qs = CreditDebitNote.objects.filter(
        tenant=tenant,
        ndate__gte=start_date,
        ndate__lt=end_date,
    ).select_related('customer', 'journal').order_by('ndate', 'note_no')
    for note in cdn_qs:
        sign = Decimal('-1') if note.note_type == 'credit' else Decimal('1')
        taxable = (note.subtotal or Decimal('0.00')) * sign
        vat_amt = (note.vat or Decimal('0.00')) * sign
        total_amt = (note.total or Decimal('0.00')) * sign
        kind_label = 'ใบลดหนี้' if note.note_type == 'credit' else 'ใบเพิ่มหนี้'
        sales_rows.append({
            'date': note.ndate,
            'doc_no': note.note_no,
            'party_name': note.customer.name if note.customer_id else '',
            'tax_id': getattr(note.customer, 'tax_id', '') if note.customer_id else '',
            'branch_code': party_branch_code(note.customer) if note.customer_id else '00000',
            'taxable_amount': taxable,
            'vat': vat_amt,
            'total': total_amt,
            'status': kind_label,
            'doc_kind': note.note_type,
            'gl_posted': bool(note.journal_id and note.journal.is_posted),
            'gl_entry_no': _posted_gl_entry_no(note.journal),
        })
    cdn_journal_ids = set(cdn_qs.exclude(journal__isnull=True).values_list('journal_id', flat=True))
    invoice_journal_ids |= cdn_journal_ids

    purchase_rows = []
    purchase_qs = Purchase.objects.filter(
        tenant=tenant,
        pdate__gte=start_date,
        pdate__lt=end_date,
    ).exclude(status='voided').select_related('supplier', 'journal').order_by('pdate', 'pur_no')
    for purchase in purchase_qs:
        vat_amt = purchase.vat or Decimal('0.00')
        if vat_amt <= 0:
            # ไม่มีภาษีซื้อ (เช่น ซื้อต่างชาติ) — ไม่ใส่ในรายงานภาษีซื้อ
            continue
        doc_no = (getattr(purchase, 'supplier_tax_invoice_no', None) or '').strip() or purchase.pur_no
        purchase_rows.append({
            'date': getattr(purchase, 'supplier_tax_invoice_date', None) or purchase.pdate,
            'doc_no': doc_no,
            'party_name': purchase.supplier.name,
            'tax_id': purchase.supplier.tax_id,
            'branch_code': party_branch_code(purchase.supplier),
            'taxable_amount': purchase.subtotal or Decimal('0.00'),
            'vat': vat_amt,
            'total': purchase.total or Decimal('0.00'),
            'status': purchase.get_status_display(),
            'doc_kind': 'purchase',
            'gl_posted': bool(purchase.journal_id and purchase.journal.is_posted),
            'gl_entry_no': _posted_gl_entry_no(purchase.journal),
        })
    # ใบสำคัญจ่ายค่าใช้จ่ายที่มี VAT
    from .models import PaymentVoucher, PaymentVoucherPayment
    pv_qs = (
        PaymentVoucher.objects.filter(
            tenant=tenant,
            kind='expense',
            vat__gt=0,
            claim_vat=True,
            vdate__gte=start_date,
            vdate__lt=end_date,
        )
        .exclude(status='void')
        .select_related('supplier')
        .prefetch_related('settlements__journal')
        .order_by('vdate', 'voucher_no')
    )
    for pv in pv_qs:
        party = pv.supplier
        gl_entry_nos = []
        for settlement in pv.settlements.all():
            if settlement.is_void:
                continue
            entry_no = _posted_gl_entry_no(settlement.journal)
            if entry_no and entry_no not in gl_entry_nos:
                gl_entry_nos.append(entry_no)
        purchase_rows.append({
            'date': pv.tax_invoice_date or pv.vdate,
            'doc_no': (pv.tax_invoice_no or '').strip() or pv.voucher_no,
            'party_name': pv.payee_name or (party.name if party else ''),
            'tax_id': getattr(party, 'tax_id', '') if party else '',
            'branch_code': party_branch_code(party) if party else '00000',
            'taxable_amount': pv.subtotal or Decimal('0.00'),
            'vat': pv.vat or Decimal('0.00'),
            'total': (Decimal(str(pv.subtotal or 0)) + Decimal(str(pv.vat or 0))).quantize(Decimal('0.01')),
            'status': pv.get_status_display(),
            'doc_kind': 'payment_voucher',
            'gl_entry_no': ', '.join(gl_entry_nos),
        })
    purchase_journal_ids = set(
        purchase_qs.filter(vat__gt=0).exclude(journal__isnull=True).values_list('journal_id', flat=True)
    )
    pv_journal_ids = set(
        PaymentVoucherPayment.objects.filter(
            voucher__in=pv_qs, is_void=False,
        ).exclude(journal__isnull=True).values_list('journal_id', flat=True)
    )
    purchase_journal_ids |= pv_journal_ids

    linked_journal_ids = invoice_journal_ids | purchase_journal_ids
    # Cancel clears document.journal FK then posts a reverse entry. Voided docs are
    # already excluded above, but their original VAT lines would reappear via the
    # orphan journal fallback — suppress those journals (and their reverses).
    linked_journal_ids |= _vat_report_voided_doc_journal_ids(tenant, start_date, end_date)
    # PV ที่ไม่เครดิตภาษีซื้อ — อย่าให้ journal (ที่อาจยัง Dr ภาษีซื้ออยู่) โผล่ทาง orphan
    non_claim_pv_journal_ids = set(
        PaymentVoucherPayment.objects.filter(
            tenant=tenant,
            is_void=False,
            voucher__kind='expense',
            voucher__claim_vat=False,
            voucher__vat__gt=0,
        )
        .exclude(journal__isnull=True)
        .exclude(voucher__status='void')
        .values_list('journal_id', flat=True)
    )
    linked_journal_ids |= non_claim_pv_journal_ids
    tax_lines_qs = (
        JournalLine.objects
        .filter(
            journal__tenant=tenant,
            journal__is_posted=True,
            journal__jdate__gte=start_date,
            journal__jdate__lt=end_date,
        )
        .exclude(journal_id__in=linked_journal_ids)
        .exclude(journal__ref_type='reverse_entry')
        .select_related('journal', 'account')
        .order_by('journal__jdate', 'journal__entry_no', 'id')
    )
    sales_tax_lines = tax_lines_qs.filter(
        Q(account__code='2201') |
        Q(account__name__icontains='ภาษีขาย') |
        Q(account__name__icontains='ภาษีมูลค่าเพิ่มขาย') |
        (Q(account__code='2200') & Q(description__icontains='VAT'))
    )
    for line in sales_tax_lines:
        vat_amount = (line.credit or Decimal('0.00')) or (line.debit or Decimal('0.00'))
        if vat_amount <= 0:
            continue
        sales_rows.append({
            'date': line.journal.jdate,
            'doc_no': line.journal.entry_no,
            'party_name': line.journal.description,
            'tax_id': '',
            'branch_code': '00000',
            'taxable_amount': (vat_amount / vat_rate).quantize(Decimal('0.01')) if vat_rate else Decimal('0.00'),
            'vat': vat_amount,
            'total': Decimal('0.00'),
            'status': 'สมุดรายวัน',
            'doc_kind': 'journal',
            'gl_posted': True,
            'gl_entry_no': line.journal.entry_no or '',
        })

    purchase_tax_lines = tax_lines_qs.filter(
        Q(account__code__in=['1401', '1600']) |
        Q(account__name__icontains='ภาษีซื้อ') |
        Q(account__name__icontains='ภาษีมูลค่าเพิ่มซื้อ')
    )
    for line in purchase_tax_lines:
        vat_amount = (line.debit or Decimal('0.00')) or (line.credit or Decimal('0.00'))
        if vat_amount <= 0:
            continue
        purchase_rows.append({
            'date': line.journal.jdate,
            'doc_no': line.journal.entry_no,
            'party_name': line.journal.description,
            'tax_id': '',
            'branch_code': '00000',
            'taxable_amount': (vat_amount / vat_rate).quantize(Decimal('0.01')) if vat_rate else Decimal('0.00'),
            'vat': vat_amount,
            'total': Decimal('0.00'),
            'status': 'สมุดรายวัน',
            'doc_kind': 'journal',
            'gl_posted': True,
            'gl_entry_no': line.journal.entry_no or '',
        })

    sales_rows.sort(key=lambda row: (row['date'], row['doc_no']))
    purchase_rows.sort(key=lambda row: (row['date'], row['doc_no']))
    pending_sales_rows = [row for row in sales_rows if row.get('gl_posted') is False]
    pending_purchase_rows = [row for row in purchase_rows if row.get('gl_posted') is False]
    sales_rows = [row for row in sales_rows if row.get('gl_posted') is not False]
    purchase_rows = [row for row in purchase_rows if row.get('gl_posted') is not False]

    sales_taxable_total = sum((row['taxable_amount'] for row in sales_rows), Decimal('0.00'))
    sales_vat_total = sum((row['vat'] for row in sales_rows), Decimal('0.00'))
    sales_total = sum((row['total'] for row in sales_rows), Decimal('0.00'))
    purchase_taxable_total = sum((row['taxable_amount'] for row in purchase_rows), Decimal('0.00'))
    purchase_vat_total = sum((row['vat'] for row in purchase_rows), Decimal('0.00'))
    purchase_total = sum((row['total'] for row in purchase_rows), Decimal('0.00'))
    net_vat_payable = sales_vat_total - purchase_vat_total

    from .tax_month_close import apply_and_persist_vat_settlement
    settlement = apply_and_persist_vat_settlement(
        tenant, start_date.year, start_date.month, sales_vat_total, purchase_vat_total,
    )

    return {
        'tax_month_value': selected_month,
        'tax_month_label': start_date.strftime('%m/%Y'),
        'tax_period_start': start_date,
        'tax_period_end': end_date - timedelta(days=1),
        'sales_vat_rows': sales_rows,
        'purchase_vat_rows': purchase_rows,
        'pending_sales_rows': pending_sales_rows,
        'pending_purchase_rows': pending_purchase_rows,
        'sales_taxable_total': sales_taxable_total,
        'sales_vat_total': sales_vat_total,
        'sales_total': sales_total,
        'purchase_taxable_total': purchase_taxable_total,
        'purchase_vat_total': purchase_vat_total,
        'purchase_total': purchase_total,
        'net_vat_payable': net_vat_payable,
        'net_vat_is_payable': settlement['net_vat_is_payable'],
        'vat_payable_before_bf': settlement['vat_payable_before_bf'],
        'vat_excess_this_month': settlement['vat_excess_this_month'],
        'vat_excess_brought_forward': settlement['vat_excess_brought_forward'],
        'vat_credit_used': settlement['vat_credit_used'],
        'vat_amount_to_pay': settlement['vat_amount_to_pay'],
        'vat_excess_carry_forward': settlement['vat_excess_carry_forward'],
        'vat_excess_bf_manual': settlement['vat_excess_bf_manual'],
        'has_vat_excess': settlement['has_vat_excess'],
    }


def _wht_certificate_pay_date(cert):
    return cert.payment_date or cert.certificate_date


def _wht_payroll_pay_date(payment):
    calc_date = payment.calculation_date
    period = payment.period
    if calc_date and calc_date.year == period.year and calc_date.month == period.month:
        return calc_date
    last_day = calendar.monthrange(period.year, period.month)[1]
    return date(period.year, period.month, last_day)


def _wht_income_type_label(cert):
    from .models import is_wht_income_type_other, normalize_wht_income_type
    if is_wht_income_type_other(cert.income_type) and cert.income_description:
        return cert.income_description
    key = normalize_wht_income_type(cert.income_type)
    return INCOME_TYPE_RD_LABELS.get(key, cert.income_description or 'อื่น ๆ')


def _guess_wht_form_type_for_supplier(supplier) -> str:
    """Heuristic: company-style names → ภ.ง.ด.53, otherwise ภ.ง.ด.3."""
    name = (getattr(supplier, 'name', None) or '').strip()
    company_prefixes = (
        'บริษัท', 'ห้างหุ้นส่วนจำกัด', 'ห้างหุ้นส่วน', 'บมจ.', 'บจก.', 'หจก.',
        'บริษัทจำกัด', 'มูลนิธิ', 'สมาคม',
    )
    if any(name.startswith(prefix) for prefix in company_prefixes):
        return 'pnd53'
    return 'pnd3'


def _wht_suppliers_form_context(tenant, selected_supplier_id=None):
    """รายชื่อคู่ค้าสำหรับเลือกผู้ถูกหักในฟอร์มใบหัก ณ ที่จ่าย"""
    suppliers = list(
        Supplier.objects.filter(tenant=tenant).order_by('name')[:800]
    )
    suppliers_json = {
        str(s.id): {
            'name': s.name or '',
            'tax_id': s.tax_id or '',
            'address': s.address or '',
            'branch_code': (s.branch_code or '00000'),
            'form_type': _guess_wht_form_type_for_supplier(s),
        }
        for s in suppliers
    }
    return {
        'suppliers': suppliers,
        'suppliers_json': suppliers_json,
        'selected_supplier_id': int(selected_supplier_id) if selected_supplier_id else None,
    }


def _purchase_wht_effective_pay_date(purchase):
    """Date used for ภ.ง.ด. month: actual AP payment date, else purchase date."""
    pay = (
        Payment.objects
        .filter(purchase_id=purchase.id)
        .order_by('-pdate', '-id')
        .only('pdate')
        .first()
    )
    if pay and pay.pdate:
        return pay.pdate
    return purchase.pdate


class _SyntheticPurchaseWhtCert:
    """Stand-in certificate so purchases with WHT but no issued cert still appear in ภ.ง.ด."""

    def __init__(self, purchase, *, pay_date, form_type, company_setting=None):
        supplier = purchase.supplier
        wht = Decimal(str(purchase.withholding_tax or 0)).quantize(Decimal('0.01'))
        gross = Decimal(str(purchase.total or purchase.subtotal or 0)).quantize(Decimal('0.01'))
        rate = Decimal('0.00')
        if gross > 0 and wht > 0:
            rate = (wht * Decimal('100') / gross).quantize(Decimal('0.01'))
        self.id = None
        self.pk = None
        self.is_synthetic = True
        self.purchase = purchase
        self.purchase_id = purchase.id
        self.receipt = None
        self.receipt_id = None
        self.form_type = form_type
        self.certificate_no = f'รอออกใบ/{purchase.pur_no}'
        self.certificate_date = pay_date
        self.payment_date = pay_date
        self.income_type = '2'
        self.income_description = ''
        self.gross_amount = gross
        self.withheld_amount = wht
        self.tax_rate = rate or Decimal('3.00')
        self.payee_name = supplier.name if supplier else ''
        self.payee_tax_id = (supplier.tax_id if supplier else '') or ''
        self.payee_branch_code = getattr(supplier, 'branch_code', None) or '00000'
        self.payee_address = (supplier.address if supplier else '') or ''
        self.payer_name = (company_setting.company_name if company_setting else '') or ''
        self.payer_tax_id = (company_setting.tax_id if company_setting else '') or ''
        self.payer_branch_code = '00000'
        self.payer_address = (company_setting.address if company_setting else '') or ''
        self.payer_condition = 'withhold'


def build_monthly_wht_report(tenant, month_value=None, month_to=None):
    from django.db.models.functions import Coalesce

    start_date, end_date, month_from_val, month_to_val, period_label, value_key = parse_monthly_vat_period_range(
        month_value, month_to,
    )
    end_inclusive = end_date - timedelta(days=1)

    # ภ.ง.ด. ใช้วันที่จ่ายเงิน (fallback วันที่หนังสือรับรอง)
    # ไม่นับใบที่ผูกใบเสร็จรับเงิน — กรณีนั้นบริษัทเป็นผู้ถูกหัก ไม่ใช่ผู้หักนำส่ง
    certs_qs = (
        WithholdingTaxCertificate.objects
        .filter(tenant=tenant, receipt__isnull=True)
        .annotate(effective_pay_date=Coalesce('payment_date', 'certificate_date'))
        .filter(effective_pay_date__gte=start_date, effective_pay_date__lt=end_date)
        .select_related('purchase__supplier', 'purchase', 'payment_voucher__supplier')
        .order_by('effective_pay_date', 'certificate_no', 'id')
    )

    pnd2_certificates = list(certs_qs.filter(form_type='pnd2'))
    pnd3_certificates = list(certs_qs.filter(form_type='pnd3'))
    pnd53_certificates = list(certs_qs.filter(form_type='pnd53'))
    pnd54_certificates = list(certs_qs.filter(form_type='pnd54'))

    # ใบซื้อที่มีหัก ณ ที่จ่ายแต่ยังไม่ออกหนังสือรับรอง — เติมเข้ารายงานเพื่อไม่ให้รายการหลุด
    certed_purchase_ids = set(
        WithholdingTaxCertificate.objects
        .filter(tenant=tenant, purchase__isnull=False)
        .values_list('purchase_id', flat=True)
    )
    company_setting = get_company_setting_safe(tenant)
    missing_wht_purchases = []
    for purchase in (
        Purchase.objects
        .filter(tenant=tenant, withholding_tax__gt=0)
        .exclude(status='voided')
        .exclude(id__in=certed_purchase_ids)
        .select_related('supplier')
        .order_by('pdate', 'pur_no')
    ):
        pay_date = _purchase_wht_effective_pay_date(purchase)
        if not pay_date or pay_date < start_date or pay_date >= end_date:
            continue
        form_type = _guess_wht_form_type_for_supplier(purchase.supplier)
        synthetic = _SyntheticPurchaseWhtCert(
            purchase,
            pay_date=pay_date,
            form_type=form_type,
            company_setting=company_setting,
        )
        missing_wht_purchases.append({
            'purchase': purchase,
            'pur_no': purchase.pur_no,
            'payee_name': synthetic.payee_name,
            'pay_date': pay_date,
            'withheld_amount': synthetic.withheld_amount,
            'form_type': form_type,
            'form_label': dict(WITHHOLDING_FORM_TYPES).get(form_type, form_type),
        })
        if form_type == 'pnd53':
            pnd53_certificates.append(synthetic)
        elif form_type == 'pnd54':
            pnd54_certificates.append(synthetic)
        elif form_type == 'pnd2':
            pnd2_certificates.append(synthetic)
        else:
            pnd3_certificates.append(synthetic)

    # ใบสำคัญจ่ายที่มีหัก ณ ที่จ่ายแต่ยังไม่ออกหนังสือรับรอง
    certed_pv_ids = set(
        WithholdingTaxCertificate.objects
        .filter(tenant=tenant, payment_voucher__isnull=False)
        .values_list('payment_voucher_id', flat=True)
    )
    from .models import PaymentVoucher as _PaymentVoucher
    for pv in (
        _PaymentVoucher.objects
        .filter(tenant=tenant, withholding_tax__gt=0)
        .exclude(status='void')
        .exclude(id__in=certed_pv_ids)
        .select_related('supplier')
        .order_by('vdate', 'voucher_no')
    ):
        last_pay = (
            pv.settlements.filter(is_void=False)
            .order_by('-pdate', '-id')
            .only('pdate')
            .first()
        )
        pay_date = last_pay.pdate if last_pay and last_pay.pdate else pv.vdate
        if not pay_date or pay_date < start_date or pay_date >= end_date:
            continue
        form_type = _guess_wht_form_type_for_supplier(pv.supplier) if pv.supplier_id else 'pnd3'
        wht = Decimal(str(pv.withholding_tax or 0)).quantize(Decimal('0.01'))
        gross = pv.gross_amount
        if gross <= 0:
            gross = (Decimal(str(pv.total_amount or 0)) + wht).quantize(Decimal('0.01'))
        rate = Decimal(str(pv.wht_rate_percent or 0)).quantize(Decimal('0.01'))
        if rate <= 0 and gross > 0 and wht > 0:
            rate = (wht * Decimal('100') / gross).quantize(Decimal('0.01'))
        synthetic = type('SyntheticPvWht', (), {})()
        synthetic.id = None
        synthetic.pk = None
        synthetic.is_synthetic = True
        synthetic.purchase = None
        synthetic.purchase_id = None
        synthetic.payment_voucher = pv
        synthetic.payment_voucher_id = pv.id
        synthetic.receipt = None
        synthetic.receipt_id = None
        synthetic.form_type = form_type
        synthetic.certificate_no = f'รอออกใบ/{pv.voucher_no}'
        synthetic.certificate_date = pay_date
        synthetic.payment_date = pay_date
        synthetic.income_type = '2'
        synthetic.income_description = pv.description or ''
        synthetic.gross_amount = gross
        synthetic.withheld_amount = wht
        synthetic.tax_rate = rate or Decimal('3.00')
        synthetic.payee_name = (pv.payee_name or '').strip() or (pv.supplier.name if pv.supplier else '')
        synthetic.payee_tax_id = (pv.supplier.tax_id if pv.supplier else '') or ''
        synthetic.payee_branch_code = getattr(pv.supplier, 'branch_code', None) or '00000'
        synthetic.payee_address = (pv.supplier.address if pv.supplier else '') or ''
        synthetic.payer_name = (company_setting.company_name if company_setting else '') or ''
        synthetic.payer_tax_id = (company_setting.tax_id if company_setting else '') or ''
        synthetic.payer_branch_code = '00000'
        synthetic.payer_address = (company_setting.address if company_setting else '') or ''
        synthetic.payer_condition = 'withhold'
        if form_type == 'pnd53':
            pnd53_certificates.append(synthetic)
        elif form_type == 'pnd54':
            pnd54_certificates.append(synthetic)
        elif form_type == 'pnd2':
            pnd2_certificates.append(synthetic)
        else:
            pnd3_certificates.append(synthetic)

    # ภ.ง.ด.1 — เงินเดือนในช่วงเดือนที่เลือก
    pnd1_period_q = Q()
    cursor = date(start_date.year, start_date.month, 1)
    while cursor < end_date:
        pnd1_period_q |= Q(period__year=cursor.year, period__month=cursor.month)
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    pnd1_payments = list(
        PayrollPayment.objects.filter(
            tenant=tenant,
            withholding_tax__gt=0,
        ).filter(pnd1_period_q).select_related('employee', 'period').order_by(
            'period__year', 'period__month', 'employee__emp_no', 'id',
        )
    )

    # ภ.ง.ด.1ก — สรุปทั้งปีปฏิทินที่อยู่ในช่วงที่เลือก
    pnd1k_payments = list(
        PayrollPayment.objects.filter(
            tenant=tenant,
            period__year__gte=start_date.year,
            period__year__lte=end_inclusive.year,
            withholding_tax__gt=0,
        ).select_related('employee', 'period').order_by('period__year', 'period__month', 'employee__emp_no', 'id')
    )

    def certificate_row(cert):
        is_synthetic = bool(getattr(cert, 'is_synthetic', False))
        cert_id = None if is_synthetic else getattr(cert, 'pk', None)
        return {
            'certificate_id': cert_id,
            'certificate_no': cert.certificate_no,
            'payee_name': cert.payee_name,
            'tax_id': cert.payee_tax_id,
            'pay_date': _wht_certificate_pay_date(cert),
            'income_type': _wht_income_type_label(cert),
            'gross_amount': cert.gross_amount,
            'withheld_amount': cert.withheld_amount,
            'tax_rate': cert.tax_rate,
            'is_synthetic': is_synthetic,
            'purchase_id': getattr(cert, 'purchase_id', None),
            'payment_voucher_id': getattr(cert, 'payment_voucher_id', None),
        }

    pnd2_rows = [certificate_row(cert) for cert in pnd2_certificates]
    pnd3_rows = [certificate_row(cert) for cert in pnd3_certificates]
    pnd53_rows = [certificate_row(cert) for cert in pnd53_certificates]
    pnd54_rows = [certificate_row(cert) for cert in pnd54_certificates]
    pnd1_rows = [{
        'employee_name': payment.employee.name,
        'tax_id': payment.employee.tax_id,
        'pay_date': _wht_payroll_pay_date(payment),
        'gross_amount': payment.amount,
        'withheld_amount': payment.withholding_tax,
        'payment_type': payment.get_payment_type_display(),
    } for payment in pnd1_payments]
    pnd1k_rows = [{
        'employee_name': payment.employee.name,
        'tax_id': payment.employee.tax_id,
        'pay_date': _wht_payroll_pay_date(payment),
        'period_month': payment.period.month,
        'gross_amount': payment.amount,
        'withheld_amount': payment.withholding_tax,
        'payment_type': payment.get_payment_type_display(),
    } for payment in pnd1k_payments]

    pnd1_withheld_total = sum((row['withheld_amount'] for row in pnd1_rows), Decimal('0.00'))
    pnd1k_withheld_total = sum((row['withheld_amount'] for row in pnd1k_rows), Decimal('0.00'))
    pnd2_withheld_total = sum((row['withheld_amount'] for row in pnd2_rows), Decimal('0.00'))
    pnd3_withheld_total = sum((row['withheld_amount'] for row in pnd3_rows), Decimal('0.00'))
    pnd53_withheld_total = sum((row['withheld_amount'] for row in pnd53_rows), Decimal('0.00'))
    pnd54_withheld_total = sum((row['withheld_amount'] for row in pnd54_rows), Decimal('0.00'))

    return {
        'tax_month_value': value_key,
        'tax_month_from': month_from_val,
        'tax_month_to': month_to_val,
        'tax_month_is_range': month_from_val != month_to_val,
        'tax_month_label': period_label,
        'tax_period_start': start_date,
        'tax_period_end': end_inclusive,
        'tax_year': start_date.year,
        'tax_year_to': end_inclusive.year,
        'pnd1_payments': pnd1_payments,
        'pnd1k_payments': pnd1k_payments,
        'pnd2_certificates': pnd2_certificates,
        'pnd3_certificates': pnd3_certificates,
        'pnd53_certificates': pnd53_certificates,
        'pnd54_certificates': pnd54_certificates,
        'pnd1_rows': pnd1_rows,
        'pnd1k_rows': pnd1k_rows,
        'pnd2_rows': pnd2_rows,
        'pnd3_rows': pnd3_rows,
        'pnd53_rows': pnd53_rows,
        'pnd54_rows': pnd54_rows,
        'pnd1_count': len(pnd1_rows),
        'pnd1k_count': len(pnd1k_rows),
        'pnd2_count': len(pnd2_rows),
        'pnd3_count': len(pnd3_rows),
        'pnd53_count': len(pnd53_rows),
        'pnd54_count': len(pnd54_rows),
        'pnd1_withheld_total': pnd1_withheld_total,
        'pnd1k_withheld_total': pnd1k_withheld_total,
        'pnd2_withheld_total': pnd2_withheld_total,
        'pnd3_withheld_total': pnd3_withheld_total,
        'pnd53_withheld_total': pnd53_withheld_total,
        'pnd54_withheld_total': pnd54_withheld_total,
        'missing_wht_purchases': missing_wht_purchases,
        'missing_wht_purchase_count': len(missing_wht_purchases),
    }


VAT_LAYOUT_CONFIG_DIR = settings.BASE_DIR / 'runtime_data'
VAT_LAYOUT_CONFIG_PATH = VAT_LAYOUT_CONFIG_DIR / 'vat_form_layouts.json'
VAT_LAYOUT_CONFIG_PATH_LEGACY = settings.BASE_DIR / 'vat_form_layouts.json'
VAT_LAYOUT_GLOBAL_KEY = '_global'

VAT_LAYOUT_FIELD_LABELS = {
    'month': 'เดือนภาษี',
    'year': 'ปี',
    'company': 'ชื่อผู้ประกอบการ',
    'tax_id_boxes': 'เลขผู้เสียภาษี (ช่องกรอบ)',
    'establishment': 'ชื่อสถานประกอบการ',
    'hq_mark': 'เครื่องหมายสำนักงานใหญ่',
    'start_y': 'บรรทัดรายการแรก (Y)',
    'row_height': 'ระยะห่างแต่ละบรรทัด',
    'totals_y': 'บรรทัดรวม (Y)',
    'taxable_x': 'ยอดก่อน VAT (X)',
    'vat_x': 'VAT (X)',
    'date_x': 'วันที่ (X)',
    'doc_no_x': 'เลขที่เอกสาร (X)',
    'party_x': 'ชื่อคู่ค้า (X)',
    'party_max': 'จำนวนตัวอักษรชื่อคู่ค้า',
    'tax_id_boxes_x': 'เลขผู้เสียภาษีคู่ค้า (X)',
    'tax_id_spacing': 'ระยะช่องเลขผู้เสียภาษีคู่ค้า',
    'branch_x': 'สาขา 00000 (X)',
    'seq_x': 'ลำดับที่ (X)',
    'day_x': 'วัน (X)',
    'month_x': 'เดือน (X)',
    'year_x': 'ปีเอกสาร (X)',
}

VAT_LAYOUT_COMPONENT_LABELS = ['X', 'Y', 'ระยะช่อง']


def _copy_default_vat_layouts():
    return json.loads(json.dumps(VAT_FORM_LAYOUTS))


def load_vat_layout_config():
    for path in (VAT_LAYOUT_CONFIG_PATH, VAT_LAYOUT_CONFIG_PATH_LEGACY):
        if not path.exists():
            continue
        try:
            with open(path, 'r', encoding='utf-8') as config_file:
                return json.load(config_file)
        except (OSError, json.JSONDecodeError):
            continue
    return {}


def save_vat_layout_config(config):
    VAT_LAYOUT_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = VAT_LAYOUT_CONFIG_PATH.with_suffix('.json.tmp')
    with open(tmp_path, 'w', encoding='utf-8') as config_file:
        json.dump(config, config_file, ensure_ascii=False, indent=2)
    tmp_path.replace(VAT_LAYOUT_CONFIG_PATH)


def _is_vat_layout_sections(value):
    return isinstance(value, dict) and ('sales' in value or 'purchase' in value)


def _extract_global_vat_layout_overrides(config):
    """อ่านค่าปรับตำแหน่งแบบกลาง (ใช้ร่วมทุก tenant).

    รองรับไฟล์เก่าที่เก็บแยกตาม tenant.id — ถ้ายังไม่มีค่ากลาง
    จะดึงค่าจาก tenant แรกที่มีไว้เป็นจุดตั้งต้น
    """
    if not isinstance(config, dict) or not config:
        return {}
    global_value = config.get(VAT_LAYOUT_GLOBAL_KEY)
    if _is_vat_layout_sections(global_value):
        return global_value
    # รูปแบบตรง ๆ: {sales:..., purchase:...}
    if 'sales' in config and isinstance(config.get('sales'), dict) and (
        'header' in config['sales'] or 'table' in config['sales']
    ):
        return {'sales': config.get('sales') or {}, 'purchase': config.get('purchase') or {}}
    for key, value in config.items():
        if key == VAT_LAYOUT_GLOBAL_KEY or str(key).startswith('_'):
            continue
        if _is_vat_layout_sections(value):
            return value
    return {}


def get_vat_layouts():
    """ตำแหน่งแบบฟอร์ม PDF ภาษีซื้อ-ขาย — ค่าเดียวกันทุก tenant."""
    layouts = _copy_default_vat_layouts()
    overrides = _extract_global_vat_layout_overrides(load_vat_layout_config())
    for report_type, sections in overrides.items():
        if report_type not in layouts or not isinstance(sections, dict):
            continue
        for section, values in sections.items():
            if section not in layouts[report_type] or not isinstance(values, dict):
                continue
            layouts[report_type][section].update(values)
    return layouts


def get_tenant_vat_layouts(tenant=None):
    """Deprecated alias — ตำแหน่งแบบฟอร์มเป็นค่ากลาง ไม่แยก tenant."""
    return get_vat_layouts()


def get_tenant_vat_layout(tenant, report_type):
    return get_vat_layouts().get(report_type, VAT_FORM_LAYOUTS[report_type])


def get_vat_layout(report_type):
    return get_vat_layouts().get(report_type, VAT_FORM_LAYOUTS[report_type])


def build_vat_layout_forms(tenant=None):
    layouts = get_vat_layouts()
    forms = []
    for report_type, title in [('sales', 'รายงานภาษีขาย'), ('purchase', 'รายงานภาษีซื้อ')]:
        sections = []
        for section_key, section_title in [('header', 'หัวแบบฟอร์ม'), ('table', 'ตารางรายการ')]:
            fields = []
            values = layouts[report_type][section_key]
            for key, value in values.items():
                label = VAT_LAYOUT_FIELD_LABELS.get(key, key)
                if isinstance(value, list):
                    inputs = [
                        {
                            'name': f'vatpos__{report_type}__{section_key}__{key}__{index}',
                            'label': VAT_LAYOUT_COMPONENT_LABELS[index] if index < len(VAT_LAYOUT_COMPONENT_LABELS) else f'ค่า {index + 1}',
                            'value': component,
                        }
                        for index, component in enumerate(value)
                    ]
                else:
                    inputs = [{
                        'name': f'vatpos__{report_type}__{section_key}__{key}',
                        'label': label,
                        'value': value,
                    }]
                fields.append({'key': key, 'label': label, 'inputs': inputs})
            sections.append({'title': section_title, 'fields': fields})
        forms.append({'report_type': report_type, 'title': title, 'sections': sections})
    return forms


def _user_can_edit_vat_pdf_layout(user):
    """Superuser แก้ตำแหน่งแบบฟอร์ม PDF ได้จาก Tenant ใดก็ได้ (ค่ากลางทั้งระบบ)."""
    return bool(
        user
        and getattr(user, 'is_authenticated', False)
        and getattr(user, 'is_superuser', False)
    )


def save_vat_layouts_from_post(tenant, post_data):
    """บันทึกตำแหน่งแบบฟอร์มเป็นค่ากลาง (ไม่แยก tenant)."""
    layouts = _copy_default_vat_layouts()
    for report_type, sections in layouts.items():
        for section_key, values in sections.items():
            for key, default_value in list(values.items()):
                if isinstance(default_value, list):
                    updated = []
                    for index, fallback in enumerate(default_value):
                        raw_value = post_data.get(f'vatpos__{report_type}__{section_key}__{key}__{index}', fallback)
                        updated.append(float(raw_value or fallback))
                    values[key] = updated
                else:
                    raw_value = post_data.get(f'vatpos__{report_type}__{section_key}__{key}', default_value)
                    values[key] = float(raw_value or default_value)
    existing = load_vat_layout_config()
    meta = existing.get('_meta') if isinstance(existing.get('_meta'), dict) else {}
    meta = {
        **meta,
        'note': 'Global VAT PDF form positions — same for all tenants; editable by superuser from any tenant',
    }
    save_vat_layout_config({'_meta': meta, VAT_LAYOUT_GLOBAL_KEY: layouts})


def reset_tenant_vat_layouts(tenant=None):
    """คืนค่าตำแหน่งแบบฟอร์มกลางเป็นค่าเริ่มต้นจากโค้ด."""
    save_vat_layout_config({})


def file_response(content, content_type, filename):
    response = HttpResponse(content, content_type=content_type)
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    # Prevent browser + Cloudflare edge from keeping stale PDF/Excel exports.
    response['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0, private'
    response['Pragma'] = 'no-cache'
    response['Expires'] = '0'
    response['CDN-Cache-Control'] = 'no-store'
    response['Cloudflare-CDN-Cache-Control'] = 'no-store'
    return response


def manual_accounting_view(request):
    manual_path = settings.BASE_DIR / 'manual_accounting.html'
    if not manual_path.exists():
        return HttpResponse('Manual file not found', status=404)
    # Buffered response avoids gunicorn sync-worker stalls on large FileResponse streams.
    return HttpResponse(
        manual_path.read_bytes(),
        content_type='text/html; charset=utf-8',
    )


def manual_accounting_docx_view(request):
    """Download detailed Word user manual (.docx)."""
    candidates = [
        settings.BASE_DIR / 'BizFlow_User_Manual_Detailed.docx',
        settings.BASE_DIR / 'BizFlow_คู่มือการใช้งาน_ละเอียด.docx',
        settings.BASE_DIR / 'assets' / 'BizFlow_User_Manual_Detailed.docx',
        settings.BASE_DIR / 'assets' / 'BizFlow_คู่มือการใช้งาน_ละเอียด.docx',
    ]
    manual_path = next((p for p in candidates if p.exists()), None)
    if manual_path is None:
        return HttpResponse('Word manual file not found', status=404)
    response = HttpResponse(
        manual_path.read_bytes(),
        content_type='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    )
    response['Content-Disposition'] = (
        'attachment; filename="BizFlow_User_Manual_Detailed.docx"'
    )
    return response


def _document_storage_dir(*, create=False):
    document_dir = settings.MEDIA_ROOT / 'documents'
    if create:
        try:
            document_dir.mkdir(parents=True, exist_ok=True)
        except PermissionError as exc:
            raise PermissionError(
                f'ไม่มีสิทธิ์สร้างโฟลเดอร์ {document_dir} — '
                f'รันบน server: sudo mkdir -p {document_dir} && '
                f'sudo chown -R www-data:www-data {settings.MEDIA_ROOT}'
            ) from exc
    return document_dir


def _latest_document_path():
    document_dir = _document_storage_dir()
    index_path = document_dir / 'latest.txt'
    if index_path.exists():
        filename = index_path.read_text(encoding='utf-8').strip()
        document_path = document_dir / filename
        if filename and document_path.exists():
            return document_path

    manual_path = settings.BASE_DIR / 'คู่มือการใช้งาน.md'
    if manual_path.exists():
        return manual_path
    return None


def _available_document_files():
    document_dir = _document_storage_dir()
    if not document_dir.exists():
        return []

    documents = []
    for document_path in sorted(document_dir.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True):
        if not document_path.is_file() or document_path.name == 'latest.txt':
            continue
        stat = document_path.stat()
        documents.append({
            'name': document_path.name,
            'size': stat.st_size,
            'modified_at': stat.st_mtime,
        })
    return documents


def document_download_view(request):
    if not request.user.is_authenticated:
        return HttpResponse('Authentication required', status=403)
    if not request.user.is_superuser:
        return HttpResponse('Forbidden — superuser only', status=403)

    try:
        documents = _available_document_files()
    except PermissionError as exc:
        return HttpResponse(str(exc), status=500)

    return render(request, 'accounting/document_download.html', {
        'section': 'documents',
        'documents': documents,
    })


def document_file_download_view(request, filename):
    if not request.user.is_authenticated:
        return HttpResponse('Authentication required', status=403)
    if not request.user.is_superuser:
        return HttpResponse('Forbidden — superuser only', status=403)

    document_path = _document_storage_dir() / Path(filename).name
    if not document_path.exists() or not document_path.is_file():
        messages.error(request, 'ไม่พบเอกสารที่เลือก')
        return tenant_redirect(request, 'accounting:document_download')
    return FileResponse(
        open(document_path, 'rb'),
        as_attachment=True,
        filename=document_path.name,
    )


def document_upload_view(request):
    if not request.user.is_superuser:
        return HttpResponse('Forbidden — superuser only', status=403)

    allowed_ext = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.png', '.jpg', '.jpeg', '.zip', '.txt'}
    max_bytes = 20 * 1024 * 1024

    if request.method == 'POST':
        uploaded_file = request.FILES.get('document')
        if not uploaded_file:
            messages.error(request, 'กรุณาเลือกไฟล์เอกสาร')
            return tenant_redirect(request, 'accounting:document_upload')

        filename = get_valid_filename(Path(uploaded_file.name).name)
        ext = Path(filename).suffix.lower()
        if ext not in allowed_ext:
            messages.error(
                request,
                f'ชนิดไฟล์ไม่ได้รับอนุญาต ({ext or "ไม่มีนามสกุล"}) — ใช้ได้: {", ".join(sorted(allowed_ext))}',
            )
            return tenant_redirect(request, 'accounting:document_upload')
        if uploaded_file.size and uploaded_file.size > max_bytes:
            messages.error(request, 'ไฟล์ใหญ่เกิน 20MB')
            return tenant_redirect(request, 'accounting:document_upload')

        try:
            document_dir = _document_storage_dir(create=True)
        except PermissionError as exc:
            messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:document_upload')

        document_path = document_dir / filename
        with open(document_path, 'wb+') as destination:
            for chunk in uploaded_file.chunks():
                destination.write(chunk)

        (document_dir / 'latest.txt').write_text(filename, encoding='utf-8')
        messages.success(request, f'อัปโหลดเอกสาร {uploaded_file.name} สำเร็จ')
        return tenant_redirect(request, 'accounting:document_upload')

    document_path = _latest_document_path()
    return render(request, 'accounting/document_upload.html', {
        'section': 'documents',
        'document_name': document_path.name if document_path else '',
    })


def app_version_view(request):
    if not request.user.is_superuser:
        return HttpResponse('Forbidden — superuser only', status=403)

    from .release_log import (
        normalize_version,
        prepend_changelog_entry,
        read_changelog_file,
        read_version_file,
        save_changelog_file,
        write_version_file,
    )

    if request.method == 'POST':
        action = request.POST.get('action')
        if action in {'create_version', 'edit_version'}:
            version_raw = request.POST.get('version', '').strip()
            release_date = request.POST.get('release_date') or date.today()
            notes = request.POST.get('notes', '').strip()
            is_current = request.POST.get('is_current') == 'on'
            write_files = request.POST.get('write_changelog') == 'on'

            if not version_raw:
                messages.error(request, 'กรุณาระบุเลขเวอร์ชัน')
                return tenant_redirect(request, 'accounting:app_version')
            try:
                version_text = normalize_version(version_raw)
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:app_version')

            version_id = request.POST.get('version_id')
            app_version = get_object_or_404(AppVersion, pk=version_id) if action == 'edit_version' else AppVersion()
            duplicate = AppVersion.objects.filter(version=version_text).exclude(pk=app_version.pk).exists()
            if duplicate:
                messages.error(request, f'มีเวอร์ชัน {version_text} อยู่แล้ว')
                return tenant_redirect(request, 'accounting:app_version')
            # Normalize release_date string → date (release metadata only; not part of x.y.z)
            if isinstance(release_date, str):
                try:
                    release_date = date.fromisoformat(release_date)
                except ValueError:
                    release_date = date.today()
            app_version.version = version_text
            app_version.release_date = release_date
            app_version.notes = notes
            app_version.is_current = is_current or not AppVersion.objects.exclude(pk=app_version.pk).filter(is_current=True).exists()
            if app_version.is_current:
                AppVersion.objects.exclude(pk=app_version.pk).update(is_current=False)
            app_version.save()
            if write_files or action == 'create_version':
                try:
                    if app_version.is_current:
                        write_version_file(version_text)
                    if action == 'create_version':
                        prepend_changelog_entry(
                            version=version_text,
                            release_date=app_version.release_date,
                            notes=notes,
                            git_tag=version_text,
                        )
                    messages.success(
                        request,
                        f'บันทึกเวอร์ชัน {app_version.version} แล้ว · อัปเดต VERSION/CHANGELOG.md แล้ว '
                        f'(อย่าลืม commit + git tag {app_version.version} แล้ว push)',
                    )
                except OSError as exc:
                    messages.warning(
                        request,
                        f'บันทึกเวอร์ชันในฐานข้อมูลแล้ว แต่เขียนไฟล์ไม่สำเร็จ: {exc}',
                    )
            else:
                messages.success(request, f'บันทึกเวอร์ชัน {app_version.version} แล้ว')
        elif action == 'set_current':
            app_version = get_object_or_404(AppVersion, pk=request.POST.get('version_id'))
            AppVersion.objects.exclude(pk=app_version.pk).update(is_current=False)
            app_version.is_current = True
            app_version.save(update_fields=['is_current', 'updated_at'])
            try:
                write_version_file(app_version.version)
            except OSError:
                pass
            messages.success(request, f'ตั้ง {app_version.version} เป็นเวอร์ชันปัจจุบันแล้ว')
        elif action == 'delete_version':
            app_version = get_object_or_404(AppVersion, pk=request.POST.get('version_id'))
            deleted_version = app_version.version
            app_version.delete()
            if not AppVersion.objects.filter(is_current=True).exists():
                latest = AppVersion.objects.order_by('-release_date', '-id').first()
                if latest:
                    latest.is_current = True
                    latest.save(update_fields=['is_current', 'updated_at'])
            messages.success(request, f'ลบเวอร์ชัน {deleted_version} แล้ว')
        elif action == 'save_changelog':
            content = request.POST.get('changelog_text') or ''
            try:
                save_changelog_file(content)
                messages.success(request, 'บันทึก CHANGELOG.md แล้ว — commit ขึ้น GitHub เพื่อเก็บประวัติ')
            except OSError as exc:
                messages.error(request, f'บันทึก CHANGELOG.md ไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:app_version')

    versions = AppVersion.objects.all()
    current_version = versions.filter(is_current=True).first()
    file_version = read_version_file()
    changelog_text = read_changelog_file()
    return render(request, 'accounting/app_version.html', {
        'section': 'app_version',
        'versions': versions,
        'current_version': current_version,
        'file_version': file_version,
        'changelog_text': changelog_text,
        'today': date.today(),
    })


def _webhook_response_looks_like_html(text):
    stripped = (text or '').lstrip().lower()
    return stripped.startswith('<') or stripped.startswith('<!doctype')


def _parse_n8n_webhook_response(response_text):
    if _webhook_response_looks_like_html(response_text):
        return None, (
            'n8n webhook ตอบกลับเป็นหน้า HTML แทน JSON — '
            'ตรวจสอบว่า workflow เปิดใช้งานแล้ว และ URL เป็น Production Webhook '
            '(เช่น .../webhook/accounting-ai-chat ไม่ใช่ webhook-test)'
        )

    try:
        response_data = json.loads(response_text)
    except json.JSONDecodeError:
        return None, 'n8n webhook ตอบกลับไม่ใช่ JSON ที่อ่านได้'

    reply = response_text
    action = None
    if isinstance(response_data, dict):
        reply = (
            response_data.get('reply')
            or response_data.get('response')
            or response_data.get('answer')
            or response_data.get('message')
            or response_data.get('output')
            or response_text
        )
        action = response_data.get('action')
    elif isinstance(response_data, list) and response_data:
        first = response_data[0]
        if isinstance(first, dict):
            reply = (
                first.get('reply')
                or first.get('response')
                or first.get('answer')
                or first.get('message')
                or first.get('output')
                or response_text
            )
            action = first.get('action')

    if isinstance(action, str):
        try:
            action = json.loads(action)
        except json.JSONDecodeError:
            action = None

    return {'reply': str(reply), 'action': action}, None


def _current_fiscal_year_for_request(request):
    fy_id = request.session.get('fiscal_year_id')
    if fy_id:
        fiscal_year = FiscalYear.objects.filter(pk=fy_id, tenant=request.tenant).first()
        if fiscal_year:
            return fiscal_year
    return FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()


def _chart_of_accounts_ai_description(tenant, *, selected_file='', chart_file_key='', account_count=0, postable_count=0, parent_count=0):
    """Human-readable CoA guide for the AI advisor (Thai + English)."""
    tenant_name = getattr(tenant, 'name', '') if tenant else ''
    tenant_slug = getattr(tenant, 'slug', '') if tenant else ''
    return "\n".join([
        "CHART OF ACCOUNTS DESCRIPTION / คำอธิบายผังบัญชี:",
        f"- Tenant: {tenant_name} ({tenant_slug})",
        f"- Selected chart file: {selected_file or 'not set'}",
        f"- Qdrant chart_file key: {chart_file_key or 'not set'}",
        f"- Active accounts sent: {account_count} (postable={postable_count}, parent/control={parent_count})",
        "- Structure (โครงสร้าง):",
        "  - parent / บัญชีคุม = control/summary account (role=parent). Do NOT post journal lines here unless the user explicitly asks for a control account.",
        "  - postable = leaf account used for journal debit/credit lines.",
        "  - parent field points to the control account code (may be short codes like 11/12 or x000 like 1100/1200).",
        "  - Thai standard reference chart (standard_thai_account) uses groups 10/20/30/40/50/60, mid controls 11/12/21/22/31/41/42/51/61-64, and 4-digit leaf codes.",
        "  - x000 codes such as 1000/1100/1200/2000/2100/4000/6000 are also available as control aliases in the standard chart.",
        "- Coding tips:",
        "  - Cash/bank usually under 11xx (e.g. 1101 cash, 1102+ bank deposits).",
        "  - Trade AR often 1110; trade AP often 2101; sales revenue 4101/4102; salary expense under 62xx.",
        "  - VAT input often 1133; VAT output often 2120; WHT receivable 1134; WHT payable 2121.",
        "- Rules:",
        "  - Prefer postable accounts that already exist in this tenant list.",
        "  - Do not invent account codes.",
        "  - If the user does not specify a code, search Qdrant with the active chart_file first, then fall back to standard_thai_account.",
        "  - If a needed account is missing, explain which account should be created instead of fabricating a journal.",
    ])


def _active_chart_of_accounts_context(tenant):
    if not tenant:
        return {
            'selected_file': '',
            'chart_file': '',
            'account_count': 0,
            'accounts': [],
            'description': 'No tenant chart of accounts is available.',
            'prompt_text': 'No tenant chart of accounts is available.',
        }

    accounts = list(
        Account.objects.filter(tenant=tenant, is_active=True)
        .order_by('code')
        .values('code', 'name', 'type', 'normal', 'parent', 'opening_balance')[:250]
    )
    parent_codes = {account['parent'] for account in accounts if account.get('parent')}
    account_rows = []
    prompt_lines = []
    for account in accounts:
        row = {
            'code': account['code'],
            'name': account['name'],
            'type': account['type'],
            'normal': account['normal'],
            'parent': account['parent'],
            'opening_balance': str(account['opening_balance']),
            'is_postable': account['code'] not in parent_codes,
        }
        account_rows.append(row)
        postable_label = 'postable' if row['is_postable'] else 'parent'
        prompt_lines.append(
            f"- {row['code']} | {row['name']} | type={row['type']} | normal={row['normal']} | parent={row['parent'] or '-'} | {postable_label}"
        )

    selected_file = ''
    try:
        selected_file = _selected_chart_of_accounts_name(tenant)
    except Exception:
        selected_file = ''

    from .coa_ai_sync import active_chart_file_key

    chart_file_key = active_chart_file_key(tenant) if tenant else ''
    postable_count = sum(1 for row in account_rows if row['is_postable'])
    parent_count = len(account_rows) - postable_count
    description = _chart_of_accounts_ai_description(
        tenant,
        selected_file=selected_file,
        chart_file_key=chart_file_key,
        account_count=len(account_rows),
        postable_count=postable_count,
        parent_count=parent_count,
    )
    prompt_text = (
        f"{description}\n\n"
        "ACTIVE CHART ACCOUNTS FROM APP:\n"
        + ("\n".join(prompt_lines) if prompt_lines else "- No active accounts")
    )
    return {
        'selected_file': selected_file,
        'chart_file': chart_file_key,
        'account_count': len(account_rows),
        'accounts': account_rows,
        'description': description,
        'prompt_text': prompt_text,
    }


def _message_mentions_account_code(message, account_code):
    account_code = str(account_code or '').strip()
    if not account_code:
        return False
    return bool(re.search(rf'(?<!\w){re.escape(account_code)}(?!\w)', message or ''))


def ai_chat_view(request):
    from .ai_chat_config import ai_chat_webhook_headers, resolve_ai_chat_config

    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Session หมดอายุหรือยังไม่ได้เข้าสู่ระบบ กรุณา login ใหม่แล้วลองเรียก AI อีกครั้ง'}, status=401)

    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        body = request.POST

    message = (body.get('message') or '').strip()
    if not message:
        return JsonResponse({'error': 'กรุณาพิมพ์ข้อความก่อนส่ง'}, status=400)

    setting = resolve_ai_chat_config()
    if not setting.is_configured:
        return JsonResponse({'error': 'ยังไม่ได้ตั้งค่า AI Chat webhook URL — กรอกใน ตั้งค่าบริษัท (Super Admin) → AI Chat'}, status=400)

    tenant = getattr(request, 'tenant', None)
    chart_context = _active_chart_of_accounts_context(tenant)
    account_instructions = (
        "When returning a journal draft, use this exact action format: "
        "{type: 'journal_draft', date: 'YYYY-MM-DD', description: string, "
        "lines: [{account_code: string, description: string, debit: number, credit: number}]}. "
        "Every account_code must exist in chart_of_accounts.accounts for this tenant. "
        "If the user does not explicitly specify an account code, search Qdrant for the best matching account using "
        "chart_of_accounts.qdrant_filter.chart_file as the chart_file filter. If Qdrant returns no match for that chart file, "
        "fall back to chart_file = 'standard_thai_account', then use the matched account code. "
        "Payroll rule: for salary payment with withholding tax or social security, debit gross salary/wage expense, "
        "credit cash/bank only for net paid, credit withholding tax payable for tax withheld, and credit social security payable for social security. "
        "Never credit a salary/wage expense account for net cash paid or tax withheld."
    )
    system_prompt = (
        f"{setting.system_prompt}\n\n"
        f"{chart_context['prompt_text']}\n\n"
        f"{account_instructions}"
    )
    current_fy = _current_fiscal_year_for_request(request) if tenant else None
    payload = {
        'message': message,
        'system_prompt': system_prompt,
        'tenant': {
            'slug': tenant.slug if tenant else '',
            'name': tenant.name if tenant else '',
        },
        'user': {
            'username': request.user.username,
            'is_superuser': request.user.is_superuser,
        },
        'page': body.get('page') or request.META.get('HTTP_REFERER', ''),
        'allow_actions': ['journal_draft'],
        'chart_of_accounts_name': chart_context['selected_file'],
        'chart_of_accounts': {
            'selected_file': chart_context['selected_file'],
            'chart_file': chart_context.get('chart_file') or '',
            'description': chart_context.get('description') or '',
            'qdrant_filter': {
                'chart_file': chart_context.get('chart_file') or '',
                'fallback_chart_file': 'standard_thai_account',
                'tenant_slug': tenant.slug if tenant else '',
            },
            'account_count': chart_context['account_count'],
            'accounts': chart_context['accounts'],
            'instructions': account_instructions,
        },
        'accounts': chart_context['accounts'],
        'current_fiscal_year': {
            'id': current_fy.id,
            'label': current_fy.year_label,
            'start_date': current_fy.start_date.isoformat(),
            'end_date': current_fy.end_date.isoformat(),
        } if current_fy else None,
    }

    try:
        webhook_request = urllib.request.Request(
            setting.webhook_url,
            data=json.dumps(payload).encode('utf-8'),
            headers=ai_chat_webhook_headers(tenant=tenant, username=request.user.username),
            method='POST',
        )
        timeout_seconds = setting.timeout_seconds
        with urllib.request.urlopen(webhook_request, timeout=timeout_seconds) as response:
            response_text = response.read().decode('utf-8', errors='replace')
    except urllib.error.HTTPError as exc:
        error_text = exc.read().decode('utf-8', errors='replace') if exc.fp else str(exc)
        return JsonResponse({'error': f'n8n webhook error ({exc.code}): {error_text}'}, status=502)
    except Exception as exc:
        return JsonResponse({'error': f'ไม่สามารถเชื่อมต่อ AI webhook ได้: {exc}'}, status=502)

    parsed, parse_error = _parse_n8n_webhook_response(response_text)
    if parse_error:
        return JsonResponse({'error': parse_error}, status=502)
    if tenant and isinstance(parsed, dict):
        parsed['action'] = _normalize_ai_journal_action_accounts(tenant, parsed.get('action'), message)

    return JsonResponse(parsed)


def _ai_qa_title(question):
    text = ' '.join((question or '').split())
    if not text:
        return 'Q&A'
    if len(text) > 80:
        return text[:80] + '…'
    return text


def _ai_qa_library_qs(request):
    tenant = getattr(request, 'tenant', None)
    qs = AIChatQAEntry.objects.all()
    if tenant:
        return qs.filter(tenant=tenant)
    return qs.filter(created_by=request.user, tenant__isnull=True)


def _serialize_ai_qa_entry(entry):
    return {
        'id': entry.id,
        'title': entry.title,
        'question': entry.question,
        'answer': entry.answer,
        'created_at': entry.created_at.isoformat() if entry.created_at else '',
        'created_by': entry.created_by.username if entry.created_by_id else '',
    }


def _ai_qa_auth_error(request):
    if not request.user.is_authenticated:
        return JsonResponse(
            {'error': 'Session หมดอายุหรือยังไม่ได้เข้าสู่ระบบ กรุณา login ใหม่'},
            status=401,
        )
    return None


def ai_chat_qa_library_view(request):
    auth_error = _ai_qa_auth_error(request)
    if auth_error:
        return auth_error

    qs = _ai_qa_library_qs(request)

    if request.method == 'GET':
        query = (request.GET.get('q') or '').strip()
        if query:
            qs = qs.filter(
                Q(title__icontains=query) | Q(question__icontains=query) | Q(answer__icontains=query)
            )
        items = [_serialize_ai_qa_entry(entry) for entry in qs[:100]]
        return JsonResponse({'items': items})

    if request.method != 'POST':
        return JsonResponse({'error': 'GET or POST required'}, status=405)

    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    question = (body.get('question') or '').strip()
    answer = (body.get('answer') or '').strip()
    if not question or not answer:
        return JsonResponse({'error': 'กรุณาเลือกคำถามและคำตอบก่อนบันทึก'}, status=400)

    tenant = getattr(request, 'tenant', None)
    existing = qs.filter(question=question, answer=answer).first()
    if existing:
        return JsonResponse({'ok': True, 'item': _serialize_ai_qa_entry(existing), 'duplicate': True})

    entry = AIChatQAEntry.objects.create(
        tenant=tenant,
        created_by=request.user,
        title=_ai_qa_title(question),
        question=question,
        answer=answer,
    )
    return JsonResponse({'ok': True, 'item': _serialize_ai_qa_entry(entry)})


def ai_chat_qa_library_item_view(request, pk):
    auth_error = _ai_qa_auth_error(request)
    if auth_error:
        return auth_error

    entry = get_object_or_404(_ai_qa_library_qs(request), pk=pk)

    if request.method == 'GET':
        return JsonResponse({'item': _serialize_ai_qa_entry(entry)})

    if request.method in {'DELETE', 'POST'}:
        action = ''
        if request.method == 'POST':
            try:
                body = json.loads(request.body.decode('utf-8') or '{}')
            except json.JSONDecodeError:
                body = {}
            action = (body.get('action') or '').strip().lower()
        if request.method == 'DELETE' or action == 'delete':
            entry.delete()
            return JsonResponse({'ok': True})
        return JsonResponse({'error': 'Unsupported action'}, status=400)

    return JsonResponse({'error': 'GET, POST or DELETE required'}, status=405)


def _find_ai_account_by_text(tenant, text):
    lookup_text = (text or '').strip()
    if not lookup_text:
        return None

    account = Account.objects.filter(tenant=tenant, name=lookup_text, is_active=True).order_by('code').first()
    if account:
        return account

    account = Account.objects.filter(tenant=tenant, name__icontains=lookup_text, is_active=True).order_by('code').first()
    if account:
        return account

    for account in Account.objects.filter(tenant=tenant, is_active=True).order_by('code'):
        if account.name and account.name in lookup_text:
            return account

    return None


def _normalize_ai_journal_action_accounts(tenant, action, user_message=''):
    if not isinstance(action, dict) or action.get('type') not in {'journal_draft', 'create_journal_draft'}:
        return action

    normalized_action = action.copy()
    normalized_lines = []
    mapped_accounts = []
    for line in action.get('lines') or []:
        normalized_line = line.copy()
        account_code = str(normalized_line.get('account_code') or normalized_line.get('account') or '').strip()
        description = str(
            normalized_line.get('account_name')
            or normalized_line.get('description')
            or normalized_action.get('description')
            or ''
        ).strip()

        account = None
        if not _message_mentions_account_code(user_message, account_code):
            account = _find_ai_account_by_text(tenant, description)

        if account is None:
            account = Account.objects.filter(tenant=tenant, code=account_code, is_active=True).first()

        if account is None:
            account, _ = _resolve_ai_journal_account(tenant, account_code, description)

        if account:
            if account_code != account.code:
                mapped_accounts.append(f'{account_code or "-"} → {account.code} {account.name}')
            normalized_line['account_code'] = account.code
            normalized_line['account_name'] = account.name
        normalized_lines.append(normalized_line)

    normalized_action['lines'] = normalized_lines
    if user_message:
        normalized_action['_user_message'] = user_message
    if mapped_accounts:
        normalized_action['mapped_accounts'] = mapped_accounts
    return normalized_action


def _resolve_ai_journal_account(tenant, account_code, description):
    account = Account.objects.filter(tenant=tenant, code=account_code, is_active=True).first()
    if account:
        return account, False

    description = (description or '').strip()
    legacy_hints = {
        '1101': 'เงินสด',
        '1102': 'เงินฝากธนาคาร',
        '1201': 'ลูกหนี้การค้า',
        '2101': 'เจ้าหนี้การค้า',
        '1401': 'ภาษี',
        '1402': 'หัก ณ ที่จ่าย',
        '2201': 'ภาษี',
        '2202': 'หัก ณ ที่จ่าย',
    }
    lookup_text = description or legacy_hints.get(account_code, '')
    if not lookup_text:
        return None, False

    account = _find_ai_account_by_text(tenant, lookup_text)
    return (account, True) if account else (None, False)


@transaction.atomic
def ai_post_journal_view(request):
    if request.method != 'POST':
        return JsonResponse({'error': 'POST required'}, status=405)
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'Session หมดอายุหรือยังไม่ได้เข้าสู่ระบบ กรุณา login ใหม่แล้วลองบันทึกอีกครั้ง'}, status=401)
    if not hasattr(request, 'tenant') or not request.tenant:
        return JsonResponse({'error': 'Tenant not found'}, status=404)

    try:
        body = json.loads(request.body.decode('utf-8') or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    action = body.get('action') or {}
    if action.get('type') not in {'journal_draft', 'create_journal_draft'}:
        return JsonResponse({'error': 'Unsupported AI action'}, status=400)
    action = _normalize_ai_journal_action_accounts(request.tenant, action, action.get('_user_message', ''))

    current_fy = _current_fiscal_year_for_request(request)
    if not current_fy:
        return JsonResponse({'error': 'ยังไม่ได้ตั้งค่าปีงบประมาณ กรุณาสร้าง/เลือกปีงบประมาณก่อนบันทึกด้วย AI'}, status=400)

    journal_date_raw = action.get('date') or date.today().isoformat()
    try:
        journal_date = date.fromisoformat(str(journal_date_raw))
    except ValueError:
        return JsonResponse({'error': 'วันที่รายการบัญชีไม่ถูกต้อง กรุณาใช้รูปแบบ YYYY-MM-DD'}, status=400)
    if not (current_fy.start_date <= journal_date <= current_fy.end_date):
        return JsonResponse({
            'error': (
                f'วันที่ {journal_date.isoformat()} อยู่นอกปีงบประมาณที่เลือก '
                f'{current_fy.year_label} ({current_fy.start_date.isoformat()} ถึง {current_fy.end_date.isoformat()}) '
                'ทำให้รายงานไม่แสดงยอด กรุณาให้ AI สร้างรายการใหม่โดยระบุวันที่ให้อยู่ในปีงบประมาณนี้'
            )
        }, status=400)
    description = (action.get('description') or 'AI generated journal').strip()
    lines_data = action.get('lines') or []
    if not lines_data:
        return JsonResponse({'error': 'ไม่มีรายการบัญชีให้บันทึก'}, status=400)

    total_debit = Decimal('0.00')
    total_credit = Decimal('0.00')
    lines = []
    missing_accounts = []
    mapped_accounts = []

    for line in lines_data:
        account_code = str(line.get('account_code') or line.get('account') or '').strip()
        line_desc = str(line.get('description') or description).strip()
        try:
            debit = Decimal(str(line.get('debit') or 0)).quantize(Decimal('0.01'))
            credit = Decimal(str(line.get('credit') or 0)).quantize(Decimal('0.01'))
        except Exception:
            return JsonResponse({'error': f'ยอดเดบิต/เครดิตของบัญชี {account_code or "-"} ไม่ถูกต้อง'}, status=400)

        if not account_code:
            return JsonResponse({'error': 'พบรายการที่ไม่มี account_code'}, status=400)
        if debit < 0 or credit < 0:
            return JsonResponse({'error': 'ยอดเดบิต/เครดิตต้องไม่ติดลบ'}, status=400)
        if debit and credit:
            return JsonResponse({'error': f'บัญชี {account_code} ห้ามมีทั้งเดบิตและเครดิตในบรรทัดเดียว'}, status=400)
        if not debit and not credit:
            return JsonResponse({'error': f'บัญชี {account_code} ต้องมีเดบิตหรือเครดิต'}, status=400)
        account, was_mapped = _resolve_ai_journal_account(request.tenant, account_code, line_desc)
        if not account:
            missing_accounts.append(account_code)
            continue
        if was_mapped:
            mapped_accounts.append(f'{account_code} → {account.code} {account.name}')
            account_code = account.code

        total_debit += debit
        total_credit += credit
        lines.append((account_code, line_desc, debit, credit))

    if missing_accounts:
        return JsonResponse({'error': f'ไม่พบบัญชี: {", ".join(sorted(set(missing_accounts)))}'}, status=400)
    if total_debit != total_credit:
        return JsonResponse({'error': f'เดบิต ({total_debit:,.2f}) ไม่เท่ากับเครดิต ({total_credit:,.2f})'}, status=400)

    try:
        journal = post_journal(journal_date, description, lines, 'ai_chat', '', fiscal_year=current_fy, tenant=request.tenant)
    except Exception as exc:
        return JsonResponse({'error': str(exc)}, status=400)

    return JsonResponse({
        'ok': True,
        'message': f'บันทึกรายการ {journal.entry_no} สำเร็จ' + (f' (ปรับรหัสบัญชี: {", ".join(mapped_accounts)})' if mapped_accounts else ''),
        'entry_no': journal.entry_no,
    })


def auto_journal_account_side(account):
    if account.type == 'revenue':
        return 'credit'
    if account.type in ('expense', 'cogs'):
        return 'debit'
    if account.type == 'asset':
        return 'debit'
    return account.normal


def is_cash_or_bank_account(account):
    account_text = f'{account.code} {account.name}'.lower()
    cash_bank_terms = ('เงินสด', 'ธนาคาร', 'เงินฝาก', 'cash', 'bank', 'ออมทรัพย์', 'กระแสรายวัน')
    return any(term in account_text for term in cash_bank_terms)


def _get_cash_bank_accounts(tenant):
    """Postable cash / bank deposit accounts for payment & receipt forms."""
    accounts = list(_get_postable_accounts(tenant, 'asset'))
    cash_bank = [acc for acc in accounts if is_cash_or_bank_account(acc)]
    return cash_bank or accounts


def _cash_bank_account_groups(tenant):
    """Split cash vs bank deposit accounts for receipt/payment selectors."""
    cash_accounts = []
    bank_accounts = []
    for acc in _get_cash_bank_accounts(tenant):
        name = (acc.name or '').lower()
        if 'เงินสด' in name or 'cash' in name:
            cash_accounts.append(acc)
        else:
            bank_accounts.append(acc)
    return cash_accounts, bank_accounts


def _next_bank_deposit_account_code(tenant):
    """Allocate next leaf code under 11xx for a bank deposit account."""
    existing = set(
        Account.objects.filter(tenant=tenant, code__startswith='11').values_list('code', flat=True)
    )
    for num in range(1105, 1199):
        code = str(num)
        if code not in existing:
            return code
    # Fallback if 11xx is full
    for num in range(11101, 11999):
        code = str(num)
        if code not in existing:
            return code
    raise ValueError('ไม่พบรหัสบัญชีว่างสำหรับบัญชีเงินฝากธนาคาร')


def _create_bank_deposit_account_from_post(request, tenant):
    """Create a per-bank deposit account from POST. Returns (account_or_None, redirect_code)."""
    bank_key = (request.POST.get('bank_name') or '').strip()
    custom_bank = (request.POST.get('custom_bank_name') or '').strip()
    account_no = (request.POST.get('bank_account_no') or '').strip()
    account_type_label = (request.POST.get('bank_account_type') or 'ออมทรัพย์').strip()
    bank_name = custom_bank if bank_key == 'อื่น ๆ' else bank_key
    if not bank_name:
        raise ValueError('กรุณาระบุชื่อธนาคาร')
    name_parts = [f'เงินฝาก{bank_name}']
    if account_type_label and account_type_label != 'ทั่วไป':
        name_parts.append(account_type_label)
    if account_no:
        name_parts.append(account_no)
    account_name = ' '.join(name_parts)
    existing = Account.objects.filter(tenant=tenant, name=account_name).first()
    if existing:
        return existing, 'exists'
    code = _next_bank_deposit_account_code(tenant)
    account = Account.objects.create(
        tenant=tenant,
        code=code,
        name=account_name,
        type='asset',
        normal='debit',
        parent=_bank_deposit_parent_code(tenant),
        is_active=True,
    )
    return account, 'created'


def _bank_deposit_parent_code(tenant):
    for code in ('1102', '1100', '1000'):
        if Account.objects.filter(tenant=tenant, code=code).exists():
            return code
    return ''


THAI_BANK_CHOICES = [
    ('กสิกรไทย', 'ธนาคารกสิกรไทย'),
    ('ไทยพาณิชย์', 'ธนาคารไทยพาณิชย์'),
    ('กรุงเทพ', 'ธนาคารกรุงเทพ'),
    ('กรุงไทย', 'ธนาคารกรุงไทย'),
    ('กรุงศรีอยุธยา', 'ธนาคารกรุงศรีอยุธยา'),
    ('ทหารไทยธนชาต', 'ธนาคารทหารไทยธนชาต'),
    ('ออมสิน', 'ธนาคารออมสิน'),
    ('เพื่อการเกษตร', 'ธนาคารเพื่อการเกษตรและสหกรณ์การเกษตร'),
    ('ซีไอเอ็มบี', 'ธนาคารซีไอเอ็มบีไทย'),
    ('ยูโอบี', 'ธนาคารยูโอบี'),
]


ACCOUNT_IMPORT_HEADERS = {
    'code': {'code', 'account_code', 'account code', 'รหัส', 'เลขที่บัญชี'},
    'name': {'name', 'account_name', 'account name', 'ชื่อบัญชี'},
    'type': {'type', 'account_type', 'account type', 'หมวด', 'ประเภทบัญชี'},
    'normal': {'normal', 'normal_side', 'normal side', 'ด้านปกติ'},
    'parent': {'parent', 'parent_code', 'parent code', 'บัญชีคุม', 'บัญชีหลัก'},
    'opening_balance': {'opening_balance', 'opening balance', 'ยอดยกมา'},
    'is_active': {'is_active', 'active', 'ใช้งาน'},
}

ACCOUNT_IMPORT_TYPE_MAP = {
    'asset': 'asset',
    'assets': 'asset',
    'สินทรัพย์': 'asset',
    'ส/ท': 'asset',
    'liability': 'liability',
    'liabilities': 'liability',
    'หนี้สิน': 'liability',
    'equity': 'equity',
    'ทุน': 'equity',
    'ส่วนของผู้ถือหุ้น': 'equity',
    'revenue': 'revenue',
    'income': 'revenue',
    'รายได้': 'revenue',
    'cogs': 'cogs',
    'cost_of_goods_sold': 'cogs',
    'ต้นทุนขาย': 'cogs',
    'expense': 'expense',
    'expenses': 'expense',
    'ค่าใช้จ่าย': 'expense',
    'คชจ.': 'expense',
}

ACCOUNT_NORMAL_BY_TYPE = {
    'asset': 'debit',
    'liability': 'credit',
    'equity': 'credit',
    'revenue': 'credit',
    'cogs': 'debit',
    'expense': 'debit',
}


def clean_import_cell(value):
    if value is None:
        return ''
    return str(value).replace('\xa0', ' ').strip()


def normalize_import_header(value):
    return clean_import_cell(value).lower().replace('-', '_').replace(' ', '_')


def account_import_column_map(headers):
    normalized_headers = [normalize_import_header(header) for header in headers]
    column_map = {}
    for field, aliases in ACCOUNT_IMPORT_HEADERS.items():
        normalized_aliases = {normalize_import_header(alias) for alias in aliases}
        for index, header in enumerate(normalized_headers):
            if header in normalized_aliases:
                column_map[field] = index
                break
    return column_map


def account_type_from_import(value):
    normalized = clean_import_cell(value).lower()
    return ACCOUNT_IMPORT_TYPE_MAP.get(normalized, '')


def normal_side_from_import(value, account_type):
    normalized = clean_import_cell(value).lower()
    if normalized in ('debit', 'dr', 'เดบิต'):
        return 'debit'
    if normalized in ('credit', 'cr', 'เครดิต'):
        return 'credit'
    return ACCOUNT_NORMAL_BY_TYPE.get(account_type, 'debit')


def active_from_import(value):
    normalized = clean_import_cell(value).lower()
    if normalized in ('', '1', 'true', 'yes', 'y', 'ใช่', 'active'):
        return True
    if normalized in ('0', 'false', 'no', 'n', 'ไม่ใช่', 'inactive'):
        return False
    return True


CHART_OF_ACCOUNTS_ALLOWED_SUFFIXES = {'.csv', '.xlsx'}


def _chart_of_accounts_storage_dir(*, create=False):
    chart_dir = settings.MEDIA_ROOT / 'chart_of_accounts'
    if create:
        try:
            chart_dir.mkdir(parents=True, exist_ok=True)
        except PermissionError as exc:
            raise PermissionError(
                f'ไม่มีสิทธิ์สร้างโฟลเดอร์ {chart_dir} — '
                f'รันบน server: sudo mkdir -p {chart_dir} && '
                f'sudo chown -R www-data:www-data {settings.MEDIA_ROOT}'
            ) from exc
    return chart_dir


def _chart_selection_dir(*, create=False):
    selection_dir = _chart_of_accounts_storage_dir(create=create) / 'selections'
    if create:
        selection_dir.mkdir(parents=True, exist_ok=True)
    return selection_dir


def _chart_selection_path(tenant, *, create=False):
    tenant_key = get_valid_filename(getattr(tenant, 'slug', '') or str(tenant.pk))
    return _chart_selection_dir(create=create) / f'{tenant_key}.txt'


def _validate_chart_of_accounts_filename(filename):
    safe_name = get_valid_filename(Path(filename).name)
    suffix = Path(safe_name).suffix.lower()
    if not safe_name or suffix not in CHART_OF_ACCOUNTS_ALLOWED_SUFFIXES:
        raise ValueError('รองรับเฉพาะไฟล์ .csv และ .xlsx เท่านั้น')
    return safe_name


def _chart_of_accounts_path(filename):
    safe_name = _validate_chart_of_accounts_filename(filename)
    chart_path = _chart_of_accounts_storage_dir() / safe_name
    if not chart_path.exists() or not chart_path.is_file():
        raise FileNotFoundError('ไม่พบไฟล์ผังบัญชีที่เลือก')
    return chart_path


def _available_chart_of_account_files():
    chart_dir = _chart_of_accounts_storage_dir()
    if not chart_dir.exists():
        return []

    chart_files = []
    for chart_path in sorted(chart_dir.iterdir(), key=lambda item: item.stat().st_mtime, reverse=True):
        if not chart_path.is_file() or chart_path.suffix.lower() not in CHART_OF_ACCOUNTS_ALLOWED_SUFFIXES:
            continue
        stat = chart_path.stat()
        chart_files.append({
            'name': chart_path.name,
            'size': stat.st_size,
            'modified_at': stat.st_mtime,
        })
    return chart_files


def _save_chart_of_accounts_file(uploaded_file):
    chart_dir = _chart_of_accounts_storage_dir(create=True)
    filename = _validate_chart_of_accounts_filename(uploaded_file.name)
    chart_path = chart_dir / filename
    if chart_path.exists():
        stem = chart_path.stem
        suffix = chart_path.suffix
        counter = 2
        while chart_path.exists():
            chart_path = chart_dir / f'{stem}_{counter}{suffix}'
            counter += 1

    with open(chart_path, 'wb+') as destination:
        for chunk in uploaded_file.chunks():
            destination.write(chunk)
    return chart_path.name


def _selected_chart_of_accounts_name(tenant):
    selection_path = _chart_selection_path(tenant)
    if not selection_path.exists():
        return ''
    filename = selection_path.read_text(encoding='utf-8').strip()
    try:
        _chart_of_accounts_path(filename)
    except (FileNotFoundError, ValueError):
        return ''
    return filename


def _set_selected_chart_of_accounts_name(tenant, filename):
    selection_path = _chart_selection_path(tenant, create=True)
    selection_path.write_text(filename, encoding='utf-8')


def export_chart_of_accounts_template_view(request):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Chart of Accounts'
    headers = ['code', 'name', 'type', 'normal', 'parent', 'opening_balance', 'is_active']
    ws.append(headers)
    ws.append(['1100', 'เงินสด', 'asset', 'debit', '1000', 0, 'TRUE'])
    ws.append(['1200', 'ลูกหนี้การค้า', 'asset', 'debit', '1000', 0, 'TRUE'])
    ws.append(['2101', 'เจ้าหนี้การค้า', 'liability', 'credit', '2100', 0, 'TRUE'])
    ws.append(['4100', 'รายได้จากการขาย', 'revenue', 'credit', '4000', 0, 'TRUE'])
    ws.append(['6008', 'ค่าไฟฟ้า', 'expense', 'debit', '6000', 0, 'TRUE'])
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    ws.column_dimensions['A'].width = 16
    ws.column_dimensions['B'].width = 36
    ws.column_dimensions['C'].width = 18
    ws.column_dimensions['D'].width = 14
    ws.column_dimensions['E'].width = 16
    ws.column_dimensions['F'].width = 18
    ws.column_dimensions['G'].width = 12

    help_ws = wb.create_sheet('Allowed Values')
    help_ws.append(['type', 'normal'])
    for account_type, normal in ACCOUNT_NORMAL_BY_TYPE.items():
        help_ws.append([account_type, normal])
    help_ws.append([])
    help_ws.append(['Required columns', 'code, name, type'])
    help_ws.append(['Optional columns', 'normal, parent, opening_balance, is_active'])
    help_ws.append(['Thai SPK headers supported', 'เลขที่บัญชี, ชื่อบัญชี, หมวด, บัญชีคุม'])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return file_response(
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'chart_of_accounts_import_template.xlsx',
    )


def export_chart_of_accounts_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Chart of Accounts'
    headers = ['code', 'name', 'type', 'normal', 'parent', 'opening_balance', 'is_active']
    ws.append(headers)
    accounts = Account.objects.filter(tenant=request.tenant).order_by('code')
    for account in accounts:
        ws.append([
            account.code,
            account.name,
            account.type,
            account.normal,
            account.parent,
            float(account.opening_balance or Decimal('0.00')),
            account.is_active,
        ])
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for column_cells in ws.columns:
        ws.column_dimensions[column_cells[0].column_letter].width = min(
            max(len(str(cell.value or '')) for cell in column_cells) + 3,
            42,
        )

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return file_response(
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        f'chart_of_accounts_{request.tenant.slug}.xlsx',
    )


def read_chart_of_accounts_rows(uploaded_file):
    filename = (getattr(uploaded_file, 'name', '') or '').lower()
    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower()
    is_csv = filename.endswith('.csv') or content_type in ('text/csv', 'application/csv')

    if is_csv:
        raw_content = uploaded_file.read()
        for encoding in ('utf-8-sig', 'utf-8', 'cp874', 'tis-620'):
            try:
                decoded_content = raw_content.decode(encoding)
                break
            except UnicodeDecodeError:
                decoded_content = None
        if decoded_content is None:
            raise ValueError('ไม่สามารถอ่านไฟล์ CSV ได้ กรุณาบันทึกเป็น UTF-8 หรือ Windows Thai (CP874)')
        return list(csv.reader(io.StringIO(decoded_content)))

    import openpyxl

    if hasattr(uploaded_file, 'seek'):
        uploaded_file.seek(0)
    wb = openpyxl.load_workbook(uploaded_file, data_only=True)
    ws = wb.active
    return list(ws.iter_rows(values_only=True))


def chart_rows_for_editor(filename):
    chart_path = _chart_of_accounts_path(filename)
    with open(chart_path, 'rb') as chart_file:
        rows = read_chart_of_accounts_rows(chart_file)
    if not rows:
        return []

    column_map = account_import_column_map(rows[0])
    missing_columns = [field for field in ('code', 'name', 'type') if field not in column_map]
    if missing_columns:
        raise ValueError('ไฟล์ต้องมีคอลัมน์ code, name, type หรือหัวตารางไทย เลขที่บัญชี, ชื่อบัญชี, หมวด')

    editor_rows = []
    for row in rows[1:]:
        code = clean_import_cell(row[column_map['code']] if len(row) > column_map['code'] else '')
        name = clean_import_cell(row[column_map['name']] if len(row) > column_map['name'] else '')
        raw_type = row[column_map['type']] if len(row) > column_map['type'] else ''
        account_type = account_type_from_import(raw_type) or clean_import_cell(raw_type)
        if not code and not name and not account_type:
            continue

        normal = clean_import_cell(row[column_map['normal']] if 'normal' in column_map and len(row) > column_map['normal'] else '')
        parent = clean_import_cell(row[column_map['parent']] if 'parent' in column_map and len(row) > column_map['parent'] else '')
        opening_balance = clean_import_cell(row[column_map['opening_balance']] if 'opening_balance' in column_map and len(row) > column_map['opening_balance'] else '')
        is_active = clean_import_cell(row[column_map['is_active']] if 'is_active' in column_map and len(row) > column_map['is_active'] else 'TRUE')
        editor_rows.append({
            'code': code,
            'name': name,
            'type': account_type,
            'normal': normal_side_from_import(normal, account_type),
            'parent': parent,
            'opening_balance': opening_balance or '0.00',
            'is_active': 'FALSE' if active_from_import(is_active) is False else 'TRUE',
        })
    return editor_rows


def write_chart_of_accounts_file(filename, chart_rows):
    chart_path = _chart_of_accounts_path(filename)
    headers = ['code', 'name', 'type', 'normal', 'parent', 'opening_balance', 'is_active']
    output_rows = [headers]

    seen_codes = set()
    for index, row in enumerate(chart_rows, start=1):
        code = clean_import_cell(row.get('code'))
        name = clean_import_cell(row.get('name'))
        account_type = account_type_from_import(row.get('type')) or clean_import_cell(row.get('type')).lower()
        normal = normal_side_from_import(row.get('normal'), account_type)
        parent = clean_import_cell(row.get('parent'))
        opening_balance_text = clean_import_cell(row.get('opening_balance')) or '0.00'
        is_active = 'FALSE' if clean_import_cell(row.get('is_active')).lower() in ('false', '0', 'no', 'n', 'ไม่ใช่', 'inactive') else 'TRUE'

        if not code and not name:
            continue
        if not code or not name or account_type not in ACCOUNT_NORMAL_BY_TYPE:
            raise ValueError(f'แถว {index}: ต้องมี code, name และ type ที่ถูกต้อง')
        if code in seen_codes:
            raise ValueError(f'แถว {index}: รหัสบัญชี {code} ซ้ำในไฟล์')
        try:
            opening_balance = Decimal(opening_balance_text.replace(',', ''))
        except Exception as exc:
            raise ValueError(f'แถว {index}: ยอดยกมาไม่ถูกต้อง') from exc

        seen_codes.add(code)
        output_rows.append([code, name, account_type, normal, parent, opening_balance, is_active])

    if len(output_rows) == 1:
        raise ValueError('กรุณาเพิ่มบัญชีอย่างน้อย 1 รายการ')

    if chart_path.suffix.lower() == '.csv':
        with open(chart_path, 'w', newline='', encoding='utf-8-sig') as destination:
            writer = csv.writer(destination)
            writer.writerows(output_rows)
        return len(output_rows) - 1

    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Chart of Accounts'
    for output_row in output_rows:
        ws.append(output_row)
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for column_cells in ws.columns:
        ws.column_dimensions[column_cells[0].column_letter].width = min(
            max(len(str(cell.value or '')) for cell in column_cells) + 3,
            42,
        )
    wb.save(chart_path)
    return len(output_rows) - 1


def import_chart_of_accounts(uploaded_file, tenant, replace_active=False):
    rows = read_chart_of_accounts_rows(uploaded_file)
    if not rows:
        raise ValueError('ไฟล์ไม่มีข้อมูล')

    column_map = account_import_column_map(rows[0])
    missing_columns = [field for field in ('code', 'name', 'type') if field not in column_map]
    if missing_columns:
        raise ValueError('ไฟล์ต้องมีคอลัมน์ code, name, type หรือหัวตารางไทย เลขที่บัญชี, ชื่อบัญชี, หมวด')

    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors = []
    account_payloads = []

    for row_number, row in enumerate(rows[1:], start=2):
        code = clean_import_cell(row[column_map['code']] if len(row) > column_map['code'] else '')
        name = clean_import_cell(row[column_map['name']] if len(row) > column_map['name'] else '')
        raw_type = row[column_map['type']] if len(row) > column_map['type'] else ''
        account_type = account_type_from_import(raw_type)

        if not code and not name:
            continue
        if not code or not name or not account_type:
            errors.append(f'แถว {row_number}: ต้องมี code, name และ type ที่ถูกต้อง')
            skipped_count += 1
            continue

        parent = ''
        if 'parent' in column_map and len(row) > column_map['parent']:
            parent = clean_import_cell(row[column_map['parent']])
        normal = normal_side_from_import(
            row[column_map['normal']] if 'normal' in column_map and len(row) > column_map['normal'] else '',
            account_type,
        )
        opening_balance = Decimal('0.00')
        if 'opening_balance' in column_map and len(row) > column_map['opening_balance']:
            opening_value = clean_import_cell(row[column_map['opening_balance']])
            if opening_value:
                try:
                    opening_balance = Decimal(opening_value.replace(',', ''))
                except Exception:
                    errors.append(f'แถว {row_number}: ยอดยกมาไม่ถูกต้อง')
                    skipped_count += 1
                    continue
        is_active = active_from_import(
            row[column_map['is_active']] if 'is_active' in column_map and len(row) > column_map['is_active'] else ''
        )

        account_payloads.append({
            'code': code,
            'name': name,
            'type': account_type,
            'normal': normal,
            'parent': parent,
            'opening_balance': opening_balance,
            'is_active': is_active,
        })

    if replace_active and not account_payloads:
        raise ValueError('ไม่พบบัญชีที่นำเข้าได้ในไฟล์')

    with transaction.atomic():
        if replace_active:
            Account.objects.filter(tenant=tenant).update(is_active=False)

        for account_payload in account_payloads:
            code = account_payload.pop('code')
            account, created = Account.objects.update_or_create(
                tenant=tenant,
                code=code,
                defaults=account_payload,
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

    return created_count, updated_count, skipped_count, errors

def build_account_ledger(account_code, tenant=None):
    selected_account = get_object_or_404(Account, code=account_code, tenant=tenant) if tenant else get_object_or_404(Account, code=account_code)
    child_accounts = Account.objects.filter(parent=account_code, is_active=True).values_list('code', flat=True)
    account_codes = [account_code] + list(child_accounts)
    lines = JournalLine.objects.select_related('journal', 'account').filter(
        account__code__in=account_codes, journal__is_posted=True,
    ).order_by('journal__jdate', 'journal_id', 'id')
    if tenant:
        lines = lines.filter(journal__tenant=tenant)
    ledger_rows = []
    balance = Decimal('0.00')
    for line in lines:
        balance += line.debit - line.credit if selected_account.normal == 'debit' else line.credit - line.debit
        ledger_rows.append({'line': line, 'running_balance': balance})
    return selected_account, ledger_rows


def build_reverse_journal_preview(journal_id, tenant=None):
    journal = get_object_or_404(Journal.objects.prefetch_related('lines__account'), pk=journal_id, tenant=tenant) if tenant else get_object_or_404(Journal.objects.prefetch_related('lines__account'), pk=journal_id)
    lines = []
    for line in journal.lines.all().order_by('id'):
        lines.append({
            'account': line.account,
            'description': line.description,
            'debit': line.credit,
            'credit': line.debit,
        })
    return {
        'journal': journal,
        'description': f'Reverse entry of {journal.entry_no}: {journal.description}',
        'lines': lines,
    }


def _build_delete_journals_preview(tenant, journal_ids):
    """Preview journals selected for hard-delete (superuser)."""
    ids = []
    for raw in journal_ids or []:
        try:
            ids.append(int(raw))
        except (TypeError, ValueError):
            continue
    ids = list(dict.fromkeys(ids))
    if not ids:
        return None
    journals = list(
        Journal.objects.filter(tenant=tenant, id__in=ids)
        .prefetch_related('lines__account', 'attachments')
        .order_by('jdate', 'id')
    )
    if not journals:
        return None
    items = []
    for journal in journals:
        total_dr = sum((line.debit or Decimal('0.00')) for line in journal.lines.all())
        total_cr = sum((line.credit or Decimal('0.00')) for line in journal.lines.all())
        items.append({
            'journal': journal,
            'ref_type': journal.ref_type or 'manual',
            'is_reverse': (journal.ref_type or '') == 'reverse_entry',
            'line_count': journal.lines.count(),
            'attachment_count': journal.attachments.count(),
            'total_debit': total_dr,
            'total_credit': total_cr,
            'lines': list(journal.lines.all().order_by('id')),
        })
    return {
        'journals': journals,
        'items': items,
        'journal_ids': [j.id for j in journals],
        'count': len(journals),
    }


def _hard_delete_journals(tenant, journal_ids, user=None):
    """
    RD89: ห้ามลบ journal ที่โพสต์เข้าบัญชีแยกประเภทแล้ว
    — ลบได้เฉพาะรายการเสมือน (is_posted=False)
    — รายการที่โพสต์แล้วต้องใช้ Reverse Entry
    """
    preview = _build_delete_journals_preview(tenant, journal_ids)
    if not preview:
        raise ValueError('ไม่พบรายการที่ต้องการลบ')
    posted = [item for item in preview['items'] if getattr(item['journal'], 'is_posted', True)]
    unposted = [item for item in preview['items'] if not getattr(item['journal'], 'is_posted', True)]
    if posted and not unposted:
        labels = ', '.join(f"{i['journal'].entry_no}" for i in posted[:8])
        raise ValueError(
            'ตามประกาศกรมสรรพากรฉบับที่ 89 ไม่สามารถลบรายการที่โอนเข้าบัญชีแยกประเภทแล้วได้ '
            f'— กรุณาใช้ Reverse Entry แทน (เช่น {labels})'
        )
    if posted:
        raise ValueError(
            'มีรายการที่โพสต์แล้วปนอยู่ — แยกลบเฉพาะสมุดเสมือน หรือใช้ Reverse Entry สำหรับรายการที่โพสต์แล้ว'
        )
    deleted_labels = []
    with transaction.atomic():
        for item in unposted:
            journal = item['journal']
            entry_no = journal.entry_no
            ref_type = journal.ref_type or 'manual'
            description = journal.description
            journal_pk = journal.id
            label = f'{entry_no} ({ref_type})'
            try:
                log_activity(
                    tenant=tenant,
                    user=user,
                    category=CAT_DOCUMENT,
                    action='journal.delete',
                    summary=f'ลบรายการบัญชีเสมือน {label}: {description}',
                    object_type='Journal',
                    object_id=str(journal_pk),
                    object_label=entry_no,
                    reason='ลบสมุดรายวันเสมือนที่ยังไม่โพสต์',
                )
            except Exception:
                pass
            for attachment in list(journal.attachments.all()):
                try:
                    if attachment.file:
                        attachment.file.delete(save=False)
                except Exception:
                    pass
            journal.delete()
            deleted_labels.append(label)
    return deleted_labels


def _journals_reversible_or_error(tenant, journals, reverse_date=None):
    """Return error message if any journal cannot be reversed (closed month)."""
    from .services import assert_can_reverse_journal
    rev_date = reverse_date or date.today()
    for journal in journals:
        if not journal:
            continue
        try:
            assert_can_reverse_journal(tenant, journal, rev_date)
        except ValueError as exc:
            return str(exc)
    return None


def _void_journal_with_reverse(tenant, journal, reverse_date=None):
    """ยกเลิก journal: ถ้ายังเสมือนให้ลบ (ห้ามลงสมุดจริง) ถ้าโพสต์แล้วให้ Reverse Entry"""
    if not journal:
        return None
    try:
        journal = Journal.objects.get(pk=journal.pk, tenant=tenant)
    except Journal.DoesNotExist:
        return None
    if not journal.is_posted:
        journal.delete()
        return None
    if Journal.objects.filter(tenant=tenant, ref_type='reverse_entry', ref_id=str(journal.id)).exists():
        return None
    preview = build_reverse_journal_preview(journal.id, tenant=tenant)
    lines = [
        (row['account'].code, row['description'], row['debit'], row['credit'])
        for row in preview['lines']
    ]
    from .services import assert_can_reverse_journal
    assert_can_reverse_journal(tenant, journal, reverse_date or date.today())
    return post_journal(
        reverse_date or date.today(),
        preview['description'],
        lines,
        'reverse_entry',
        str(journal.id),
        tenant=tenant,
    )


def _discard_unposted_ref_journals(tenant, ref_type, ref_id):
    """ลบสมุดเสมือนของเอกสารนี้ที่ค้าง/กำพร้า ไม่ให้หลงไป reverse ในสมุดจริง"""
    if not ref_id:
        return 0
    qs = Journal.objects.filter(
        tenant=tenant, ref_type=ref_type, ref_id=str(ref_id), is_posted=False,
    )
    count = qs.count()
    if count:
        qs.delete()
    return count


def _collect_purchase_related_journal_ids(tenant, purchase):
    """Journal ของใบสั่งซื้อ + ใบสำคัญจ่าย + reverse entries ที่เกี่ยวข้อง"""
    ids = []
    journal_ids = []
    if purchase.journal_id:
        journal_ids.append(purchase.journal_id)
    for pay in Payment.objects.filter(tenant=tenant, purchase=purchase).exclude(journal__isnull=True):
        if pay.journal_id:
            journal_ids.append(pay.journal_id)
    for jid in journal_ids:
        ids.append(jid)
        ids.extend(
            Journal.objects.filter(
                tenant=tenant, ref_type='reverse_entry', ref_id=str(jid),
            ).values_list('id', flat=True)
        )
    return list(dict.fromkeys(ids))


def _cancel_purchase_document(tenant, purchase, *, user=None):
    """ยกเลิกเอกสาร: reverse สต็อก + reverse journal เก็บเอกสารสถานะ voided"""
    from .audit_trail import snapshot_purchase

    if purchase.status == 'voided':
        return {'ok': False, 'error': f'{purchase.pur_no} ถูกยกเลิกแล้ว'}
    pur_no = purchase.pur_no
    before = snapshot_purchase(purchase)
    journals_to_void = []
    if purchase.journal_id:
        journals_to_void.append(purchase.journal)
    for pay in Payment.objects.filter(tenant=tenant, purchase=purchase).select_related('journal'):
        if pay.journal_id:
            journals_to_void.append(pay.journal)
    block_msg = _journals_reversible_or_error(tenant, journals_to_void)
    if block_msg:
        return {'ok': False, 'error': block_msg}
    _reverse_ref_stock_moves(tenant, 'purchase', pur_no)
    purchase.stock_received = False
    purchase.received_at = None
    if purchase.journal_id:
        journal = purchase.journal
        purchase.journal = None
        purchase.save(update_fields=['journal'])
        _void_journal_with_reverse(tenant, journal, reverse_date=date.today())
    _discard_unposted_ref_journals(tenant, 'purchase', pur_no)
    for pay in Payment.objects.filter(tenant=tenant, purchase=purchase).select_related('journal'):
        if pay.journal_id:
            pay_journal = pay.journal
            pay.journal = None
            pay.save(update_fields=['journal'])
            _void_journal_with_reverse(tenant, pay_journal, reverse_date=date.today())
        if pay.pay_no:
            _discard_unposted_ref_journals(tenant, 'payment', pay.pay_no)
    note_line = f'[ยกเลิกเอกสาร {date.today().isoformat()}]'
    purchase.status = 'voided'
    purchase.note = (f'{purchase.note}\n{note_line}' if (purchase.note or '').strip() else note_line)
    purchase.save(update_fields=['status', 'note', 'stock_received', 'received_at'])
    try:
        log_activity(
            tenant=tenant,
            user=user,
            category=CAT_DOCUMENT,
            action='purchase.cancel',
            summary=f'ยกเลิกใบสั่งซื้อ {pur_no} (reverse entry)',
            object_type='Purchase',
            object_id=str(purchase.id),
            object_label=pur_no,
            before_data=before,
            after_data=snapshot_purchase(purchase),
        )
    except Exception:
        pass
    return {'ok': True, 'purchase': purchase}


def _delete_purchase_document(tenant, purchase, *, user=None):
    """
    RD89: ห้าม hard-delete เอกสารภาษี/บัญชี
    — แปลงเป็นการยกเลิก (cancel + reverse) แทน
    """
    result = _cancel_purchase_document(tenant, purchase, user=user)
    if result.get('ok'):
        result['mode'] = 'voided'
        result['pur_no'] = result['purchase'].pur_no
    return result


def _void_invoice_document(tenant, invoice, *, user=None, reason=''):
    """ยกเลิกใบกำกับ: reverse สต็อก + reverse journal เก็บเอกสารสถานะ voided (RD89)."""
    from .audit_trail import (
        ACTION_REVERSE,
        SCOPE_GL,
        SCOPE_SALES_VAT,
        SCOPE_WHT,
        record_tax_audit,
        snapshot_invoice,
    )

    if invoice.status == 'voided':
        return {'ok': False, 'error': f'{invoice.inv_no} ถูกยกเลิกแล้ว'}
    inv_no = invoice.inv_no
    before = snapshot_invoice(invoice)
    reason_text = (reason or '').strip() or f'ยกเลิกใบกำกับภาษี {inv_no} ตามมาตรฐานกรมสรรพากร (ห้ามลบ)'

    journals_to_void = []
    if invoice.journal_id:
        journals_to_void.append(invoice.journal)
    journals_to_void.extend(
        list(Journal.objects.filter(tenant=tenant, ref_type='cogs', ref_id=inv_no))
    )
    for receipt in invoice.receipt_set.all().select_related('journal'):
        if receipt.journal_id:
            journals_to_void.append(receipt.journal)
    block_msg = _journals_reversible_or_error(tenant, journals_to_void)
    if block_msg:
        return {'ok': False, 'error': block_msg}

    _reverse_ref_stock_moves(tenant, 'sale', inv_no)
    _reverse_ref_stock_moves(tenant, 'invoice', inv_no)

    if invoice.journal_id:
        inv_journal = invoice.journal
        invoice.journal = None
        invoice.save(update_fields=['journal'])
        _void_journal_with_reverse(tenant, inv_journal, reverse_date=date.today())
    _discard_unposted_ref_journals(tenant, 'invoice', inv_no)
    for cogs_j in list(Journal.objects.filter(tenant=tenant, ref_type='cogs', ref_id=inv_no)):
        _void_journal_with_reverse(tenant, cogs_j, reverse_date=date.today())
    _discard_unposted_ref_journals(tenant, 'cogs', inv_no)
    for receipt in invoice.receipt_set.all().select_related('journal'):
        if receipt.journal_id:
            rec_journal = receipt.journal
            receipt.journal = None
            receipt.save(update_fields=['journal'])
            _void_journal_with_reverse(tenant, rec_journal, reverse_date=date.today())

    note_line = f'[ยกเลิกเอกสาร {date.today().isoformat()}] {reason_text}'
    invoice.status = 'voided'
    invoice.note = (f'{invoice.note}\n{note_line}' if (invoice.note or '').strip() else note_line)
    invoice.save(update_fields=['status', 'note'])

    try:
        log_activity(
            tenant=tenant,
            user=user,
            category=CAT_DOCUMENT,
            action='invoice.cancel',
            summary=f'ยกเลิกใบกำกับภาษี {inv_no} (reverse entry — ห้ามลบตาม RD89)',
            object_type='Invoice',
            object_id=str(invoice.id),
            object_label=inv_no,
            reason=reason_text,
            before_data=before,
            after_data=snapshot_invoice(invoice),
            tax_scopes=[SCOPE_SALES_VAT, SCOPE_GL, SCOPE_WHT],
        )
    except Exception:
        try:
            record_tax_audit(
                tenant=tenant,
                user=user,
                action=ACTION_REVERSE,
                scopes=[SCOPE_SALES_VAT, SCOPE_GL],
                object_type='Invoice',
                object_id=str(invoice.id),
                object_label=inv_no,
                summary=f'ยกเลิกใบกำกับ {inv_no}',
                reason=reason_text,
                before_data=before,
                after_data=snapshot_invoice(invoice),
            )
        except Exception:
            pass
    return {'ok': True, 'invoice': invoice}


def create_sales_invoice(request):
    from .warehouse_stock import get_warehouse_for_tenant
    from .rd_compliance import require_editor_for_post

    editor_block = require_editor_for_post(request)
    if editor_block:
        messages.error(request, editor_block)
        return None, None

    customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'))
    from django.utils import timezone as _tz
    try:
        sale_date = date.fromisoformat((request.POST.get('idate') or '').strip()[:10])
    except ValueError:
        sale_date = _tz.localdate()
    due_date = request.POST.get('due_date') or sale_date
    use_vat = request.POST.get('use_vat') == 'on'
    from .tax_compliance import resolve_document_use_vat
    use_vat = resolve_document_use_vat(request.tenant, use_vat)
    vat_type = request.POST.get('vat_type', 'exclusive')
    note = request.POST.get('note', '')
    sale_mode = request.POST.get('sale_mode', 'credit')
    project_name = (request.POST.get('project_name') or '').strip()
    reference_doc = (request.POST.get('reference_doc') or '').strip()
    print_signature = request.POST.get('print_signature') == 'on'
    print_stamp = request.POST.get('print_stamp') == 'on'
    product_ids = request.POST.getlist('product_id')
    descriptions = request.POST.getlist('item_description')
    qtys = request.POST.getlist('qty')
    prices = request.POST.getlist('price')
    units = request.POST.getlist('item_unit')
    if not units:
        units = request.POST.getlist('unit')
    item_warehouse_ids = request.POST.getlist('item_warehouse_id')
    subtotal_before_discount = Decimal('0.00')
    vat_rate = get_tenant_vat_rate(request.tenant)
    tenant = request.tenant
    default_warehouse = get_warehouse_for_tenant(tenant, request.POST.get('warehouse_id'))
    salesperson = None
    salesperson_id = request.POST.get('salesperson_id') or ''
    if salesperson_id:
        salesperson = get_object_or_404(Employee, pk=salesperson_id, tenant=tenant)
    item_rows = []
    row_count = max(len(product_ids), len(descriptions), len(qtys), len(prices))
    for idx in range(row_count):
        product_id = product_ids[idx] if idx < len(product_ids) else ''
        qty_value = Decimal((qtys[idx] if idx < len(qtys) else '0') or '0')
        price_value = Decimal((prices[idx] if idx < len(prices) else '0') or '0')
        line_desc = (descriptions[idx] if idx < len(descriptions) else '') or ''
        line_desc = line_desc.strip()
        unit_val = ((units[idx] if idx < len(units) else '') or '').strip()
        if qty_value <= 0:
            continue
        product = None
        if product_id:
            product = get_object_or_404(Product, pk=product_id, tenant=tenant)
        if not product and not line_desc:
            continue
        if not line_desc and product:
            line_desc = product.name
        if not line_desc:
            raise ValueError('กรุณากรอกรายละเอียดเมื่อไม่ผูกสินค้า')
        if not unit_val and product:
            unit_val = (product.unit or '').strip()
        if vat_type == 'inclusive' and use_vat:
            net_price = price_value / (Decimal('1') + vat_rate)
            amount = qty_value * net_price
        else:
            amount = qty_value * price_value
        subtotal_before_discount += amount
        line_warehouse = None
        if product and getattr(product, 'product_type', 'product') == 'product':
            line_wh_id = item_warehouse_ids[idx] if idx < len(item_warehouse_ids) else ''
            line_warehouse = get_warehouse_for_tenant(tenant, line_wh_id or default_warehouse.id)
        item_rows.append((product, line_desc, qty_value, price_value, amount, line_warehouse, unit_val))
    if not item_rows:
        raise ValueError('กรุณาเลือกรายการสินค้าหรือกรอกรายละเอียดอย่างน้อย 1 รายการ')
    discount_type, discount_percent, discount = _resolve_sales_discount(
        request.POST, subtotal_before_discount,
    )
    subtotal = subtotal_before_discount - discount
    vat = subtotal * vat_rate if use_vat else Decimal('0.00')
    total = subtotal + vat
    withholding_tax, _wht_rate = _parse_sales_withholding(request.POST, subtotal)
    other_fees = _parse_sales_other_fees(request.POST)
    if withholding_tax + other_fees > total:
        raise ValueError('ภาษีหัก ณ ที่จ่ายและค่าธรรมเนียมรวมกันต้องไม่เกินยอดรวมใบกำกับ')
    status = 'issued' if sale_mode == 'credit' else 'paid'
    warehouse = next((row[5] for row in item_rows if row[5]), default_warehouse)
    job_order = None
    job_order_id = request.POST.get('job_order_id')
    if job_order_id:
        from .models import JobOrder
        job_order = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()

    from .currency_fx import apply_fx_to_amounts, fx_journal_note, resolve_document_fx
    fx_currency, fx_rate, is_foreign = resolve_document_fx(
        tenant,
        currency_code=request.POST.get('currency_code'),
        exchange_rate=request.POST.get('exchange_rate'),
        doc_date=sale_date,
    )
    # Line amounts above are in document currency; convert totals to base for GL fields.
    foreign_subtotal = subtotal_before_discount
    foreign_vat = vat
    foreign_total = total
    base_subtotal_before, base_vat, base_total, foreign_subtotal, foreign_vat, foreign_total = apply_fx_to_amounts(
        foreign_subtotal=foreign_subtotal,
        foreign_vat=foreign_vat,
        foreign_total=foreign_total,
        rate=fx_rate,
        is_foreign=is_foreign,
    )
    fx_note_text = ''
    if is_foreign:
        # Convert discount / WHT / fees and line amounts to base for storage
        discount = apply_fx_to_amounts(
            foreign_subtotal=discount, foreign_vat=0, foreign_total=discount,
            rate=fx_rate, is_foreign=True,
        )[0]
        withholding_tax = apply_fx_to_amounts(
            foreign_subtotal=withholding_tax, foreign_vat=0, foreign_total=withholding_tax,
            rate=fx_rate, is_foreign=True,
        )[0]
        other_fees = apply_fx_to_amounts(
            foreign_subtotal=other_fees, foreign_vat=0, foreign_total=other_fees,
            rate=fx_rate, is_foreign=True,
        )[0]
        converted_rows = []
        for product, line_desc, qty_value, price_value, amount, line_warehouse, unit_val in item_rows:
            base_amount = apply_fx_to_amounts(
                foreign_subtotal=amount, foreign_vat=0, foreign_total=amount,
                rate=fx_rate, is_foreign=True,
            )[0]
            base_price = apply_fx_to_amounts(
                foreign_subtotal=price_value, foreign_vat=0, foreign_total=price_value,
                rate=fx_rate, is_foreign=True,
            )[0]
            converted_rows.append(
                (product, line_desc, qty_value, base_price, base_amount, line_warehouse, unit_val)
            )
        item_rows = converted_rows
        subtotal_before_discount = base_subtotal_before
        vat = base_vat
        total = base_total
        # Revenue amount for journal must be base (after discount)
        subtotal = (subtotal_before_discount - discount).quantize(Decimal('0.01'))
        fx_note_text = fx_journal_note(fx_currency, fx_rate, foreign_total, base_total)
        note = (note or '').strip()
        note = f'{note} | FX: {fx_note_text}'.strip(' |') if note else f'FX: {fx_note_text}'

    invoice = Invoice.objects.create(
        tenant=tenant,
        inv_no=next_no('INV', Invoice, 'inv_no', tenant),
        delivery_note_no=next_no('DN', Invoice, 'delivery_note_no', tenant),
        idate=sale_date,
        due_date=due_date,
        customer=customer,
        job_order=job_order,
        warehouse=warehouse,
        subtotal=subtotal_before_discount,
        discount=discount,
        discount_type=discount_type,
        discount_percent=discount_percent,
        vat=vat,
        total=total,
        withholding_tax=withholding_tax,
        other_fees=other_fees,
        status=status,
        project_name=project_name,
        reference_doc=reference_doc,
        salesperson=salesperson,
        print_signature=print_signature,
        print_stamp=print_stamp,
        note=note,
        payment_date=sale_date if status == 'paid' else None,
        currency=fx_currency,
        exchange_rate=fx_rate,
        foreign_subtotal=foreign_subtotal,
        foreign_vat=foreign_vat,
        foreign_total=foreign_total,
    )
    for product, line_desc, qty_value, price_value, amount, line_warehouse, unit_val in item_rows:
        InvoiceItem.objects.create(
            invoice=invoice, product=product, warehouse=line_warehouse,
            description=line_desc, unit=unit_val, qty=qty_value, price=price_value, amount=amount,
        )
        if product and getattr(product, 'product_type', 'product') == 'product' and line_warehouse:
            _stock_out(
                tenant, product, qty_value, sale_date, cost=product.cost,
                ref_type='sale', ref_id=invoice.inv_no,
                warehouse=line_warehouse,
                note=f'ขายจากคลัง {line_warehouse.code}',
            )
    lines = _build_sales_journal_lines(
        tenant, invoice, subtotal, post_data=request.POST, sale_mode=sale_mode,
        withholding_tax=withholding_tax, other_fees=other_fees,
    )
    journal = post_journal(
        sale_date, f'ขาย: {customer.name} | {invoice.inv_no}', lines, 'sale', invoice.inv_no,
        tenant=tenant, fx_note=fx_note_text,
    )
    invoice.journal = journal
    invoice.save(update_fields=['journal'])
    receipt = None
    if sale_mode in ['cash', 'transfer']:
        receipt_method = 'เงินสด' if sale_mode == 'cash' else 'โอนเงิน'
        receipt = Receipt.objects.create(
            tenant=tenant,
            rec_no=next_no('REC', Receipt, 'rec_no', tenant),
            rdate=sale_date,
            invoice=invoice,
            customer=customer,
            amount=total,
            withholding_tax=withholding_tax,
            other_fees=other_fees,
            method=receipt_method,
            note=f'รับชำระจากการขาย {invoice.inv_no}',
            journal=journal,
        )
    cogs_total = sum(
        (row[0].cost or Decimal('0.00')) * row[2]
        for row in item_rows
        if row[0] and getattr(row[0], 'product_type', 'product') == 'product'
    )
    if cogs_total > 0:
        cogs_code = pick_account_code(tenant, 'journal_cogs_account', request.POST, _resolve_cogs_account, ['cogs'])
        inv_code = pick_account_code(tenant, 'journal_inventory_cogs_account', request.POST, _resolve_inventory_account, ['asset'])
        if not cogs_code or not inv_code:
            raise ValueError('กรุณาเลือกบัญชีต้นทุนขายและสินค้าคงเหลือ')
        post_journal(
            sale_date,
            f'ต้นทุนขาย: {invoice.inv_no}',
            [
                (cogs_code, '', cogs_total, Decimal('0.00')),
                (inv_code, '', Decimal('0.00'), cogs_total),
            ],
            'cogs',
            invoice.inv_no,
            tenant=tenant,
        )
    try:
        from .audit_trail import snapshot_invoice, snapshot_receipt
        log_document_tax_audit(
            tenant=tenant,
            user=getattr(request, 'user', None),
            action='invoice.create',
            obj=invoice,
            object_type='Invoice',
            after_data=snapshot_invoice(invoice),
            request=request,
            summary=f'สร้างใบกำกับภาษี {invoice.inv_no}',
        )
        if receipt is not None:
            log_document_tax_audit(
                tenant=tenant,
                user=getattr(request, 'user', None),
                action='receipt.create',
                obj=receipt,
                object_type='Receipt',
                after_data=snapshot_receipt(receipt),
                request=request,
                summary=f'สร้างใบเสร็จรับเงิน {receipt.rec_no}',
            )
    except Exception:
        pass
    return invoice, receipt


def fiscal_years_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    is_admin = is_tenant_admin_user(request.user, tenant)

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'create':
            FiscalYear.objects.filter(tenant=tenant).update(is_active=False)
            fy = FiscalYear.objects.create(
                tenant=tenant,
                year_label=request.POST['year_label'],
                start_date=request.POST['start_date'],
                end_date=request.POST['end_date'],
                is_active=True,
            )
            request.session['fiscal_year_id'] = fy.id
            messages.success(request, f'สร้างปีงบประมาณ {fy.year_label} แล้ว')
        elif action == 'edit':
            fy = get_object_or_404(FiscalYear, pk=request.POST.get('fy_id'), tenant=tenant)
            if fy.is_closed or fy.year_end_status == 'posted':
                messages.error(request, 'ไม่สามารถแก้ไขปีงบประมาณที่ปิดบัญชีแล้ว')
            else:
                year_label = (request.POST.get('year_label') or '').strip()
                start_date = request.POST.get('start_date')
                end_date = request.POST.get('end_date')
                if not year_label or not start_date or not end_date:
                    messages.error(request, 'กรุณากรอกชื่องวด วันเริ่มต้น และวันสิ้นสุดให้ครบ')
                elif start_date > end_date:
                    messages.error(request, 'วันเริ่มต้นต้องไม่เกินวันสิ้นสุด')
                elif FiscalYear.objects.filter(tenant=tenant, year_label=year_label).exclude(pk=fy.pk).exists():
                    messages.error(request, f'ชื่องวด "{year_label}" มีอยู่แล้ว')
                else:
                    fy.year_label = year_label
                    fy.start_date = start_date
                    fy.end_date = end_date
                    fy.save(update_fields=['year_label', 'start_date', 'end_date'])
                    messages.success(request, f'แก้ไขปีงบประมาณ {fy.year_label} แล้ว')
        elif action == 'activate':
            fy_id = request.POST.get('fy_id')
            fy = get_object_or_404(FiscalYear, pk=fy_id, tenant=tenant)
            if fy.is_closed or fy.year_end_status == 'posted':
                messages.error(request, 'ไม่สามารถเปิดใช้งานปีงบประมาณที่ปิดบัญชีแล้ว')
            else:
                FiscalYear.objects.filter(tenant=tenant).update(is_active=False)
                FiscalYear.objects.filter(pk=fy_id, tenant=tenant).update(is_active=True)
                request.session['fiscal_year_id'] = int(fy_id)
                messages.success(request, 'เปลี่ยนปีงบประมาณแล้ว')
        elif action == 'request_year_end_close':
            fy = get_object_or_404(FiscalYear, pk=request.POST.get('fy_id'), tenant=tenant)
            if fy.is_closed or fy.year_end_status == 'posted':
                messages.error(request, 'ปีงบประมาณนี้ปิดบัญชีไปแล้ว')
            elif fy.year_end_status == 'pending_approval':
                messages.warning(request, 'รอ Tenant Admin อนุมัติปิดบัญชีอยู่แล้ว')
            else:
                try:
                    prepare_year_end_close(tenant, fy)
                    fy.year_end_status = 'pending_approval'
                    fy.save(update_fields=['year_end_status'])
                    messages.success(
                        request,
                        f'ส่งคำขอปิดบัญชีปี {fy.year_label} แล้ว — รอ Tenant Admin อนุมัติ Post'
                    )
                except Exception as exc:
                    messages.error(request, f'เตรียมปิดบัญชีไม่สำเร็จ: {exc}')
        elif action == 'cancel_year_end_close':
            if not is_admin:
                messages.error(request, 'เฉพาะ Tenant Admin เท่านั้นที่จัดการคำขอปิดบัญชีได้')
            else:
                fy = get_object_or_404(FiscalYear, pk=request.POST.get('fy_id'), tenant=tenant)
                if fy.year_end_status == 'pending_approval':
                    fy.year_end_status = 'open'
                    fy.save(update_fields=['year_end_status'])
                    messages.success(request, f'ยกเลิกคำขอปิดบัญชีปี {fy.year_label} แล้ว')
                else:
                    messages.warning(request, 'ไม่มีคำขอที่รออนุมัติ')
        elif action == 'approve_year_end_close':
            if not is_admin:
                messages.error(request, 'เฉพาะ Tenant Admin เท่านั้นที่อนุมัติ Post บัญชีสิ้นปีได้')
            else:
                fy = get_object_or_404(FiscalYear, pk=request.POST.get('fy_id'), tenant=tenant)
                next_fy_id = request.POST.get('next_fy_id')
                if not next_fy_id:
                    messages.error(request, 'กรุณาเลือกปีงบประมาณถัดไปสำหรับยกยอด')
                elif fy.is_closed or fy.year_end_status == 'posted':
                    carried = (
                        f' — ยกยอดไปปี {fy.next_fiscal_year.year_label} แล้ว'
                        if fy.next_fiscal_year_id else ''
                    )
                    messages.info(
                        request,
                        f'ปีงบประมาณ {fy.year_label} ปิดบัญชีไปแล้ว{carried} ไม่ต้องอนุมัติซ้ำ',
                    )
                elif fy.year_end_status not in ('open', 'pending_approval'):
                    messages.error(request, 'ปีงบประมาณนี้ไม่พร้อมสำหรับอนุมัติปิดบัญชี')
                else:
                    next_fy = get_object_or_404(FiscalYear, pk=next_fy_id, tenant=tenant)
                    try:
                        result = post_year_end_close(tenant, fy, next_fy, request.user)
                        request.session['fiscal_year_id'] = next_fy.id
                        profit = result['net_profit']
                        profit_label = f'กำไรสุทธิ {profit:,.2f}' if profit >= 0 else f'ขาดทุนสุทธิ {abs(profit):,.2f}'
                        messages.success(
                            request,
                            f'ปิดบัญชีปี {fy.year_label} สำเร็จ — {profit_label} บาท '
                            f'ถูกยกเข้าบัญชีกำไรสะสม และยกยอดไปปี {next_fy.year_label} แล้ว'
                        )
                    except Exception as exc:
                        messages.error(request, f'อนุมัติปิดบัญชีไม่สำเร็จ: {exc}')
        elif action == 'close_month':
            fy = get_object_or_404(FiscalYear, pk=request.POST.get('fy_id'), tenant=tenant)
            if fy.is_closed or fy.year_end_status == 'posted':
                messages.error(request, 'ปีงบประมาณนี้ปิดบัญชีแล้ว ไม่ต้องปิดงบเดือนเพิ่ม')
            else:
                try:
                    year_i = int(request.POST.get('year'))
                    month_i = int(request.POST.get('month'))
                    if not (1 <= month_i <= 12):
                        raise ValueError('เดือนไม่ถูกต้อง')
                    # month must overlap FY
                    from calendar import monthrange
                    month_start = date(year_i, month_i, 1)
                    month_end = date(year_i, month_i, monthrange(year_i, month_i)[1])
                    if month_end < fy.start_date or month_start > fy.end_date:
                        raise ValueError('เดือนนี้อยู่นอกช่วงปีงบประมาณ')
                    note = (request.POST.get('note') or '').strip()[:255]
                    obj, created = FiscalMonthClose.objects.get_or_create(
                        tenant=tenant,
                        year=year_i,
                        month=month_i,
                        defaults={
                            'fiscal_year': fy,
                            'note': note,
                            'closed_by': request.user if request.user.is_authenticated else None,
                        },
                    )
                    if not created:
                        messages.warning(request, f'เดือน {obj.period_label} ถูกปิดงบไว้แล้ว')
                    else:
                        messages.success(
                            request,
                            f'ปิดงบเดือน {obj.period_label} แล้ว — '
                            f'ห้ามเพิ่ม / แก้ไข / Reverse Entry ในเดือนนี้จนกว่า Tenant Admin จะเปิดงบ',
                        )
                except (TypeError, ValueError) as exc:
                    messages.error(request, f'ปิดงบเดือนไม่สำเร็จ: {exc}')
        elif action == 'reopen_month':
            if not is_admin:
                messages.error(request, 'เฉพาะ Tenant Admin เท่านั้นที่เปิดงบเดือนได้')
            else:
                try:
                    year_i = int(request.POST.get('year'))
                    month_i = int(request.POST.get('month'))
                    deleted, _ = FiscalMonthClose.objects.filter(
                        tenant=tenant, year=year_i, month=month_i,
                    ).delete()
                    if deleted:
                        thai_months = (
                            '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
                            'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
                        )
                        messages.success(
                            request,
                            f'เปิดงบเดือน {thai_months[month_i]} {year_i + 543} แล้ว สามารถบันทึกรายการได้ตามปกติ',
                        )
                    else:
                        messages.warning(request, 'ไม่พบการปิดงบเดือนนี้')
                except (TypeError, ValueError) as exc:
                    messages.error(request, f'เปิดงบเดือนไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:fiscal_years')

    fiscal_years = list(
        FiscalYear.objects.filter(tenant=tenant)
        .select_related('next_fiscal_year')
        .order_by('-start_date')
    )
    year_end_previews = {}
    year_end_preview_json = {}
    for fy in fiscal_years:
        if fy.is_closed or fy.year_end_status == 'posted':
            continue
        try:
            preview = prepare_year_end_close(tenant, fy)
            year_end_previews[fy.id] = preview
            year_end_preview_json[str(fy.id)] = {
                'net_profit': str(preview['net_profit']),
                'revenue_total': str(preview['revenue_total']),
                'cogs_total': str(preview['cogs_total']),
                'expense_total': str(preview['expense_total']),
                'retained_earnings_code': preview['retained_earnings_code'],
                'closing_lines': [
                    {
                        'code': row['code'],
                        'name': row['name'],
                        'debit': str(row['debit']),
                        'credit': str(row['credit']),
                        'note': row['note'],
                    }
                    for row in preview['closing_lines']
                ],
                'carry_rows': [
                    {
                        'code': row['code'],
                        'name': row['name'],
                        'ending_balance': str(row['ending_balance']),
                    }
                    for row in preview['carry_rows'][:30]
                ],
                'carry_count': len(preview['carry_rows']),
                'error': '',
            }
        except Exception as exc:
            year_end_previews[fy.id] = {'error': str(exc), 'can_close': False}
            year_end_preview_json[str(fy.id)] = {'error': str(exc)}

    from .services import iter_fiscal_year_months
    thai_months = (
        '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
        'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
    )
    closed_months = {
        (c.year, c.month): c
        for c in FiscalMonthClose.objects.filter(tenant=tenant).select_related('closed_by', 'fiscal_year')
    }
    closed_month_keys = set(closed_months.keys())
    year_end_checklists = {}
    year_end_checklist_json = {}
    for fy in fiscal_years:
        if fy.is_closed or fy.year_end_status == 'posted':
            continue
        checklist = build_year_end_checklist(
            tenant, fy, all_fiscal_years=fiscal_years, closed_months=closed_month_keys,
        )
        year_end_checklists[fy.id] = checklist
        year_end_checklist_json[str(fy.id)] = checklist
    month_close_sections = []
    for fy in fiscal_years:
        if fy.is_closed or fy.year_end_status == 'posted':
            continue
        rows = []
        for year_i, month_i, month_start, month_end in iter_fiscal_year_months(fy):
            close_obj = closed_months.get((year_i, month_i))
            posted_count = Journal.objects.filter(
                tenant=tenant, is_posted=True,
                jdate__gte=month_start, jdate__lte=month_end,
            ).count()
            rows.append({
                'year': year_i,
                'month': month_i,
                'label': f'{thai_months[month_i]} {year_i + 543}',
                'start': month_start,
                'end': month_end,
                'is_closed': close_obj is not None,
                'closed_at': getattr(close_obj, 'closed_at', None),
                'closed_by': getattr(close_obj, 'closed_by', None),
                'note': getattr(close_obj, 'note', '') if close_obj else '',
                'posted_count': posted_count,
            })
        if rows:
            month_close_sections.append({'fiscal_year': fy, 'months': rows})

    return render(request, 'accounting/fiscal_years.html', {
        'section': 'fiscal_years',
        'fiscal_years': fiscal_years,
        'is_tenant_admin': is_admin,
        'year_end_previews': year_end_previews,
        'year_end_preview_json': year_end_preview_json,
        'year_end_checklists': year_end_checklists,
        'year_end_checklist_json': year_end_checklist_json,
        'open_next_years': [fy for fy in fiscal_years if not fy.is_closed and fy.year_end_status != 'posted'],
        'month_close_sections': month_close_sections,
        'thb': thb,
    })


def select_fiscal_year_view(request, fy_id):
    fy = get_object_or_404(FiscalYear, pk=fy_id, tenant=request.tenant)
    request.session['fiscal_year_id'] = fy.id
    messages.success(request, f'เปลี่ยนเป็นปีงบประมาณ {fy.year_label} แล้ว')
    return redirect(request.META.get('HTTP_REFERER', '/'))


def payroll_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    ssf_rate = get_tenant_social_security_rate(tenant)
    ssf_max = get_tenant_social_security_max(tenant)
    
    if request.method == 'POST' and request.POST.get('action') == 'add_employee':
        dist_raw = request.POST.get('commute_distance_km', '').strip()
        v_age_raw = request.POST.get('vehicle_age', '').strip()
        emp_no = (request.POST.get('emp_no') or '').strip()
        if not emp_no:
            emp_no = next_no('WK-', Employee, 'emp_no', tenant)
        if Employee.objects.filter(tenant=tenant, emp_no=emp_no).exists():
            messages.error(request, f'รหัสพนักงาน {emp_no} มีอยู่แล้วในระบบ')
            return _payroll_redirect(request)
        Employee.objects.create(
            tenant=tenant,
            emp_no=emp_no,
            name=request.POST.get('name'),
            position=request.POST.get('position'),
            department=request.POST.get('department', ''),
            employment_type=request.POST.get('employment_type', 'monthly'),
            salary=Decimal(request.POST.get('salary')),
            tax_id=request.POST.get('tax_id', ''),
            bank_name=request.POST.get('bank_name', ''),
            bank_account=request.POST.get('bank_account', ''),
            start_date=request.POST.get('start_date'),
            address=request.POST.get('address', ''),
            phone=request.POST.get('phone', ''),
            commute_type=request.POST.get('commute_type', ''),
            vehicle_brand=request.POST.get('vehicle_brand', ''),
            vehicle_age=int(v_age_raw) if v_age_raw else None,
            fuel_type=request.POST.get('fuel_type', ''),
            commute_distance_km=Decimal(dist_raw) if dist_raw else None,
            annual_allowance=Decimal(request.POST.get('annual_allowance') or '60000'),
            deduct_social_security=request.POST.get('deduct_social_security') == 'on',
        )
        messages.success(request, 'เพิ่มพนักงานเรียบร้อยแล้ว')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'edit_employee':
        try:
            employee = get_object_or_404(Employee, pk=request.POST.get('employee_id'), tenant=tenant)
            dist_raw = request.POST.get('commute_distance_km', '').strip()
            v_age_raw = request.POST.get('vehicle_age', '').strip()
            new_emp_no = (request.POST.get('emp_no') or '').strip()
            if Employee.objects.filter(tenant=tenant, emp_no=new_emp_no).exclude(pk=employee.pk).exists():
                messages.error(request, f'รหัสพนักงาน {new_emp_no} มีอยู่แล้วในระบบ')
                return _payroll_redirect(request)
            employee.emp_no = new_emp_no
            employee.name = request.POST.get('name')
            employee.position = request.POST.get('position')
            employee.department = request.POST.get('department', '')
            employee.employment_type = request.POST.get('employment_type', 'monthly')
            employee.salary = Decimal(request.POST.get('salary'))
            employee.tax_id = request.POST.get('tax_id', '')
            employee.bank_name = request.POST.get('bank_name', '')
            employee.bank_account = request.POST.get('bank_account', '')
            employee.start_date = request.POST.get('start_date')
            employee.address = request.POST.get('address', '')
            employee.phone = request.POST.get('phone', '')
            employee.commute_type = request.POST.get('commute_type', '')
            employee.vehicle_brand = request.POST.get('vehicle_brand', '')
            employee.vehicle_age = int(v_age_raw) if v_age_raw else None
            employee.fuel_type = request.POST.get('fuel_type', '')
            employee.commute_distance_km = Decimal(dist_raw) if dist_raw else None
            employee.annual_allowance = Decimal(request.POST.get('annual_allowance') or '60000')
            employee.deduct_social_security = request.POST.get('deduct_social_security') == 'on'
            employee.save()
            messages.success(request, 'แก้ไขพนักงานเรียบร้อยแล้ว')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'delete_employee':
        try:
            employee = get_object_or_404(Employee, pk=request.POST.get('employee_id'), tenant=tenant)
            employee_name = employee.name
            employee.delete()
            messages.success(request, f'ลบพนักงาน {employee_name} สำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'calculate_salary':
        try:
            period = get_object_or_404(PayrollPeriod, pk=request.POST.get('period_id'), tenant=tenant)
            emp_ids = request.POST.getlist('emp_ids')
            if emp_ids:
                selected_employees = Employee.objects.filter(tenant=tenant, id__in=emp_ids, is_active=True)
            else:
                selected_employees = Employee.objects.filter(tenant=tenant, employment_type='monthly', is_active=True)
            count = 0
            for emp in selected_employees:
                wht = calc_monthly_wht(emp.salary, emp.annual_allowance)
                ssf = calc_employee_social_security(emp, emp.salary, tenant)
                PayrollPayment.objects.create(
                    tenant=tenant,
                    period=period,
                    employee=emp,
                    payment_type='salary',
                    amount=emp.salary,
                    days_worked=0,
                    withholding_tax=wht,
                    social_security_deduction=ssf,
                    note=f'เงินเดือน {period.month}/{period.year}'
                )
                count += 1
            period.status = 'calculated'
            period.save(update_fields=['status'])
            messages.success(request, f'คิดเงินเดือนสำหรับ {count} พนักงานสำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'edit_payment':
        try:
            pay = get_object_or_404(PayrollPayment, pk=request.POST.get('payment_id'), tenant=tenant)
            pay.amount = Decimal(request.POST.get('amount'))
            pay.days_worked = int(request.POST.get('days_worked') or 0)
            pay.note = request.POST.get('note', '')
            wht_raw = request.POST.get('withholding_tax', '').strip()
            ssf_raw = request.POST.get('social_security_deduction', '').strip()
            pay.withholding_tax = Decimal(wht_raw) if wht_raw else calc_monthly_wht(pay.amount, pay.employee.annual_allowance)
            if ssf_raw:
                pay.social_security_deduction = Decimal(ssf_raw)
            else:
                pay.social_security_deduction = calc_employee_social_security(pay.employee, pay.amount, tenant)
            pay.save(update_fields=['amount', 'days_worked', 'note', 'withholding_tax', 'social_security_deduction'])
            messages.success(request, 'แก้ไขรายการสำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'delete_payment':
        try:
            pay = get_object_or_404(PayrollPayment, pk=request.POST.get('payment_id'), tenant=tenant)
            pay.delete()
            messages.success(request, 'ลบรายการสำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'calculate_wage':
        try:
            period = get_object_or_404(PayrollPeriod, pk=request.POST.get('period_id'), tenant=tenant)
            daily_employees = Employee.objects.filter(tenant=tenant, employment_type='daily', is_active=True)
            count = 0
            for emp in daily_employees:
                days = int(request.POST.get(f'days_{emp.id}', 0) or 0)
                if days > 0:
                    amount = emp.salary * days
                    wht = calc_monthly_wht(amount, emp.annual_allowance)
                    ssf = calc_employee_social_security(emp, amount, tenant)
                    PayrollPayment.objects.create(
                        tenant=tenant,
                        period=period,
                        employee=emp,
                        payment_type='wage',
                        amount=amount,
                        days_worked=days,
                        withholding_tax=wht,
                        social_security_deduction=ssf,
                        note=f'ค่าแรง {days} วัน - {period.month}/{period.year}'
                    )
                    count += 1
            if count > 0:
                period.status = 'calculated'
                period.save(update_fields=['status'])
            messages.success(request, f'คิดค่าแรงสำหรับ {count} พนักงานสำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'pay_payroll':
        try:
            payroll_payment = get_object_or_404(PayrollPayment, pk=request.POST.get('payroll_payment_id'), tenant=tenant)
            pay_date = _parse_date_input(request.POST.get('pay_date'))
            desc = _post_payroll_payment_journal(
                tenant,
                payroll_payment,
                pay_date=pay_date,
                cash_account_code=request.POST.get('cash_account_code'),
                expense_account_code=request.POST.get('expense_account_code'),
                job_order_id=request.POST.get('job_order_id'),
            )
            messages.success(request, f'บันทึกการจ่าย {desc} สำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payroll_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'create_period':
        PayrollPeriod.objects.create(
            tenant=tenant,
            month=int(request.POST.get('month')),
            year=int(request.POST.get('year')),
            status='draft',
        )
        messages.success(request, 'สร้างรอบจ่ายเงินเดือนเรียบร้อยแล้ว')
        return _payroll_redirect(request)
    
    from django.db.models import Sum as _Sum
    filter_params = _list_date_filter_params(request)
    request.session['payroll_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    employees = Employee.objects.filter(tenant=tenant).order_by('emp_no')
    periods = PayrollPeriod.objects.filter(tenant=tenant).order_by('-year', '-month')
    payments_qs = PayrollPayment.objects.filter(tenant=tenant).select_related('period', 'employee')
    if filter_params['filter_start']:
        payments_qs = payments_qs.filter(calculation_date__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        payments_qs = payments_qs.filter(calculation_date__lte=filter_params['filter_end'])
    payments = list(payments_qs.order_by('-calculation_date')[:500])
    for payment in payments:
        amount, wht, ssf, net_pay = _payroll_payment_amounts(payment, tenant)
        payment.ssf_amount = ssf
        payment.net_pay = net_pay
        payment.wht_amount = wht
    total_wht_qs = PayrollPayment.objects.filter(tenant=tenant, is_paid=False)
    if filter_params['filter_start']:
        total_wht_qs = total_wht_qs.filter(calculation_date__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        total_wht_qs = total_wht_qs.filter(calculation_date__lte=filter_params['filter_end'])
    total_wht = total_wht_qs.aggregate(t=_Sum('withholding_tax'))['t'] or Decimal('0')

    cash_only_accounts, bank_deposit_accounts = _cash_bank_account_groups(tenant)
    cash_accounts = _get_cash_bank_accounts(tenant)
    payroll_expense_accounts = list(_get_postable_accounts(tenant, 'expense', 'cogs'))
    default_salary_expense = _default_payroll_expense_account(tenant, 'salary')
    default_wage_expense = _default_payroll_expense_account(tenant, 'wage')
    wht_account_code = _resolve_wht_payable_account(tenant)
    ssf_account_code = _resolve_ssf_payable_account(tenant)
    account_name_map = {
        acc.code: acc.name
        for acc in Account.objects.filter(tenant=tenant, is_active=True).only('code', 'name')
    }
    from .cost_accounting import get_open_job_orders

    context = {
        'section': 'payroll',
        'employees': employees,
        'periods': periods,
        'payments': payments,
        'total_wht': total_wht,
        'thb': thb,
        'social_security_rate': ssf_rate,
        'social_security_max': ssf_max,
        'today': date.today(),
        'next_employee_no': next_no('WK-', Employee, 'emp_no', tenant),
        'cash_accounts': cash_accounts,
        'cash_only_accounts': cash_only_accounts,
        'bank_deposit_accounts': bank_deposit_accounts,
        'payroll_expense_accounts': payroll_expense_accounts,
        'open_job_orders': get_open_job_orders(tenant),
        'default_salary_expense': default_salary_expense,
        'default_wage_expense': default_wage_expense,
        'wht_payable_code': wht_account_code or '',
        'ssf_payable_code': ssf_account_code or '',
        'payroll_account_names_json': json.dumps(account_name_map, ensure_ascii=False),
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    }
    return render(request, 'accounting/payroll.html', context)


def _contact_edit_payload(contact):
    """JSON-safe contact fields for the edit modal."""
    return {
        'id': contact.id,
        'code': contact.code or '',
        'name': contact.name or '',
        'contact_name': getattr(contact, 'contact_name', None) or '',
        'tax_id': contact.tax_id or '',
        'phone': contact.phone or '',
        'address': contact.address or '',
        'credit_days': contact.credit_days if contact.credit_days is not None else 30,
        'email': getattr(contact, 'email', None) or '',
        'line_id': getattr(contact, 'line_id', None) or '',
        'branch_code': (getattr(contact, 'branch_code', None) or '').strip(),
        'bank_name': getattr(contact, 'bank_name', None) or '',
        'bank_account_name': getattr(contact, 'bank_account_name', None) or '',
        'bank_account_number': getattr(contact, 'bank_account_number', None) or '',
        'bank_account_type': getattr(contact, 'bank_account_type', None) or '',
    }


def contacts_view(request):
    """List all customers and suppliers for the tenant."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    def _back():
        from django.urls import reverse
        base = reverse('accounting:contacts')
        return redirect(request.META.get('HTTP_REFERER') or f'/{request.tenant.slug}{base}')
    if request.method == 'GET':
        customers = list(Customer.objects.filter(tenant=tenant).order_by('name'))
        suppliers = list(Supplier.objects.filter(tenant=tenant).order_by('name'))
        return render(request, 'accounting/contacts.html', {
            'section': 'contacts',
            'customers': customers,
            'suppliers': suppliers,
            'contacts_edit_json': {
                'customer': {str(c.id): _contact_edit_payload(c) for c in customers},
                'supplier': {str(s.id): _contact_edit_payload(s) for s in suppliers},
            },
        })
    action = request.POST.get('action', 'create_contact')
    contact_type = request.POST.get('contact_type', 'customer')

    if action == 'import_contacts':
        uploaded_file = request.FILES.get('contact_file')
        if not uploaded_file:
            messages.error(request, 'กรุณาเลือกไฟล์ Excel สำหรับนำเข้า')
            return _back()
        try:
            summary = import_contacts_from_excel(uploaded_file, tenant)
            messages.success(
                request,
                f'นำเข้าเรียบร้อย: เพิ่ม {summary["created"]} รายการ, '
                f'อัปเดต {summary["updated"]} รายการ, ข้าม {summary["skipped"]} รายการ'
            )
            if summary['errors']:
                messages.warning(request, ' / '.join(summary['errors'][:5]))
        except Exception as exc:
            messages.error(request, f'นำเข้าไฟล์ไม่สำเร็จ: {exc}')
        return _back()

    if action == 'delete_contact':
        model = Supplier if contact_type == 'supplier' else Customer
        contact = get_object_or_404(model, pk=request.POST.get('contact_id'), tenant=tenant)
        contact_name = contact.name
        try:
            contact.delete()
            messages.success(request, f'ลบ "{contact_name}" เรียบร้อยแล้ว')
        except ProtectedError:
            messages.error(request, f'ไม่สามารถลบ "{contact_name}" ได้ เพราะมีเอกสารหรือรายการที่ใช้งานอยู่')
        return _back()

    if action == 'bulk_delete_contacts':
        model = Supplier if contact_type == 'supplier' else Customer
        selected_ids = request.POST.getlist('contact_ids')
        if not selected_ids:
            messages.warning(request, 'กรุณาเลือกรายการที่ต้องการลบ')
            return _back()
        contacts = list(model.objects.filter(tenant=tenant, id__in=selected_ids))
        if not contacts:
            messages.warning(request, 'ไม่พบรายการที่เลือก')
            return _back()

        deleted_count = 0
        blocked_names = []
        for contact in contacts:
            try:
                contact.delete()
                deleted_count += 1
            except ProtectedError:
                blocked_names.append(contact.name)

        if deleted_count:
            messages.success(request, f'ลบข้อมูลสำเร็จ {deleted_count} รายการ')
        if blocked_names:
            blocked_preview = ', '.join(blocked_names[:5])
            if len(blocked_names) > 5:
                blocked_preview += ' ...'
            messages.error(
                request,
                f'ไม่สามารถลบบางรายการได้เพราะมีเอกสารอ้างอิง: {blocked_preview}'
            )
        return _back()

    name = request.POST.get('name', '').strip()
    if not name:
        messages.error(request, 'กรุณาระบุชื่อ')
        return _back()
    tax_id = request.POST.get('tax_id', '')
    address = request.POST.get('address', '')
    phone = request.POST.get('phone', '')
    credit_days = int(request.POST.get('credit_days') or 30)
    contact_name = (request.POST.get('contact_name') or '').strip()
    email = (request.POST.get('email') or '').strip()
    line_id = (request.POST.get('line_id') or '').strip()
    bank_name = (request.POST.get('bank_name') or '').strip()
    bank_account_name = (request.POST.get('bank_account_name') or '').strip()
    bank_account_number = (request.POST.get('bank_account_number') or '').strip()
    bank_account_type = _normalize_contact_bank_account_type(request.POST.get('bank_account_type'))
    from .tax_compliance import resolve_contact_branch_code
    branch_code = resolve_contact_branch_code(
        request.POST.get('branch_kind', ''),
        request.POST.get('branch_code', ''),
    )
    contact_fields = {
        'name': name,
        'tax_id': tax_id,
        'address': address,
        'contact_name': contact_name,
        'phone': phone,
        'credit_days': credit_days,
        'email': email,
        'line_id': line_id,
        'bank_name': bank_name,
        'bank_account_name': bank_account_name,
        'bank_account_number': bank_account_number,
        'bank_account_type': bank_account_type,
        'branch_code': branch_code,
    }

    if action == 'edit_contact':
        original_type = (request.POST.get('original_contact_type') or contact_type or 'customer').strip()
        if original_type not in ('customer', 'supplier'):
            original_type = 'customer'
        new_type = contact_type if contact_type in ('customer', 'supplier') else original_type
        source_model = Supplier if original_type == 'supplier' else Customer
        contact = get_object_or_404(source_model, pk=request.POST.get('contact_id'), tenant=tenant)

        if new_type == original_type:
            for field, value in contact_fields.items():
                setattr(contact, field, value)
            contact.save(update_fields=list(contact_fields.keys()))
            messages.success(request, f'แก้ไข "{name}" เรียบร้อยแล้ว')
        else:
            ok, msg = _convert_contact_type(tenant, contact, original_type, new_type, contact_fields)
            if ok:
                messages.success(request, msg)
            else:
                messages.error(request, msg)
    elif contact_type == 'supplier':
        code = _next_contact_code(Supplier, tenant, 'S')
        Supplier.objects.create(tenant=tenant, code=code, **contact_fields)
        messages.success(request, f'เพิ่มผู้จำหน่าย "{name}" เรียบร้อยแล้ว')
    else:
        code = _next_contact_code(Customer, tenant, 'C')
        Customer.objects.create(tenant=tenant, code=code, **contact_fields)
        messages.success(request, f'เพิ่มลูกค้า "{name}" เรียบร้อยแล้ว')
    return _back()


def _convert_contact_type(tenant, source, original_type, new_type, contact_fields):
    """
    Move/copy a contact from customer↔supplier.
    Deletes the source when possible; keeps both if source is still referenced.
    """
    target_model = Supplier if new_type == 'supplier' else Customer
    prefix = 'S' if new_type == 'supplier' else 'C'
    from_label = 'คู่ค้า' if original_type == 'supplier' else 'ลูกค้า'
    to_label = 'คู่ค้า' if new_type == 'supplier' else 'ลูกค้า'

    # Always assign a fresh target-side code (C###↔S###), never reuse the old number.
    old_code = (getattr(source, 'code', '') or '').strip()
    new_code = _next_contact_code(target_model, tenant, prefix)

    with transaction.atomic():
        target_model.objects.create(tenant=tenant, code=new_code, **contact_fields)
        try:
            source.delete()
            return True, (
                f'เปลี่ยน "{contact_fields["name"]}" จาก{from_label}เป็น{to_label}เรียบร้อยแล้ว '
                f'(รหัส {old_code or "-"} → {new_code})'
            )
        except ProtectedError:
            return True, (
                f'สร้างรายการ{to_label} "{contact_fields["name"]}" (รหัส {new_code}) แล้ว '
                f'แต่ยังคงรายการ{from_label}เดิม ({old_code or "-"}) ไว้ เพราะมีเอกสารหรือรายการที่อ้างอิงอยู่'
            )


CONTACT_EXPORT_HEADERS = [
    'code', 'name', 'contact_name', 'tax_id', 'branch_code', 'phone', 'email', 'line_id', 'address', 'credit_days',
    'bank_name', 'bank_account_name', 'bank_account_number', 'bank_account_type',
]
CONTACT_IMPORT_HEADERS = {
    'code': ['code', 'รหัส', 'รหัสลูกค้า', 'รหัสคู่ค้า', 'รหัสผู้จำหน่าย'],
    'name': ['name', 'ชื่อ', 'ชื่อลูกค้า', 'ชื่อคู่ค้า', 'ชื่อผู้จำหน่าย', 'บริษัท'],
    'contact_name': ['contact_name', 'contact name', 'contact', 'ชื่อผู้ติดต่อ', 'ผู้ติดต่อ'],
    'tax_id': ['tax_id', 'tax id', 'เลขภาษี', 'เลขผู้เสียภาษี', 'เลขประจำตัวผู้เสียภาษี'],
    'branch_code': ['branch_code', 'branch', 'สาขา', 'รหัสสาขา'],
    'phone': ['phone', 'โทรศัพท์', 'เบอร์โทร', 'เบอร์โทรศัพท์'],
    'email': ['email', 'e-mail', 'อีเมล', 'อีเมล์'],
    'line_id': ['line_id', 'line id', 'line', 'ไลน์'],
    'address': ['address', 'ที่อยู่'],
    'credit_days': ['credit_days', 'credit days', 'เครดิต', 'เครดิตวัน', 'เครดิต (วัน)'],
    'bank_name': ['bank_name', 'bank', 'ธนาคาร'],
    'bank_account_name': ['bank_account_name', 'account name', 'account_name', 'ชื่อบัญชี'],
    'bank_account_number': ['bank_account_number', 'account number', 'account_number', 'เลขบัญชี', 'หมายเลขบัญชี'],
    'bank_account_type': ['bank_account_type', 'account type', 'account_type', 'ประเภทบัญชี'],
}


def _normalize_contact_bank_account_type(value):
    raw = (value or '').strip().lower()
    if raw in {'saving', 'savings', 'ออมทรัพย์'}:
        return 'saving'
    if raw in {'current', 'checking', 'กระแสรายวัน', 'กระแส'}:
        return 'current'
    return ''


def _contact_import_column_map(headers):
    normalized_headers = [normalize_import_header(header) for header in headers]
    column_map = {}
    for field, aliases in CONTACT_IMPORT_HEADERS.items():
        normalized_aliases = {normalize_import_header(alias) for alias in aliases}
        for index, header in enumerate(normalized_headers):
            if header in normalized_aliases:
                column_map[field] = index
                break
    return column_map


def _next_contact_code(model, tenant, prefix):
    """Next C### / S### after the highest existing numeric suffix for this model."""
    max_n = 0
    for code in model.objects.filter(tenant=tenant, code__startswith=prefix).values_list('code', flat=True):
        suffix = (code or '')[len(prefix):]
        if suffix.isdigit():
            max_n = max(max_n, int(suffix))
    n = max_n + 1
    width = 3 if n < 1000 else len(str(n))
    while True:
        code = f'{prefix}{n:0{width}d}'
        if not model.objects.filter(tenant=tenant, code=code).exists():
            return code
        n += 1
        if n > 99999:
            return f'{prefix}{model.objects.filter(tenant=tenant).count() + 1:03d}'


def _contact_cell(row, column_map, field, default=''):
    if field not in column_map or len(row) <= column_map[field]:
        return default
    return clean_import_cell(row[column_map[field]])


def _contact_credit_days(value, row_number):
    cleaned = clean_import_cell(value)
    if not cleaned:
        return 30
    try:
        return max(int(float(cleaned.replace(',', ''))), 0)
    except Exception as exc:
        raise ValueError(f'แถว {row_number}: เครดิต (วัน) ไม่ถูกต้อง') from exc


def export_contacts_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Customers'
    supplier_ws = wb.create_sheet('Suppliers')

    def write_sheet(sheet, contacts):
        sheet.append(CONTACT_EXPORT_HEADERS)
        for contact in contacts:
            sheet.append([
                contact.code,
                contact.name,
                contact.contact_name,
                contact.tax_id,
                contact.branch_code,
                contact.phone,
                contact.email,
                contact.line_id,
                contact.address,
                contact.credit_days,
                contact.bank_name,
                contact.bank_account_name,
                contact.bank_account_number,
                contact.bank_account_type,
            ])
        for cell in sheet[1]:
            cell.fill = PatternFill('solid', fgColor='17385D')
            cell.font = Font(color='FFFFFF', bold=True)
        for column_cells in sheet.columns:
            sheet.column_dimensions[column_cells[0].column_letter].width = min(
                max(len(str(cell.value or '')) for cell in column_cells) + 3,
                42,
            )

    write_sheet(ws, Customer.objects.filter(tenant=request.tenant).order_by('code'))
    write_sheet(supplier_ws, Supplier.objects.filter(tenant=request.tenant).order_by('code'))

    customer_count = Customer.objects.filter(tenant=request.tenant).count()
    supplier_count = Supplier.objects.filter(tenant=request.tenant).count()
    try:
        from .security_monitor import note_pii_export
        note_pii_export(
            request=request,
            tenant=request.tenant,
            user=request.user,
            record_count=customer_count + supplier_count,
            source='contacts_excel_export',
            detail={'customers': customer_count, 'suppliers': supplier_count},
        )
        log_activity(
            tenant=request.tenant,
            user=request.user,
            category=CAT_USER,
            action='data.export_contacts',
            summary=f'ส่งออกรายชื่อติดต่อ {customer_count + supplier_count} รายการ',
            detail=f'customers={customer_count}; suppliers={supplier_count}',
            request=request,
            write_tax_audit=False,
        )
    except Exception:
        pass

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return file_response(
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        f'contacts_{request.tenant.slug}.xlsx',
    )


def import_contacts_from_excel(uploaded_file, tenant):
    filename = (getattr(uploaded_file, 'name', '') or '').lower()
    if not filename.endswith('.xlsx'):
        raise ValueError('รองรับเฉพาะไฟล์ .xlsx')

    import openpyxl

    if hasattr(uploaded_file, 'seek'):
        uploaded_file.seek(0)
    wb = openpyxl.load_workbook(uploaded_file, data_only=True)

    sheet_configs = [
        ('customer', Customer, 'C', ('customers', 'customer', 'ลูกค้า')),
        ('supplier', Supplier, 'S', ('suppliers', 'supplier', 'คู่ค้า', 'ซัพพลายเออร์', 'ผู้จำหน่าย')),
    ]
    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors = []

    with transaction.atomic():
        for contact_type, model, prefix, sheet_aliases in sheet_configs:
            sheets = [
                ws for ws in wb.worksheets
                if normalize_import_header(ws.title) in {normalize_import_header(alias) for alias in sheet_aliases}
            ]
            if not sheets and len(wb.worksheets) == 1 and contact_type == 'customer':
                sheets = [wb.active]
            if not sheets:
                continue

            for ws in sheets:
                rows = list(ws.iter_rows(values_only=True))
                if not rows:
                    continue
                column_map = _contact_import_column_map(rows[0])
                if 'name' not in column_map:
                    skipped_count += max(len(rows) - 1, 0)
                    errors.append(f'ชีต {ws.title}: ต้องมีคอลัมน์ name หรือ ชื่อ')
                    continue

                for row_number, row in enumerate(rows[1:], start=2):
                    code = _contact_cell(row, column_map, 'code')
                    name = _contact_cell(row, column_map, 'name')
                    if not code and not name:
                        continue
                    if not name:
                        skipped_count += 1
                        errors.append(f'ชีต {ws.title} แถว {row_number}: ต้องมีชื่อ')
                        continue

                    try:
                        credit_days = _contact_credit_days(_contact_cell(row, column_map, 'credit_days'), row_number)
                    except ValueError as exc:
                        skipped_count += 1
                        errors.append(str(exc))
                        continue

                    if not code:
                        code = _next_contact_code(model, tenant, prefix)

                    defaults = {
                        'name': name,
                        'contact_name': _contact_cell(row, column_map, 'contact_name'),
                        'tax_id': _contact_cell(row, column_map, 'tax_id'),
                        'branch_code': _contact_cell(row, column_map, 'branch_code') or '00000',
                        'phone': _contact_cell(row, column_map, 'phone'),
                        'email': _contact_cell(row, column_map, 'email'),
                        'line_id': _contact_cell(row, column_map, 'line_id'),
                        'address': _contact_cell(row, column_map, 'address'),
                        'credit_days': credit_days,
                        'bank_name': _contact_cell(row, column_map, 'bank_name'),
                        'bank_account_name': _contact_cell(row, column_map, 'bank_account_name'),
                        'bank_account_number': _contact_cell(row, column_map, 'bank_account_number'),
                        'bank_account_type': _normalize_contact_bank_account_type(
                            _contact_cell(row, column_map, 'bank_account_type')
                        ),
                    }
                    _, created = model.objects.update_or_create(
                        tenant=tenant,
                        code=code,
                        defaults=defaults,
                    )
                    if created:
                        created_count += 1
                    else:
                        updated_count += 1

    return {'created': created_count, 'updated': updated_count, 'skipped': skipped_count, 'errors': errors}


def quotations_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    if request.method == 'POST' and request.POST.get('action') == 'create_quotation':
        customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'), tenant=tenant)
        qdate = request.POST.get('qdate')
        valid_until = request.POST.get('valid_until') or None
        use_vat = request.POST.get('use_vat') == 'on'
        from .tax_compliance import resolve_document_use_vat
        use_vat = resolve_document_use_vat(tenant, use_vat)
        vat_type = request.POST.get('vat_type', 'exclusive')
        discount_type = request.POST.get('discount_type', 'amount') or 'amount'
        if discount_type not in ('amount', 'percent'):
            discount_type = 'amount'
        discount_input = Decimal(request.POST.get('discount') or '0')
        payment_terms = (request.POST.get('payment_terms') or '').strip()
        project_name = (request.POST.get('project_name') or '').strip()
        reference_doc = (request.POST.get('reference_doc') or '').strip()
        note = request.POST.get('note', '')
        salesperson = None
        salesperson_id = request.POST.get('salesperson_id') or ''
        if salesperson_id:
            salesperson = get_object_or_404(Employee, pk=salesperson_id, tenant=tenant)
        product_ids = request.POST.getlist('product_id')
        line_nos = request.POST.getlist('line_no')
        descriptions = request.POST.getlist('item_description')
        qtys = request.POST.getlist('qty')
        prices = request.POST.getlist('unit_price')
        units = request.POST.getlist('unit')
        subtotal = Decimal('0.00')
        item_rows = []
        for pid, line_no, desc, qty, price, unit in zip(product_ids, line_nos, descriptions, qtys, prices, units):
            qty_v = Decimal(qty or '0')
            price_v = Decimal(price or '0')
            amount = qty_v * price_v
            product = None
            if pid:
                try:
                    product = Product.objects.get(pk=pid, tenant=tenant)
                    if not desc:
                        desc = product.name
                except Product.DoesNotExist:
                    pass
            unit_val = (unit or '').strip()
            if not unit_val and product:
                unit_val = product.unit or ''
            line_no_val = (line_no or '').strip()
            if not desc.strip() and not product and qty_v == 0 and price_v == 0 and not line_no_val:
                continue
            subtotal += amount
            item_rows.append((product, line_no_val, desc, qty_v, price_v, amount, unit_val))
        if discount_type == 'percent':
            discount_percent = discount_input
            discount = (subtotal * discount_percent / Decimal('100')).quantize(Decimal('0.01'))
        else:
            discount_percent = Decimal('0.00')
            discount = discount_input
        if discount < 0:
            discount = Decimal('0.00')
        if discount > subtotal:
            discount = subtotal
        if use_vat and vat_type == 'inclusive':
            offered_price = subtotal - discount
            vat = (offered_price * vat_rate / (1 + vat_rate)).quantize(Decimal('0.01'))
            total = offered_price
        elif use_vat:
            subtotal_after_discount = subtotal - discount
            vat = (subtotal_after_discount * vat_rate).quantize(Decimal('0.01'))
            total = subtotal_after_discount + vat
        else:
            vat = Decimal('0.00')
            total = subtotal - discount
        numbering_mode = get_numbering_mode(tenant, 'quotation')
        try:
            quot_no = resolve_doc_no(
                'QT', Quotation, 'quot_no', tenant,
                mode=numbering_mode,
                manual_value=request.POST.get('quot_no', ''),
            )
        except ValueError as exc:
            messages.error(request, str(exc))
            return _quotations_redirect(request)
        quot = Quotation.objects.create(
            tenant=tenant,
            quot_no=quot_no,
            qdate=qdate, valid_until=valid_until,
            customer=customer, subtotal=subtotal,
            discount=discount, discount_type=discount_type, discount_percent=discount_percent,
            vat=vat, total=total,
            project_name=project_name, reference_doc=reference_doc,
            payment_terms=payment_terms, salesperson=salesperson,
            note=note, status='draft', vat_type=vat_type,
        )
        for product, line_no_val, desc, qty_v, price_v, amount, unit_val in item_rows:
            if qty_v > 0 or desc or line_no_val:
                QuotationItem.objects.create(
                    quotation=quot, product=product, line_no=line_no_val, description=desc,
                    unit=unit_val, qty=qty_v, unit_price=price_v, amount=amount,
                )
        messages.success(request, f'สร้างใบเสนอราคา {quot.quot_no} เรียบร้อยแล้ว')
        return _quotations_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'update_status':
        quot_id = (request.POST.get('quot_id') or '').strip()
        if not quot_id.isdigit():
            messages.error(request, 'ไม่พบใบเสนอราคาที่ต้องการอัปเดต กรุณาลองใหม่อีกครั้ง')
            return _quotations_redirect(request)
        quot = get_object_or_404(Quotation, pk=quot_id, tenant=tenant)
        new_status = (request.POST.get('status') or '').strip()
        if new_status not in dict(Quotation.STATUS_CHOICES):
            messages.error(request, 'สถานะไม่ถูกต้อง')
            return _quotations_redirect(request)
        quot.status = new_status
        quot.save(update_fields=['status'])
        messages.success(request, f'อัปเดตสถานะ {quot.quot_no} เป็น "{quot.get_status_display()}" แล้ว')
        return _quotations_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'delete_quotation':
        quot_id = (request.POST.get('quot_id') or '').strip()
        if not quot_id.isdigit():
            messages.error(request, 'ไม่พบใบเสนอราคาที่ต้องการลบ กรุณาเปิดเมนูลบอีกครั้ง')
            return _quotations_redirect(request)
        quot = get_object_or_404(Quotation, pk=quot_id, tenant=tenant)
        quot_no = quot.quot_no
        try:
            quot.delete()
        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception('quotation delete failed: tenant=%s quotation_id=%s', tenant.pk, quot_id)
            messages.error(request, f'ลบใบเสนอราคา {quot_no} ไม่สำเร็จ: {exc}')
            return _quotations_redirect(request)
        messages.success(request, f'ลบใบเสนอราคา {quot_no} เรียบร้อยแล้ว')
        return _quotations_redirect(request)
    quot_prefill = None
    quot_prefill_items = []
    duplicate_from = (request.GET.get('duplicate_from') or '').strip()
    if duplicate_from.isdigit():
        source = Quotation.objects.filter(tenant=tenant, pk=int(duplicate_from)).prefetch_related('items').first()
        if source:
            discount_type = source.discount_type or 'amount'
            # Form "ส่วนลด" shows % value when type is percent, else baht amount
            discount_input = (
                source.discount_percent if discount_type == 'percent' else source.discount
            )
            quot_prefill = {
                'source_no': source.quot_no,
                'customer_id': source.customer_id,
                'qdate': date.today().strftime('%Y-%m-%d'),
                'valid_until': source.valid_until.strftime('%Y-%m-%d') if source.valid_until else '',
                'discount': discount_input or Decimal('0.00'),
                'discount_type': discount_type,
                'use_vat': bool((source.vat or Decimal('0')) > 0),
                'vat_type': source.vat_type or 'exclusive',
                'project_name': source.project_name or '',
                'reference_doc': source.reference_doc or '',
                'salesperson_id': source.salesperson_id or '',
                'payment_terms': source.payment_terms or '',
                'note': source.note or '',
            }
            for item in source.items.all().order_by('id'):
                quot_prefill_items.append({
                    'line_no': item.line_no or '',
                    'product_id': item.product_id or '',
                    'description': item.description or '',
                    'qty': item.qty,
                    'unit': item.unit or '',
                    'unit_price': item.unit_price,
                })

    filter_params = _list_date_filter_params(request)
    request.session['quotations_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    quotation_qs = Quotation.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        quotation_qs = quotation_qs.filter(qdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        quotation_qs = quotation_qs.filter(qdate__lte=filter_params['filter_end'])
    quotations = quotation_qs.select_related('customer', 'salesperson').prefetch_related('items').order_by('-id')
    return render(request, 'accounting/quotations.html', {
        'section': 'quotations',
        'quotations': quotations,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'employees': Employee.objects.filter(tenant=tenant, is_active=True).order_by('name'),
        'today': date.today(),
        'line_count': range(3),
        'quot_prefill': quot_prefill,
        'quot_prefill_items': quot_prefill_items,
        'quotation_numbering_mode': get_numbering_mode(tenant, 'quotation'),
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    })


def edit_quotation_view(request, quot_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    quot = get_object_or_404(Quotation.objects.select_related('customer', 'salesperson').prefetch_related('items__product'), pk=quot_id, tenant=tenant)
    if request.method == 'POST':
        customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'), tenant=tenant)
        qdate = request.POST.get('qdate')
        valid_until = request.POST.get('valid_until') or None
        use_vat = request.POST.get('use_vat') == 'on'
        from .tax_compliance import resolve_document_use_vat
        use_vat = resolve_document_use_vat(tenant, use_vat)
        vat_type = request.POST.get('vat_type', 'exclusive')
        discount_type = request.POST.get('discount_type', 'amount') or 'amount'
        if discount_type not in ('amount', 'percent'):
            discount_type = 'amount'
        discount_input = Decimal(request.POST.get('discount') or '0')
        payment_terms = (request.POST.get('payment_terms') or '').strip()
        project_name = (request.POST.get('project_name') or '').strip()
        reference_doc = (request.POST.get('reference_doc') or '').strip()
        note = request.POST.get('note', '')
        salesperson = None
        salesperson_id = request.POST.get('salesperson_id') or ''
        if salesperson_id:
            salesperson = get_object_or_404(Employee, pk=salesperson_id, tenant=tenant)
        product_ids = request.POST.getlist('product_id')
        line_nos = request.POST.getlist('line_no')
        descriptions = request.POST.getlist('item_description')
        qtys = request.POST.getlist('qty')
        prices = request.POST.getlist('unit_price')
        units = request.POST.getlist('unit')
        subtotal = Decimal('0.00')
        item_rows = []
        for pid, line_no, desc, qty, price, unit in zip(product_ids, line_nos, descriptions, qtys, prices, units):
            qty_v = Decimal(qty or '0')
            price_v = Decimal(price or '0')
            amount = qty_v * price_v
            product = None
            if pid:
                try:
                    product = Product.objects.get(pk=pid, tenant=tenant)
                    if not desc:
                        desc = product.name
                except Product.DoesNotExist:
                    pass
            unit_val = (unit or '').strip()
            if not unit_val and product:
                unit_val = product.unit or ''
            line_no_val = (line_no or '').strip()
            if not desc.strip() and not product and qty_v == 0 and price_v == 0 and not line_no_val:
                continue
            subtotal += amount
            item_rows.append((product, line_no_val, desc, qty_v, price_v, amount, unit_val))
        if discount_type == 'percent':
            discount_percent = discount_input
            discount = (subtotal * discount_percent / Decimal('100')).quantize(Decimal('0.01'))
        else:
            discount_percent = Decimal('0.00')
            discount = discount_input
        if discount < 0:
            discount = Decimal('0.00')
        if discount > subtotal:
            discount = subtotal
        if use_vat and vat_type == 'inclusive':
            offered_price = subtotal - discount
            vat = (offered_price * vat_rate / (1 + vat_rate)).quantize(Decimal('0.01'))
            total = offered_price
        elif use_vat:
            subtotal_after_discount = subtotal - discount
            vat = (subtotal_after_discount * vat_rate).quantize(Decimal('0.01'))
            total = subtotal_after_discount + vat
        else:
            vat = Decimal('0.00')
            total = subtotal - discount
        quot.customer = customer
        quot.qdate = qdate
        quot.valid_until = valid_until
        quot.subtotal = subtotal
        quot.discount = discount
        quot.discount_type = discount_type
        quot.discount_percent = discount_percent
        quot.vat = vat
        quot.total = total
        quot.project_name = project_name
        quot.reference_doc = reference_doc
        quot.payment_terms = payment_terms
        quot.salesperson = salesperson
        quot.note = note
        quot.vat_type = vat_type
        quot.status = request.POST.get('status', quot.status)
        quot.save()
        quot.items.all().delete()
        for product, line_no_val, desc, qty_v, price_v, amount, unit_val in item_rows:
            if qty_v > 0 or desc or line_no_val:
                QuotationItem.objects.create(
                    quotation=quot, product=product, line_no=line_no_val, description=desc,
                    unit=unit_val, qty=qty_v, unit_price=price_v, amount=amount,
                )
        messages.success(request, f'แก้ไขใบเสนอราคา {quot.quot_no} เรียบร้อยแล้ว')
        return _quotations_redirect(request)
    return render(request, 'accounting/quotation_edit.html', {
        'section': 'quotations',
        'quot': quot,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'employees': Employee.objects.filter(tenant=tenant, is_active=True).order_by('name'),
        'today': date.today(),
    })


def duplicate_quotation_view(request, quot_id):
    """Open create-quotation form prefilled from an existing quotation (not saved yet)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    orig = get_object_or_404(Quotation, pk=quot_id, tenant=tenant)
    messages.info(
        request,
        f'เปิดฟอร์มสร้างใบเสนอราคาใหม่ โดยดึงข้อมูลจาก {orig.quot_no} — '
        f'ยังไม่บันทึกจนกว่าจะกดบันทึก (ระบบจะออกเลขที่ใหม่)',
    )
    return _quotations_redirect(request, {'duplicate_from': orig.id})


def duplicate_purchase_order_view(request, purchase_id):
    """Open purchase order form prefilled from an existing document (unsaved)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    orig = get_object_or_404(Purchase, pk=purchase_id, tenant=tenant)
    messages.info(request, f'โหลดข้อมูลจาก {orig.pur_no} แล้ว — ตรวจสอบและกดบันทึกเพื่อสร้าง PO ใหม่')
    return tenant_redirect_with_query(
        request,
        'accounting:purchase_orders',
        query_params={'duplicate_from': orig.id},
    )


def convert_quotation_to_invoice_view(request, quot_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    quotation = get_object_or_404(Quotation.objects.prefetch_related('items__product'), pk=quot_id, tenant=tenant)

    try:
        with transaction.atomic():
            from .warehouse_stock import ensure_default_warehouse
            sale_wh = ensure_default_warehouse(tenant)
            invoice = Invoice.objects.create(
                tenant=tenant,
                inv_no=next_no('INV', Invoice, 'inv_no', tenant),
                delivery_note_no=next_no('DN', Invoice, 'delivery_note_no', tenant),
                idate=date.today(),
                due_date=date.today(),
                customer=quotation.customer,
                warehouse=sale_wh,
                subtotal=quotation.subtotal,
                discount=quotation.discount,
                discount_type=quotation.discount_type or 'amount',
                discount_percent=quotation.discount_percent or Decimal('0.00'),
                vat=quotation.vat,
                total=quotation.total,
                project_name=quotation.project_name or '',
                reference_doc=quotation.reference_doc or '',
                salesperson=quotation.salesperson,
                note=f'แปลงจากใบเสนอราคา {quotation.quot_no}. {quotation.note}' if quotation.note else f'แปลงจากใบเสนอราคา {quotation.quot_no}',
                status='issued',
            )

            for item in quotation.items.all():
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
                if item.product and item.product.product_type == 'product' and (item.qty or 0) > 0:
                    _stock_out(
                        tenant, item.product, item.qty, date.today(),
                        cost=item.product.cost or Decimal('0.00'),
                        ref_type='sale', ref_id=invoice.inv_no,
                        warehouse=sale_wh,
                        note=f'ขายจากคลัง {sale_wh.code}',
                    )

            revenue_amount = (invoice.subtotal or Decimal('0.00')) - (invoice.discount or Decimal('0.00'))
            lines = _build_sales_journal_lines(tenant, invoice, revenue_amount)
            journal = post_journal(
                date.today(),
                f'ขาย: {quotation.customer.name} | {invoice.inv_no}',
                lines,
                'invoice',
                invoice.inv_no,
                tenant=tenant,
            )
            invoice.journal = journal
            invoice.save(update_fields=['journal'])

            cogs_total = sum(
                (item.product.cost or Decimal('0.00')) * item.qty
                for item in quotation.items.all()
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

            quotation.status = 'accepted'
            quotation.save(update_fields=['status'])
            try:
                from .audit_trail import snapshot_invoice
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='quotation.convert',
                    obj=invoice,
                    object_type='Invoice',
                    after_data=snapshot_invoice(invoice),
                    request=request,
                    summary=f'แปลงใบเสนอราคา {quotation.quot_no} → ใบกำกับ {invoice.inv_no}',
                )
            except Exception:
                pass
    except ValueError as exc:
        messages.error(request, str(exc))
        return _quotations_redirect(request)

    messages.success(request, f'แปลงใบเสนอราคา {quotation.quot_no} → ใบกำกับภาษี {invoice.inv_no} สำเร็จ')
    return tenant_redirect(request, 'accounting:sales_history')


def quotation_print_view(request, quot_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    quot = get_object_or_404(
        Quotation.objects.select_related('customer', 'salesperson').prefetch_related('items__product'),
        pk=quot_id, tenant=tenant,
    )
    items = list(quot.items.select_related('product').order_by('id'))
    show_amounts = any((item.unit_price or Decimal('0')) > 0 for item in items) or (quot.total or Decimal('0')) > 0
    show_qty_col = any((item.qty or Decimal('0')) > 0 for item in items)
    show_unit_col = any(
        bool((item.unit or '').strip())
        or (show_amounts and item.product_id and getattr(item.product, 'unit', ''))
        for item in items
    )
    company_settings = get_company_setting_safe(tenant)
    return render(request, 'accounting/quotation_print.html', {
        'quot': quot,
        'items': items,
        'show_amounts': show_amounts,
        'show_qty_col': show_qty_col,
        'show_unit_col': show_unit_col,
        'thb': thb,
        'company_settings': company_settings,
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
    })


def _payroll_periods_in_date_range(tenant, start, end):
    """Return PayrollPeriod ids whose month/year falls within [start, end]."""
    period_ids = []
    for period in PayrollPeriod.objects.filter(tenant=tenant).only('id', 'month', 'year'):
        try:
            period_day = date(period.year, period.month, 1)
        except ValueError:
            continue
        if start <= period_day <= end:
            period_ids.append(period.id)
    return period_ids


def _delete_tenant_payroll(tenant, *, period_ids=None, calculation_date_range=None):
    """
    Delete payroll payments/records/periods for a tenant.
    If period_ids / calculation_date_range are given, only matching rows are removed.
    """
    payment_filter = Q(tenant=tenant) | Q(period__tenant=tenant)
    record_filter = Q(tenant=tenant) | Q(period__tenant=tenant)
    period_qs = PayrollPeriod.objects.filter(tenant=tenant)

    if period_ids is not None and calculation_date_range is not None:
        payment_qs = PayrollPayment.objects.filter(payment_filter).filter(
            Q(period_id__in=period_ids) | Q(calculation_date__range=calculation_date_range)
        )
        record_qs = PayrollRecord.objects.filter(record_filter, period_id__in=period_ids)
        period_qs = period_qs.filter(id__in=period_ids)
    elif period_ids is not None:
        payment_qs = PayrollPayment.objects.filter(payment_filter, period_id__in=period_ids)
        record_qs = PayrollRecord.objects.filter(record_filter, period_id__in=period_ids)
        period_qs = period_qs.filter(id__in=period_ids)
    elif calculation_date_range is not None:
        payment_qs = PayrollPayment.objects.filter(payment_filter, calculation_date__range=calculation_date_range)
        record_qs = PayrollRecord.objects.none()
        period_qs = PayrollPeriod.objects.none()
    else:
        payment_qs = PayrollPayment.objects.filter(payment_filter)
        record_qs = PayrollRecord.objects.filter(record_filter)

    deleted = {
        'รายการคำนวณเงินเดือน': payment_qs.delete()[0],
        'รายการเงินเดือน': record_qs.delete()[0],
        'รอบเงินเดือน': period_qs.delete()[0],
    }
    return deleted


def _reset_tenant_transactions(tenant):
    """Delete all transactional documents for a tenant (keep master data)."""
    from .models import (
        JobCost, JobOrder, JobOrderEmployee, JournalAttachment, JournalLine,
        OnlineOrder, OnlineOrderItem, OverheadAllocationLine, OverheadAllocationRun,
        StockBalance,
    )

    deleted_counts = {}

    def _del(label, queryset):
        deleted_counts[label] = queryset.delete()[0]

    # Children that PROTECT parents must go first
    _del('การใช้มัดจำลูกค้า', CustomerDepositApplication.objects.filter(deposit__tenant=tenant))
    _del('มัดจำลูกค้า', CustomerDeposit.objects.filter(tenant=tenant))
    _del(
        'การใช้มัดจำคู่ค้า',
        VendorDepositApplication.objects.filter(Q(deposit__tenant=tenant) | Q(purchase__tenant=tenant)),
    )
    _del('มัดจำคู่ค้า', VendorDeposit.objects.filter(tenant=tenant))
    _del('หนังสือรับรองหัก ณ ที่จ่าย', WithholdingTaxCertificate.objects.filter(tenant=tenant))
    _del('รายการออเดอร์ออนไลน์', OnlineOrderItem.objects.filter(order__tenant=tenant))
    _del('ออเดอร์ออนไลน์', OnlineOrder.objects.filter(tenant=tenant))
    _del('ใบเสร็จรับเงิน', Receipt.objects.filter(tenant=tenant))
    _del('รายการจ่ายชำระ', Payment.objects.filter(tenant=tenant))
    _del('เครดิต/เดบิตโน้ต', CreditDebitNote.objects.filter(tenant=tenant))
    _del('ใบกำกับภาษี/ขาย', Invoice.objects.filter(tenant=tenant))
    # รายการสั่งซื้อ / ใบสั่งจ้าง (doc_kind=purchase|hire) — ลบ item ก่อน แล้วค่อยหัวเอกสาร
    Payment.objects.filter(tenant=tenant, purchase__isnull=False).update(purchase=None)
    _del('รายการในใบสั่งซื้อ', PurchaseItem.objects.filter(purchase__tenant=tenant))
    _del('รายการสั่งซื้อ / ใบสั่งจ้าง', Purchase.objects.filter(tenant=tenant))
    _del('ใบเสนอราคา', Quotation.objects.filter(tenant=tenant))
    _del('ค่าไฟฟ้า', ElectricityBill.objects.filter(tenant=tenant))
    deleted_counts.update(_delete_tenant_payroll(tenant))
    _del('ต้นทุนงาน', JobCost.objects.filter(tenant=tenant))
    _del('พนักงานในใบสั่งงาน', JobOrderEmployee.objects.filter(tenant=tenant))
    _del('ใบสั่งงาน', JobOrder.objects.filter(tenant=tenant))
    _del('รายการจัดสรรโสหุ้ย', OverheadAllocationLine.objects.filter(run__tenant=tenant))
    _del('รอบจัดสรรโสหุ้ย', OverheadAllocationRun.objects.filter(tenant=tenant))
    _del('รายการสต็อก', StockMove.objects.filter(tenant=tenant))
    _del('ยอดคงเหลือคลัง', StockBalance.objects.filter(tenant=tenant))
    _del('รายการตัดค่าเสื่อม', DepreciationRunLine.objects.filter(run__tenant=tenant))
    _del('รอบตัดค่าเสื่อม', DepreciationRun.objects.filter(tenant=tenant))
    _del('ทะเบียนสินทรัพย์', FixedAsset.objects.filter(tenant=tenant))
    _del('งบประมาณ', Budget.objects.filter(tenant=tenant))
    _del('ไฟล์แนบสมุดรายวัน', JournalAttachment.objects.filter(journal__tenant=tenant))
    _del('รายการสมุดรายวัน', JournalLine.objects.filter(journal__tenant=tenant))
    _del('สมุดรายวัน', Journal.objects.filter(tenant=tenant))

    Account.objects.filter(tenant=tenant).update(opening_balance=Decimal('0.00'))
    Product.objects.filter(tenant=tenant).update(qty=Decimal('0.00'))
    return deleted_counts


@transaction.atomic
def clear_transactions_view(request, fy_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not request.user.is_superuser:
        return HttpResponse('Forbidden — superuser only', status=403)
    if request.method != 'POST':
        return tenant_redirect(request, 'accounting:fiscal_years')
    tenant = request.tenant
    fy = get_object_or_404(FiscalYear, pk=fy_id, tenant=tenant)
    confirm_text = request.POST.get('confirm', '').strip()
    if confirm_text != fy.year_label:
        messages.error(request, f'ยืนยันไม่ถูกต้อง — กรุณาพิมพ์ "{fy.year_label}" ให้ตรงกัน')
        return tenant_redirect(request, 'accounting:fiscal_years')
    start, end = fy.start_date, fy.end_date
    # Delete in safe order to respect FK constraints
    CustomerDepositApplication.objects.filter(deposit__tenant=tenant, adate__range=(start, end)).delete()
    CustomerDeposit.objects.filter(tenant=tenant, ddate__range=(start, end)).delete()
    VendorDepositApplication.objects.filter(deposit__tenant=tenant, adate__range=(start, end)).delete()
    VendorDeposit.objects.filter(tenant=tenant, ddate__range=(start, end)).delete()
    Receipt.objects.filter(tenant=tenant, rdate__range=(start, end)).delete()
    Payment.objects.filter(tenant=tenant, pdate__range=(start, end)).delete()
    WithholdingTaxCertificate.objects.filter(tenant=tenant, certificate_date__range=(start, end)).delete()
    CreditDebitNote.objects.filter(tenant=tenant, ndate__range=(start, end)).delete()
    Quotation.objects.filter(tenant=tenant, qdate__range=(start, end)).delete()
    Invoice.objects.filter(tenant=tenant, idate__range=(start, end)).delete()
    VendorDepositApplication.objects.filter(
        Q(deposit__tenant=tenant, adate__range=(start, end))
        | Q(purchase__tenant=tenant, purchase__pdate__range=(start, end))
    ).delete()
    Payment.objects.filter(tenant=tenant, purchase__pdate__range=(start, end)).update(purchase=None)
    PurchaseItem.objects.filter(purchase__tenant=tenant, purchase__pdate__range=(start, end)).delete()
    Purchase.objects.filter(tenant=tenant, pdate__range=(start, end)).delete()
    period_ids = _payroll_periods_in_date_range(tenant, start, end)
    _delete_tenant_payroll(
        tenant,
        period_ids=period_ids,
        calculation_date_range=(start, end),
    )
    ElectricityBill.objects.filter(tenant=tenant, bill_date__range=(start, end)).delete()
    dep_asset_ids = list(
        FixedAsset.objects.filter(tenant=tenant, purchase_date__range=(start, end))
        .values_list('id', flat=True)
    )
    DepreciationRunLine.objects.filter(asset_id__in=dep_asset_ids).delete()
    FixedAsset.objects.filter(tenant=tenant, purchase_date__range=(start, end)).delete()
    StockMove.objects.filter(tenant=tenant, sdate__range=(start, end)).delete()
    Journal.objects.filter(tenant=tenant, fiscal_year=fy).delete()
    Product.objects.filter(tenant=tenant).update(qty=0)
    messages.success(request, f'✅ ล้างธุรกรรมทั้งหมดของปีงบประมาณ {fy.year_label} เรียบร้อยแล้ว (ยอดสต็อคถูก reset เป็น 0)')
    return tenant_redirect(request, 'accounting:fiscal_years')


@transaction.atomic
def reset_tenant_data_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not request.user.is_superuser:
        return HttpResponse('Forbidden — superuser only', status=403)
    if request.method != 'POST':
        return tenant_redirect(request, 'accounting:fiscal_years')
    tenant = request.tenant
    confirm_text = request.POST.get('confirm', '').strip()
    if confirm_text != tenant.slug:
        messages.error(request, f'ยืนยันไม่ถูกต้อง — กรุณาพิมพ์ "{tenant.slug}" ให้ตรงกัน')
        return tenant_redirect(request, 'accounting:fiscal_years')
    reset_tenant_fresh_data(tenant)
    request.session.pop('fiscal_year_id', None)
    messages.success(
        request,
        f'✅ รีเซ็ตข้อมูล Tenant "{tenant.name}" เรียบร้อยแล้ว — ผังบัญชีเริ่มต้นถูกโหลดใหม่ กรุณาสร้างปีงบประมาณใหม่',
    )
    return tenant_redirect(request, 'accounting:fiscal_years')


def electricity_bill_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'repost_journal':
            bill = get_object_or_404(ElectricityBill, pk=request.POST.get('bill_id'), tenant=tenant)
            try:
                _repost_electricity_journal(tenant, bill)
                messages.success(request, f'Reset ลงบัญชี {bill.bill_no} สำเร็จ')
            except ValueError as exc:
                messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:electricity_bills')
        if action == 'delete':
            bill_id = request.POST.get('bill_id')
            bill = get_object_or_404(ElectricityBill, pk=bill_id, tenant=tenant)
            if bill.journal_id:
                try:
                    _void_journal_with_reverse(tenant, bill.journal, reverse_date=date.today())
                except ValueError as exc:
                    messages.error(request, str(exc))
                    return tenant_redirect(request, 'accounting:electricity_bills')
                bill.journal = None
                bill.save(update_fields=['journal'])
                try:
                    log_activity(
                        tenant=tenant,
                        user=request.user,
                        category=CAT_DOCUMENT,
                        action='journal.reverse',
                        summary=f'ยกเลิกรายการค่าไฟฟ้า {bill.bill_no} (reverse entry — ห้ามลบ journal ตาม RD89)',
                        object_type='ElectricityBill',
                        object_id=str(bill.id),
                        object_label=bill.bill_no,
                        reason='ยกเลิกค่าไฟฟ้า',
                    )
                except Exception:
                    pass
                messages.success(
                    request,
                    f'ยกเลิกการลงบัญชีค่าไฟฟ้า {bill.bill_no} แล้ว (reverse entry) — เก็บเอกสารไว้ตามประกาศฯ 89',
                )
            else:
                bill.delete()
                messages.success(request, 'ลบรายการค่าไฟฟ้าที่ยังไม่ลงบัญชีแล้ว')
            return tenant_redirect(request, 'accounting:electricity_bills')
        if action == 'export_selected_bills_pdf':
            selected_bill_ids = [int(raw_id) for raw_id in request.POST.getlist('selected_bill_ids') if str(raw_id).isdigit()]
            if not selected_bill_ids:
                messages.error(request, 'กรุณาเลือกรายการที่ต้องการพิมพ์')
                return tenant_redirect(request, 'accounting:electricity_bills')
            bills = list(
                ElectricityBill.objects.filter(tenant=tenant, id__in=selected_bill_ids)
                .select_related('journal')
                .prefetch_related('journal__lines__account')
                .order_by('bill_date', 'id')
            )
            if not bills:
                messages.error(request, 'ไม่พบรายการที่เลือก')
                return tenant_redirect(request, 'accounting:electricity_bills')
            codes = {bill.payment_account for bill in bills if bill.payment_account}
            payment_account_names = {
                acc.code: acc.name
                for acc in Account.objects.filter(tenant=tenant, code__in=codes)
            }
            company_setting = get_company_setting_safe(tenant)
            content = export_electricity_bills_pdf(bills, company_setting, payment_account_names)
            if not content:
                messages.error(request, 'ไม่สามารถสร้างไฟล์ PDF ได้')
                return tenant_redirect(request, 'accounting:electricity_bills')
            return file_response(content, 'application/pdf', f'electricity_bills_{date.today().isoformat()}.pdf')
        if action != 'create':
            return tenant_redirect(request, 'accounting:electricity_bills')

        bill_date_raw = request.POST.get('bill_date')
        if not bill_date_raw:
            messages.error(request, 'กรุณาระบุวันที่')
            return tenant_redirect(request, 'accounting:electricity_bills')
        bill_date = date.fromisoformat(bill_date_raw)
        billing_period = request.POST.get('billing_period', '')
        meter_start = request.POST.get('meter_start') or None
        meter_end = request.POST.get('meter_end') or None
        kwh = Decimal(request.POST.get('kwh') or '0')
        peak_demand = Decimal(request.POST.get('peak_demand') or '0')
        energy_charge = Decimal(request.POST.get('energy_charge') or '0')
        service_charge = Decimal(request.POST.get('service_charge') or '0')
        ft_charge = Decimal(request.POST.get('ft_charge') or '0')
        peak_demand_charge = Decimal(request.POST.get('peak_demand_charge') or '0')
        charge_sum = energy_charge + service_charge + ft_charge + peak_demand_charge
        vat_type = request.POST.get('vat_type', 'exclusive')
        if vat_type == 'exclusive':
            subtotal = charge_sum
            vat = (subtotal * vat_rate).quantize(Decimal('0.01'))
            total = subtotal + vat
        elif vat_type == 'inclusive':
            # ยอดที่กรอกเป็นยอดรวม VAT — แยกเป็นยอดก่อน VAT แล้วเก็บส่วนประกอบแบบไม่รวม VAT
            # เพื่อให้ค่าพลังงาน+ค่าบริการ+ค่า Ft+Peak = ยอดก่อน VAT บนรายการ/PDF
            total = charge_sum
            vat = (total * vat_rate / (1 + vat_rate)).quantize(Decimal('0.01'))
            subtotal = total - vat
            if charge_sum:
                factor = subtotal / charge_sum
                energy_charge = (energy_charge * factor).quantize(Decimal('0.01'))
                service_charge = (service_charge * factor).quantize(Decimal('0.01'))
                ft_charge = (ft_charge * factor).quantize(Decimal('0.01'))
                peak_demand_charge = (peak_demand_charge * factor).quantize(Decimal('0.01'))
                rounding_diff = subtotal - (energy_charge + service_charge + ft_charge + peak_demand_charge)
                energy_charge += rounding_diff
            else:
                energy_charge = service_charge = ft_charge = peak_demand_charge = Decimal('0.00')
        else:
            subtotal = charge_sum
            vat = Decimal('0.00')
            total = subtotal
        payment_account = request.POST.get('payment_account', '2101')
        note = request.POST.get('note', '')
        uploaded_bill = request.FILES.get('bill_file')
        if uploaded_bill:
            ok, file_error = _validate_electricity_bill_file(uploaded_bill)
            if not ok:
                messages.error(request, file_error)
                return tenant_redirect(request, 'accounting:electricity_bills')
        bill_no = next_no('ELEC', ElectricityBill, 'bill_no', tenant)
        bill = ElectricityBill.objects.create(
            tenant=tenant,
            bill_no=bill_no,
            bill_date=bill_date,
            billing_period=billing_period,
            meter_start=meter_start,
            meter_end=meter_end,
            kwh=kwh,
            peak_demand=peak_demand,
            energy_charge=energy_charge,
            service_charge=service_charge,
            ft_charge=ft_charge,
            peak_demand_charge=peak_demand_charge,
            subtotal=subtotal,
            vat=vat,
            total=total,
            payment_account=payment_account,
            note=note,
            bill_file=uploaded_bill if uploaded_bill else None,
            bill_file_name=Path(uploaded_bill.name).name if uploaded_bill else '',
            bill_file_content_type=getattr(uploaded_bill, 'content_type', '') if uploaded_bill else '',
        )
        try:
            lines = [('6008', f'ค่าไฟฟ้า {billing_period} ({kwh} kWh)', subtotal, 0)]
            if vat > 0:
                lines.append(('1401', f'VAT ค่าไฟฟ้า {bill_no}', vat, 0))
            lines.append((payment_account, f'ค่าไฟฟ้า {bill_no}', 0, total))
            journal = post_journal(bill_date, f'ค่าไฟฟ้า {billing_period} | {bill_no}', lines, 'electricity', bill_no, tenant=tenant)
            bill.journal = journal
            bill.save(update_fields=['journal'])
        except ValueError as e:
            messages.warning(request, f'บันทึกค่าไฟฟ้าสำเร็จ แต่บันทึกบัญชีไม่ครบ: {e}')
            return tenant_redirect(request, 'accounting:electricity_bills')
        messages.success(request, f'บันทึกค่าไฟฟ้า {bill_no} ({kwh} kWh) สำเร็จ')
        return tenant_redirect(request, 'accounting:electricity_bills')

    bills = list(ElectricityBill.objects.filter(tenant=tenant).order_by('-bill_date', '-id'))
    pay_accounts = Account.objects.filter(tenant=tenant, is_active=True).filter(
        Q(type='liability') | Q(type='asset', code__startswith='11')
    ).order_by('code')
    chart_bills = list(reversed(bills))
    chart_labels = []
    chart_energy = []
    chart_peak_kw = []
    chart_peak_charge = []
    for bill in chart_bills:
        label = (bill.billing_period or '').strip() or bill.bill_date.strftime('%m/%Y')
        chart_labels.append(label)
        chart_energy.append(float(bill.display_energy_charge or 0))
        chart_peak_kw.append(float(bill.peak_demand or 0))
        chart_peak_charge.append(float(bill.display_peak_demand_charge or 0))
    total_kwh = sum((bill.kwh or Decimal('0')) for bill in bills)
    peak_values = [bill.peak_demand or Decimal('0') for bill in bills if (bill.peak_demand or 0) > 0]
    avg_peak_demand = (sum(peak_values) / len(peak_values)) if peak_values else Decimal('0')
    max_peak_demand = max(peak_values) if peak_values else Decimal('0')
    return render(request, 'accounting/electricity_bills.html', {
        'section': 'electricity_bills',
        'bills': bills,
        'pay_accounts': pay_accounts,
        'today': date.today(),
        'thb': thb,
        'vat_rate': vat_rate,
        'vat_rate_percent': (vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        'total_kwh': total_kwh,
        'avg_peak_demand': avg_peak_demand,
        'max_peak_demand': max_peak_demand,
        'chart_labels_json': json.dumps(chart_labels, ensure_ascii=False),
        'chart_energy_json': json.dumps(chart_energy),
        'chart_peak_kw_json': json.dumps(chart_peak_kw),
        'chart_peak_charge_json': json.dumps(chart_peak_charge),
    })


def export_electricity_bill_pdf_view(request, bill_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    bill = get_object_or_404(
        ElectricityBill.objects.select_related('journal').prefetch_related('journal__lines__account'),
        pk=bill_id,
        tenant=tenant,
    )
    journal_lines = list(bill.journal.lines.all()) if bill.journal_id else []
    payment_account_name = ''
    acc = Account.objects.filter(tenant=tenant, code=bill.payment_account).first()
    if acc:
        payment_account_name = acc.name
    company_setting = get_company_setting_safe(tenant)
    content = export_electricity_bill_pdf(bill, company_setting, journal_lines, payment_account_name)
    return file_response(content, 'application/pdf', f'electricity_{bill.bill_no}.pdf')


def dashboard_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return redirect('home')
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    metrics = dashboard_metrics(current_fy, tenant=request.tenant)
    journals_qs = Journal.objects.filter(tenant=request.tenant).order_by('-id')
    if current_fy:
        journals_qs = journals_qs.filter(fiscal_year=current_fy)
    journals = journals_qs[:10]
    invoices = Invoice.objects.filter(tenant=request.tenant).select_related('customer').filter(status='issued').order_by('due_date')[:10]
    context = {
        'section': 'dashboard',
        'metrics': metrics,
        'journals': journals,
        'open_invoices': invoices,
        'thb': thb,
    }
    return render(request, 'accounting/dashboard.html', context)


def dashboard_charts_api(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return JsonResponse({'error': 'no tenant'}, status=404)
    tenant = request.tenant
    today = date.today()
    range_param = request.GET.get('range', 'current_month')

    def sub_months(d, n):
        month = d.month - n
        year = d.year
        while month <= 0:
            month += 12
            year -= 1
        return date(year, month, 1)

    def last_day(d):
        import calendar as cal
        return d.replace(day=cal.monthrange(d.year, d.month)[1])

    if range_param == 'current_month':
        date_from = today.replace(day=1)
        date_to = today
    elif range_param == 'prev_month':
        date_from = sub_months(today, 1)
        date_to = last_day(date_from)
    elif range_param == '2months':
        date_from = sub_months(today, 1)
        date_to = today
    elif range_param == '3months':
        date_from = sub_months(today, 2)
        date_to = today
    elif range_param == '6months':
        date_from = sub_months(today, 5)
        date_to = today
    elif range_param == 'ytd':
        date_from = date(today.year, 1, 1)
        date_to = today
    elif range_param == '1year':
        date_from = sub_months(today, 11)
        date_to = today
    elif range_param == 'prev_year':
        date_from = date(today.year - 1, 1, 1)
        date_to = date(today.year - 1, 12, 31)
    else:
        date_from = today.replace(day=1)
        date_to = today

    def get_buckets(from_d, to_d):
        buckets = []
        y, m = from_d.year, from_d.month
        while (y, m) <= (to_d.year, to_d.month):
            buckets.append((y, m))
            m += 1
            if m > 12:
                m = 1
                y += 1
        return buckets

    buckets = get_buckets(date_from, date_to)
    TH_MONTHS = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.']
    labels = [f"{TH_MONTHS[m-1]} {str(y)[-2:]}" for y, m in buckets]

    def bucket_sum(qs, date_field, amount_field):
        result = {b: 0.0 for b in buckets}
        rows = (qs.filter(**{f'{date_field}__gte': date_from, f'{date_field}__lte': date_to})
                  .annotate(month=TruncMonth(date_field))
                  .values('month')
                  .annotate(total=Sum(amount_field))
                  .order_by('month'))
        for row in rows:
            key = (row['month'].year, row['month'].month)
            if key in result:
                result[key] = float(row['total'] or 0)
        return [result[b] for b in buckets]

    sales = bucket_sum(Invoice.objects.filter(tenant=tenant), 'idate', 'total')
    from .analysis_services import online_invoice_id_set
    online_ids = online_invoice_id_set(tenant)
    online_sales = bucket_sum(
        Invoice.objects.filter(tenant=tenant, pk__in=online_ids),
        'idate',
        'total',
    )
    offline_sales = bucket_sum(
        Invoice.objects.filter(tenant=tenant).exclude(pk__in=online_ids),
        'idate',
        'total',
    )
    online_total = sum(online_sales)
    offline_total = sum(offline_sales)
    cashflow_in = bucket_sum(Receipt.objects.filter(tenant=tenant), 'rdate', 'amount')
    cashflow_out = bucket_sum(Payment.objects.filter(tenant=tenant), 'pdate', 'amount')

    expense_rows = (
        JournalLine.objects
        .filter(journal__tenant=tenant, account__type='expense', journal__is_posted=True,
                journal__jdate__gte=date_from, journal__jdate__lte=date_to)
        .values('account__name')
        .annotate(total=Sum('debit'))
        .order_by('-total')[:10]
    )
    expense_labels = [r['account__name'] for r in expense_rows]
    expense_data = [float(r['total'] or 0) for r in expense_rows]

    return JsonResponse({
        'labels': labels,
        'sales': sales,
        'online_sales': online_sales,
        'offline_sales': offline_sales,
        'online_total': online_total,
        'offline_total': offline_total,
        'cashflow_in': cashflow_in,
        'cashflow_out': cashflow_out,
        'collections': cashflow_in,
        'payments': cashflow_out,
        'expense_labels': expense_labels,
        'expense_data': expense_data,
    })


def ensure_tenant_product_units(tenant):
    """Seed default ProductUnit rows for tenant if none exist; return active units queryset."""
    qs = ProductUnit.objects.filter(tenant=tenant)
    if not qs.exists():
        ProductUnit.objects.bulk_create([
            ProductUnit(tenant=tenant, name=name, sort_order=idx, is_active=True)
            for idx, name in enumerate(DEFAULT_PRODUCT_UNITS)
        ])
        qs = ProductUnit.objects.filter(tenant=tenant)
    return qs.filter(is_active=True).order_by('sort_order', 'name')


def ensure_tenant_warehouses(tenant):
    from .warehouse_stock import ensure_default_warehouse, list_active_warehouses
    ensure_default_warehouse(tenant)
    return Warehouse.objects.filter(tenant=tenant).order_by('sort_order', 'code')


def company_settings_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    form = None
    app_form = None
    migration_required = False
    try:
        ensure_tenant_product_units(tenant)
        ensure_tenant_warehouses(tenant)
        if request.method == 'POST':
            unit_action = request.POST.get('action')
            if unit_action == 'test_platform_smtp':
                if not request.user.is_superuser:
                    return HttpResponseForbidden('เฉพาะ Superuser')
                from .models import AppSetting
                from .mail_notify import get_package_signup_notify_emails, send_platform_smtp_test
                app = AppSetting.get_singleton()
                if 'platform-smtp_host' in request.POST or 'platform-smtp_username' in request.POST:
                    app.smtp_host = (request.POST.get('platform-smtp_host') or app.smtp_host or 'smtp.gmail.com').strip()
                    try:
                        app.smtp_port = int(request.POST.get('platform-smtp_port') or app.smtp_port or 587)
                    except (TypeError, ValueError):
                        app.smtp_port = 587
                    app.smtp_use_tls = request.POST.get('platform-smtp_use_tls') in ('on', 'true', '1', 'True')
                    app.smtp_use_ssl = request.POST.get('platform-smtp_use_ssl') in ('on', 'true', '1', 'True')
                    app.smtp_username = (request.POST.get('platform-smtp_username') or '').strip()
                    app.smtp_from_email = (request.POST.get('platform-smtp_from_email') or '').strip()
                    notify = (request.POST.get('platform-notify_email') or '').strip()
                    if notify:
                        app.notify_email = notify
                    update_fields = [
                        'smtp_host', 'smtp_port', 'smtp_use_tls', 'smtp_use_ssl',
                        'smtp_username', 'smtp_from_email', 'notify_email',
                    ]
                    new_pw = (request.POST.get('platform-smtp_password') or '').strip()
                    if new_pw:
                        app.smtp_password = new_pw
                        update_fields.append('smtp_password')
                    app.save(update_fields=update_fields)
                to_email = (
                    (request.POST.get('platform_smtp_test_to') or '').strip()
                    or (app.notify_email or '').strip()
                    or (request.user.email or '').strip()
                )
                ok, detail = send_platform_smtp_test(to_email=to_email)
                if ok:
                    recipients = ', '.join(get_package_signup_notify_emails()) or '-'
                    messages.success(request, f'{detail} · ผู้รับแจ้งสมัคร: {recipients}')
                else:
                    messages.error(request, detail)
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'test_telegram':
                if not request.user.is_superuser:
                    return HttpResponseForbidden('เฉพาะ Superuser')
                from .models import AppSetting
                from .security_monitor import send_telegram_test
                app = AppSetting.get_singleton()
                form_token = (request.POST.get('platform-security_telegram_bot_token') or '').strip()
                form_chat = (request.POST.get('platform-security_telegram_chat_id') or '').strip()
                update_fields = []
                if form_chat and form_chat != (app.security_telegram_chat_id or ''):
                    app.security_telegram_chat_id = form_chat
                    update_fields.append('security_telegram_chat_id')
                if form_token:
                    app.security_telegram_bot_token = form_token
                    update_fields.append('security_telegram_bot_token')
                if update_fields:
                    app.save(update_fields=update_fields)
                ok, detail = send_telegram_test(
                    bot_token=form_token or '',
                    chat_id=form_chat or (app.security_telegram_chat_id or ''),
                )
                if ok:
                    messages.success(request, detail)
                else:
                    messages.error(request, detail)
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'test_smtp':
                settings_obj = CompanySetting.objects.filter(tenant=tenant).first()
                if not settings_obj:
                    settings_obj = CompanySetting(tenant=tenant)
                # Prefer values currently in the form (so user can test before save).
                host = (request.POST.get('smtp_host') or settings_obj.smtp_host or 'smtp.gmail.com').strip()
                try:
                    port = int(request.POST.get('smtp_port') or settings_obj.smtp_port or 587)
                except (TypeError, ValueError):
                    port = 587
                username = (request.POST.get('smtp_username') or settings_obj.smtp_username or '').strip()
                password = (request.POST.get('smtp_password') or '').strip()
                if not password:
                    password = (settings_obj.smtp_password or '').strip()
                from_email = (request.POST.get('smtp_from_email') or settings_obj.smtp_from_email or '').strip()
                if 'smtp_host' in request.POST or 'smtp_username' in request.POST:
                    use_tls = request.POST.get('smtp_use_tls') in ('on', 'true', '1', 'True')
                    use_ssl = request.POST.get('smtp_use_ssl') in ('on', 'true', '1', 'True')
                else:
                    use_tls = bool(getattr(settings_obj, 'smtp_use_tls', True))
                    use_ssl = bool(getattr(settings_obj, 'smtp_use_ssl', False))

                probe = CompanySetting(
                    tenant=tenant,
                    company_name=settings_obj.company_name or tenant.name,
                    email=settings_obj.email or '',
                    smtp_host=host,
                    smtp_port=port,
                    smtp_use_tls=use_tls and not use_ssl,
                    smtp_use_ssl=use_ssl,
                    smtp_username=username,
                    smtp_password=password,
                    smtp_from_email=from_email,
                )
                to_email = (
                    (request.POST.get('smtp_test_to') or '').strip()
                    or username
                    or (settings_obj.email or '').strip()
                    or (request.user.email or '').strip()
                )
                from .mail_notify import send_company_smtp_test
                ok, detail = send_company_smtp_test(company=probe, to_email=to_email, request=request)
                if ok:
                    messages.success(request, detail)
                else:
                    messages.error(request, detail)
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'add_product_unit':
                unit_name = (request.POST.get('unit_name') or '').strip()
                if not unit_name:
                    messages.error(request, 'กรุณาระบุชื่อหน่วย')
                elif ProductUnit.objects.filter(tenant=tenant, name=unit_name).exists():
                    messages.error(request, f'มีหน่วย "{unit_name}" อยู่แล้ว')
                else:
                    max_order = (
                        ProductUnit.objects.filter(tenant=tenant)
                        .order_by('-sort_order')
                        .values_list('sort_order', flat=True)
                        .first()
                    ) or 0
                    ProductUnit.objects.create(
                        tenant=tenant, name=unit_name, sort_order=max_order + 1, is_active=True,
                    )
                    messages.success(request, f'เพิ่มหน่วย "{unit_name}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'toggle_product_unit':
                unit = get_object_or_404(ProductUnit, pk=request.POST.get('unit_id'), tenant=tenant)
                unit.is_active = not unit.is_active
                unit.save(update_fields=['is_active'])
                messages.success(
                    request,
                    f'{"เปิดใช้" if unit.is_active else "ปิดใช้"}หน่วย "{unit.name}" แล้ว',
                )
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'delete_product_unit':
                unit = get_object_or_404(ProductUnit, pk=request.POST.get('unit_id'), tenant=tenant)
                name = unit.name
                unit.delete()
                messages.success(request, f'ลบหน่วย "{name}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'add_product_category' and _online_feature_flags()['has_ecommerce_category']:
                name = (request.POST.get('category_name') or '').strip()
                name_en = (request.POST.get('category_name_en') or '').strip()
                if not name and not name_en:
                    messages.error(request, 'กรุณาระบุชื่อหมวดสินค้า')
                else:
                    max_order = (
                        EcommerceProductCategory.objects.filter(tenant=tenant)
                        .order_by('-sort_order')
                        .values_list('sort_order', flat=True)
                        .first()
                    ) or 0
                    EcommerceProductCategory.objects.create(
                        tenant=tenant,
                        name=name or name_en,
                        name_en=name_en,
                        sort_order=max_order + 1,
                        is_active=True,
                    )
                    messages.success(request, f'เพิ่มหมวด "{name or name_en}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'save_product_category' and _online_feature_flags()['has_ecommerce_category']:
                category = get_object_or_404(
                    EcommerceProductCategory, pk=request.POST.get('category_id'), tenant=tenant,
                )
                name = (request.POST.get('category_name') or '').strip()
                name_en = (request.POST.get('category_name_en') or '').strip()
                try:
                    sort_order = max(1, int(request.POST.get('sort_order') or category.sort_order))
                except (TypeError, ValueError):
                    sort_order = category.sort_order
                if not name and not name_en:
                    messages.error(request, 'กรุณาระบุชื่อหมวดสินค้า')
                else:
                    category.name = name or name_en
                    category.name_en = name_en
                    category.sort_order = sort_order
                    category.save()
                    messages.success(request, f'บันทึกหมวด "{category.name}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'toggle_product_category' and _online_feature_flags()['has_ecommerce_category']:
                category = get_object_or_404(
                    EcommerceProductCategory, pk=request.POST.get('category_id'), tenant=tenant,
                )
                category.is_active = not category.is_active
                category.save(update_fields=['is_active'])
                messages.success(
                    request,
                    f'{"เปิดใช้" if category.is_active else "ปิดใช้"}หมวด "{category.name}" แล้ว',
                )
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'delete_product_category' and _online_feature_flags()['has_ecommerce_category']:
                category = get_object_or_404(
                    EcommerceProductCategory, pk=request.POST.get('category_id'), tenant=tenant,
                )
                cat_name = category.name
                Product.objects.filter(tenant=tenant, ecommerce_category=category).update(ecommerce_category=None)
                category.delete()
                messages.success(request, f'ลบหมวด "{cat_name}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'add_warehouse':
                code = (request.POST.get('warehouse_code') or '').strip().upper()
                name = (request.POST.get('warehouse_name') or '').strip()
                address = (request.POST.get('warehouse_address') or '').strip()
                make_default = request.POST.get('warehouse_is_default') == 'on'
                if not code or not name:
                    messages.error(request, 'กรุณาระบุรหัสและชื่อคลัง / Location')
                elif Warehouse.objects.filter(tenant=tenant, code=code).exists():
                    messages.error(request, f'มีรหัสคลัง "{code}" อยู่แล้ว')
                else:
                    max_order = (
                        Warehouse.objects.filter(tenant=tenant)
                        .order_by('-sort_order')
                        .values_list('sort_order', flat=True)
                        .first()
                    ) or 0
                    if make_default or not Warehouse.objects.filter(tenant=tenant).exists():
                        Warehouse.objects.filter(tenant=tenant, is_default=True).update(is_default=False)
                        make_default = True
                    Warehouse.objects.create(
                        tenant=tenant,
                        code=code,
                        name=name,
                        address=address,
                        is_default=make_default,
                        is_active=True,
                        sort_order=max_order + 1,
                    )
                    messages.success(request, f'เพิ่มคลัง / Location "{code} — {name}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'toggle_warehouse':
                warehouse = get_object_or_404(Warehouse, pk=request.POST.get('warehouse_id'), tenant=tenant)
                if warehouse.is_default and warehouse.is_active:
                    messages.error(request, 'ไม่สามารถปิดคลังหลักได้ — ตั้งคลังอื่นเป็นหลักก่อน')
                else:
                    warehouse.is_active = not warehouse.is_active
                    warehouse.save(update_fields=['is_active'])
                    messages.success(
                        request,
                        f'{"เปิดใช้" if warehouse.is_active else "ปิดใช้"}คลัง "{warehouse.code}" แล้ว',
                    )
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'set_default_warehouse':
                warehouse = get_object_or_404(Warehouse, pk=request.POST.get('warehouse_id'), tenant=tenant)
                Warehouse.objects.filter(tenant=tenant, is_default=True).update(is_default=False)
                warehouse.is_default = True
                warehouse.is_active = True
                warehouse.save(update_fields=['is_default', 'is_active'])
                messages.success(request, f'ตั้ง "{warehouse.code}" เป็นคลังหลักแล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
            if unit_action == 'delete_warehouse':
                warehouse = get_object_or_404(Warehouse, pk=request.POST.get('warehouse_id'), tenant=tenant)
                if warehouse.is_default:
                    messages.error(request, 'ไม่สามารถลบคลังหลักได้')
                elif warehouse.stock_balances.filter(qty__gt=0).exists():
                    messages.error(request, 'ไม่สามารถลบคลังที่มีสต็อกคงเหลือได้ — ย้ายสินค้าออกก่อน')
                else:
                    code = warehouse.code
                    warehouse.stock_balances.all().delete()
                    warehouse.delete()
                    messages.success(request, f'ลบคลัง "{code}" แล้ว')
                return tenant_redirect(request, 'accounting:company_settings')
        settings_obj = CompanySetting.objects.filter(tenant=tenant).first()
        if not settings_obj:
            settings_obj = CompanySetting.objects.filter(tenant__isnull=True).first()
            if settings_obj:
                settings_obj.tenant = tenant
                if hasattr(settings_obj, 'business_type') and settings_obj.business_type is None:
                    settings_obj.business_type = ''
                settings_obj.save()
            else:
                create_kwargs = {'tenant': tenant}
                if any(f.name == 'business_type' for f in CompanySetting._meta.fields):
                    create_kwargs['business_type'] = ''
                settings_obj = CompanySetting.objects.create(**create_kwargs)
        form = CompanySettingForm(request.POST or None, request.FILES or None, instance=settings_obj)
        from .permissions import get_tenant_package_features
        from .services import is_tenant_admin_user
        if not is_tenant_admin_user(request.user, tenant):
            form.fields.pop('date_display_format', None)
        if 'virtual_journals' not in get_tenant_package_features(tenant):
            form.fields.pop('virtual_journal_enabled', None)
        if request.user.is_superuser:
            from .models import AppSetting
            app_form = AppSettingForm(
                request.POST or None,
                request.FILES or None,
                instance=AppSetting.get_singleton(),
                prefix='platform',
            )
        if request.method == 'POST':
            forms_valid = form.is_valid()
            if app_form is not None:
                forms_valid = forms_valid and app_form.is_valid()
            if forms_valid:
                try:
                    form.save()
                    if app_form is not None:
                        app_form.save()
                except Exception as exc:
                    import logging
                    logging.getLogger(__name__).exception('company_settings save failed')
                    messages.error(request, f'บันทึกไม่สำเร็จ: {exc}')
                else:
                    messages.success(request, 'บันทึกตั้งค่าแล้ว')
                    return tenant_redirect(request, 'accounting:company_settings')
            messages.error(request, 'บันทึกไม่สำเร็จ กรุณาตรวจสอบข้อมูลที่กรอก')
            if form.errors:
                for field, errs in form.errors.items():
                    label = form.fields[field].label if field in form.fields else field
                    messages.error(request, f'{label}: {", ".join(str(e) for e in errs)}')
            if app_form is not None and app_form.errors:
                for field, errs in app_form.errors.items():
                    label = app_form.fields[field].label if field in app_form.fields else field
                    messages.error(request, f'{label}: {", ".join(str(e) for e in errs)}')
    except ProgrammingError:
        migration_required = True
    from accounting.ai_icons import ai_advisor_icon_options
    flags = _online_feature_flags()
    product_categories = []
    if flags['has_ecommerce_category']:
        product_categories = EcommerceProductCategory.objects.filter(tenant=tenant).order_by('sort_order', 'name')
    context = {
        'section': 'company_settings',
        'form': form,
        'app_form': app_form,
        'migration_required': migration_required,
        'product_units': ProductUnit.objects.filter(tenant=tenant).order_by('sort_order', 'name'),
        'product_categories': product_categories,
        'has_ecommerce_category': flags['has_ecommerce_category'],
        'warehouses': Warehouse.objects.filter(tenant=tenant).order_by('sort_order', 'code'),
        'ai_advisor_icon_options': ai_advisor_icon_options(),
    }
    return render(request, 'accounting/company_settings.html', context)


def chart_change_balance_blockers(tenant):
    blockers = []
    accounts = Account.objects.filter(tenant=tenant).order_by('code')
    for account in accounts:
        totals = JournalLine.objects.filter(
            account=account, journal__tenant=tenant, journal__is_posted=True,
        ).aggregate(
            debit=Sum('debit'),
            credit=Sum('credit'),
        )
        debit = totals['debit'] or Decimal('0.00')
        credit = totals['credit'] or Decimal('0.00')
        line_balance = debit - credit if account.normal == 'debit' else credit - debit
        balance = (account.opening_balance or Decimal('0.00')) + line_balance
        if balance != Decimal('0.00'):
            blockers.append({
                'code': account.code,
                'name': account.name,
                'balance': balance,
            })
    return blockers


def _resolve_balance_adjustment_counter(tenant, exclude_code=''):
    """Offset account for balance-adjustment journals.

    The previous handler always posted against 3100, which is not in the default
    Thai chart (3001/3002) and caused a 500 when the code was missing.
    """
    exclude_code = (exclude_code or '').strip()
    parent_codes = set(
        Account.objects.filter(tenant=tenant, is_active=True)
        .exclude(parent='')
        .values_list('parent', flat=True)
    )

    def _usable(code):
        if not code or code == exclude_code:
            return False
        exists = Account.objects.filter(tenant=tenant, code=code, is_active=True).exists()
        return exists and code not in parent_codes

    try:
        from .services import resolve_account_code
        code = resolve_account_code(
            tenant,
            preferred_codes=['3002', '3100', '3003', '3001'],
            keywords=['กำไรสะสม', 'retained earnings'],
            account_types=['equity'],
        )
        if _usable(code):
            return code
    except ValueError:
        pass
    other = _get_postable_accounts(tenant, 'equity').exclude(code=exclude_code).first()
    if other:
        return other.code
    raise ValueError(
        'ไม่พบบัญชีคู่ปรับยอด (กำไรสะสม / ส่วนของผู้ถือหุ้น) — กรุณาเพิ่มในผังบัญชีก่อน'
    )


def accounts_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if request.method == 'POST' and request.POST.get('action') == 'sync_coa_to_ai':
        from .coa_ai_sync import push_tenant_coa_to_ai

        try:
            result = push_tenant_coa_to_ai(request.tenant)
            upserted = result.get('response', {}).get('upserted') or result.get('account_count') or 0
            messages.success(
                request,
                f'อัปโหลดผังบัญชีเข้า AI/Qdrant แล้ว ({upserted} รายการ, chart_file={result.get("chart_file")})',
            )
        except Exception as exc:
            messages.error(request, f'อัปโหลดผังบัญชีเข้า AI ไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'seed_accounts':
        if not Account.objects.filter(tenant=request.tenant).exists():
            seed_default_accounts(request.tenant)
            messages.success(request, 'โหลดผังบัญชีมาตรฐานไทยแล้ว')
        else:
            messages.warning(request, 'มีผังบัญชีอยู่แล้ว ไม่สามารถโหลดซ้ำได้')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'upload_chart_of_accounts':
        uploaded_file = request.FILES.get('chart_file')
        if not uploaded_file:
            messages.error(request, 'กรุณาเลือกไฟล์ CSV หรือ Excel ผังบัญชี')
            return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files'})
        try:
            saved_filename = _save_chart_of_accounts_file(uploaded_file)
            messages.success(request, f'บันทึกไฟล์ผังบัญชี {saved_filename} ไว้ในระบบแล้ว')
        except Exception as exc:
            messages.error(request, f'บันทึกไฟล์ผังบัญชีไม่สำเร็จ: {exc}')
            return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files'})
        return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files', 'chart_file': saved_filename})
    if request.method == 'POST' and request.POST.get('action') == 'create_chart_of_accounts_file':
        filename = request.POST.get('new_chart_filename', '').strip()
        try:
            safe_name = _validate_chart_of_accounts_filename(filename)
            chart_dir = _chart_of_accounts_storage_dir(create=True)
            chart_path = chart_dir / safe_name
            if chart_path.exists():
                messages.error(request, f'มีไฟล์ {safe_name} อยู่แล้ว')
                return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files'})
            headers = ['code', 'name', 'type', 'normal', 'parent', 'opening_balance', 'is_active']
            if chart_path.suffix.lower() == '.csv':
                with open(chart_path, 'w', newline='', encoding='utf-8-sig') as destination:
                    csv.writer(destination).writerow(headers)
            else:
                import openpyxl
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.title = 'Chart of Accounts'
                ws.append(headers)
                wb.save(chart_path)
            messages.success(request, f'สร้างไฟล์ผังบัญชี {safe_name} แล้ว')
            return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files', 'chart_file': safe_name})
        except Exception as exc:
            messages.error(request, f'สร้างไฟล์ผังบัญชีไม่สำเร็จ: {exc}')
            return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files'})
    if request.method == 'POST' and request.POST.get('action') == 'delete_chart_of_accounts_file':
        filename = request.POST.get('chart_filename', '').strip()
        try:
            chart_path = _chart_of_accounts_path(filename)
            chart_path.unlink()
            if _selected_chart_of_accounts_name(request.tenant) == chart_path.name:
                selection_path = _chart_selection_path(request.tenant)
                if selection_path.exists():
                    selection_path.unlink()
            messages.success(request, f'ลบไฟล์ผังบัญชี {chart_path.name} แล้ว')
        except Exception as exc:
            messages.error(request, f'ลบไฟล์ผังบัญชีไม่สำเร็จ: {exc}')
        return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files'})
    if request.method == 'POST' and request.POST.get('action') == 'save_chart_of_accounts_file':
        filename = request.POST.get('chart_filename', '').strip()
        chart_rows = []
        for code, name, account_type, normal, parent, opening_balance, is_active in zip(
            request.POST.getlist('chart_code'),
            request.POST.getlist('chart_name'),
            request.POST.getlist('chart_type'),
            request.POST.getlist('chart_normal'),
            request.POST.getlist('chart_parent'),
            request.POST.getlist('chart_opening_balance'),
            request.POST.getlist('chart_is_active'),
        ):
            chart_rows.append({
                'code': code,
                'name': name,
                'type': account_type,
                'normal': normal,
                'parent': parent,
                'opening_balance': opening_balance,
                'is_active': is_active,
            })
        try:
            saved_count = write_chart_of_accounts_file(filename, chart_rows)
            messages.success(request, f'บันทึกไฟล์ผังบัญชี {filename} แล้ว ({saved_count} รายการ)')
        except Exception as exc:
            messages.error(request, f'บันทึกไฟล์ผังบัญชีไม่สำเร็จ: {exc}')
        return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files', 'chart_file': filename})
    if request.method == 'POST' and request.POST.get('action') == 'import_chart_of_accounts':
        selected_filename = request.POST.get('chart_filename', '').strip()
        uploaded_file = request.FILES.get('chart_file')
        if not selected_filename and not uploaded_file:
            messages.error(request, 'กรุณาเลือกไฟล์ผังบัญชีจากระบบ หรืออัปโหลดไฟล์ใหม่')
            return tenant_redirect(request, 'accounting:accounts')
        balance_blockers = chart_change_balance_blockers(request.tenant)
        if balance_blockers:
            preview = ', '.join(f"{item['code']} {item['name']}" for item in balance_blockers[:5])
            more = f' และอีก {len(balance_blockers) - 5} บัญชี' if len(balance_blockers) > 5 else ''
            messages.warning(
                request,
                f'ไม่สามารถเปลี่ยนผังบัญชีได้ เนื่องจากมีบัญชีที่มียอดคงเหลือ: {preview}{more} กรุณาล้าง/ปรับยอดให้เป็นศูนย์ก่อน',
            )
            return tenant_redirect_with_query(request, 'accounting:accounts', {'tab': 'chart_files', 'chart_file': selected_filename})
        try:
            if uploaded_file:
                selected_filename = _save_chart_of_accounts_file(uploaded_file)
            chart_path = _chart_of_accounts_path(selected_filename)
            with open(chart_path, 'rb') as chart_file:
                created_count, updated_count, skipped_count, errors = import_chart_of_accounts(chart_file, request.tenant, replace_active=True)
            _set_selected_chart_of_accounts_name(request.tenant, chart_path.name)
            message = f'นำเข้าผังบัญชีสำเร็จ: เพิ่ม {created_count} รายการ, อัปเดต {updated_count} รายการ'
            if skipped_count:
                message += f', ข้าม {skipped_count} รายการ'
            message += f' (ใช้ไฟล์ {chart_path.name})'
            messages.success(request, message)
            for error in errors[:5]:
                messages.warning(request, error)
            if len(errors) > 5:
                messages.warning(request, f'มีข้อผิดพลาดเพิ่มเติมอีก {len(errors) - 5} รายการ')
        except Exception as exc:
            messages.error(request, f'นำเข้าผังบัญชีไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'set_opening_balance':
        account_code = request.POST.get('account_code')
        opening_balance = Decimal(request.POST.get('opening_balance', '0'))
        account = get_object_or_404(Account, code=account_code, tenant=request.tenant)
        account.opening_balance = opening_balance
        account.save(update_fields=['opening_balance'])
        messages.success(request, f'ตั้งยอดยกมา {account.code} - {account.name} เป็น {opening_balance} บาท แล้ว')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'set_budget':
        fy = request.session.get('fiscal_year_id')
        current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
        account_code = request.POST.get('account_code')
        budget_amount = Decimal(request.POST.get('budget_amount', '0'))
        account = get_object_or_404(Account, code=account_code, tenant=request.tenant)
        Budget.objects.update_or_create(
            tenant=request.tenant,
            fiscal_year=current_fy,
            account=account,
            defaults={'amount': budget_amount},
        )
        messages.success(request, f'ตั้งงบประมาณ {account.code} - {account.name} เป็น {budget_amount:,.2f} บาท แล้ว')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'edit_account':
        original_code = request.POST.get('original_code', '').strip()
        account = get_object_or_404(Account, code=original_code, tenant=request.tenant)
        new_code = request.POST.get('code', '').strip()
        if not new_code:
            messages.error(request, 'กรุณาระบุรหัสบัญชี')
            return tenant_redirect(request, 'accounting:accounts')
        if new_code != original_code and Account.objects.filter(tenant=request.tenant, code=new_code).exists():
            messages.error(request, f'รหัสบัญชี {new_code} มีอยู่แล้ว')
            return tenant_redirect(request, 'accounting:accounts')
        old_code = account.code
        account.code = new_code
        account.name = request.POST.get('name', '').strip()
        account.type = request.POST.get('type', account.type)
        account.normal = request.POST.get('normal', account.normal)
        account.parent = request.POST.get('parent', '').strip()
        if account.parent == new_code:
            messages.error(request, 'บัญชีหลักต้องไม่ใช่รหัสเดียวกับบัญชีที่แก้ไข')
            return tenant_redirect(request, 'accounting:accounts')
        account.is_active = request.POST.get('is_active') == 'on'
        account.save()
        if new_code != old_code:
            Account.objects.filter(tenant=request.tenant, parent=old_code).update(parent=new_code)
        messages.success(request, f'แก้ไขบัญชี {account.code} - {account.name} แล้ว')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'delete_account':
        if not request.user.is_superuser:
            return HttpResponse('Forbidden — superuser only', status=403)
        account_code = request.POST.get('account_code', '').strip()
        account = get_object_or_404(Account, code=account_code, tenant=request.tenant)
        if JournalLine.objects.filter(account=account).exists():
            messages.error(request, f'ไม่สามารถลบบัญชี {account.code} ได้ เพราะมีรายการบัญชีใช้งานอยู่')
        elif Account.objects.filter(tenant=request.tenant, parent=account.code).exists():
            messages.error(request, f'ไม่สามารถลบบัญชี {account.code} ได้ เพราะมีบัญชีย่อยอยู่')
        else:
            account_label = f'{account.code} - {account.name}'
            account.delete()
            messages.success(request, f'ลบบัญชี {account_label} แล้ว')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'export_selected_ledgers_pdf':
        selected_codes = [code.strip() for code in request.POST.getlist('selected_accounts') if code.strip()]
        if not selected_codes:
            messages.warning(request, 'กรุณาเลือกบัญชีที่ต้องการพิมพ์สมุดบัญชี')
            return tenant_redirect(request, 'accounting:accounts')
        accounts = list(
            Account.objects.filter(tenant=request.tenant, code__in=selected_codes).order_by('code')
        )
        if not accounts:
            messages.error(request, 'ไม่พบบัญชีที่เลือก')
            return tenant_redirect(request, 'accounting:accounts')
        ledger_packs = [build_account_ledger(account.code, tenant=request.tenant) for account in accounts]
        company_setting = get_company_setting_safe(request.tenant)
        content = export_account_ledgers_pdf(ledger_packs, company_setting)
        if not content:
            messages.error(request, 'ไม่สามารถสร้างไฟล์ PDF ได้')
            return tenant_redirect(request, 'accounting:accounts')
        return file_response(
            content,
            'application/pdf',
            f'account_ledgers_{date.today().isoformat()}.pdf',
        )
    if request.method == 'POST' and request.POST.get('action') == 'export_selected_ledgers_excel':
        selected_codes = [code.strip() for code in request.POST.getlist('selected_accounts') if code.strip()]
        if not selected_codes:
            messages.warning(request, 'กรุณาเลือกบัญชีที่ต้องการพิมพ์สมุดบัญชี')
            return tenant_redirect(request, 'accounting:accounts')
        accounts = list(
            Account.objects.filter(tenant=request.tenant, code__in=selected_codes).order_by('code')
        )
        if not accounts:
            messages.error(request, 'ไม่พบบัญชีที่เลือก')
            return tenant_redirect(request, 'accounting:accounts')
        ledger_packs = [build_account_ledger(account.code, tenant=request.tenant) for account in accounts]
        content = export_account_ledgers_excel(ledger_packs)
        if not content:
            messages.error(request, 'ไม่สามารถสร้างไฟล์ Excel ได้')
            return tenant_redirect(request, 'accounting:accounts')
        return file_response(
            content,
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            f'account_ledgers_{date.today().isoformat()}.xlsx',
        )
    if request.method == 'POST' and request.POST.get('action') == 'bulk_delete_accounts':
        if not request.user.is_superuser:
            return HttpResponse('Forbidden — superuser only', status=403)
        selected_codes = [code.strip() for code in request.POST.getlist('selected_accounts') if code.strip()]
        if not selected_codes:
            messages.warning(request, 'กรุณาเลือกบัญชีที่ต้องการลบ')
            return tenant_redirect(request, 'accounting:accounts')
        selected_accounts = Account.objects.filter(tenant=request.tenant, code__in=selected_codes)
        protected_codes = set(
            JournalLine.objects.filter(account__in=selected_accounts)
            .values_list('account__code', flat=True)
            .distinct()
        )
        if protected_codes:
            messages.error(request, f'ไม่สามารถลบได้ เพราะบัญชีเหล่านี้มีรายการบัญชีใช้งานอยู่: {", ".join(sorted(protected_codes))}')
            return tenant_redirect(request, 'accounting:accounts')
        child_blockers = Account.objects.filter(tenant=request.tenant, parent__in=selected_codes).exclude(code__in=selected_codes)
        if child_blockers.exists():
            blocker_codes = ', '.join(child_blockers.values_list('parent', flat=True).distinct())
            messages.error(request, f'ไม่สามารถลบได้ เพราะบัญชีเหล่านี้ยังมีบัญชีย่อยที่ไม่ได้เลือก: {blocker_codes}')
            return tenant_redirect(request, 'accounting:accounts')
        deleted_count = selected_accounts.delete()[0]
        messages.success(request, f'ลบบัญชีที่เลือกแล้ว {deleted_count} รายการ')
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'reset_all_transactions':
        if not request.user.is_superuser:
            return HttpResponse('Forbidden — superuser only', status=403)
        password_1 = request.POST.get('password_1', '')
        password_2 = request.POST.get('password_2', '')
        confirm_text = request.POST.get('confirm_text', '').strip()
        if not request.user.check_password(password_1) or not request.user.check_password(password_2):
            messages.error(request, 'รหัสผ่าน superuser ไม่ถูกต้อง')
            return tenant_redirect(request, 'accounting:accounts')
        if confirm_text != 'ล้างทั้งหมด':
            messages.error(request, 'ข้อความยืนยันไม่ถูกต้อง กรุณาพิมพ์ "ล้างทั้งหมด"')
            return tenant_redirect(request, 'accounting:accounts')
        tenant = request.tenant
        try:
            with transaction.atomic():
                deleted_counts = _reset_tenant_transactions(tenant)
        except ProtectedError as exc:
            blocked = sorted({obj.__class__.__name__ for obj in getattr(exc, 'protected_objects', [])}) or ['unknown']
            messages.error(
                request,
                'ล้างรายการไม่สำเร็จ เพราะมีข้อมูลที่ถูกป้องกันการลบ: ' + ', '.join(blocked[:20]),
            )
            return tenant_redirect(request, 'accounting:accounts')
        total_deleted = sum(deleted_counts.values())
        payroll_deleted = (
            deleted_counts.get('รายการคำนวณเงินเดือน', 0)
            + deleted_counts.get('รายการเงินเดือน', 0)
            + deleted_counts.get('รอบเงินเดือน', 0)
        )
        purchase_deleted = (
            deleted_counts.get('รายการสั่งซื้อ / ใบสั่งจ้าง', 0)
            + deleted_counts.get('รายการในใบสั่งซื้อ', 0)
        )
        messages.success(
            request,
            f'ล้างรายการทั้งหมดแล้ว ({total_deleted} รายการ'
            f' รวมสั่งซื้อ {purchase_deleted}, payroll {payroll_deleted}) '
            f'และรีเซ็ตยอดบัญชี/สต็อกเป็นศูนย์',
        )
        return tenant_redirect(request, 'accounting:accounts')
    if request.method == 'POST' and request.POST.get('action') == 'adjust_balance':
        account_code = (request.POST.get('account_code') or '').strip()
        if not account_code:
            messages.error(request, 'ไม่พบบัญชีที่ต้องการปรับยอด')
            return tenant_redirect(request, 'accounting:accounts')
        raw_amount = (request.POST.get('adjustment_amount') or '').replace(',', '').strip()
        try:
            adjustment_amount = Decimal(raw_amount or '0').quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError):
            messages.error(request, 'ยอดปรับไม่ถูกต้อง')
            return tenant_redirect(request, 'accounting:accounts')
        account = get_object_or_404(Account, code=account_code, tenant=request.tenant)
        if adjustment_amount == Decimal('0.00'):
            messages.warning(request, 'ไม่มีการปรับยอด (ยอดปรับเป็น 0)')
            return tenant_redirect(request, 'accounting:accounts')
        try:
            counter_account_code = _resolve_balance_adjustment_counter(
                request.tenant, exclude_code=account.code,
            )
            amount = abs(adjustment_amount)
            if adjustment_amount > 0:
                lines = [
                    (account.code, f'ปรับยอด {account.code}', amount, Decimal('0.00')),
                    (counter_account_code, f'ปรับยอด {account.code}', Decimal('0.00'), amount),
                ]
            else:
                lines = [
                    (account.code, f'ปรับยอด {account.code}', Decimal('0.00'), amount),
                    (counter_account_code, f'ปรับยอด {account.code}', amount, Decimal('0.00')),
                ]
            description = f'ปรับยอดคงเหลือ {account.code} {account.name}'[:255]
            with transaction.atomic():
                journal = post_journal(
                    date.today(),
                    description,
                    lines,
                    'adjustment',
                    account.code,
                    tenant=request.tenant,
                    user=request.user,
                    force_posted=True,
                )
                account.opening_balance = Decimal('0.00')
                account.save(update_fields=['opening_balance'])
            log_activity(
                tenant=request.tenant,
                user=request.user,
                category=CAT_ACCOUNT,
                action='account.adjust_balance',
                summary=f'ปรับยอด {account.code} - {account.name} เป็น {adjustment_amount}',
                object_type='Account',
                object_id=str(account.id),
                object_label=account.code,
                request=request,
            )
            messages.success(
                request,
                f'ปรับยอด {account.code} - {account.name} สำเร็จ (JV: {journal.entry_no}) '
                f'คู่บัญชี {counter_account_code} และล้างยอดยกมาแล้ว',
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        return tenant_redirect(request, 'accounting:accounts')
    form = AccountForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        account = form.save(commit=False)
        account.tenant = request.tenant
        parent = request.POST.get('parent', '').strip()
        if parent:
            account.parent = parent
        else:
            account.parent = f"{account.code[:1]}000" if account.code else ''
        try:
            account.save()
            messages.success(request, f'เพิ่มบัญชี {account.code} - {account.name} แล้ว')
            return tenant_redirect(request, 'accounting:accounts')
        except Exception:
            messages.error(request, 'รหัสบัญชีซ้ำ')
    accounts = Account.objects.filter(tenant=request.tenant, is_active=True).order_by('code')
    account_rows = [{'account': account, 'balance': account_balance(account.code, tenant=request.tenant)} for account in accounts]
    chart_change_blockers = chart_change_balance_blockers(request.tenant)
    chart_account_files = _available_chart_of_account_files()
    selected_chart_file = _selected_chart_of_accounts_name(request.tenant)
    edit_chart_file = request.GET.get('chart_file', '').strip()
    active_tab = 'chart_files' if request.GET.get('tab') == 'chart_files' or edit_chart_file else 'accounts'
    chart_file_rows = []
    chart_file_error = ''
    if not edit_chart_file and chart_account_files:
        edit_chart_file = selected_chart_file or chart_account_files[0]['name']
    if edit_chart_file:
        try:
            chart_file_rows = chart_rows_for_editor(edit_chart_file)
        except Exception as exc:
            chart_file_error = str(exc)
    selected_code = request.GET.get('account')
    ledger_rows = []
    selected_account = None
    if selected_code:
        selected_account, ledger_rows = build_account_ledger(selected_code, tenant=request.tenant)
    fy_id = request.session.get('fiscal_year_id')
    current_fy_for_budget = FiscalYear.objects.filter(pk=fy_id, tenant=request.tenant).first() if fy_id else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    budget_map = {b.account_id: b.amount for b in Budget.objects.filter(tenant=request.tenant, fiscal_year=current_fy_for_budget)}
    for row in account_rows:
        row['budget'] = budget_map.get(row['account'].id, Decimal('0.00'))
    from .coa_ai_sync import coa_ai_sync_status
    from .ai_chat_config import resolve_ai_chat_config

    coa_sync = coa_ai_sync_status(request.tenant)
    has_coa_ingest = resolve_ai_chat_config().ingest_webhook_url != ''
    context = {
        'section': 'accounts',
        'form': form,
        'account_rows': account_rows,
        'selected_account': selected_account,
        'ledger_rows': ledger_rows,
        'accounts': accounts,
        'chart_account_files': chart_account_files,
        'selected_chart_file': selected_chart_file,
        'edit_chart_file': edit_chart_file,
        'chart_file_rows': chart_file_rows,
        'chart_file_error': chart_file_error,
        'chart_change_blockers': chart_change_blockers,
        'chart_change_locked': bool(chart_change_blockers),
        'active_tab': active_tab,
        'account_type_options': Account._meta.get_field('type').choices,
        'normal_side_options': Account._meta.get_field('normal').choices,
        'thb': thb,
        'has_accounts': Account.objects.filter(tenant=request.tenant).exists(),
        'current_fy_for_budget': current_fy_for_budget,
        'coa_sync_status': coa_sync,
        'has_coa_ingest_webhook': has_coa_ingest,
    }
    return render(request, 'accounting/accounts.html', context)


def export_account_ledger_excel_view(request, account_code):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    account, ledger_rows = build_account_ledger(account_code, tenant=request.tenant)
    content = export_account_ledger_excel(account, ledger_rows)
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', f'ledger_{account.code}.xlsx')


def export_account_ledger_pdf_view(request, account_code):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    account, ledger_rows = build_account_ledger(account_code, tenant=request.tenant)
    company_setting = get_company_setting_safe(request.tenant)
    content = export_account_ledger_pdf(account, ledger_rows, company_setting)
    return file_response(content, 'application/pdf', f'ledger_{account.code}.pdf')


def _stock_move_product_ids_from_request(request):
    selected_product_ids = []
    for raw_id in request.GET.getlist('product_id'):
        if str(raw_id).isdigit():
            selected_product_ids.append(int(raw_id))
    if request.GET.get('product_ids'):
        for raw_id in request.GET.get('product_ids', '').split(','):
            raw_id = raw_id.strip()
            if raw_id.isdigit():
                selected_product_ids.append(int(raw_id))
    return list(dict.fromkeys(selected_product_ids))


def _stock_moves_filter_params(request):
    date_filter = request.GET.get('moves_date_filter', 'all')
    move_month = (request.GET.get('move_month') or '').strip()
    start_date = (request.GET.get('moves_start_date') or '').strip()
    end_date = (request.GET.get('moves_end_date') or '').strip()
    filter_start = None
    filter_end = None
    filter_end_exclusive = None

    if date_filter == 'month':
        if not move_month:
            today = date.today()
            move_month = f'{today.year:04d}-{today.month:02d}'
        filter_start, filter_end_exclusive, move_month = parse_monthly_vat_period(move_month)
    elif date_filter == 'custom':
        try:
            if start_date:
                filter_start = date.fromisoformat(start_date)
            if end_date:
                filter_end = date.fromisoformat(end_date)
            if filter_start and filter_end and filter_start > filter_end:
                filter_start, filter_end = filter_end, filter_start
                start_date, end_date = end_date, start_date
        except ValueError:
            date_filter = 'all'
            start_date = ''
            end_date = ''
    else:
        date_filter = 'all'

    return {
        'moves_date_filter': date_filter,
        'move_month': move_month,
        'moves_start_date': start_date,
        'moves_end_date': end_date,
        'filter_start': filter_start,
        'filter_end': filter_end,
        'filter_end_exclusive': filter_end_exclusive,
    }


def _filter_stock_moves_queryset(qs, filter_params):
    date_filter = filter_params['moves_date_filter']
    if date_filter == 'month' and filter_params['filter_start'] and filter_params['filter_end_exclusive']:
        return qs.filter(
            sdate__gte=filter_params['filter_start'],
            sdate__lt=filter_params['filter_end_exclusive'],
        )
    if date_filter == 'custom':
        if filter_params['filter_start']:
            qs = qs.filter(sdate__gte=filter_params['filter_start'])
        if filter_params['filter_end']:
            qs = qs.filter(sdate__lte=filter_params['filter_end'])
    return qs


def _stock_moves_query_dict(selected_product_ids, filter_params, *, include_show_moves=False):
    from urllib.parse import urlencode
    query = []
    if include_show_moves:
        query.append(('show_moves', '1'))
    for product_id in selected_product_ids:
        query.append(('product_id', str(product_id)))
    if filter_params['moves_date_filter'] != 'all':
        query.append(('moves_date_filter', filter_params['moves_date_filter']))
        if filter_params['move_month']:
            query.append(('move_month', filter_params['move_month']))
        if filter_params['moves_start_date']:
            query.append(('moves_start_date', filter_params['moves_start_date']))
        if filter_params['moves_end_date']:
            query.append(('moves_end_date', filter_params['moves_end_date']))
    return urlencode(query)


def export_stock_moves_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    moves_qs = StockMove.objects.filter(tenant=tenant).select_related('product').order_by('-id')
    selected_product_ids = _stock_move_product_ids_from_request(request)
    filter_params = _stock_moves_filter_params(request)
    if selected_product_ids:
        moves_qs = moves_qs.filter(product_id__in=selected_product_ids)
    moves_qs = _filter_stock_moves_queryset(moves_qs, filter_params)
    moves = moves_qs[:500]
    content = export_stock_moves_excel(moves)
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', f'stock_moves_{date.today()}.xlsx')


PRODUCT_EXPORT_HEADERS = [
    'code', 'name', 'category', 'product_type', 'unit', 'cost', 'price', 'qty',
    'min_qty', 'description', 'storage_location', 'barcode', 'is_active',
]
PRODUCT_IMPORT_HEADERS = {
    'code': ['code', 'รหัส', 'รหัสสินค้า', 'รหัสบริการ'],
    'name': ['name', 'ชื่อ', 'ชื่อสินค้า', 'ชื่อบริการ', 'สินค้า'],
    'category': ['category', 'หมวด', 'หมวดสินค้า', 'หมวดหมู่'],
    'product_type': ['product_type', 'type', 'ประเภท', 'ประเภทสินค้า'],
    'unit': ['unit', 'หน่วย'],
    'cost': ['cost', 'ต้นทุน', 'ราคาทุน'],
    'price': ['price', 'ราคาขาย', 'ขาย'],
    'qty': ['qty', 'quantity', 'คงเหลือ', 'จำนวนคงเหลือ', 'จำนวน'],
    'min_qty': ['min_qty', 'minimum_qty', 'ขั้นต่ำ', 'ขั้นต่ำสต็อค', 'จุดสั่งซื้อ'],
    'description': ['description', 'รายละเอียด', 'รายละเอียดสินค้า'],
    'storage_location': ['storage_location', 'storage', 'ที่เก็บ', 'สถานที่เก็บ'],
    'barcode': ['barcode', 'บาร์โค้ด', 'รหัสบาร์โค้ด'],
    'is_active': ['is_active', 'active', 'สถานะ', 'ใช้งาน'],
}
PRODUCT_TYPE_IMPORT_MAP = {
    '': 'product',
    'product': 'product',
    'สินค้า': 'product',
    'service': 'service',
    'บริการ': 'service',
}


def _product_import_column_map(headers):
    normalized_headers = [normalize_import_header(header) for header in headers]
    column_map = {}
    for field, aliases in PRODUCT_IMPORT_HEADERS.items():
        normalized_aliases = {normalize_import_header(alias) for alias in aliases}
        for index, header in enumerate(normalized_headers):
            if header in normalized_aliases:
                column_map[field] = index
                break
    return column_map


def _product_cell(row, column_map, field, default=''):
    if field not in column_map or len(row) <= column_map[field]:
        return default
    return clean_import_cell(row[column_map[field]])


def _product_decimal(value, field_label, row_number):
    cleaned = clean_import_cell(value)
    if not cleaned:
        return Decimal('0.00')
    try:
        return Decimal(cleaned.replace(',', ''))
    except Exception as exc:
        raise ValueError(f'แถว {row_number}: {field_label} ไม่ถูกต้อง') from exc


def _product_type_from_import(value, row_number):
    product_type = PRODUCT_TYPE_IMPORT_MAP.get(clean_import_cell(value).lower())
    if product_type:
        return product_type
    raise ValueError(f'แถว {row_number}: ประเภทต้องเป็น product/service หรือ สินค้า/บริการ')


def export_products_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    import openpyxl
    from openpyxl.styles import Font, PatternFill

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Products'
    ws.append(PRODUCT_EXPORT_HEADERS)
    has_category = _online_feature_flags()['has_ecommerce_category']
    product_qs = Product.objects.filter(tenant=request.tenant).order_by('code')
    if has_category:
        product_qs = product_qs.select_related('ecommerce_category')
    for product in product_qs:
        ws.append([
            product.code,
            product.name,
            (product.ecommerce_category.name if has_category and product.ecommerce_category_id else ''),
            product.product_type,
            product.unit,
            float(product.cost or Decimal('0.00')),
            float(product.price or Decimal('0.00')),
            float(product.qty or Decimal('0.00')),
            float(product.min_qty or Decimal('0.00')),
            product.description,
            product.storage_location,
            product.barcode,
            product.is_active,
        ])
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for column_cells in ws.columns:
        ws.column_dimensions[column_cells[0].column_letter].width = min(
            max(len(str(cell.value or '')) for cell in column_cells) + 3,
            42,
        )

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return file_response(
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        f'products_{request.tenant.slug}.xlsx',
    )


def import_products_from_excel(uploaded_file, tenant):
    filename = (getattr(uploaded_file, 'name', '') or '').lower()
    if not filename.endswith('.xlsx'):
        raise ValueError('รองรับเฉพาะไฟล์ .xlsx')

    import openpyxl

    if hasattr(uploaded_file, 'seek'):
        uploaded_file.seek(0)
    wb = openpyxl.load_workbook(uploaded_file, data_only=True)
    sheet = wb['Products'] if 'Products' in wb.sheetnames else wb.active
    rows = list(sheet.iter_rows(values_only=True))
    if not rows:
        raise ValueError('ไฟล์ไม่มีข้อมูล')

    column_map = _product_import_column_map(rows[0])
    missing_columns = [field for field in ('code', 'name') if field not in column_map]
    if missing_columns:
        raise ValueError('ไฟล์ต้องมีคอลัมน์ code และ name หรือหัวตารางไทย รหัสสินค้า และ ชื่อสินค้า')

    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors = []

    with transaction.atomic():
        for row_number, row in enumerate(rows[1:], start=2):
            code = _product_cell(row, column_map, 'code')
            name = _product_cell(row, column_map, 'name')
            if not code and not name:
                continue
            if not code or not name:
                skipped_count += 1
                errors.append(f'แถว {row_number}: ต้องมี code และ name')
                continue

            try:
                product_type = _product_type_from_import(_product_cell(row, column_map, 'product_type'), row_number)
                cost = _product_decimal(_product_cell(row, column_map, 'cost'), 'ต้นทุน', row_number)
                price = _product_decimal(_product_cell(row, column_map, 'price'), 'ราคาขาย', row_number)
                qty = _product_decimal(_product_cell(row, column_map, 'qty'), 'จำนวนคงเหลือ', row_number)
                min_qty = _product_decimal(_product_cell(row, column_map, 'min_qty'), 'ขั้นต่ำสต็อค', row_number)
            except ValueError as exc:
                skipped_count += 1
                errors.append(str(exc))
                continue

            defaults = {
                'name': name,
                'product_type': product_type,
                'unit': _product_cell(row, column_map, 'unit', 'ชิ้น') or 'ชิ้น',
                'cost': cost,
                'price': price,
                'qty': qty,
                'min_qty': min_qty,
                'description': _product_cell(row, column_map, 'description'),
                'storage_location': _product_cell(row, column_map, 'storage_location'),
                'barcode': _product_cell(row, column_map, 'barcode'),
                'is_active': active_from_import(_product_cell(row, column_map, 'is_active')),
            }
            category_name = _product_cell(row, column_map, 'category')
            if category_name and _online_feature_flags()['has_ecommerce_category']:
                category = EcommerceProductCategory.objects.filter(
                    tenant=tenant, name__iexact=category_name,
                ).first()
                if category:
                    defaults['ecommerce_category'] = category
            _, created = Product.objects.update_or_create(
                tenant=tenant,
                code=code,
                defaults=defaults,
            )
            if created:
                created_count += 1
            else:
                updated_count += 1

    return {'created': created_count, 'updated': updated_count, 'skipped': skipped_count, 'errors': errors}


def fixed_assets_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    from .depreciation import (
        post_monthly_depreciation,
        preview_monthly_depreciation,
        resolve_depreciation_accounts,
    )
    from .models import DepreciationRun

    if request.method == 'POST' and request.POST.get('action') == 'delete':
        asset = get_object_or_404(FixedAsset, pk=request.POST.get('asset_id'), tenant=tenant)
        if asset.depreciation_lines.exists():
            messages.error(
                request,
                f'ไม่สามารถลบ {asset.asset_code} ได้ เพราะมีการบันทึกค่าเสื่อมแล้ว',
            )
            return tenant_redirect(request, 'accounting:fixed_assets')
        asset.delete()
        messages.success(request, f'ลบสินทรัพย์ {asset.asset_code} แล้ว')
        return tenant_redirect(request, 'accounting:fixed_assets')

    if request.method == 'POST' and request.POST.get('action') == 'post_depreciation':
        try:
            year = int(request.POST.get('period_year') or date.today().year)
            month = int(request.POST.get('period_month') or date.today().month)
        except (TypeError, ValueError):
            messages.error(request, 'งวดปี/เดือนไม่ถูกต้อง')
            return tenant_redirect(request, 'accounting:fixed_assets')
        if month < 1 or month > 12:
            messages.error(request, 'เดือนต้องอยู่ระหว่าง 1–12')
            return tenant_redirect(request, 'accounting:fixed_assets')
        jdate_raw = (request.POST.get('jdate') or '').strip()
        jdate = None
        if jdate_raw:
            try:
                jdate = date.fromisoformat(jdate_raw)
            except ValueError:
                messages.error(request, 'วันที่ลงบัญชีไม่ถูกต้อง')
                return tenant_redirect(request, 'accounting:fixed_assets')
        note = (request.POST.get('note') or '').strip()
        try:
            run, preview = post_monthly_depreciation(
                tenant, year, month,
                jdate=jdate,
                note=note,
                user=request.user if request.user.is_authenticated else None,
            )
            entry_no = run.journal.entry_no if run.journal else '-'
            messages.success(
                request,
                f'บันทึกค่าเสื่อม {month:02d}/{year} แล้ว {preview["asset_count"]} รายการ '
                f'รวม {run.total_amount:,.2f} บาท (JV: {entry_no})',
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        except Exception as exc:
            messages.error(request, f'บันทึกค่าเสื่อมไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:fixed_assets')

    initial = {
        'asset_code': next_no('FA', FixedAsset, 'asset_code', tenant=tenant),
        'purchase_date': date.today(),
    }
    form = FixedAssetForm(request.POST or None, initial=initial)
    if request.method == 'POST' and request.POST.get('action') == 'create' and form.is_valid():
        asset = form.save(commit=False)
        asset.tenant = tenant
        try:
            asset.save()
            messages.success(request, f'ลงทะเบียนสินทรัพย์ {asset.asset_code} - {asset.name} แล้ว')
            return tenant_redirect(request, 'accounting:fixed_assets')
        except Exception:
            messages.error(request, 'รหัสสินทรัพย์ซ้ำ กรุณาเปลี่ยนรหัส')

    sort_key = request.GET.get('sort', 'purchase_date')
    sort_dir = request.GET.get('dir', 'desc')
    if sort_dir not in {'asc', 'desc'}:
        sort_dir = 'desc'

    sortable_fields = {
        'asset_code': ('asset_code', 'รหัส'),
        'name': ('name', 'สินทรัพย์'),
        'purchase_date': ('purchase_date', 'วันที่ซื้อ'),
        'purchase_price': ('purchase_price', 'ราคาซื้อ'),
        'salvage_value': ('salvage_value', 'มูลค่าซาก'),
        'useful_life_years': ('useful_life_years', 'อายุ'),
        'annual_depreciation': ('annual_depreciation', 'ค่าเสื่อม/ปี'),
        'monthly_depreciation': ('monthly_depreciation', 'ค่าเสื่อม/เดือน'),
        'accumulated_depreciation': ('accumulated_depreciation', 'ค่าเสื่อมสะสม'),
        'book_value': ('book_value', 'มูลค่าคงเหลือ'),
    }
    if sort_key not in sortable_fields:
        sort_key = 'purchase_date'

    db_sort_fields = {'asset_code', 'name', 'purchase_date', 'purchase_price', 'salvage_value', 'useful_life_years'}
    if sort_key in db_sort_fields:
        ordering = sortable_fields[sort_key][0]
        if sort_dir == 'desc':
            ordering = f'-{ordering}'
        assets = list(
            FixedAsset.objects.filter(tenant=tenant, is_active=True)
            .prefetch_related('depreciation_lines__run')
            .order_by(ordering, '-id')
        )
    else:
        assets = list(
            FixedAsset.objects.filter(tenant=tenant, is_active=True)
            .prefetch_related('depreciation_lines__run')
            .order_by('-purchase_date', '-id')
        )
        assets.sort(key=lambda asset: getattr(asset, sort_key), reverse=(sort_dir == 'desc'))

    sort_links = {}
    for key, (_, label) in sortable_fields.items():
        next_dir = 'desc' if sort_key == key and sort_dir == 'asc' else 'asc'
        sort_links[key] = {
            'label': label,
            'url': f'?sort={key}&dir={next_dir}',
            'active': sort_key == key,
            'dir': sort_dir if sort_key == key else '',
            'next_dir': next_dir,
        }

    try:
        dep_year = int(request.GET.get('dep_year') or date.today().year)
        dep_month = int(request.GET.get('dep_month') or date.today().month)
    except (TypeError, ValueError):
        dep_year, dep_month = date.today().year, date.today().month
    if dep_month < 1 or dep_month > 12:
        dep_month = date.today().month
    dep_preview = preview_monthly_depreciation(tenant, dep_year, dep_month)
    dep_runs = list(
        DepreciationRun.objects.filter(tenant=tenant, status='posted')
        .select_related('journal', 'expense_account', 'accum_account')
        .order_by('-period_year', '-period_month')[:12]
    )
    expense_acct, accum_acct = resolve_depreciation_accounts(tenant)

    context = {
        'section': 'fixed_assets',
        'form': form,
        'assets': assets,
        'sort_key': sort_key,
        'sort_dir': sort_dir,
        'sort_links': sort_links,
        'total_purchase_price': sum((asset.purchase_price for asset in assets), Decimal('0.00')),
        'total_annual_depreciation': sum((asset.annual_depreciation for asset in assets), Decimal('0.00')),
        'total_accumulated_depreciation': sum((asset.accumulated_depreciation for asset in assets), Decimal('0.00')),
        'total_book_value': sum((asset.book_value for asset in assets), Decimal('0.00')),
        'default_life_years': FIXED_ASSET_DEFAULT_LIFE_YEARS,
        'today': date.today(),
        'thb': thb,
        'dep_preview': dep_preview,
        'dep_year': dep_year,
        'dep_month': dep_month,
        'dep_runs': dep_runs,
        'dep_expense_account': expense_acct,
        'dep_accum_account': accum_acct,
        'dep_months': list(range(1, 13)),
    }
    return render(request, 'accounting/fixed_assets.html', context)


def _auto_journal_wht_amount(cleaned, base_amount):
    """Return withholding amount from auto-journal form (2dp)."""
    if not cleaned.get('use_wht'):
        return Decimal('0.00')
    choice = (cleaned.get('wht_rate_choice') or '').strip()
    if choice == 'amount':
        return _money2(cleaned.get('wht_amount') or 0)
    if choice == 'custom':
        rate = cleaned.get('wht_rate')
        if rate is None:
            raise ValueError('กรุณาระบุอัตราหัก ณ ที่จ่าย')
    elif choice:
        try:
            rate = Decimal(str(choice))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError('อัตราหัก ณ ที่จ่ายไม่ถูกต้อง')
    else:
        raise ValueError('กรุณาเลือกอัตราหัก ณ ที่จ่าย')
    if rate <= 0:
        raise ValueError('อัตราหัก ณ ที่จ่ายต้องมากกว่า 0')
    return _money2(base_amount * rate / Decimal('100'))


def _build_auto_journal_lines(tenant, cleaned):
    """Build balanced journal lines for quick auto entry (VAT / WHT / offsets)."""
    source = cleaned['cash_account']
    offset = cleaned['offset_account']
    vat_account = cleaned.get('vat_account') if cleaned.get('use_vat') else None
    wht_account = cleaned.get('wht_account') if cleaned.get('use_wht') else None
    entry_side = cleaned.get('entry_side') or auto_journal_account_side(source)
    amount = _money2(cleaned['amount'])
    vat_rate = get_tenant_vat_rate(tenant)
    vat_type = (cleaned.get('vat_type') or 'exclusive').strip() or 'exclusive'
    use_vat = bool(cleaned.get('use_vat') and vat_account)
    use_wht = bool(cleaned.get('use_wht') and wht_account)

    if use_vat and vat_rate > 0 and vat_type == 'inclusive':
        base = _money2(amount / (Decimal('1') + vat_rate))
        vat = _money2(amount - base)
    elif use_vat and vat_rate > 0:
        base = amount
        vat = _money2(base * vat_rate)
    else:
        base = amount
        vat = Decimal('0.00')

    wht = _auto_journal_wht_amount(cleaned, base) if use_wht else Decimal('0.00')
    if wht > (base + vat):
        raise ValueError('ยอดหัก ณ ที่จ่ายเกินยอดรายการ')

    description = cleaned['description']
    lines = []

    def add_line(account, debit=Decimal('0.00'), credit=Decimal('0.00')):
        debit = _money2(debit)
        credit = _money2(credit)
        if debit <= 0 and credit <= 0:
            return
        lines.append({
            'account': account,
            'code': account.code,
            'name': account.name,
            'debit': debit,
            'credit': credit,
        })

    if entry_side == 'credit':
        add_line(source, credit=base)
    else:
        add_line(source, debit=base)

    if vat > 0 and vat_account:
        vat_side = auto_journal_account_side(vat_account)
        if vat_side == 'credit':
            add_line(vat_account, credit=vat)
        else:
            add_line(vat_account, debit=vat)

    if wht > 0 and wht_account:
        wht_side = auto_journal_account_side(wht_account)
        if wht_side == 'credit':
            add_line(wht_account, credit=wht)
        else:
            add_line(wht_account, debit=wht)

    total_dr = sum((line['debit'] for line in lines), Decimal('0.00'))
    total_cr = sum((line['credit'] for line in lines), Decimal('0.00'))
    residual = _money2(total_dr - total_cr)
    if residual > 0:
        add_line(offset, credit=residual)
    elif residual < 0:
        add_line(offset, debit=abs(residual))

    total_dr = sum((line['debit'] for line in lines), Decimal('0.00'))
    total_cr = sum((line['credit'] for line in lines), Decimal('0.00'))
    if abs(total_dr - total_cr) > Decimal('0.01'):
        raise ValueError(f'รายการไม่สมดุล เดบิต {total_dr:,.2f} / เครดิต {total_cr:,.2f}')
    if len(lines) < 2:
        raise ValueError('กรุณาเลือกบัญชีให้ครบเพื่อลงรายการ')

    meta = {
        'base': base,
        'vat': vat,
        'wht': wht,
        'gross': _money2(base + vat),
        'net': _money2(base + vat - wht),
        'entry_side': entry_side,
        'vat_type': vat_type if use_vat else '',
        'use_vat': use_vat,
        'use_wht': use_wht,
        'description': description,
        'total_debit': total_dr,
        'total_credit': total_cr,
    }
    return lines, meta


def _auto_journal_attachment_files(request):
    files = []
    for uploaded in list(request.FILES.getlist('attachments')) + [
        request.FILES.get('attachment_1'),
        request.FILES.get('attachment_2'),
    ]:
        if uploaded and uploaded not in files:
            files.append(uploaded)
    if len(files) > 2:
        raise ValueError('แนบไฟล์ได้สูงสุด 2 ไฟล์ (ใบเสร็จ/ใบกำกับ และใบสั่งซื้อ/ใบแจ้งหนี้)')
    return files


def auto_journal_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    auto_form = QuickCashEntryForm(
        request.POST or None,
        initial={'jdate': date.today(), 'entry_side': 'debit', 'vat_type': 'exclusive', 'wht_rate_choice': '3'},
        tenant=tenant,
    )
    preview = None
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.POST.get('preview_only') == '1'
    if request.method == 'POST' and auto_form.is_valid():
        try:
            lines, meta = _build_auto_journal_lines(tenant, auto_form.cleaned_data)
        except ValueError as exc:
            if is_ajax:
                return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
            messages.error(request, str(exc))
        else:
            if is_ajax:
                return JsonResponse({
                    'ok': True,
                    'jdate': auto_form.cleaned_data['jdate'].isoformat(),
                    'description': meta['description'],
                    'base': f"{meta['base']:.2f}",
                    'vat': f"{meta['vat']:.2f}",
                    'wht': f"{meta['wht']:.2f}",
                    'gross': f"{meta['gross']:.2f}",
                    'net': f"{meta['net']:.2f}",
                    'total_debit': f"{meta['total_debit']:.2f}",
                    'total_credit': f"{meta['total_credit']:.2f}",
                    'lines': [
                        {
                            'code': line['code'],
                            'name': line['name'],
                            'debit': f"{line['debit']:.2f}",
                            'credit': f"{line['credit']:.2f}",
                        }
                        for line in lines
                    ],
                })
            if request.POST.get('confirm') == 'yes':
                try:
                    attachments = _auto_journal_attachment_files(request)
                except ValueError as exc:
                    messages.error(request, str(exc))
                else:
                    invalid = []
                    valid_files = []
                    for uploaded in attachments:
                        ok, error_message = _validate_journal_attachment(uploaded)
                        if ok:
                            valid_files.append(uploaded)
                        else:
                            invalid.append(f'{uploaded.name}: {error_message}')
                    if invalid and not valid_files and attachments:
                        messages.error(request, 'ไฟล์แนบไม่ถูกต้อง: ' + ' · '.join(invalid))
                    else:
                        description = meta['description']
                        jdate = auto_form.cleaned_data['jdate']
                        post_lines = [
                            (line['code'], description, line['debit'], line['credit'])
                            for line in lines
                        ]
                        journal = post_journal(
                            jdate, description, post_lines, 'quick_cash',
                            auto_form.cleaned_data.get('entry_side') or '',
                            tenant=tenant, user=request.user, force_virtual=True,
                        )
                        saved_count = 0
                        attach_errors = list(invalid)
                        if valid_files:
                            saved_count, save_errors = _save_journal_attachments(journal, valid_files)
                            attach_errors.extend(save_errors)
                        msg = f'บันทึกลงสมุดรายวันเสมือน {journal.entry_no} แล้ว — กด Post เพื่อลงสมุดจริง'
                        if saved_count:
                            msg = f'{msg} (แนบไฟล์ {saved_count} ไฟล์)'
                        messages.success(request, msg)
                        for error_message in attach_errors:
                            messages.warning(request, error_message)
                        return tenant_redirect(request, 'accounting:virtual_journals')
            preview = {
                'jdate': auto_form.cleaned_data['jdate'],
                'description': meta['description'],
                'amount': auto_form.cleaned_data['amount'],
                'base': meta['base'],
                'vat': meta['vat'],
                'wht': meta['wht'],
                'net': meta['net'],
                'lines': lines,
            }
    elif request.method == 'POST' and is_ajax:
        errors = []
        for field, field_errors in auto_form.errors.items():
            errors.extend([str(err) for err in field_errors])
        return JsonResponse({'ok': False, 'error': ' · '.join(errors) or 'กรุณาตรวจสอบข้อมูลที่กรอก'}, status=400)
    try:
        fixed_assets = list(FixedAsset.objects.filter(tenant=tenant, is_active=True).order_by('asset_code'))
    except ProgrammingError:
        fixed_assets = []
    accumulated_depreciation_account = Account.objects.filter(
        tenant=tenant,
        is_active=True,
    ).filter(
        Q(code='1502') | Q(name__icontains='ค่าเสื่อมราคาสะสม')
    ).order_by('code').first()
    auto_journal_accounts = list(auto_form.fields['cash_account'].queryset)

    def _existing_account_id(*, codes=None, keywords=None, account_types=None, exclude_keywords=None):
        qs = [a for a in auto_journal_accounts]
        if account_types:
            qs = [a for a in qs if a.type in account_types]
        if exclude_keywords:
            lowered = tuple(k.lower() for k in exclude_keywords)
            qs = [a for a in qs if not any(k in (a.name or '').lower() for k in lowered)]
        if keywords:
            for keyword in keywords:
                key = keyword.lower()
                for acc in qs:
                    if key in (acc.name or '').lower():
                        return str(acc.id)
        if codes:
            code_set = set(codes)
            for acc in qs:
                if acc.code in code_set:
                    return str(acc.id)
        return ''

    vat_input_id = _existing_account_id(
        codes=['1401', '1133', '1600'],
        keywords=['ภาษีมูลค่าเพิ่มซื้อ', 'ภาษีซื้อ', 'vat input'],
        account_types=['asset'],
        exclude_keywords=['หัก ณ ที่จ่าย'],
    )
    vat_output_id = _existing_account_id(
        codes=['2201', '2200'],
        keywords=['ภาษีมูลค่าเพิ่มขาย', 'ภาษีขายรอนำส่ง', 'ภาษีขาย'],
        account_types=['liability'],
        exclude_keywords=['ซื้อ', 'รอเครดิต'],
    )
    wht_payable_id = _existing_account_id(
        codes=['2202', '2210', '2105'],
        keywords=['ภาษีหัก ณ ที่จ่าย', 'หัก ณ ที่จ่ายค้าง', 'ภงด'],
        account_types=['liability'],
        exclude_keywords=['รอเครดิต', 'ถูกหัก'],
    )
    wht_receivable_id = _existing_account_id(
        codes=['1402'],
        keywords=['หัก', 'รอเครดิต'],
        account_types=['asset'],
    )
    company_setting = get_company_setting_safe(tenant)
    vat_rate_percent = Decimal(str(getattr(company_setting, 'vat_rate', None) or '7'))
    auto_journal_account_rules = {
        str(account.id): {
            'type': account.type,
            'normal': account.normal,
            'defaultSide': auto_journal_account_side(account),
            'isCashOrBank': is_cash_or_bank_account(account),
        }
        for account in auto_journal_accounts
    }
    context = {
        'section': 'auto_journal',
        'form': auto_form,
        'preview': preview,
        'fixed_assets': fixed_assets,
        'accumulated_depreciation_account': accumulated_depreciation_account,
        'auto_journal_account_rules': auto_journal_account_rules,
        'vat_input_account_id': vat_input_id,
        'vat_output_account_id': vat_output_id,
        'wht_payable_account_id': wht_payable_id,
        'wht_receivable_account_id': wht_receivable_id,
        'vat_rate_percent': vat_rate_percent,
        'thb': thb,
    }
    return render(request, 'accounting/auto_journal.html', context)


JOURNAL_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
JOURNAL_ATTACHMENT_ALLOWED_TYPES = {
    'image/jpeg', 'image/png', 'image/gif', 'image/webp', 'image/bmp', 'application/pdf',
}
JOURNAL_ATTACHMENT_ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp', '.pdf'}

ELECTRICITY_BILL_FILE_MAX_SIZE = 10 * 1024 * 1024
ELECTRICITY_BILL_FILE_ALLOWED_TYPES = {'image/jpeg', 'image/png', 'application/pdf'}
ELECTRICITY_BILL_FILE_ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.pdf'}

PURCHASE_ATTACHMENT_MAX_SIZE = 10 * 1024 * 1024
PURCHASE_ATTACHMENT_ALLOWED_TYPES = {
    'image/jpeg', 'image/jpg', 'image/pjpeg', 'image/png', 'application/pdf',
}
PURCHASE_ATTACHMENT_ALLOWED_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.pdf'}


def _validate_journal_attachment(uploaded_file):
    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower()
    extension = Path(uploaded_file.name).suffix.lower()
    if content_type not in JOURNAL_ATTACHMENT_ALLOWED_TYPES and extension not in JOURNAL_ATTACHMENT_ALLOWED_EXTENSIONS:
        return False, 'รองรับเฉพาะไฟล์รูปภาพ (JPG, PNG, GIF, WEBP) หรือ PDF'
    if uploaded_file.size > JOURNAL_ATTACHMENT_MAX_SIZE:
        return False, 'ขนาดไฟล์ต้องไม่เกิน 10 MB'
    return True, ''


def _save_journal_attachments(journal, uploaded_files):
    saved = 0
    errors = []
    for uploaded_file in uploaded_files:
        ok, error_message = _validate_journal_attachment(uploaded_file)
        if not ok:
            errors.append(f'{uploaded_file.name}: {error_message}')
            continue
        JournalAttachment.objects.create(
            journal=journal,
            file=uploaded_file,
            original_name=Path(uploaded_file.name).name,
            content_type=getattr(uploaded_file, 'content_type', ''),
        )
        saved += 1
    return saved, errors


def _delete_journal_attachments(journal):
    deleted = 0
    for attachment in list(journal.attachments.all()):
        try:
            if attachment.file:
                attachment.file.delete(save=False)
        except Exception:
            pass
        attachment.delete()
        deleted += 1
    return deleted


def _replace_journal_attachments(journal, uploaded_files):
    valid_files = []
    errors = []
    for uploaded_file in uploaded_files:
        ok, error_message = _validate_journal_attachment(uploaded_file)
        if not ok:
            errors.append(f'{uploaded_file.name}: {error_message}')
            continue
        valid_files.append(uploaded_file)
    if not valid_files:
        return 0, errors
    _delete_journal_attachments(journal)
    saved, save_errors = _save_journal_attachments(journal, valid_files)
    return saved, errors + save_errors


def _validate_electricity_bill_file(uploaded_file):
    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower()
    extension = Path(uploaded_file.name).suffix.lower()
    if content_type not in ELECTRICITY_BILL_FILE_ALLOWED_TYPES and extension not in ELECTRICITY_BILL_FILE_ALLOWED_EXTENSIONS:
        return False, 'รองรับเฉพาะไฟล์ PDF, JPG หรือ PNG'
    if uploaded_file.size > ELECTRICITY_BILL_FILE_MAX_SIZE:
        return False, 'ขนาดไฟล์ต้องไม่เกิน 10 MB'
    return True, ''


def _validate_purchase_attachment(uploaded_file):
    content_type = (getattr(uploaded_file, 'content_type', '') or '').lower()
    extension = Path(uploaded_file.name).suffix.lower()
    if content_type not in PURCHASE_ATTACHMENT_ALLOWED_TYPES and extension not in PURCHASE_ATTACHMENT_ALLOWED_EXTENSIONS:
        return False, 'รองรับเฉพาะไฟล์ PDF, JPG หรือ PNG'
    if uploaded_file.size > PURCHASE_ATTACHMENT_MAX_SIZE:
        return False, 'ขนาดไฟล์ต้องไม่เกิน 10 MB'
    return True, ''


def _apply_purchase_attachment(purchase, uploaded_file=None, clear=False):
    """Attach, replace, or clear a purchase attachment. Returns (ok, error_message)."""
    if clear and not uploaded_file:
        if purchase.attachment:
            purchase.attachment.delete(save=False)
        purchase.attachment = None
        purchase.attachment_name = ''
        purchase.attachment_content_type = ''
        return True, ''
    if not uploaded_file:
        return True, ''
    ok, error_message = _validate_purchase_attachment(uploaded_file)
    if not ok:
        return False, error_message
    if purchase.attachment:
        purchase.attachment.delete(save=False)
    purchase.attachment = uploaded_file
    purchase.attachment_name = Path(uploaded_file.name).name
    purchase.attachment_content_type = getattr(uploaded_file, 'content_type', '') or ''
    return True, ''


def _apply_purchase_payment_proof(purchase, uploaded_file=None):
    if not uploaded_file:
        return True, ''
    ok, error_message = _validate_purchase_attachment(uploaded_file)
    if not ok:
        return False, error_message
    if purchase.payment_proof:
        purchase.payment_proof.delete(save=False)
    purchase.payment_proof = uploaded_file
    purchase.payment_proof_name = Path(uploaded_file.name).name
    purchase.payment_proof_content_type = getattr(uploaded_file, 'content_type', '') or ''
    return True, ''


def _apply_payment_attachment(payment, uploaded_file=None):
    if not uploaded_file:
        return True, ''
    ok, error_message = _validate_purchase_attachment(uploaded_file)
    if not ok:
        return False, error_message
    if payment.attachment:
        payment.attachment.delete(save=False)
    payment.attachment = uploaded_file
    payment.attachment_name = Path(uploaded_file.name).name
    payment.attachment_content_type = getattr(uploaded_file, 'content_type', '') or ''
    return True, ''


def journals_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    header_form = JournalHeaderForm(request.POST or None, initial={'jdate': date.today()})
    reverse_preview = None
    delete_preview = None
    action = request.POST.get('action')
    selected_journal_ids = []
    if request.method == 'POST':
        for raw_id in request.POST.getlist('selected_journal_ids'):
            if str(raw_id).isdigit():
                selected_journal_ids.append(int(raw_id))
    if request.method == 'POST' and request.POST.get('action') == 'create_journal' and header_form.is_valid():
        from .rd_compliance import require_editor_for_post
        editor_block = require_editor_for_post(request)
        if editor_block:
            messages.error(request, editor_block)
            return tenant_redirect(request, 'accounting:journals')
        account_codes = request.POST.getlist('account_code')
        descriptions = request.POST.getlist('line_description')
        debits = request.POST.getlist('debit')
        credits = request.POST.getlist('credit')
        lines = []
        total_dr = Decimal('0.00')
        total_cr = Decimal('0.00')
        for account_code, line_desc, debit, credit in zip(account_codes, descriptions, debits, credits):
            dr = Decimal(debit or '0')
            cr = Decimal(credit or '0')
            if account_code and (dr > 0 or cr > 0):
                lines.append((account_code, line_desc, dr, cr))
                total_dr += dr
                total_cr += cr
        if lines and abs(total_dr - total_cr) < Decimal('0.01'):
            try:
                journal = post_journal(
                    header_form.cleaned_data['jdate'],
                    header_form.cleaned_data['description'],
                    lines,
                    tenant=tenant,
                    user=request.user,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:journals')
            try:
                from .audit_trail import snapshot_journal
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='journal.create',
                    obj=journal,
                    object_type='Journal',
                    after_data=snapshot_journal(journal),
                    request=request,
                    summary=f'บันทึกรายการบัญชี {journal.entry_no}',
                )
            except Exception:
                pass
            attachments = request.FILES.getlist('attachments')
            if journal.is_posted:
                msg = f'บันทึกรายการ {journal.entry_no} แล้ว'
                if attachments:
                    saved_count, attachment_errors = _save_journal_attachments(journal, attachments)
                    if saved_count:
                        msg = f'{msg} (แนบไฟล์ {saved_count} ไฟล์)'
                    for error_message in attachment_errors:
                        messages.warning(request, error_message)
                messages.success(request, msg)
                return tenant_redirect(request, 'accounting:journals')
            if attachments:
                saved_count, attachment_errors = _save_journal_attachments(journal, attachments)
                if saved_count:
                    messages.success(request, f'บันทึกลงสมุดเสมือน {journal.entry_no} แล้ว (แนบไฟล์ {saved_count} ไฟล์) — กด Post เพื่อลงสมุดจริง')
                else:
                    messages.success(request, f'บันทึกลงสมุดเสมือน {journal.entry_no} แล้ว — กด Post เพื่อลงสมุดจริง')
                for error_message in attachment_errors:
                    messages.warning(request, error_message)
            else:
                messages.success(request, f'บันทึกลงสมุดเสมือน {journal.entry_no} แล้ว — กด Post เพื่อลงสมุดจริง')
            return tenant_redirect(request, 'accounting:virtual_journals')
        messages.error(request, 'Journal ไม่สมดุล หรือไม่มีรายการ')
    if request.method == 'POST' and action == 'attach_journal_files':
        journal_id = request.POST.get('journal_id')
        journal = None
        if str(journal_id or '').isdigit():
            journal = Journal.objects.filter(tenant=tenant, is_posted=True, id=int(journal_id)).first()
        if not journal:
            messages.error(request, 'ไม่พบรายการที่ต้องการแนบไฟล์')
            return tenant_redirect(request, 'accounting:journals')
        uploaded_files = list(request.FILES.getlist('attachments'))
        if not uploaded_files:
            messages.error(request, 'กรุณาเลือกไฟล์ที่ต้องการแนบ')
            return tenant_redirect(request, 'accounting:journals')
        had_existing = journal.attachments.exists()
        saved_count, attachment_errors = _replace_journal_attachments(journal, uploaded_files)
        if saved_count:
            if had_existing:
                messages.success(request, f'แทนที่ไฟล์แนบของ {journal.entry_no} แล้ว ({saved_count} ไฟล์)')
            else:
                messages.success(request, f'แนบไฟล์ประกอบ {journal.entry_no} แล้ว ({saved_count} ไฟล์)')
        else:
            messages.error(request, 'ไม่สามารถแนบไฟล์ได้')
        for error_message in attachment_errors:
            messages.warning(request, error_message)
        return tenant_redirect(request, 'accounting:journals')
    if request.method == 'POST' and action == 'export_selected_journals_pdf':
        if not selected_journal_ids:
            messages.error(request, 'กรุณาเลือกรายการที่ต้องการพิมพ์')
            return tenant_redirect(request, 'accounting:journals')
        journals = list(
            Journal.objects.filter(tenant=tenant, is_posted=True, id__in=selected_journal_ids)
            .prefetch_related('lines__account', 'attachments')
            .order_by('jdate', 'id')
        )
        if not journals:
            messages.error(request, 'ไม่พบรายการที่เลือก')
            return tenant_redirect(request, 'accounting:journals')
        company_setting = get_company_setting_safe(tenant)
        content = export_journal_entries_pdf(journals, company_setting)
        if not content:
            messages.error(request, 'ไม่สามารถสร้างไฟล์ PDF ได้')
            return tenant_redirect(request, 'accounting:journals')
        return file_response(content, 'application/pdf', f'journals_{date.today().isoformat()}.pdf')
    if request.method == 'POST' and action == 'export_selected_journals_excel':
        if not selected_journal_ids:
            messages.error(request, 'กรุณาเลือกรายการที่ต้องการพิมพ์')
            return tenant_redirect(request, 'accounting:journals')
        journals = list(
            Journal.objects.filter(tenant=tenant, is_posted=True, id__in=selected_journal_ids)
            .prefetch_related('lines__account', 'attachments')
            .order_by('jdate', 'id')
        )
        if not journals:
            messages.error(request, 'ไม่พบรายการที่เลือก')
            return tenant_redirect(request, 'accounting:journals')
        company_setting = get_company_setting_safe(tenant)
        content = export_journal_entries_excel(journals, company_setting)
        return file_response(
            content,
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            f'journals_{date.today().isoformat()}.xlsx',
        )
    if request.method == 'POST' and action == 'reverse_journal_preview':
        selected_journal_id = selected_journal_ids[0] if selected_journal_ids else None
        if len(selected_journal_ids) > 1:
            messages.error(request, 'Reverse Entry เลือกได้ครั้งละ 1 รายการเท่านั้น')
        elif selected_journal_id:
            source = Journal.objects.filter(pk=selected_journal_id, tenant=tenant).first()
            if not source:
                messages.error(request, 'ไม่พบรายการที่เลือก')
            elif Journal.objects.filter(
                tenant=tenant, ref_type='reverse_entry', ref_id=str(source.id),
            ).exists():
                existing = (
                    Journal.objects.filter(
                        tenant=tenant, ref_type='reverse_entry', ref_id=str(source.id),
                    )
                    .order_by('id')
                    .values_list('entry_no', flat=True)
                )
                messages.error(
                    request,
                    f'{source.entry_no} มี Reverse Entry แล้ว ({", ".join(existing)}) '
                    '— ไม่สามารถ reverse ซ้ำได้ หากต้องการยกเลิก reverse ให้เลือกใบ Reverse นั้นแล้วทำ Reverse Entry อีกครั้ง',
                )
            else:
                from .services import assert_can_reverse_journal
                try:
                    assert_can_reverse_journal(tenant, source, date.today())
                except ValueError as exc:
                    messages.error(request, str(exc))
                else:
                    reverse_preview = build_reverse_journal_preview(selected_journal_id, tenant)
        else:
            messages.error(request, 'กรุณาเลือกเลขที่รายการที่ต้องการ reverse')
    if request.method == 'POST' and action == 'reverse_journal_confirm':
        selected_journal_id = request.POST.get('selected_journal_id')
        if selected_journal_id:
            source = Journal.objects.filter(pk=selected_journal_id, tenant=tenant).first()
            if not source:
                messages.error(request, 'ไม่พบรายการที่เลือก')
                return tenant_redirect(request, 'accounting:journals')
            if Journal.objects.filter(
                tenant=tenant, ref_type='reverse_entry', ref_id=str(source.id),
            ).exists():
                existing = (
                    Journal.objects.filter(
                        tenant=tenant, ref_type='reverse_entry', ref_id=str(source.id),
                    )
                    .order_by('id')
                    .values_list('entry_no', flat=True)
                )
                messages.error(
                    request,
                    f'{source.entry_no} มี Reverse Entry แล้ว ({", ".join(existing)}) — ไม่สร้างซ้ำ',
                )
                return tenant_redirect(request, 'accounting:journals')
            reverse_preview = build_reverse_journal_preview(selected_journal_id, tenant)
            reverse_lines = [
                (line['account'].code, line['description'], line['debit'], line['credit'])
                for line in reverse_preview['lines']
            ]
            from .audit_trail import snapshot_journal
            before = snapshot_journal(reverse_preview['journal'])
            try:
                from .services import assert_can_reverse_journal
                assert_can_reverse_journal(tenant, source, date.today())
                rev_journal = post_journal(
                    date.today(),
                    reverse_preview['description'],
                    reverse_lines,
                    'reverse_entry',
                    str(reverse_preview['journal'].id),
                    tenant=tenant,
                    user=request.user,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:journals')
            try:
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='journal.reverse',
                    obj=rev_journal,
                    object_type='Journal',
                    before_data=before,
                    after_data=snapshot_journal(rev_journal),
                    request=request,
                    summary=f"กลับรายการบัญชี {reverse_preview['journal'].entry_no}",
                )
            except Exception:
                pass
            messages.success(request, f"สร้าง Reverse Entry สำหรับ {reverse_preview['journal'].entry_no} แล้ว ({rev_journal.entry_no})")
            return tenant_redirect(request, 'accounting:journals')
        messages.error(request, 'กรุณาเลือกเลขที่รายการที่ต้องการ reverse')

    if request.method == 'POST' and action in ('delete_journals_preview', 'delete_journals_confirm'):
        messages.error(
            request,
            'ตามประกาศกรมสรรพากรฉบับที่ 89 ไม่สามารถลบรายการในสมุดรายวันทั่วไปได้ '
            '— กรุณาใช้ปุ่ม Reverse Entry เพื่อกลับรายการแทน',
        )
        return tenant_redirect(request, 'accounting:journals')

    date_filter = request.GET.get('date_filter', 'all')
    today = date.today()
    start_date = request.GET.get('start_date', '')
    end_date = request.GET.get('end_date', '')
    selected_month = (request.GET.get('month') or '').strip()
    filter_start = None
    filter_end = None

    if date_filter == 'today':
        filter_start = today
        filter_end = today
    elif date_filter == 'week':
        filter_start = today - timedelta(days=today.weekday())
        filter_end = today
    elif date_filter == 'month':
        filter_start = today.replace(day=1)
        filter_end = today
        selected_month = today.strftime('%Y-%m')
    elif date_filter == 'year':
        filter_start = date(today.year, 1, 1)
        filter_end = today
    elif date_filter == 'pick_month':
        if not selected_month:
            selected_month = today.strftime('%Y-%m')
        try:
            year_text, month_text = selected_month.split('-', 1)
            year_i, month_i = int(year_text), int(month_text)
            if not (1 <= month_i <= 12):
                raise ValueError('invalid month')
            filter_start = date(year_i, month_i, 1)
            filter_end = date(year_i, month_i, calendar.monthrange(year_i, month_i)[1])
            selected_month = f'{year_i:04d}-{month_i:02d}'
        except (TypeError, ValueError):
            messages.error(request, 'รูปแบบเดือนสำหรับตัวกรองไม่ถูกต้อง')
            date_filter = 'all'
            selected_month = ''
            filter_start = None
            filter_end = None
    elif date_filter == 'custom':
        try:
            filter_start = date.fromisoformat(start_date) if start_date else None
            filter_end = date.fromisoformat(end_date) if end_date else None
        except ValueError:
            messages.error(request, 'รูปแบบวันที่สำหรับตัวกรองไม่ถูกต้อง')
            filter_start = None
            filter_end = None
    else:
        date_filter = 'all'

    # Dropdown เดือน: จากเดือนแรกที่มีรายการ → เดือนปัจจุบัน (+เผื่ออนาคตเล็กน้อย)
    thai_months = (
        '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
        'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
    )
    month_choices = []
    earliest = (
        Journal.objects.filter(tenant=tenant, is_posted=True)
        .order_by('jdate')
        .values_list('jdate', flat=True)
        .first()
    )
    cursor = (earliest.replace(day=1) if earliest else today.replace(day=1))
    end_cursor = today.replace(day=1)
    # include a couple future months for entries dated ahead
    for _ in range(2):
        if end_cursor.month == 12:
            end_cursor = date(end_cursor.year + 1, 1, 1)
        else:
            end_cursor = date(end_cursor.year, end_cursor.month + 1, 1)
    # walk forward but list newest-first for the select
    months_asc = []
    guard = 0
    while cursor <= end_cursor and guard < 240:
        months_asc.append(cursor)
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
        guard += 1
    for mdate in reversed(months_asc):
        value = mdate.strftime('%Y-%m')
        label = f'{thai_months[mdate.month]} {mdate.year + 543}'
        month_choices.append({'value': value, 'label': label})
    if selected_month and not any(c['value'] == selected_month for c in month_choices):
        try:
            y, m = [int(x) for x in selected_month.split('-')[:2]]
            month_choices.insert(0, {
                'value': selected_month,
                'label': f'{thai_months[m]} {y + 543}',
            })
        except (TypeError, ValueError, IndexError):
            pass

    sort_by = request.GET.get('sort_by', 'jdate')
    sort_dir = request.GET.get('sort_dir', 'desc')
    hide_reversed = request.GET.get('hide_reversed') == '1'
    sort_map = {
        'entry_no': 'journal__entry_no',
        'jdate': 'journal__jdate',
        'description': 'journal__description',
        'account': 'account__code',
        'debit': 'debit',
        'credit': 'credit',
    }
    sort_field = sort_map.get(sort_by, 'journal__jdate')
    sort_prefix = '-' if sort_dir == 'desc' else ''

    journal_qs = JournalLine.objects.filter(
        journal__tenant=tenant, journal__is_posted=True,
    ).select_related('journal', 'account')
    if filter_start:
        journal_qs = journal_qs.filter(journal__jdate__gte=filter_start)
    if filter_end:
        journal_qs = journal_qs.filter(journal__jdate__lte=filter_end)
    if hide_reversed:
        reversed_source_ids_all = {
            int(ref_id)
            for ref_id in Journal.objects.filter(
                tenant=tenant, is_posted=True, ref_type='reverse_entry',
            ).values_list('ref_id', flat=True)
            if str(ref_id).isdigit()
        }
        journal_qs = journal_qs.exclude(
            Q(journal_id__in=reversed_source_ids_all) |
            Q(journal__ref_type='reverse_entry')
        )
    journals = journal_qs.order_by(f'{sort_prefix}{sort_field}', f'{sort_prefix}journal_id', f'{sort_prefix}id')[:200]
    journal_groups = []
    grouped = {}
    for line in journals:
        entry = grouped.setdefault(line.journal_id, {'journal': line.journal, 'lines': []})
        entry['lines'].append(line)
    journal_groups = list(grouped.values())
    journal_ids = [entry['journal'].id for entry in journal_groups]
    attachments_by_journal = {}
    if journal_ids:
        for attachment in JournalAttachment.objects.filter(journal_id__in=journal_ids):
            attachments_by_journal.setdefault(attachment.journal_id, []).append(attachment)
    reversed_source_ids = set()
    if journal_ids:
        reversed_source_ids = {
            int(ref_id)
            for ref_id in Journal.objects.filter(
                tenant=tenant,
                ref_type='reverse_entry',
                ref_id__in=[str(i) for i in journal_ids],
            ).values_list('ref_id', flat=True)
            if str(ref_id).isdigit()
        }
    reverse_source_ids = {
        int(entry['journal'].ref_id)
        for entry in journal_groups
        if (entry['journal'].ref_type or '') == 'reverse_entry' and str(entry['journal'].ref_id or '').isdigit()
    }
    reverse_source_entry_nos = {}
    if reverse_source_ids:
        reverse_source_entry_nos = dict(
            Journal.objects.filter(tenant=tenant, id__in=reverse_source_ids).values_list('id', 'entry_no')
        )
    for entry in journal_groups:
        entry['already_reversed'] = entry['journal'].id in reversed_source_ids
        if entry['already_reversed']:
            entry['reverse_entry_nos'] = list(
                Journal.objects.filter(
                    tenant=tenant,
                    ref_type='reverse_entry',
                    ref_id=str(entry['journal'].id),
                ).order_by('id').values_list('entry_no', flat=True)
            )
        else:
            entry['reverse_entry_nos'] = []
        src_id = None
        if (entry['journal'].ref_type or '') == 'reverse_entry' and str(entry['journal'].ref_id or '').isdigit():
            src_id = int(entry['journal'].ref_id)
        entry['reverses_journal_id'] = src_id
        entry['reverses_entry_no'] = reverse_source_entry_nos.get(src_id, '') if src_id else ''
    context = {
        'section': 'journals',
        'form': header_form,
        'accounts': Account.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'journals': journals,
        'journal_groups': journal_groups,
        'attachments_by_journal': attachments_by_journal,
        'reverse_preview': reverse_preview,
        'delete_preview': delete_preview,
        'is_superuser': bool(getattr(request.user, 'is_superuser', False)),
        'date_filter': date_filter,
        'selected_month': selected_month,
        'month_choices': month_choices,
        'start_date': start_date or (filter_start.isoformat() if filter_start and date_filter == 'custom' else ''),
        'end_date': end_date or (filter_end.isoformat() if filter_end and date_filter == 'custom' else ''),
        'filter_start': filter_start,
        'filter_end': filter_end,
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'hide_reversed': hide_reversed,
        'thb': thb,
        'line_count': range(4),
        'mobile_base_url': (
            getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
        ),
        'mobile_page_url': (
            (getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/'))
            + tenant_path(request, 'accounting:journals')
        ),
    }
    return render(request, 'accounting/journals.html', context)


def journal_attach_qr_view(request, journal_id):
    """PNG QR linking the phone straight to the dedicated capture page."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    journal = get_object_or_404(
        Journal, pk=journal_id, tenant=request.tenant, is_posted=True,
    )
    from io import BytesIO
    from urllib.parse import quote
    from .security_utils import make_journal_mobile_attach_token

    token = make_journal_mobile_attach_token(tenant_id=request.tenant.pk, journal_id=journal.id)
    mobile_base_url = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    page_url = (
        f'{mobile_base_url}'
        f'{tenant_path(request, "accounting:journal_mobile_attach", journal.id)}'
        f'?t={quote(token, safe="")}'
    )
    try:
        import qrcode
        image = qrcode.make(page_url)
        output = BytesIO()
        image.save(output, format='PNG')
        response = HttpResponse(output.getvalue(), content_type='image/png')
        response['Cache-Control'] = 'no-store'
        return response
    except Exception:
        return HttpResponse('QR unavailable', status=503)


def journal_mobile_attach_view(request, journal_id):
    """หน้าถ่ายรูป/แนบไฟล์สำหรับมือถือ (เปิดจากการสแกน QR) — ต้องมี signed token หรือเป็นสมาชิก tenant"""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    journal = get_object_or_404(Journal, pk=journal_id, tenant=tenant, is_posted=True)

    from urllib.parse import quote
    from .security_utils import (
        make_journal_mobile_attach_token,
        user_belongs_to_tenant,
        verify_journal_mobile_attach_token,
    )

    token = (request.GET.get('t') or request.POST.get('t') or '').strip()
    token_ok = verify_journal_mobile_attach_token(
        token, tenant_id=tenant.pk, journal_id=journal.id,
    )
    member_ok = user_belongs_to_tenant(request.user, tenant)
    if not token_ok and not member_ok:
        return HttpResponseForbidden(
            '<h1>403 Forbidden</h1><p>ลิงก์หมดอายุหรือไม่ถูกต้อง กรุณาสแกน QR ใหม่จากหน้าสมุดรายวัน</p>'
        )

    if not token:
        token = make_journal_mobile_attach_token(tenant_id=tenant.pk, journal_id=journal.id)
    post_url = (
        f'{tenant_path(request, "accounting:journal_mobile_attach", journal.id)}'
        f'?t={quote(token, safe="")}'
    )

    saved_count = 0
    errors = []
    if request.method == 'POST':
        uploaded_files = list(request.FILES.getlist('attachments'))
        if not uploaded_files:
            errors.append('กรุณาถ่ายรูปหรือเลือกไฟล์อย่างน้อย 1 ไฟล์')
        else:
            saved_count, errors = _save_journal_attachments(journal, uploaded_files)

    attachments = list(journal.attachments.all())
    return render(request, 'accounting/mobile_attach.html', {
        'page_title': f'แนบไฟล์ {journal.entry_no}',
        'heading': 'แนบไฟล์ประกอบรายการ',
        'doc_label': 'เลขที่รายการ',
        'doc_no': journal.entry_no,
        'doc_meta': f'{journal.jdate} · {journal.description}',
        'attachments': attachments,
        'post_url': post_url,
        'saved_count': saved_count,
        'errors': errors,
    })


def virtual_journals_view(request):
    """สมุดรายวันเสมือน — รายการที่ยังไม่ Post ลงสมุดจริง"""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    from .services import is_virtual_journal_enabled, commit_virtual_journal
    feature_on = is_virtual_journal_enabled(tenant)
    can_post = is_tenant_admin_user(request.user, tenant)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        selected_ids = []
        for raw_id in request.POST.getlist('selected_ids'):
            if str(raw_id).isdigit():
                selected_ids.append(int(raw_id))

        if action == 'post_selected':
            from .rd_compliance import require_editor_for_post
            editor_block = require_editor_for_post(request)
            if editor_block:
                messages.error(request, editor_block)
                return tenant_redirect(request, 'accounting:virtual_journals')
            if not can_post:
                messages.error(request, 'เฉพาะ Tenant Admin หรือ Superuser เท่านั้นที่สามารถ Post ได้')
                return tenant_redirect(request, 'accounting:virtual_journals')
            if not selected_ids:
                messages.error(request, 'กรุณาเลือกรายการที่ต้องการ Post')
                return tenant_redirect(request, 'accounting:virtual_journals')
            ok, fail = 0, 0
            for journal in Journal.objects.filter(tenant=tenant, is_posted=False, id__in=selected_ids).order_by('id'):
                try:
                    commit_virtual_journal(journal, user=request.user)
                    ok += 1
                except Exception as exc:
                    fail += 1
                    messages.error(request, f'Post {journal.entry_no} ไม่สำเร็จ: {exc}')
            if ok:
                messages.success(request, f'Post รายการสำเร็จ {ok} รายการ ไปยังสมุดรายวันทั่วไป')
            return tenant_redirect(request, 'accounting:virtual_journals')

        if action == 'post_one':
            from .rd_compliance import require_editor_for_post
            editor_block = require_editor_for_post(request)
            if editor_block:
                messages.error(request, editor_block)
                return tenant_redirect(request, 'accounting:virtual_journals')
            if not can_post:
                messages.error(request, 'เฉพาะ Tenant Admin หรือ Superuser เท่านั้นที่สามารถ Post ได้')
                return tenant_redirect(request, 'accounting:virtual_journals')
            journal = get_object_or_404(Journal, pk=request.POST.get('journal_id'), tenant=tenant, is_posted=False)
            try:
                commit_virtual_journal(journal, user=request.user)
                messages.success(request, f'Post {journal.entry_no} ไปยังสมุดรายวันทั่วไปแล้ว')
            except Exception as exc:
                messages.error(request, f'Post ไม่สำเร็จ: {exc}')
            return tenant_redirect(request, 'accounting:virtual_journals')

        if action == 'delete_one':
            journal = get_object_or_404(Journal, pk=request.POST.get('journal_id'), tenant=tenant, is_posted=False)
            from .services import assert_fiscal_month_open
            try:
                assert_fiscal_month_open(tenant, journal.jdate)
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:virtual_journals')
            label = journal.entry_no
            journal.delete()
            messages.success(request, f'ลบรายการเสมือน {label} แล้ว')
            return tenant_redirect(request, 'accounting:virtual_journals')

        if action == 'delete_selected':
            if not selected_ids:
                messages.error(request, 'กรุณาเลือกรายการที่ต้องการลบ')
                return tenant_redirect(request, 'accounting:virtual_journals')
            from .services import assert_fiscal_month_open
            blocked = []
            qs = Journal.objects.filter(tenant=tenant, is_posted=False, id__in=selected_ids)
            for journal in qs:
                try:
                    assert_fiscal_month_open(tenant, journal.jdate)
                except ValueError:
                    blocked.append(journal.entry_no)
            if blocked:
                messages.error(
                    request,
                    f'ลบไม่ได้ — เดือนปิดงวดแล้ว: {", ".join(blocked[:5])}'
                    f'{" …" if len(blocked) > 5 else ""} '
                    f'(Tenant Admin ต้องเปิดงบที่หน้าปีงบประมาณก่อน)',
                )
                return tenant_redirect(request, 'accounting:virtual_journals')
            deleted, _ = qs.delete()
            messages.success(request, f'ลบรายการเสมือนแล้ว ({deleted} รายการที่เกี่ยวข้อง)')
            return tenant_redirect(request, 'accounting:virtual_journals')

        if action == 'save_edit':
            journal = get_object_or_404(Journal, pk=request.POST.get('journal_id'), tenant=tenant, is_posted=False)
            jdate_raw = (request.POST.get('jdate') or '').strip()
            description = (request.POST.get('description') or '').strip()
            try:
                jdate_val = date.fromisoformat(jdate_raw) if jdate_raw else journal.jdate
            except ValueError:
                messages.error(request, 'รูปแบบวันที่ไม่ถูกต้อง')
                return tenant_redirect(request, 'accounting:virtual_journals')
            account_codes = request.POST.getlist('account_code')
            descriptions = request.POST.getlist('line_description')
            debits = request.POST.getlist('debit')
            credits = request.POST.getlist('credit')
            lines = []
            total_dr = Decimal('0.00')
            total_cr = Decimal('0.00')
            for account_code, line_desc, debit, credit in zip(account_codes, descriptions, debits, credits):
                dr = Decimal(debit or '0')
                cr = Decimal(credit or '0')
                if account_code and (dr > 0 or cr > 0):
                    lines.append((account_code, line_desc, dr, cr))
                    total_dr += dr
                    total_cr += cr
            if not lines or abs(total_dr - total_cr) >= Decimal('0.01'):
                messages.error(request, 'แก้ไขไม่สำเร็จ: รายการไม่สมดุลหรือไม่มีบรรทัด')
                return tenant_redirect(request, 'accounting:virtual_journals')
            from .models import Account as AccModel
            missing = [c for c, *_ in lines if not AccModel.objects.filter(tenant=tenant, code=c).exists()]
            if missing:
                messages.error(request, f'ไม่พบบัญชี: {", ".join(missing)}')
                return tenant_redirect(request, 'accounting:virtual_journals')
            from .services import assert_journal_editable
            try:
                assert_journal_editable(tenant, journal, new_jdate=jdate_val)
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:virtual_journals')
            journal.jdate = jdate_val
            journal.description = description or journal.description
            journal.save(update_fields=['jdate', 'description'])
            journal.lines.all().delete()
            JournalLine.objects.bulk_create([
                JournalLine(
                    journal=journal,
                    account=AccModel.objects.get(tenant=tenant, code=code),
                    description=desc or '',
                    debit=dr,
                    credit=cr,
                )
                for code, desc, dr, cr in lines
            ])
            messages.success(request, f'แก้ไขรายการเสมือน {journal.entry_no} แล้ว')
            return tenant_redirect(request, 'accounting:virtual_journals')

    # รายการเสมือนที่วันที่เอกสารเกินเกณฑ์นี้ยังไม่ Post → เตือนให้ Post
    VJ_STALE_DAYS = VIRTUAL_JOURNAL_STALE_DAYS
    today = timezone.localdate()
    stale_cutoff = today - timedelta(days=VJ_STALE_DAYS)

    rows = list(
        Journal.objects.filter(tenant=tenant, is_posted=False)
        .prefetch_related('lines__account', 'attachments')
        .order_by('jdate', 'id')[:300]
    )
    stale_count = 0
    oldest_stale_days = 0
    for journal in rows:
        journal.total_debit = sum((ln.debit or Decimal('0')) for ln in journal.lines.all())
        journal.total_credit = sum((ln.credit or Decimal('0')) for ln in journal.lines.all())
        age_days = (today - journal.jdate).days if journal.jdate else 0
        journal.age_days = max(0, age_days)
        journal.is_stale = journal.jdate is not None and journal.jdate <= stale_cutoff
        if journal.is_stale:
            stale_count += 1
            oldest_stale_days = max(oldest_stale_days, journal.age_days)

    return render(request, 'accounting/virtual_journals.html', {
        'section': 'virtual_journals',
        'rows': rows,
        'accounts': Account.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'can_post': can_post,
        'feature_on': feature_on,
        'thb': thb,
        'pending_count': len(rows),
        'stale_count': stale_count,
        'stale_days': VJ_STALE_DAYS,
        'oldest_stale_days': oldest_stale_days,
        'stale_cutoff': stale_cutoff,
    })


def _get_journal_for_export(request, journal_id):
    return get_object_or_404(
        Journal.objects.prefetch_related('lines__account', 'attachments'),
        pk=journal_id,
        tenant=request.tenant,
    )


def export_journal_entry_excel_view(request, journal_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    journal = _get_journal_for_export(request, journal_id)
    lines = list(journal.lines.all())
    attachments = list(journal.attachments.all())
    company_setting = get_company_setting_safe(request.tenant)
    content = export_journal_entry_excel(journal, lines, attachments, company_setting)
    return file_response(
        content,
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        f'journal_{journal.entry_no}.xlsx',
    )


def export_journal_entry_pdf_view(request, journal_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    journal = _get_journal_for_export(request, journal_id)
    lines = list(journal.lines.all())
    attachments = list(journal.attachments.all())
    company_setting = get_company_setting_safe(request.tenant)
    content = export_journal_entry_pdf(journal, lines, attachments, company_setting)
    return file_response(content, 'application/pdf', f'journal_{journal.entry_no}.pdf')


def inventory_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    active_filter = _inventory_active_filter_params(request)
    try:
        from .warehouse_stock import ensure_default_warehouse
        ensure_default_warehouse(tenant)
    except Exception:
        pass
    product_units = ensure_tenant_product_units(tenant)
    unit_choices = [u.name for u in product_units]
    product_form = ProductForm(
        request.POST or None,
        request.FILES or None,
        prefix='product',
        unit_choices=unit_choices,
        tenant=tenant,
    )
    adjustment_form = StockAdjustmentForm(request.POST or None, prefix='adjust')
    show_moves_modal = request.GET.get('show_moves') == '1'
    selected_product_ids = _stock_move_product_ids_from_request(request)
    filter_params = _stock_moves_filter_params(request) if show_moves_modal else {
        'moves_date_filter': 'all',
        'move_month': '',
        'moves_start_date': '',
        'moves_end_date': '',
        'filter_start': None,
        'filter_end': None,
        'filter_end_exclusive': None,
    }
    moves_qs = StockMove.objects.filter(tenant=tenant).select_related('product').order_by('-id')
    if show_moves_modal and selected_product_ids:
        moves_qs = moves_qs.filter(product_id__in=selected_product_ids)
    if show_moves_modal:
        moves_qs = _filter_stock_moves_queryset(moves_qs, filter_params)
    selected_move_products = []
    if selected_product_ids:
        selected_move_products = list(
            Product.objects.filter(tenant=tenant, pk__in=selected_product_ids).order_by('code')
        )
    moves_limit = 500 if (selected_product_ids or filter_params['moves_date_filter'] != 'all') else 100
    moves_query_string = _stock_moves_query_dict(selected_product_ids, filter_params, include_show_moves=True)
    moves_export_query_string = _stock_moves_query_dict(selected_product_ids, filter_params)
    if request.method == 'POST':
        if request.POST.get('action') == 'import_products':
            uploaded_file = request.FILES.get('product_file')
            if not uploaded_file:
                messages.error(request, 'กรุณาเลือกไฟล์ Excel สำหรับนำเข้าสินค้า')
                return _inventory_redirect(request)
            try:
                summary = import_products_from_excel(uploaded_file, tenant)
                messages.success(
                    request,
                    f'นำเข้าสินค้าเรียบร้อย: เพิ่ม {summary["created"]} รายการ, '
                    f'อัปเดต {summary["updated"]} รายการ, ข้าม {summary["skipped"]} รายการ'
                )
                if summary['errors']:
                    messages.warning(request, ' / '.join(summary['errors'][:5]))
            except Exception as exc:
                messages.error(request, f'นำเข้าไฟล์สินค้าไม่สำเร็จ: {exc}')
            return _inventory_redirect(request)
        if request.POST.get('action') == 'create_product' and product_form.is_valid():
            product = product_form.save(commit=False)
            product.tenant = tenant
            product.save()
            _save_inventory_gallery_images(request, tenant, product)
            messages.success(request, 'เพิ่มสินค้าแล้ว')
            return _inventory_redirect(request)
        if request.POST.get('action') == 'toggle_product':
            product = get_object_or_404(Product, pk=request.POST.get('product_id'), tenant=tenant)
            product.is_active = not product.is_active
            product.save(update_fields=['is_active'])
            state = 'เปิดใช้' if product.is_active else 'ปิดใช้'
            messages.success(request, f'{state}สินค้า {product.code} แล้ว')
            return _inventory_redirect(request)
        if request.POST.get('action') == 'edit_product':
            product = get_object_or_404(Product, pk=request.POST.get('product_id'), tenant=tenant)
            _apply_inventory_product_edit(request, tenant, product)
            messages.success(request, f'แก้ไขสินค้า {product.code} แล้ว')
            return _inventory_redirect(request)
        if request.POST.get('action') == 'adjust_stock' and adjustment_form.is_valid():
            from .warehouse_stock import get_warehouse_for_tenant, record_stock_move
            product = adjustment_form.cleaned_data['product']
            move_type = adjustment_form.cleaned_data['move_type']
            qty = adjustment_form.cleaned_data['qty']
            cost = adjustment_form.cleaned_data['cost']
            note = adjustment_form.cleaned_data['note']
            try:
                warehouse = get_warehouse_for_tenant(tenant, request.POST.get('warehouse_id'))
                record_stock_move(
                    tenant, product,
                    move_type=move_type,
                    qty=qty,
                    sdate=date.today(),
                    cost=cost,
                    ref_type='adjust',
                    note=note,
                    warehouse=warehouse,
                    allow_negative=True,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                return _inventory_redirect(request)
            amount = qty * cost
            if amount > 0:
                try:
                    inventory_code = _resolve_inventory_account(tenant)
                    if move_type == 'in':
                        cash_code = _resolve_cash_account('เงินสด', tenant)
                        post_journal(
                            date.today(),
                            f'รับสินค้า: {product.code}',
                            [(inventory_code, '', amount, 0), (cash_code, '', 0, amount)],
                            'stock_in',
                            str(product.id),
                            tenant=tenant,
                        )
                    else:
                        cogs_code = _resolve_cogs_account(tenant)
                        post_journal(
                            date.today(),
                            f'จ่ายสินค้า: {product.code}',
                            [(cogs_code, '', amount, 0), (inventory_code, '', 0, amount)],
                            'stock_out',
                            str(product.id),
                            tenant=tenant,
                        )
                except ValueError as exc:
                    messages.warning(request, f'ปรับสต็อคแล้ว แต่บันทึกบัญชีไม่ครบ: {exc}')
                    return _inventory_redirect(request)
            messages.success(request, f'ปรับสต็อค {product.code} ที่คลัง {warehouse.code} แล้ว')
            return _inventory_redirect(request)
    inventory_categories = _inventory_product_categories(tenant)
    has_ecommerce_category = _online_feature_flags()['has_ecommerce_category']
    product_qs = Product.objects.filter(tenant=tenant).prefetch_related('gallery_images')
    if active_filter == 'active':
        product_qs = product_qs.filter(is_active=True)
    elif active_filter == 'inactive':
        product_qs = product_qs.filter(is_active=False)
    if active_filter == 'all':
        product_qs = product_qs.order_by('-is_active', 'code')
    else:
        product_qs = product_qs.order_by('code')
    if has_ecommerce_category:
        product_qs = product_qs.select_related('ecommerce_category')
    context = {
        'section': 'inventory',
        'products': product_qs,
        'moves': moves_qs[:moves_limit] if show_moves_modal else [],
        'suppliers': Supplier.objects.filter(tenant=tenant).order_by('name'),
        'product_form': product_form,
        'product_units': product_units,
        'adjustment_form': adjustment_form,
        'warehouses': Warehouse.objects.filter(tenant=tenant, is_active=True).order_by('sort_order', 'code'),
        'show_moves_modal': show_moves_modal,
        'selected_product_ids': selected_product_ids,
        'selected_move_products': selected_move_products,
        'moves_date_filter': filter_params['moves_date_filter'],
        'move_month': filter_params['move_month'],
        'moves_start_date': filter_params['moves_start_date'],
        'moves_end_date': filter_params['moves_end_date'],
        'moves_filter_start': filter_params['filter_start'],
        'moves_filter_end': filter_params['filter_end'],
        'moves_query_string': moves_query_string,
        'moves_export_query_string': moves_export_query_string,
        'moves_limit': moves_limit,
        'thb': thb,
        'gallery_slots_empty': _inventory_gallery_slots(),
        'gallery_prefix_add': 'addGallery',
        'gallery_prefix_edit': 'editGallery',
        'has_ecommerce_category': has_ecommerce_category,
        'ecommerce_categories': inventory_categories,
        'active_filter': active_filter,
    }
    return render(request, 'accounting/inventory.html', context)


INVENTORY_GALLERY_SLOT_COUNT = 3


def _inventory_gallery_slots(product=None):
    """Build 3 gallery slot dicts for templates."""
    slots = [{'number': i, 'url': '', 'item_id': None} for i in range(1, INVENTORY_GALLERY_SLOT_COUNT + 1)]
    if product is None or not _online_feature_flags()['has_gallery']:
        return slots
    for idx, item in enumerate(product.gallery_images.order_by('sort_order', 'id')[:INVENTORY_GALLERY_SLOT_COUNT]):
        if idx < len(slots) and item.image:
            slots[idx]['url'] = item.image.url
            slots[idx]['item_id'] = item.id
    return slots


def _save_inventory_gallery_images(request, tenant, product):
    """Save up to 3 gallery images from gallery_image_1..3 file inputs."""
    if not _online_feature_flags()['has_gallery']:
        return
    existing = list(product.gallery_images.order_by('sort_order', 'id')[:INVENTORY_GALLERY_SLOT_COUNT])
    while len(existing) < INVENTORY_GALLERY_SLOT_COUNT:
        existing.append(None)

    for idx in range(INVENTORY_GALLERY_SLOT_COUNT):
        slot = idx + 1
        current = existing[idx]
        if request.POST.get(f'remove_gallery_{slot}') == 'on':
            if current:
                current.delete()
                existing[idx] = None
                current = None
        uploaded = request.FILES.get(f'gallery_image_{slot}')
        if not uploaded:
            continue
        if current:
            current.image = uploaded
            current.sort_order = idx
            current.save(update_fields=['image', 'sort_order'])
            existing[idx] = current
        else:
            created = ProductImage.objects.create(
                tenant=tenant,
                product=product,
                image=uploaded,
                sort_order=idx,
            )
            existing[idx] = created


def _apply_inventory_product_edit(request, tenant, product):
    """Update product fields from inventory edit form POST."""
    product.name = request.POST.get('name', product.name)
    product.unit = request.POST.get('unit', product.unit)
    product.cost = Decimal(request.POST.get('cost') or product.cost)
    product.price = Decimal(request.POST.get('price') or product.price)
    product.promo_price = Decimal(request.POST.get('promo_price') or product.promo_price or Decimal('0.00'))
    product.min_qty = Decimal(request.POST.get('min_qty') or product.min_qty)
    product.description = request.POST.get('description', product.description)
    product.specs = request.POST.get('specs', product.specs)
    product.storage_location = request.POST.get('storage_location', product.storage_location)
    product.barcode = request.POST.get('barcode', product.barcode)
    product.product_type = request.POST.get('product_type', product.product_type)
    if _online_feature_flags()['has_ecommerce_category']:
        product.ecommerce_category = _resolve_ecommerce_category(
            tenant, request.POST.get('ecommerce_category_id'),
        )
    product.online_visible = request.POST.get('online_visible') == 'on'
    product.is_active = request.POST.get('is_active') == 'on'
    if request.FILES.get('image'):
        product.image = request.FILES['image']
    product.save()
    _save_inventory_gallery_images(request, tenant, product)
    return product


def inventory_product_detail_view(request, product_id):
    """Internal product detail page (inventory module — not ecommerce storefront)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product = get_object_or_404(
        _inventory_product_queryset(tenant, include_gallery=True),
        pk=product_id,
    )
    if request.method == 'POST' and request.POST.get('action') == 'toggle_product':
        product.is_active = not product.is_active
        product.save(update_fields=['is_active'])
        state = 'เปิดใช้' if product.is_active else 'ปิดใช้'
        messages.success(request, f'{state}สินค้า {product.code} แล้ว')
        return tenant_redirect(request, 'accounting:inventory_product_detail', product.id)
    if request.method == 'POST' and request.POST.get('action') == 'edit_product':
        _apply_inventory_product_edit(request, tenant, product)
        messages.success(request, f'แก้ไขสินค้า {product.code} แล้ว')
        return tenant_redirect(request, 'accounting:inventory_product_detail', product.id)

    product_units = ensure_tenant_product_units(tenant)
    gallery_images = []
    seen_urls = set()
    if product.image:
        gallery_images.append(product.image)
        seen_urls.add(product.image.url)
    if _online_feature_flags()['has_gallery']:
        for item in product.gallery_images.all():
            if item.image and item.image.url not in seen_urls:
                gallery_images.append(item.image)
                seen_urls.add(item.image.url)
    recent_moves = (
        StockMove.objects.filter(tenant=tenant, product=product)
        .select_related('warehouse')
        .order_by('-id')[:15]
    )
    return render(request, 'accounting/inventory_product_detail.html', {
        'section': 'inventory',
        'product': product,
        'gallery_images': gallery_images,
        'recent_moves': recent_moves,
        'product_detail_url': _absolute_inventory_product_detail_url(request, product.id),
        'has_promo_price': _online_feature_flags()['has_promo_price'],
        'has_ecommerce_category': _online_feature_flags()['has_ecommerce_category'],
        'ecommerce_categories': _inventory_product_categories(tenant),
        'product_units': product_units,
        'gallery_slots': _inventory_gallery_slots(product),
        'gallery_prefix': 'detailGallery',
    })


def inventory_product_detail_pdf_view(request, product_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product = get_object_or_404(_inventory_product_queryset(tenant, include_gallery=True), pk=product_id)
    recent_moves = list(
        StockMove.objects.filter(tenant=tenant, product=product)
        .select_related('warehouse')
        .order_by('-id')[:15]
    )
    content = export_product_detail_pdf(
        product,
        company_setting=get_company_setting_safe(tenant),
        recent_moves=recent_moves,
        detail_url=_absolute_inventory_product_detail_url(request, product.id),
    )
    safe_code = re.sub(r'[^\w\-]+', '_', product.code or 'product')
    return file_response(content, 'application/pdf', f'product_{safe_code}.pdf')


def inventory_product_detail_qr_view(request, product_id):
    """PNG QR linking to the internal inventory product detail page."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product = get_object_or_404(_inventory_product_queryset(tenant), pk=product_id)
    from io import BytesIO

    page_url = _absolute_inventory_product_detail_url(request, product.id)
    try:
        import qrcode
        image = qrcode.make(page_url)
        output = BytesIO()
        image.save(output, format='PNG')
        response = HttpResponse(output.getvalue(), content_type='image/png')
        response['Cache-Control'] = 'no-store'
        response['Content-Disposition'] = f'inline; filename="product-{product.code}-qr.png"'
        return response
    except Exception:
        return HttpResponse('QR unavailable', status=503)


@transaction.atomic
def stock_issue_receive_view(request):
    """Standalone เบิกสินค้า / รับสินค้า / ย้ายคลัง, with optional Job Order on issue."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    from .cost_accounting import get_open_job_orders, issue_stock, receive_stock
    from .models import JobOrder
    from .warehouse_stock import ensure_default_warehouse, get_warehouse_for_tenant, list_active_warehouses, transfer_stock

    ensure_default_warehouse(tenant)
    warehouses = list(list_active_warehouses(tenant))

    if request.method == 'POST' and request.POST.get('action') == 'transfer_stock':
        product = get_object_or_404(
            Product, pk=request.POST.get('product_id'), tenant=tenant, is_active=True, product_type='product',
        )
        qty = Decimal(request.POST.get('qty', '0') or '0')
        note = (request.POST.get('note') or '').strip()
        sdate = request.POST.get('sdate') or date.today()
        try:
            from_wh = get_warehouse_for_tenant(tenant, request.POST.get('from_warehouse_id'))
            to_wh = get_warehouse_for_tenant(tenant, request.POST.get('to_warehouse_id'))
            out_move, _in_move = transfer_stock(
                tenant, product, qty, sdate, from_wh, to_wh, note=note,
            )
            messages.success(
                request,
                f'ย้าย {product.code} จำนวน {qty} จาก {from_wh.code} → {to_wh.code} ({out_move.ref_id})',
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        return _stock_issue_receive_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'create_stock_doc':
        doc_type = request.POST.get('doc_type', 'issue')
        product = get_object_or_404(
            Product, pk=request.POST.get('product_id'), tenant=tenant, is_active=True,
        )
        qty = Decimal(request.POST.get('qty', '0') or '0')
        cost = Decimal(request.POST.get('cost', product.cost or '0') or '0')
        note = (request.POST.get('note') or '').strip()
        sdate = request.POST.get('sdate') or date.today()
        warehouse = None
        try:
            warehouse = get_warehouse_for_tenant(tenant, request.POST.get('warehouse_id'))
        except ValueError as exc:
            messages.error(request, str(exc))
            return _stock_issue_receive_redirect(request)
        job_order = None
        job_order_id = request.POST.get('job_order_id')
        if doc_type == 'issue' and job_order_id:
            job_order = get_object_or_404(
                JobOrder, pk=job_order_id, tenant=tenant, status__in=['open', 'in_progress'],
            )
        try:
            if doc_type == 'receive':
                move = receive_stock(
                    tenant, product, qty, sdate, cost=cost, note=note, warehouse=warehouse,
                )
                amount = (move.qty * move.cost).quantize(Decimal('0.01'))
                if amount > 0:
                    try:
                        inventory_code = _resolve_inventory_account(tenant)
                        cash_code = _resolve_cash_account('เงินสด', tenant)
                        post_journal(
                            sdate,
                            f'รับสินค้า: {product.code} — {product.name}',
                            [(inventory_code, '', amount, 0), (cash_code, '', 0, amount)],
                            'stock_receive',
                            str(product.id),
                            tenant=tenant,
                        )
                    except ValueError as exc:
                        messages.warning(request, f'รับสินค้าแล้ว แต่บันทึกบัญชีไม่ครบ: {exc}')
                        return _stock_issue_receive_redirect(request)
                messages.success(
                    request,
                    f'รับสินค้า {product.code} จำนวน {qty} เข้าคลัง {warehouse.code} แล้ว',
                )
            else:
                result = issue_stock(
                    tenant, product, qty, sdate, note=note, job_order=job_order, warehouse=warehouse,
                )
                if job_order is None:
                    move = result
                    amount = (move.qty * move.cost).quantize(Decimal('0.01'))
                    if amount > 0:
                        try:
                            inventory_code = _resolve_inventory_account(tenant)
                            cogs_code = _resolve_cogs_account(tenant)
                            post_journal(
                                sdate,
                                f'เบิกสินค้า: {product.code} — {product.name}',
                                [(cogs_code, '', amount, 0), (inventory_code, '', 0, amount)],
                                'stock_issue',
                                str(product.id),
                                tenant=tenant,
                            )
                        except ValueError as exc:
                            messages.warning(request, f'เบิกสินค้าแล้ว แต่บันทึกบัญชีไม่ครบ: {exc}')
                            return _stock_issue_receive_redirect(request)
                    messages.success(
                        request,
                        f'เบิกสินค้า {product.code} จำนวน {qty} จากคลัง {warehouse.code} แล้ว',
                    )
                else:
                    messages.success(
                        request,
                        f'เบิกสินค้า {product.code} จำนวน {qty} จากคลัง {warehouse.code} เข้างาน {job_order.job_no} แล้ว',
                    )
        except ValueError as exc:
            messages.error(request, str(exc))
        return _stock_issue_receive_redirect(request)

    filter_params = _list_date_filter_params(request)
    request.session['stock_issue_receive_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    moves_qs = (
        StockMove.objects.filter(
            tenant=tenant,
            ref_type__in=['stock_issue', 'stock_receive', 'job_issue', 'transfer', 'dn_issue'],
        )
        .select_related('product', 'warehouse', 'transfer_warehouse')
    )
    if filter_params['filter_start']:
        moves_qs = moves_qs.filter(sdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        moves_qs = moves_qs.filter(sdate__lte=filter_params['filter_end'])
    moves = moves_qs.order_by('-sdate', '-id')[:500]
    products = Product.objects.filter(tenant=tenant, is_active=True, product_type='product').order_by('code')
    return render(request, 'accounting/stock_issue_receive.html', {
        'section': 'stock_issue_receive',
        'moves': moves,
        'products': products,
        'warehouses': warehouses,
        'open_job_orders': get_open_job_orders(tenant).select_related('product'),
        'today': date.today(),
        'thb': thb,
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    })


def delete_product_view(request, product_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product = get_object_or_404(Product, pk=product_id, tenant=tenant)
    if request.method == 'POST':
        product.is_active = False
        product.save(update_fields=['is_active'])
        messages.success(request, f'ลบสินค้า {product.code} แล้ว')
    return _inventory_redirect(request)


@transaction.atomic
def edit_purchase_view(request, purchase_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    purchase = get_object_or_404(
        Purchase.objects.prefetch_related('items__product').select_related('supplier', 'job_order', 'warehouse'),
        pk=purchase_id, tenant=tenant
    )
    if purchase.status == 'voided':
        messages.error(request, f'{purchase.pur_no} ถูกยกเลิกแล้ว ไม่สามารถแก้ไขได้')
        return tenant_redirect(request, 'accounting:purchases')
    from .rd_compliance import document_gl_locked, require_editor_for_post
    if document_gl_locked(purchase):
        messages.error(request, 
            'ใบซื้อนี้โอนเข้าบัญชีแยกประเภทแล้ว ห้ามแก้ไขโดยตรง ให้ใช้รายการปรับปรุงตามวิธีบัญชี'
        )
        return tenant_redirect(request, 'accounting:purchases')
    if request.method == 'POST' and request.POST.get('action') not in ('create_supplier', 'create_product'):
        editor_block = require_editor_for_post(request)
        if editor_block:
            messages.error(request, editor_block)
            return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)

    from .warehouse_stock import get_warehouse_for_tenant, list_active_warehouses
    product_units = ensure_tenant_product_units(tenant)
    unit_choices = [u.name for u in product_units]
    product_form = ProductForm(
        request.POST if request.method == 'POST' and request.POST.get('action') == 'create_product' else None,
        request.FILES if request.method == 'POST' and request.POST.get('action') == 'create_product' else None,
        prefix='product',
        unit_choices=unit_choices,
    )
    open_supplier_modal = False
    open_product_modal = False

    if request.method == 'POST' and request.POST.get('action') == 'create_supplier':
        supplier_form = SupplierForm(request.POST)
        if supplier_form.is_valid():
            supplier = supplier_form.save(commit=False)
            supplier.tenant = tenant
            supplier.code = _next_contact_code(Supplier, tenant, 'S')
            supplier.save()
            messages.success(request, f'เพิ่มผู้จำหน่าย "{supplier.name}" เรียบร้อยแล้ว')
            return tenant_redirect_with_query(
                request, 'accounting:edit_purchase',
                {'new_supplier_id': supplier.id},
                purchase_id=purchase.id,
            )
        open_supplier_modal = True
        messages.error(request, 'ไม่สามารถเพิ่มผู้จำหน่ายได้ กรุณาตรวจสอบข้อมูล')
    elif request.method == 'POST' and request.POST.get('action') == 'create_product':
        if product_form.is_valid():
            product = product_form.save(commit=False)
            product.tenant = tenant
            product.save()
            messages.success(request, f'เพิ่มสินค้า "{product.code}" เรียบร้อยแล้ว')
            return tenant_redirect_with_query(
                request, 'accounting:edit_purchase',
                {'new_product_id': product.id},
                purchase_id=purchase.id,
            )
        open_product_modal = True
        messages.error(request, 'ไม่สามารถเพิ่มสินค้าได้ กรุณาตรวจสอบข้อมูล')
    elif request.method == 'POST':
        from .audit_trail import snapshot_purchase
        before = snapshot_purchase(purchase)
        supplier = get_object_or_404(Supplier, pk=request.POST.get('supplier_id'), tenant=tenant)
        pdate = _parse_date_input(request.POST.get('pdate'))
        due_date = _parse_date_input(request.POST.get('due_date'), fallback=pdate)
        use_vat = request.POST.get('use_vat') == 'on'
        from .tax_compliance import resolve_document_use_vat
        use_vat = resolve_document_use_vat(tenant, use_vat, kind='purchase')
        note = request.POST.get('note', '')
        payment_type = request.POST.get('payment_type', 'credit')
        cash_account_code = request.POST.get('cash_account_code') or _resolve_cash_account(payment_type, tenant)
        is_immediate = payment_type != 'credit'
        job_order = None
        job_order_id = (request.POST.get('job_order_id') or '').strip()
        if job_order_id:
            job_order = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()
            if not job_order:
                messages.error(request, 'ไม่พบใบสั่งงานที่เลือก')
                return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
        try:
            receive_warehouse = get_warehouse_for_tenant(tenant, request.POST.get('warehouse_id'))
        except ValueError as exc:
            messages.error(request, str(exc))
            return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
        product_ids = request.POST.getlist('product_id')
        descriptions = request.POST.getlist('description')
        qtys = request.POST.getlist('qty')
        costs = request.POST.getlist('cost')
        units = request.POST.getlist('unit')
        was_received = bool(purchase.stock_received)
        old_journal = purchase.journal
        _reverse_ref_stock_moves(tenant, 'purchase', purchase.pur_no)
        if old_journal:
            purchase.journal = None
            purchase.save(update_fields=['journal'])
            _void_journal_with_reverse(tenant, old_journal, reverse_date=date.today())
        _discard_unposted_ref_journals(tenant, 'purchase', purchase.pur_no)
        purchase.items.all().delete()
        product_subtotal = Decimal('0.00')
        service_subtotal = Decimal('0.00')
        item_rows = []
        for product_id, description, qty, cost, unit in zip(product_ids, descriptions, qtys, costs, units):
            qty_value = _money2(qty)
            cost_value = _money2(cost)
            if qty_value <= 0:
                continue
            product = None
            if product_id:
                product = get_object_or_404(Product, pk=product_id, tenant=tenant)
            desc = (description or '').strip()
            if product and not desc:
                desc = product.name
            if not product and not desc:
                continue
            unit_val = (unit or '').strip()
            if not unit_val and product:
                unit_val = product.unit or ''
            amount = _money2(qty_value * cost_value)
            if product and product.product_type == 'product':
                product_subtotal += amount
            else:
                service_subtotal += amount
            item_rows.append((product, desc, qty_value, cost_value, amount, unit_val))
        if not item_rows:
            messages.error(request, 'กรุณาระบุรายการสินค้าอย่างน้อย 1 รายการ')
            return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
        product_subtotal = _money2(product_subtotal)
        service_subtotal = _money2(service_subtotal)
        subtotal = _money2(product_subtotal + service_subtotal)
        vat_type = (request.POST.get('vat_type') or 'exclusive').strip()
        if request.POST.get('inclusive_vat') == 'on':
            vat_type = 'inclusive'
        if vat_type not in ('inclusive', 'exclusive'):
            vat_type = 'exclusive'
        if use_vat:
            if vat_type == 'inclusive':
                total = subtotal
                vat = _money2(total * vat_rate / (Decimal('1.00') + vat_rate))
                subtotal = _money2(total - vat)
            else:
                vat = _money2(subtotal * vat_rate)
                total = _money2(subtotal + vat)
        else:
            vat = Decimal('0.00')
            total = subtotal
        doc_kind = (request.POST.get('doc_kind') or 'purchase').strip()
        if doc_kind not in dict(Purchase.DOC_KIND_CHOICES):
            doc_kind = 'purchase'
        withholding_tax = Decimal('0.00')
        if Purchase.is_wht_doc_kind(doc_kind):
            post = request.POST.copy()
            post['use_wht'] = 'on'
            try:
                withholding_tax, _ = _parse_sales_withholding(post, subtotal)
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
            if withholding_tax > total:
                messages.error(request, 'ภาษีหัก ณ ที่จ่ายต้องไม่เกินยอดรวม')
                return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
        has_ap_payment = Payment.objects.filter(tenant=tenant, purchase=purchase).exists()
        purchase.supplier = supplier
        purchase.pdate = pdate
        purchase.due_date = due_date
        purchase.doc_kind = doc_kind
        purchase.job_order = job_order
        purchase.warehouse = receive_warehouse
        purchase.subtotal = subtotal
        purchase.vat = vat
        purchase.total = total
        purchase.withholding_tax = withholding_tax
        purchase.vat_type = vat_type
        purchase.note = note
        if not has_ap_payment:
            if is_immediate:
                purchase.status = 'paid'
                purchase.payment_date = pdate
            else:
                purchase.status = 'issued'
                purchase.payment_date = None
        uploaded_attachment = request.FILES.get('attachment')
        clear_attachment = request.POST.get('clear_attachment') == 'on'
        ok, file_error = _apply_purchase_attachment(
            purchase, uploaded_file=uploaded_attachment, clear=clear_attachment,
        )
        if not ok:
            messages.error(request, file_error)
            return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
        uploaded_payment_proof = request.FILES.get('payment_proof')
        if request.POST.get('clear_payment_proof') == 'on' and not uploaded_payment_proof:
            if purchase.payment_proof:
                purchase.payment_proof.delete(save=False)
            purchase.payment_proof = None
            purchase.payment_proof_name = ''
            purchase.payment_proof_content_type = ''
        elif uploaded_payment_proof:
            ok, file_error = _apply_purchase_payment_proof(purchase, uploaded_file=uploaded_payment_proof)
            if not ok:
                messages.error(request, file_error)
                return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
        purchase.save()
        should_stock = was_received or (doc_kind == 'purchase' and is_immediate)
        stockable_count = 0
        for product, desc, qty_value, cost_value, amount, unit_val in item_rows:
            PurchaseItem.objects.create(
                purchase=purchase, product=product, description=desc,
                unit=unit_val, qty=qty_value, cost=cost_value, amount=amount,
            )
            if should_stock and product and product.product_type == 'product':
                _stock_in(
                    tenant, product, qty_value, pdate, cost=cost_value,
                    ref_type='purchase', ref_id=purchase.pur_no,
                    update_product_cost=True,
                    warehouse=receive_warehouse,
                )
                stockable_count += 1
        purchase.stock_received = bool(should_stock and stockable_count)
        if purchase.stock_received and not purchase.received_at:
            purchase.received_at = timezone.now()
        elif not purchase.stock_received:
            purchase.received_at = None
        purchase.save(update_fields=['stock_received', 'received_at'])
        should_post_journal = bool(old_journal) or Purchase.is_wht_doc_kind(doc_kind) or is_immediate
        if should_post_journal:
            result = _post_purchase_journal(
                tenant, purchase, post_data=request.POST, cash_account_code=cash_account_code,
            )
            if result.get('error'):
                messages.error(request, result['error'])
                return tenant_redirect(request, 'accounting:edit_purchase', purchase_id=purchase.id)
            if not result['ok']:
                try:
                    log_document_tax_audit(
                        tenant=tenant,
                        user=request.user,
                        action='purchase.edit',
                        obj=purchase,
                        object_type='Purchase',
                        before_data=before,
                        after_data=snapshot_purchase(purchase),
                        request=request,
                        summary=f'แก้ไขใบสั่งซื้อ {purchase.pur_no}',
                    )
                except Exception:
                    pass
                messages.warning(
                    request,
                    f'แก้ไข {purchase.pur_no} แล้ว — กรุณาเลือกบัญชีเพื่อลงรายการ',
                )
                return tenant_redirect_with_query(request, 'accounting:purchases', {'pick_accounts': purchase.id})
            purchase.journal = result['journal']
            purchase.save(update_fields=['journal'])
        from .cost_accounting import sync_purchase_job_costs
        sync_purchase_job_costs(tenant, purchase)
        try:
            log_document_tax_audit(
                tenant=tenant,
                user=request.user,
                action='purchase.edit',
                obj=purchase,
                object_type='Purchase',
                before_data=before,
                after_data=snapshot_purchase(purchase),
                request=request,
                summary=f'แก้ไขใบสั่งซื้อ {purchase.pur_no}',
            )
        except Exception:
            pass
        messages.success(request, f'แก้ไข{purchase.doc_kind_verb} {purchase.pur_no} สำเร็จ')
        return tenant_redirect(request, 'accounting:purchases')

    has_wht_certificate = False
    if withholding_tax_certificate_ready(tenant):
        has_wht_certificate = WithholdingTaxCertificate.objects.filter(
            tenant=tenant, purchase=purchase,
        ).exists()
    from .cost_accounting import get_open_job_orders
    open_jobs = list(get_open_job_orders(tenant).select_related('product'))
    if purchase.job_order_id and all(j.id != purchase.job_order_id for j in open_jobs):
        open_jobs.insert(0, purchase.job_order)
    selected_supplier_id = purchase.supplier_id
    try:
        if request.GET.get('new_supplier_id'):
            selected_supplier_id = int(request.GET.get('new_supplier_id'))
    except (TypeError, ValueError):
        pass
    inferred_payment_type = 'เงินสด' if purchase.status == 'paid' else 'credit'
    context = {
        'section': 'purchases',
        'purchase': purchase,
        'suppliers': Supplier.objects.filter(tenant=tenant).order_by('code', 'name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'product_units': product_units,
        'product_form': product_form,
        'open_job_orders': open_jobs,
        'warehouses': list_active_warehouses(tenant),
        'cash_accounts': Account.objects.filter(tenant=tenant, type='asset', is_active=True).order_by('code'),
        'purchase_account_fields': _purchase_form_account_fields(tenant),
        'vat_rate_percent': (vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        'inferred_payment_type': inferred_payment_type,
        'selected_supplier_id': selected_supplier_id,
        'open_supplier_modal': open_supplier_modal,
        'open_product_modal': open_product_modal,
        'thb': thb,
        'has_wht_certificate': has_wht_certificate,
        'today': date.today(),
    }
    return render(request, 'accounting/edit_purchase.html', context)


@transaction.atomic
def invoices_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    customer_form = CustomerForm(request.POST or None, prefix='customer')
    if request.method == 'POST' and request.POST.get('action') == 'create_customer' and customer_form.is_valid():
        customer = customer_form.save(commit=False)
        customer.tenant = tenant
        customer.code = _next_contact_code(Customer, tenant, 'C')
        customer.save()
        messages.success(request, 'เพิ่มลูกค้าแล้ว')
        return tenant_redirect(request, 'accounting:invoices')
    if request.method == 'POST' and request.POST.get('action') == 'create_invoice':
        customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'), tenant=tenant)
        idate = request.POST.get('idate')
        due_date = request.POST.get('due_date')
        use_vat = request.POST.get('use_vat') == 'on'
        from .tax_compliance import resolve_document_use_vat
        use_vat = resolve_document_use_vat(tenant, use_vat)
        note = request.POST.get('note', '')
        product_ids = request.POST.getlist('product_id')
        descriptions = request.POST.getlist('item_description')
        qtys = request.POST.getlist('qty')
        prices = request.POST.getlist('price')
        subtotal_before_discount = Decimal('0.00')
        item_rows = []
        for product_id, line_desc, qty, price in zip(product_ids, descriptions, qtys, prices):
            product = get_object_or_404(Product, pk=product_id, tenant=tenant)
            qty_value = Decimal(qty or '0')
            price_value = Decimal(price or '0')
            amount = qty_value * price_value
            subtotal_before_discount += amount
            item_rows.append((product, line_desc or product.name, qty_value, price_value, amount))
        discount_type, discount_percent, discount = _resolve_sales_discount(
            request.POST, subtotal_before_discount,
        )
        subtotal = subtotal_before_discount - discount
        vat = subtotal * vat_rate if use_vat else Decimal('0.00')
        total = subtotal + vat
        invoice = Invoice.objects.create(
            tenant=tenant, inv_no=next_no('INV', Invoice, 'inv_no', tenant),
            delivery_note_no=next_no('DN', Invoice, 'delivery_note_no', tenant),
            idate=idate, due_date=due_date, customer=customer,
            subtotal=subtotal_before_discount, discount=discount,
            discount_type=discount_type, discount_percent=discount_percent,
            vat=vat, total=total, status='issued', note=note,
        )
        for product, line_desc, qty_value, price_value, amount in item_rows:
            InvoiceItem.objects.create(invoice=invoice, product=product, description=line_desc, qty=qty_value, price=price_value, amount=amount)
            if product and product.product_type == 'product':
                _stock_out(
                    tenant, product, qty_value, idate, cost=product.cost,
                    ref_type='invoice', ref_id=invoice.inv_no,
                )
        lines = _build_sales_journal_lines(tenant, invoice, subtotal, post_data=request.POST, sale_mode='credit')
        try:
            journal = post_journal(idate, f'ขาย: {customer.name} | {invoice.inv_no}', lines, 'invoice', invoice.inv_no, tenant=tenant)
            invoice.journal = journal
            invoice.save(update_fields=['journal'])
            cogs_total = sum((row[0].cost or Decimal('0.00')) * row[2] for row in item_rows)
            if cogs_total > 0:
                cogs_code = pick_account_code(tenant, 'journal_cogs_account', request.POST, _resolve_cogs_account, ['cogs'])
                inv_code = pick_account_code(tenant, 'journal_inventory_cogs_account', request.POST, _resolve_inventory_account, ['asset'])
                if not cogs_code or not inv_code:
                    raise ValueError('กรุณาเลือกบัญชีต้นทุนขายและสินค้าคงเหลือ')
                post_journal(idate, f'ต้นทุนขาย: {invoice.inv_no}', [
                    (cogs_code, '', cogs_total, Decimal('0.00')),
                    (inv_code, '', Decimal('0.00'), cogs_total),
                ], 'cogs', invoice.inv_no, tenant=tenant)
        except ValueError as e:
            try:
                from .audit_trail import snapshot_invoice
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='invoice.create',
                    obj=invoice,
                    object_type='Invoice',
                    after_data=snapshot_invoice(invoice),
                    request=request,
                    summary=f'สร้างใบกำกับภาษี {invoice.inv_no}',
                )
            except Exception:
                pass
            messages.warning(request, f'ออกใบกำกับ {invoice.inv_no} สำเร็จ แต่บันทึกบัญชีไม่ครบ: {e}')
            return tenant_redirect(request, 'accounting:invoices')
        try:
            from .audit_trail import snapshot_invoice
            log_document_tax_audit(
                tenant=tenant,
                user=request.user,
                action='invoice.create',
                obj=invoice,
                object_type='Invoice',
                after_data=snapshot_invoice(invoice),
                request=request,
                summary=f'สร้างใบกำกับภาษี {invoice.inv_no}',
            )
        except Exception:
            pass
        messages.success(request, f'ออกใบกำกับ {invoice.inv_no} สำเร็จ')
        return tenant_redirect(request, 'accounting:invoices')
    context = {
        'section': 'invoices',
        'customer_form': customer_form,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'invoices': Invoice.objects.filter(tenant=tenant).select_related('customer').order_by('-id'),
        'line_count': range(3),
        'thb': thb,
        'today': date.today(),
        'sales_form_account_fields': _sales_form_account_fields(tenant),
    }
    return render(request, 'accounting/invoices.html', context)


def _create_purchase_from_request(request, tenant):
    """Create Purchase + items + stock + journal from POST. Returns result dict."""
    from .rd_compliance import require_editor_for_post
    editor_block = require_editor_for_post(request)
    if editor_block:
        return {'ok': False, 'error': editor_block}
    try:
        return _create_purchase_from_request_inner(request, tenant)
    except Exception as exc:
        return {'ok': False, 'error': f'ไม่สามารถบันทึกใบซื้อได้: {exc}'}


def _create_purchase_from_request_inner(request, tenant):
    vat_rate = get_tenant_vat_rate(tenant)
    supplier = get_object_or_404(Supplier, pk=request.POST.get('supplier_id'), tenant=tenant)
    pdate = _parse_date_input(request.POST.get('pdate'))
    due_date = _parse_date_input(request.POST.get('due_date'), fallback=pdate)
    use_vat = request.POST.get('use_vat') == 'on'
    from .tax_compliance import resolve_document_use_vat
    use_vat = resolve_document_use_vat(tenant, use_vat, kind='purchase')
    note = request.POST.get('note', '')
    payment_type = request.POST.get('payment_type', 'credit')
    cash_account_code = request.POST.get('cash_account_code') or _resolve_cash_account(payment_type, tenant)
    product_ids = request.POST.getlist('product_id')
    descriptions = request.POST.getlist('description')
    qtys = request.POST.getlist('qty')
    costs = request.POST.getlist('cost')
    units = request.POST.getlist('unit')
    product_subtotal = Decimal('0.00')
    service_subtotal = Decimal('0.00')
    item_rows = []
    for product_id, description, qty, cost, unit in zip(product_ids, descriptions, qtys, costs, units):
        qty_value = _money2(qty)
        cost_value = _money2(cost)
        if qty_value <= 0:
            continue
        product = None
        if product_id:
            product = get_object_or_404(Product, pk=product_id, tenant=tenant)
        desc = (description or '').strip()
        if product and not desc:
            desc = product.name
        if not product and not desc:
            continue
        unit_val = (unit or '').strip()
        if not unit_val and product:
            unit_val = product.unit or ''
        amount = _money2(qty_value * cost_value)
        if product and product.product_type == 'product':
            product_subtotal += amount
        else:
            service_subtotal += amount
        item_rows.append((product, desc, qty_value, cost_value, amount, unit_val))
    if not item_rows:
        return {'ok': False, 'error': 'กรุณาระบุรายการสินค้าอย่างน้อย 1 รายการ'}
    product_subtotal = _money2(product_subtotal)
    service_subtotal = _money2(service_subtotal)
    subtotal = _money2(product_subtotal + service_subtotal)
    vat_type = request.POST.get('vat_type', 'exclusive')
    if request.POST.get('inclusive_vat') == 'on':
        vat_type = 'inclusive'
    if use_vat:
        if vat_type == 'inclusive':
            total = subtotal
            vat = _money2(total * vat_rate / (Decimal('1.00') + vat_rate))
            subtotal = _money2(total - vat)
        else:
            vat = _money2(subtotal * vat_rate)
            total = _money2(subtotal + vat)
    else:
        vat = Decimal('0.00')
        total = subtotal
    doc_kind = (request.POST.get('doc_kind') or 'purchase').strip()
    if doc_kind not in dict(Purchase.DOC_KIND_CHOICES):
        doc_kind = 'purchase'
    withholding_tax = Decimal('0.00')
    if Purchase.is_wht_doc_kind(doc_kind):
        post = request.POST.copy()
        post['use_wht'] = 'on'
        try:
            withholding_tax, _ = _parse_sales_withholding(post, subtotal)
        except ValueError as exc:
            return {'ok': False, 'error': str(exc)}
        if withholding_tax > total:
            return {'ok': False, 'error': 'ภาษีหัก ณ ที่จ่ายต้องไม่เกินยอดรวม'}
    is_immediate = payment_type != 'credit'
    job_order = None
    job_order_id = request.POST.get('job_order_id')
    if job_order_id:
        job_order = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()
    from .warehouse_stock import get_warehouse_for_tenant
    try:
        receive_warehouse = get_warehouse_for_tenant(tenant, request.POST.get('warehouse_id'))
    except ValueError as exc:
        return {'ok': False, 'error': str(exc)}
    uploaded_attachment = request.FILES.get('attachment')
    if uploaded_attachment:
        ok, file_error = _validate_purchase_attachment(uploaded_attachment)
        if not ok:
            return {'ok': False, 'error': file_error}
    uploaded_payment_proof = request.FILES.get('payment_proof')
    if uploaded_payment_proof:
        ok, file_error = _validate_purchase_attachment(uploaded_payment_proof)
        if not ok:
            return {'ok': False, 'error': file_error}

    from .currency_fx import apply_fx_to_amounts, fx_journal_note, resolve_document_fx
    try:
        fx_currency, fx_rate, is_foreign = resolve_document_fx(
            tenant,
            currency_code=request.POST.get('currency_code'),
            exchange_rate=request.POST.get('exchange_rate'),
            doc_date=pdate,
        )
    except ValueError as exc:
        return {'ok': False, 'error': str(exc)}
    foreign_subtotal, foreign_vat, foreign_total = subtotal, vat, total
    base_subtotal, base_vat, base_total, foreign_subtotal, foreign_vat, foreign_total = apply_fx_to_amounts(
        foreign_subtotal=foreign_subtotal,
        foreign_vat=foreign_vat,
        foreign_total=foreign_total,
        rate=fx_rate,
        is_foreign=is_foreign,
    )
    fx_note_text = ''
    if is_foreign:
        withholding_tax = apply_fx_to_amounts(
            foreign_subtotal=withholding_tax, foreign_vat=0, foreign_total=withholding_tax,
            rate=fx_rate, is_foreign=True,
        )[0]
        converted_rows = []
        product_subtotal = Decimal('0.00')
        service_subtotal = Decimal('0.00')
        for product, desc, qty_value, cost_value, amount, unit_val in item_rows:
            base_amount = apply_fx_to_amounts(
                foreign_subtotal=amount, foreign_vat=0, foreign_total=amount,
                rate=fx_rate, is_foreign=True,
            )[0]
            base_cost = apply_fx_to_amounts(
                foreign_subtotal=cost_value, foreign_vat=0, foreign_total=cost_value,
                rate=fx_rate, is_foreign=True,
            )[0]
            if product and product.product_type == 'product':
                product_subtotal += base_amount
            else:
                service_subtotal += base_amount
            converted_rows.append((product, desc, qty_value, base_cost, base_amount, unit_val))
        item_rows = converted_rows
        product_subtotal = _money2(product_subtotal)
        service_subtotal = _money2(service_subtotal)
        subtotal, vat, total = base_subtotal, base_vat, base_total
        fx_note_text = fx_journal_note(fx_currency, fx_rate, foreign_total, base_total)
        note = (note or '').strip()
        note = f'{note} | FX: {fx_note_text}'.strip(' |') if note else f'FX: {fx_note_text}'

    purchase = Purchase.objects.create(
        tenant=tenant, pur_no=next_no('PO', Purchase, 'pur_no', tenant),
        pdate=pdate, due_date=due_date, supplier=supplier,
        job_order=job_order,
        warehouse=receive_warehouse,
        doc_kind=doc_kind,
        subtotal=subtotal, vat=vat, total=total,
        withholding_tax=withholding_tax,
        vat_type=vat_type,
        # ใบสั่งซื้อยังไม่ลงบัญชี/ไม่ถือว่าจ่าย — ใบสั่งจ้าง/ใบสั่งค่าบริการอาจชำระทันที
        status=('issued' if doc_kind == 'purchase' else ('paid' if is_immediate else 'issued')),
        payment_date=(None if doc_kind == 'purchase' else (pdate if is_immediate else None)),
        note=note,
        currency=fx_currency,
        exchange_rate=fx_rate,
        foreign_subtotal=foreign_subtotal,
        foreign_vat=foreign_vat,
        foreign_total=foreign_total,
    )
    if uploaded_attachment:
        _apply_purchase_attachment(purchase, uploaded_file=uploaded_attachment)
        purchase.save(update_fields=['attachment', 'attachment_name', 'attachment_content_type'])
    if uploaded_payment_proof:
        _apply_purchase_payment_proof(purchase, uploaded_file=uploaded_payment_proof)
        purchase.save(update_fields=['payment_proof', 'payment_proof_name', 'payment_proof_content_type'])
    for product, description, qty_value, cost_value, amount, unit_val in item_rows:
        PurchaseItem.objects.create(
            purchase=purchase, product=product, description=description,
            unit=unit_val, qty=qty_value, cost=cost_value, amount=amount,
        )
        # Stock + journal are recorded later via "รับสินค้า" (with tax invoice).

    # ใบสั่งซื้อเครดิต = เอกสารสั่งของอย่างเดียว ไม่ลงบัญชีจนกว่าจะรับสินค้าพร้อมใบกำกับภาษี
    # ใบสั่งซื้อเงินสด/โอน = ลงบัญชีทันที (มี VAT ต้องยืนยันรายการก่อน)
    if doc_kind == 'purchase':
        if not is_immediate:
            if job_order:
                from .cost_accounting import sync_purchase_job_costs
                sync_purchase_job_costs(tenant, purchase)
            return {'ok': True, 'purchase': purchase, 'pick_accounts': False}
        purchase.status = 'paid'
        purchase.payment_date = pdate
        purchase.save(update_fields=['status', 'payment_date'])
        if vat > 0:
            return {
                'ok': True,
                'purchase': purchase,
                'confirm_journal': True,
                'cash_account_code': cash_account_code,
                'payment_type': payment_type,
            }
        result = _post_purchase_journal(
            tenant, purchase, post_data=request.POST, cash_account_code=cash_account_code,
        )
        if result['ok']:
            purchase.journal = result['journal']
            purchase.save(update_fields=['journal'])
            if job_order:
                from .cost_accounting import sync_purchase_job_costs
                sync_purchase_job_costs(tenant, purchase)
            _auto_receive_cash_purchase_stock(tenant, purchase, receive_warehouse)
            return {'ok': True, 'purchase': purchase, 'pick_accounts': False}
        if result.get('error'):
            purchase.delete()
            return {'ok': False, 'error': result['error']}
        return {
            'ok': True,
            'purchase': purchase,
            'pick_accounts': True,
            'also_receive': True,
            'cash_account_code': cash_account_code,
            'warning': (
                f'บันทึกสั่งซื้อ {purchase.pur_no} สำเร็จ — ระบบหาบัญชีอัตโนมัติไม่ครบ '
                'กรุณาเลือกบัญชีเพื่อลงรายการ'
            ),
        }

    # ใบสั่งจ้าง / ใบสั่งค่าบริการ: ลงบัญชีทันทีตามเดิม
    result = _post_purchase_journal(tenant, purchase, post_data=request.POST, cash_account_code=cash_account_code)
    if result['ok']:
        purchase.journal = result['journal']
        purchase.save(update_fields=['journal'])
        if job_order:
            from .cost_accounting import sync_purchase_job_costs
            sync_purchase_job_costs(tenant, purchase)
        return {'ok': True, 'purchase': purchase, 'pick_accounts': False}
    if result.get('error'):
        purchase.delete()
        return {'ok': False, 'error': result['error']}
    return {
        'ok': True,
        'purchase': purchase,
        'pick_accounts': True,
        'warning': (
            f'บันทึก{purchase.doc_kind_verb} {purchase.pur_no} สำเร็จ — ระบบหาบัญชีอัตโนมัติไม่ครบ กรุณาเลือกบัญชีเพื่อลงรายการ'
        ),
    }


def _redirect_after_create_purchase(request, tenant, result, *, success_url, pick_accounts_url):
    if not result.get('ok'):
        messages.error(request, result.get('error') or 'บันทึกไม่สำเร็จ')
        return tenant_redirect(request, success_url)
    purchase = result['purchase']
    try:
        from .audit_trail import snapshot_purchase
        log_document_tax_audit(
            tenant=tenant,
            user=request.user,
            action='purchase.create',
            obj=purchase,
            object_type='Purchase',
            after_data=snapshot_purchase(purchase),
            request=request,
            summary=f'สร้างใบซื้อ {purchase.pur_no}',
        )
    except Exception:
        pass
    if result.get('confirm_journal'):
        messages.info(
            request,
            f'บันทึกสั่งซื้อ {purchase.pur_no} สำเร็จ — กรุณายืนยันรายการบัญชี (มีภาษีมูลค่าเพิ่ม)',
        )
        query = {'confirm_journal': purchase.id}
        if result.get('cash_account_code'):
            query['cash_account'] = result['cash_account_code']
        if result.get('payment_type'):
            query['payment_type'] = result['payment_type']
        return _purchases_redirect(request, query)
    if result.get('pick_accounts'):
        messages.warning(request, result.get('warning') or f'บันทึกซื้อ {purchase.pur_no} สำเร็จ')
        query = {'pick_accounts': purchase.id}
        if result.get('also_receive'):
            query['also_receive'] = '1'
        if result.get('cash_account_code'):
            query['cash_account'] = result['cash_account_code']
        if pick_accounts_url == 'accounting:purchases':
            return _purchases_redirect(request, query)
        return tenant_redirect_with_query(request, pick_accounts_url, query)
    messages.success(request, f'บันทึก{purchase.doc_kind_verb} {purchase.pur_no} สำเร็จ')
    if success_url == 'accounting:purchases':
        return _purchases_redirect(request)
    return tenant_redirect(request, success_url)


def _purchase_journal_preview_lines(tenant, purchase, cash_account_code=None):
    """Build display lines for cash-purchase journal confirmation."""
    roles, missing_roles, codes = _prepare_purchase_journal_picker(
        tenant, purchase, cash_account_code=cash_account_code,
    )
    if missing_roles:
        return [], roles, missing_roles
    built = _build_purchase_journal_lines(purchase, codes)
    code_set = {line[0] for line in built}
    names = {
        acc.code: acc.name
        for acc in Account.objects.filter(tenant=tenant, code__in=code_set)
    }
    lines = []
    for code, desc, debit, credit in built:
        lines.append({
            'code': code,
            'name': names.get(code, code),
            'description': desc,
            'debit': debit,
            'credit': credit,
        })
    return lines, roles, []


def _purchase_stockable_items(purchase):
    return [
        item for item in purchase.items.all()
        if item.product_id and getattr(item.product, 'product_type', 'product') == 'product'
    ]


def _auto_receive_cash_purchase_stock(tenant, purchase, warehouse):
    """Receive stock for cash/transfer purchase that already has a journal (no VAT confirm)."""
    from django.utils import timezone

    if purchase.stock_received or purchase.uses_wht:
        return
    if not (purchase.supplier_tax_invoice_no or '').strip():
        purchase.supplier_tax_invoice_no = purchase.pur_no
        purchase.supplier_tax_invoice_date = purchase.supplier_tax_invoice_date or purchase.pdate
        purchase.save(update_fields=['supplier_tax_invoice_no', 'supplier_tax_invoice_date'])
    if warehouse and not purchase.warehouse_id:
        purchase.warehouse = warehouse
        purchase.save(update_fields=['warehouse'])
    warehouse = warehouse or purchase.warehouse
    if not warehouse:
        return
    if StockMove.objects.filter(tenant=tenant, ref_type='purchase', ref_id=str(purchase.pur_no)).exists():
        purchase.stock_received = True
        purchase.received_at = timezone.now()
        purchase.save(update_fields=['stock_received', 'received_at'])
        return
    receive_date = purchase.supplier_tax_invoice_date or purchase.pdate
    tax_no = purchase.supplier_tax_invoice_no or purchase.pur_no
    for item in _purchase_stockable_items(purchase):
        _stock_in(
            tenant, item.product, item.qty, receive_date, cost=item.cost,
            ref_type='purchase', ref_id=purchase.pur_no,
            update_product_cost=True,
            warehouse=warehouse,
            note=f'รับสินค้าจาก {purchase.pur_no} / ใบกำกับ {tax_no}',
        )
    purchase.stock_received = True
    purchase.received_at = timezone.now()
    purchase.save(update_fields=['stock_received', 'received_at'])


def _receive_purchase_into_warehouse(request, tenant, purchase):
    """Receive goods + record tax invoice + post purchase journal. Returns result dict."""
    from django.utils import timezone
    from .warehouse_stock import get_warehouse_for_tenant

    if purchase.uses_wht:
        return {'ok': False, 'error': f'{purchase.doc_kind_label}ไม่มีขั้นตอนรับสินค้า — ลงบัญชีตอนสร้างเอกสารแล้ว'}
    if purchase.stock_received:
        return {'ok': False, 'error': f'{purchase.pur_no} รับสินค้าและลงบัญชีแล้ว'}

    tax_no = (request.POST.get('supplier_tax_invoice_no') or purchase.supplier_tax_invoice_no or '').strip()
    tax_date_raw = (request.POST.get('supplier_tax_invoice_date') or '').strip()
    tax_date = None
    if tax_date_raw:
        try:
            tax_date = date.fromisoformat(tax_date_raw)
        except ValueError:
            return {'ok': False, 'error': 'รูปแบบวันที่ใบกำกับภาษีไม่ถูกต้อง'}
    elif purchase.supplier_tax_invoice_date:
        tax_date = purchase.supplier_tax_invoice_date
    vat_amount = Decimal(str(purchase.vat or 0))
    if vat_amount > 0:
        if not tax_no:
            return {'ok': False, 'error': 'กรุณาระบุเลขที่ใบกำกับภาษีซื้อ'}
        if not tax_date:
            return {'ok': False, 'error': 'กรุณาระบุวันที่ใบกำกับภาษีซื้อ'}
    else:
        tax_no = tax_no or purchase.pur_no
        tax_date = tax_date or purchase.pdate

    payment_type = request.POST.get('payment_type')
    cash_account_code = request.POST.get('cash_account_code')
    if payment_type:
        cash_account_code = cash_account_code or _resolve_cash_account(payment_type, tenant)
        is_immediate = payment_type != 'credit'
    else:
        is_immediate = purchase.status == 'paid'
        if not cash_account_code and is_immediate:
            cash_account_code = _resolve_cash_account('เงินสด', tenant)

    try:
        warehouse = get_warehouse_for_tenant(
            tenant,
            request.POST.get('warehouse_id') or (purchase.warehouse_id if purchase.warehouse_id else None),
        )
    except ValueError as exc:
        return {'ok': False, 'error': str(exc)}

    receive_date_raw = (request.POST.get('receive_date') or '').strip()
    if receive_date_raw:
        try:
            receive_date = date.fromisoformat(receive_date_raw)
        except ValueError:
            receive_date = tax_date
    else:
        receive_date = tax_date

    purchase.supplier_tax_invoice_no = tax_no
    purchase.supplier_tax_invoice_date = tax_date
    purchase.warehouse = warehouse
    update_fields = ['supplier_tax_invoice_no', 'supplier_tax_invoice_date', 'warehouse']
    if payment_type:
        purchase.status = 'paid' if is_immediate else 'issued'
        purchase.payment_date = receive_date if is_immediate else None
        update_fields.extend(['status', 'payment_date'])
    purchase.save(update_fields=update_fields)

    if not purchase.journal_id:
        journal_result = _post_purchase_journal(
            tenant, purchase,
            post_data=request.POST,
            cash_account_code=cash_account_code,
            journal_date=tax_date,
        )
        if not journal_result.get('ok'):
            return {
                'ok': False,
                'need_accounts': True,
                'purchase': purchase,
                'error': (
                    f'บันทึกใบกำกับแล้ว แต่เลือกบัญชีไม่ครบสำหรับ {purchase.pur_no} '
                    '— กรุณาเลือกบัญชีเพื่อลงรายการ (ระบบจะรับสินค้าต่อหลังลงบัญชี)'
                ),
            }
        purchase.journal = journal_result['journal']
        purchase.save(update_fields=['journal'])
        if purchase.job_order_id:
            from .cost_accounting import sync_purchase_job_costs
            sync_purchase_job_costs(tenant, purchase)

    if StockMove.objects.filter(tenant=tenant, ref_type='purchase', ref_id=str(purchase.pur_no)).exists():
        purchase.stock_received = True
        purchase.received_at = timezone.now()
        purchase.save(update_fields=['stock_received', 'received_at'])
        return {
            'ok': True,
            'purchase': purchase,
            'warehouse': warehouse,
            'item_count': 0,
            'already_stocked': True,
        }

    lot_default = (request.POST.get('lot_number') or '').strip()[:100]
    items = _purchase_stockable_items(purchase)
    for item in items:
        lot = (request.POST.get(f'lot_item_{item.id}') or lot_default).strip()[:100]
        note = f'รับสินค้าจาก {purchase.pur_no} / ใบกำกับ {tax_no}'
        if lot:
            note = f'{note} | Lot/Batch: {lot}'
        _stock_in(
            tenant, item.product, item.qty, receive_date, cost=item.cost,
            ref_type='purchase', ref_id=purchase.pur_no,
            update_product_cost=True,
            warehouse=warehouse,
            note=note,
            lot_number=lot,
        )
    purchase.stock_received = True
    purchase.received_at = timezone.now()
    purchase.save(update_fields=['stock_received', 'received_at'])
    return {
        'ok': True,
        'purchase': purchase,
        'warehouse': warehouse,
        'item_count': len(items),
    }



@never_cache
@transaction.atomic
def purchases_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    product_units = ensure_tenant_product_units(tenant)
    unit_choices = [u.name for u in product_units]
    product_form = ProductForm(
        request.POST if request.method == 'POST' and request.POST.get('action') == 'create_product' else None,
        request.FILES if request.method == 'POST' and request.POST.get('action') == 'create_product' else None,
        prefix='product',
        unit_choices=unit_choices,
    )
    open_supplier_modal = False
    open_product_modal = False
    open_job_modal = False
    if request.method == 'POST' and request.POST.get('action') == 'create_supplier':
        supplier_form = SupplierForm(request.POST)
        if supplier_form.is_valid():
            supplier = supplier_form.save(commit=False)
            supplier.tenant = tenant
            supplier.code = _next_contact_code(Supplier, tenant, 'S')
            supplier.save()
            messages.success(request, f'เพิ่มผู้จำหน่าย "{supplier.name}" เรียบร้อยแล้ว')
            return _purchases_redirect(request, {
                'open_purchase': '1',
                'supplier_id': supplier.id,
            })
        open_supplier_modal = True
        messages.error(request, 'ไม่สามารถเพิ่มผู้จำหน่ายได้ กรุณาตรวจสอบข้อมูล')
    if request.method == 'POST' and request.POST.get('action') == 'create_product':
        if product_form.is_valid():
            product = product_form.save(commit=False)
            product.tenant = tenant
            product.save()
            messages.success(request, f'เพิ่มสินค้า "{product.code}" เรียบร้อยแล้ว')
            return _purchases_redirect(request, {
                'open_purchase': '1',
                'product_id': product.id,
            })
        open_product_modal = True
        messages.error(request, 'ไม่สามารถเพิ่มสินค้าได้ กรุณาตรวจสอบข้อมูล')
    if request.method == 'POST' and request.POST.get('action') == 'create_job':
        from .cost_accounting import assign_job_employees
        from .cost_views import _parse_job_employee_rows
        customer = None
        customer_id = request.POST.get('customer_id')
        if customer_id:
            customer = get_object_or_404(Customer, pk=customer_id, tenant=tenant)
        job_product = None
        job_product_id = request.POST.get('product_id')
        if job_product_id:
            job_product = get_object_or_404(Product, pk=job_product_id, tenant=tenant)
        job = JobOrder.objects.create(
            tenant=tenant,
            job_no=next_no('JO', JobOrder, 'job_no', tenant),
            customer=customer,
            product=job_product,
            description=request.POST.get('description', ''),
            qty_ordered=Decimal(request.POST.get('qty_ordered', '1') or '1'),
            start_date=request.POST.get('start_date') or date.today(),
            due_date=request.POST.get('due_date') or None,
            status=request.POST.get('status', 'open'),
            budget_amount=Decimal(request.POST.get('budget_amount', '0') or '0'),
            note=request.POST.get('note', ''),
        )
        assign_job_employees(tenant, job, _parse_job_employee_rows(request, tenant))
        messages.success(request, f'สร้างใบสั่งงาน {job.job_no} แล้ว')
        return _purchases_redirect(request, {
            'open_purchase': '1',
            'job_order_id': job.id,
        })
    if request.method == 'POST' and request.POST.get('action') == 'post_purchase_journal':
        purchase = get_object_or_404(
            Purchase.objects.prefetch_related('items__product'),
            pk=request.POST.get('purchase_id'),
            tenant=tenant,
        )
        if purchase.status == 'voided':
            messages.error(request, f'{purchase.pur_no} ถูกยกเลิกแล้ว')
            return _purchases_redirect(request)
        if purchase.journal_id:
            messages.warning(request, f'{purchase.pur_no} มีรายการบัญชีแล้ว')
            return _purchases_redirect(request)
        # ใบสั่งซื้อต้องมีใบกำกับภาษีเมื่อมี VAT — เงินสด/โอนที่ชำระแล้วส่งมาในฟอร์มได้
        if purchase.doc_kind == 'purchase':
            tax_no = (request.POST.get('supplier_tax_invoice_no') or purchase.supplier_tax_invoice_no or '').strip()
            tax_date_raw = (request.POST.get('supplier_tax_invoice_date') or '').strip()
            tax_date = None
            if tax_date_raw:
                try:
                    tax_date = date.fromisoformat(tax_date_raw)
                except ValueError:
                    messages.error(request, 'รูปแบบวันที่ใบกำกับภาษีไม่ถูกต้อง')
                    return _purchases_redirect(request)
            elif purchase.supplier_tax_invoice_date:
                tax_date = purchase.supplier_tax_invoice_date
            vat_amount = Decimal(str(purchase.vat or 0))
            if vat_amount > 0:
                if not tax_no or not tax_date:
                    messages.error(request, 'กรุณารับสินค้าพร้อมระบุใบกำกับภาษีซื้อก่อนลงบัญชี')
                    return _purchases_redirect(request)
                purchase.supplier_tax_invoice_no = tax_no
                purchase.supplier_tax_invoice_date = tax_date
                purchase.save(update_fields=['supplier_tax_invoice_no', 'supplier_tax_invoice_date'])
            elif tax_no and tax_date:
                purchase.supplier_tax_invoice_no = tax_no
                purchase.supplier_tax_invoice_date = tax_date
                purchase.save(update_fields=['supplier_tax_invoice_no', 'supplier_tax_invoice_date'])
        cash_account_code = request.POST.get('cash_account_code') or None
        result = _post_purchase_journal(
            tenant, purchase, post_data=request.POST,
            cash_account_code=cash_account_code,
            journal_date=purchase.supplier_tax_invoice_date or purchase.pdate,
        )
        if result['ok']:
            purchase.journal = result['journal']
            purchase.save(update_fields=['journal'])
            if purchase.job_order_id:
                from .cost_accounting import sync_purchase_job_costs
                sync_purchase_job_costs(tenant, purchase)
            # หลังเลือกบัญชีจากขั้นตอนรับสินค้า — รับเข้าคลังต่อ
            if request.POST.get('also_receive') == '1' and not purchase.stock_received:
                receive_result = _receive_purchase_into_warehouse(request, tenant, purchase)
                if receive_result.get('ok'):
                    messages.success(
                        request,
                        f'บันทึกบัญชีและรับสินค้า {purchase.pur_no} '
                        f'เข้าคลัง {receive_result["warehouse"].code} สำเร็จ',
                    )
                else:
                    messages.warning(
                        request,
                        f'บันทึกบัญชี {purchase.pur_no} สำเร็จ แต่รับสินค้าไม่สำเร็จ: '
                        f'{receive_result.get("error") or "-"}',
                    )
                return _purchases_redirect(request)
            messages.success(request, f'บันทึกบัญชี {purchase.pur_no} สำเร็จ')
            return _purchases_redirect(request)
        if result.get('error'):
            messages.error(request, result['error'])
            return _purchases_redirect(request)
        messages.error(request, f'กรุณาเลือกบัญชีให้ครบทุกรายการสำหรับ {purchase.pur_no}')
        return _purchases_redirect(request, {
            'pick_accounts': purchase.id,
            'also_receive': '1' if request.POST.get('also_receive') == '1' else '',
        })
    if request.method == 'POST' and request.POST.get('action') == 'edit_purchase':
        purchase = get_object_or_404(Purchase, pk=request.POST.get('purchase_id'), tenant=tenant)
        from .audit_trail import snapshot_purchase
        before = snapshot_purchase(purchase)
        purchase.pdate = request.POST.get('pdate') or purchase.pdate
        purchase.due_date = request.POST.get('due_date') or purchase.due_date
        supplier_id = request.POST.get('supplier_id')
        if supplier_id:
            purchase.supplier = get_object_or_404(Supplier, pk=supplier_id, tenant=tenant)
        purchase.status = request.POST.get('status', purchase.status)
        purchase.note = request.POST.get('note', purchase.note)
        purchase.save()
        try:
            log_document_tax_audit(
                tenant=tenant,
                user=request.user,
                action='purchase.edit',
                obj=purchase,
                object_type='Purchase',
                before_data=before,
                after_data=snapshot_purchase(purchase),
                request=request,
                summary=f'แก้ไขใบสั่งซื้อ {purchase.pur_no}',
            )
        except Exception:
            pass
        messages.success(request, f'แก้ไขใบสั่งซื้อ {purchase.pur_no} แล้ว')
        return _purchases_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'create_purchase':
        return _redirect_after_create_purchase(
            request, tenant, _create_purchase_from_request(request, tenant),
            success_url='accounting:purchases',
            pick_accounts_url='accounting:purchases',
        )
    if request.method == 'POST' and request.POST.get('action') == 'confirm_cash_purchase_journal':
        purchase = get_object_or_404(
            Purchase.objects.prefetch_related('items__product'),
            pk=request.POST.get('purchase_id'),
            tenant=tenant,
        )
        if purchase.doc_kind != 'purchase':
            messages.error(request, 'ใช้ได้เฉพาะใบสั่งซื้อ')
            return _purchases_redirect(request)
        if purchase.journal_id and purchase.stock_received:
            messages.warning(request, f'{purchase.pur_no} ลงบัญชีและรับสินค้าแล้ว')
            return _purchases_redirect(request)
        if purchase.status != 'paid':
            messages.error(request, 'ยืนยันลงบัญชีได้เฉพาะรายการที่ชำระเงินสด/โอนแล้ว')
            return _purchases_redirect(request)
        result = _receive_purchase_into_warehouse(request, tenant, purchase)
        if result.get('ok'):
            messages.success(
                request,
                f'ยืนยันลงบัญชีและรับสินค้า {result["purchase"].pur_no} สำเร็จ'
                + (
                    f' (คลัง {result["warehouse"].code})'
                    if result.get('warehouse') else ''
                ),
            )
            return _purchases_redirect(request)
        if result.get('need_accounts'):
            messages.warning(request, result.get('error') or 'กรุณาเลือกบัญชี')
            query = {
                'pick_accounts': purchase.id,
                'also_receive': '1',
            }
            if request.POST.get('cash_account_code'):
                query['cash_account'] = request.POST.get('cash_account_code')
            return _purchases_redirect(request, query)
        messages.error(request, result.get('error') or 'ยืนยันลงบัญชีไม่สำเร็จ')
        query = {'confirm_journal': purchase.id}
        if request.POST.get('cash_account_code'):
            query['cash_account'] = request.POST.get('cash_account_code')
        if request.POST.get('payment_type'):
            query['payment_type'] = request.POST.get('payment_type')
        return _purchases_redirect(request, query)
    if request.method == 'POST' and request.POST.get('action') == 'receive_purchase':
        purchase = get_object_or_404(
            Purchase.objects.prefetch_related('items__product'),
            pk=request.POST.get('purchase_id'),
            tenant=tenant,
        )
        if purchase.status == 'voided':
            messages.error(request, f'{purchase.pur_no} ถูกยกเลิกแล้ว')
            return _purchases_redirect(request)
        result = _receive_purchase_into_warehouse(request, tenant, purchase)
        if result.get('ok'):
            item_count = result.get('item_count') or 0
            messages.success(
                request,
                f'รับสินค้า {result["purchase"].pur_no} / ใบกำกับ '
                f'{result["purchase"].supplier_tax_invoice_no} '
                f'เข้าคลัง {result["warehouse"].code}'
                f'{" (" + str(item_count) + " รายการ)" if item_count else ""} '
                f'และลงบัญชีสำเร็จ',
            )
            return _purchases_redirect(request)
        if result.get('need_accounts'):
            messages.warning(request, result.get('error') or 'กรุณาเลือกบัญชี')
            return _purchases_redirect(request, {
                'pick_accounts': purchase.id,
                'also_receive': '1',
            })
        messages.error(request, result.get('error') or 'รับสินค้าไม่สำเร็จ')
        return _purchases_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'create_payment':
        return _create_ap_payment_from_request(request, tenant, redirect_name='accounting:purchases')
    filter_params = _list_date_filter_params(request)
    request.session['purchases_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }
    wht_dict = {}
    wht_cert_ids = {}
    if withholding_tax_certificate_ready(tenant):
        for c in WithholdingTaxCertificate.objects.filter(tenant=tenant, purchase__isnull=False).values('id', 'purchase_id', 'withheld_amount'):
            wht_dict[c['purchase_id']] = c['withheld_amount']
            wht_cert_ids[c['purchase_id']] = c['id']
    purchase_qs = Purchase.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        purchase_qs = purchase_qs.filter(pdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        purchase_qs = purchase_qs.filter(pdate__lte=filter_params['filter_end'])
    purchases = list(
        purchase_qs
        .select_related('supplier', 'journal', 'warehouse', 'job_order', 'currency')
        .prefetch_related('items__product')
        .order_by('-id')
    )
    for p in purchases:
        booked_wht = Decimal(str(p.withholding_tax or 0))
        cert_wht = wht_dict.get(p.id, Decimal('0.00'))
        p.wht_amount = booked_wht if booked_wht > 0 else cert_wht
        p.net_payment = (p.total - p.wht_amount).quantize(Decimal('0.01'))
        # WHT lines at payment only when not already booked on the purchase journal
        p.wht_payment_journal = Decimal('0.00') if booked_wht > 0 else cert_wht
        p.wht_already_booked = booked_wht > 0
        p.has_wht_certificate = p.id in wht_cert_ids
        stockable = _purchase_stockable_items(p)
        p.stockable_count = len(stockable)
        p.stockable_items_json = json.dumps([
            {
                'id': item.id,
                'name': (
                    (item.description or '').strip()
                    or (item.product.name if item.product_id else '')
                    or '—'
                ),
                'code': item.product.code if item.product_id else '',
                'qty': str(item.qty),
                'unit': (item.unit or (item.product.unit if item.product_id else '') or '').strip(),
            }
            for item in stockable
        ], ensure_ascii=False)
        p.can_receive_stock = (
            not p.uses_wht
            and not p.stock_received
            and p.status != 'voided'
        )
    payment_ids_by_purchase = {}
    paid_ids = [p.id for p in purchases if p.status == 'paid']
    if paid_ids:
        for row in Payment.objects.filter(tenant=tenant, purchase_id__in=paid_ids).order_by('id').values('id', 'purchase_id'):
            payment_ids_by_purchase[row['purchase_id']] = row['id']
    for p in purchases:
        p.payment_id = payment_ids_by_purchase.get(p.id)
    from .cost_accounting import get_open_job_orders, employee_hourly_rate
    from .warehouse_stock import list_active_warehouses
    from .currency_fx import list_currencies_for_forms
    base_currency, fx_currencies = list_currencies_for_forms(tenant)
    pending_purchase = None
    pending_journal_roles = []
    confirm_purchase = None
    confirm_journal_lines = []
    confirm_missing_accounts = False
    pick_accounts_id = request.GET.get('pick_accounts')
    confirm_journal_id = request.GET.get('confirm_journal')
    cash_account_code = (request.GET.get('cash_account') or '').strip() or None
    confirm_payment_type = (request.GET.get('payment_type') or '').strip() or 'เงินสด'
    also_receive = request.GET.get('also_receive') == '1'
    if pick_accounts_id:
        pending_purchase = Purchase.objects.filter(
            pk=pick_accounts_id, tenant=tenant, journal__isnull=True,
        ).select_related('supplier').prefetch_related('items__product').first()
        if pending_purchase:
            pending_journal_roles, _, _ = _prepare_purchase_journal_picker(
                tenant, pending_purchase, cash_account_code=cash_account_code,
            )
    elif confirm_journal_id:
        confirm_purchase = Purchase.objects.filter(
            pk=confirm_journal_id, tenant=tenant, journal__isnull=True, status='paid',
        ).select_related('supplier', 'warehouse').prefetch_related('items__product').first()
        if confirm_purchase:
            confirm_journal_lines, pending_journal_roles, missing = _purchase_journal_preview_lines(
                tenant, confirm_purchase, cash_account_code=cash_account_code,
            )
            confirm_missing_accounts = bool(missing)
            also_receive = True
    employees = Employee.objects.filter(tenant=tenant, is_active=True).order_by('emp_no')
    employee_rate_map = {str(emp.id): str(employee_hourly_rate(emp)) for emp in employees}
    open_purchase = (
        request.GET.get('open_purchase') == '1'
        or open_supplier_modal
        or open_product_modal
        or open_job_modal
    )
    context = {
        'section': 'purchases',
        'suppliers': Supplier.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'product_units': product_units,
        'product_form': product_form,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'employees': employees,
        'employee_rate_map': employee_rate_map,
        'cash_accounts': Account.objects.filter(tenant=tenant, type='asset', is_active=True),
        'payment_cash_accounts': _get_cash_bank_accounts(tenant),
        'payment_account_fields': _payment_form_account_fields(tenant),
        'payment_account_names_json': json.dumps(_ap_payment_account_names(tenant), ensure_ascii=False),
        'warehouses': list_active_warehouses(tenant),
        'purchases': purchases,
        'wht_purchase_ids': set(wht_dict.keys()),
        'wht_cert_ids': wht_cert_ids,
        'line_count': range(3),
        'thb': thb,
        'today': date.today(),
        'open_purchase_modal': open_purchase,
        'selected_supplier_id': request.GET.get('supplier_id', ''),
        'selected_job_order_id': request.GET.get('job_order_id', ''),
        'open_job_orders': get_open_job_orders(tenant).select_related('product'),
        'purchase_account_fields': _purchase_form_account_fields(tenant),
        'pending_purchase': pending_purchase,
        'pending_journal_roles': pending_journal_roles,
        'open_pick_accounts_modal': bool(pending_purchase),
        'confirm_purchase': confirm_purchase,
        'confirm_journal_lines': confirm_journal_lines,
        'confirm_missing_accounts': confirm_missing_accounts,
        'confirm_cash_account_code': cash_account_code or '',
        'confirm_payment_type': confirm_payment_type,
        'open_confirm_journal_modal': bool(confirm_purchase),
        'also_receive': also_receive,
        'open_supplier_modal': open_supplier_modal,
        'open_product_modal': open_product_modal,
        'open_job_modal': open_job_modal,
        'vat_rate_percent': (vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
        'currencies': fx_currencies,
        'base_currency': base_currency,
    }
    return render(request, 'accounting/purchases.html', context)


@never_cache
@transaction.atomic
def purchase_orders_view(request):
    """Full-page purchase order entry — UI parallel to sales (รายการขาย)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product_units = ensure_tenant_product_units(tenant)
    unit_choices = [u.name for u in product_units]
    product_form = ProductForm(
        request.POST if request.method == 'POST' and request.POST.get('action') == 'create_product' else None,
        request.FILES if request.method == 'POST' and request.POST.get('action') == 'create_product' else None,
        prefix='product',
        unit_choices=unit_choices,
    )
    supplier_form = SupplierForm(
        request.POST if request.method == 'POST' and request.POST.get('action') == 'create_supplier' else None,
    )
    open_supplier_modal = False
    open_product_modal = False

    if request.method == 'POST' and request.POST.get('action') == 'create_supplier':
        if supplier_form.is_valid():
            supplier = supplier_form.save(commit=False)
            supplier.tenant = tenant
            supplier.code = _next_contact_code(Supplier, tenant, 'S')
            supplier.save()
            messages.success(request, f'เพิ่มผู้จำหน่าย "{supplier.name}" เรียบร้อยแล้ว')
            return tenant_redirect(request, 'accounting:purchase_orders')
        open_supplier_modal = True
        messages.error(request, 'ไม่สามารถเพิ่มผู้จำหน่ายได้ กรุณาตรวจสอบข้อมูล')

    if request.method == 'POST' and request.POST.get('action') == 'create_product':
        if product_form.is_valid():
            product = product_form.save(commit=False)
            product.tenant = tenant
            product.save()
            messages.success(request, f'เพิ่มสินค้า "{product.code}" เรียบร้อยแล้ว')
            return tenant_redirect(request, 'accounting:purchase_orders')
        open_product_modal = True
        messages.error(request, 'ไม่สามารถเพิ่มสินค้าได้ กรุณาตรวจสอบข้อมูล')

    if request.method == 'POST' and request.POST.get('action') == 'create_purchase':
        return _redirect_after_create_purchase(
            request, tenant, _create_purchase_from_request(request, tenant),
            success_url='accounting:purchase_orders',
            pick_accounts_url='accounting:purchases',
        )

    po_prefill = None
    po_prefill_items = []
    duplicate_from = (request.GET.get('duplicate_from') or '').strip()
    if duplicate_from.isdigit():
        source = Purchase.objects.filter(tenant=tenant, pk=int(duplicate_from)).prefetch_related('items').first()
        if source:
            po_prefill = {
                'source_no': source.pur_no,
                'doc_kind': source.doc_kind or 'purchase',
                'supplier_id': source.supplier_id,
                'pdate': date.today().strftime('%Y-%m-%d'),
                'due_date': source.due_date.strftime('%Y-%m-%d') if source.due_date else date.today().strftime('%Y-%m-%d'),
                'use_vat': bool((source.vat or Decimal('0')) > 0),
                'vat_type': source.vat_type or 'exclusive',
                'job_order_id': source.job_order_id or '',
                'warehouse_id': source.warehouse_id or '',
                'note': source.note or '',
            }
            for item in source.items.all().order_by('id'):
                po_prefill_items.append({
                    'product_id': item.product_id or '',
                    'description': item.description or '',
                    'qty': item.qty,
                    'unit': item.unit or '',
                    'cost': item.cost,
                })

    elif (request.GET.get('from_ocr') or '').strip() == '1':
        from .ai_ocr_views import OCR_PO_PREFILL_SESSION
        ocr_pack = request.session.pop(OCR_PO_PREFILL_SESSION, None)
        if isinstance(ocr_pack, dict):
            po_prefill = ocr_pack.get('header') or None
            po_prefill_items = ocr_pack.get('items') or []
            if po_prefill and not po_prefill.get('source_no'):
                po_prefill['source_no'] = 'AI-OCR'

    from .cost_accounting import get_open_job_orders
    from .warehouse_stock import list_active_warehouses
    vat_rate = get_tenant_vat_rate(tenant)
    vat_rate_percent = (vat_rate * Decimal('100')).quantize(Decimal('0.01'))
    return render(request, 'accounting/purchase_orders.html', {
        'section': 'purchase_orders',
        'supplier_form': supplier_form if open_supplier_modal else SupplierForm(),
        'product_form': product_form,
        'product_units': product_units,
        'suppliers': Supplier.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'cash_accounts': Account.objects.filter(tenant=tenant, type='asset', is_active=True),
        'warehouses': list_active_warehouses(tenant),
        'open_job_orders': get_open_job_orders(tenant).select_related('product'),
        'purchase_account_fields': _purchase_form_account_fields(tenant),
        'line_count': range(3),
        'po_prefill': po_prefill,
        'po_prefill_items': po_prefill_items,
        'today': date.today(),
        'open_supplier_modal': open_supplier_modal,
        'open_product_modal': open_product_modal,
        'vat_rate_percent': vat_rate_percent,
        'thb': thb,
    })


def _pdf_bytes_to_print_pages(pdf_bytes, label_prefix='เอกสาร'):
    """Rasterize PDF bytes into printable data-URI image pages."""
    import base64

    if not pdf_bytes:
        return []
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype='pdf')
        try:
            pages = []
            total = doc.page_count
            for index, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                data = base64.b64encode(pix.tobytes('png')).decode('ascii')
                suffix = f' (หน้า {index}/{total})' if total > 1 else ''
                pages.append({
                    'label': f'{label_prefix}{suffix}',
                    'data_uri': f'data:image/png;base64,{data}',
                })
            return pages
        finally:
            doc.close()
    except Exception:
        return []


def _file_attachment_print_pages(file_field, original_name='', content_type=''):
    """Return printable attachment pages as data-URI images (PDF pages rasterized)."""
    import base64
    import mimetypes

    if not file_field:
        return []
    try:
        path = Path(file_field.path)
    except Exception:
        return []
    if not path.exists():
        return []

    name = (original_name or path.name or '').lower()
    content_type = (content_type or '').lower()
    is_pdf = content_type == 'application/pdf' or name.endswith('.pdf')
    is_image = content_type.startswith('image/') or path.suffix.lower() in {'.jpg', '.jpeg', '.png', '.gif', '.webp'}

    label = original_name or path.name or 'ไฟล์แนบ'

    if is_image:
        mime = content_type if content_type.startswith('image/') else (mimetypes.guess_type(str(path))[0] or 'image/jpeg')
        try:
            data = base64.b64encode(path.read_bytes()).decode('ascii')
            return [{'label': label, 'data_uri': f'data:{mime};base64,{data}'}]
        except Exception:
            return []

    if is_pdf:
        try:
            return _pdf_bytes_to_print_pages(path.read_bytes(), label)
        except Exception:
            return []

    return []


def _purchase_attachment_print_pages(purchase):
    if not purchase or not getattr(purchase, 'attachment', None):
        return []
    return _file_attachment_print_pages(
        purchase.attachment,
        purchase.attachment_name,
        purchase.attachment_content_type,
    )


def _purchase_wht_print_pages(certificate):
    """Rasterize withholding-tax certificate PDF into printable image pages."""
    if not certificate:
        return []
    try:
        from .exports import WHT_EXPORT_REV, _ensure_hashlib_md5_compat, export_wht_certificate_pdf
        _ensure_hashlib_md5_compat()
        pdf_bytes = export_wht_certificate_pdf(certificate)
    except Exception:
        return []
    label = f'ใบหัก ณ ที่จ่าย {certificate.certificate_no or ""}'.strip()
    return _pdf_bytes_to_print_pages(pdf_bytes, label)


def print_purchase_view(request, purchase_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    purchase = get_object_or_404(
        Purchase.objects.prefetch_related('items__product').select_related('supplier'),
        pk=purchase_id, tenant=tenant
    )
    company_settings = CompanySetting.objects.filter(tenant=tenant).first()
    has_attachment = bool(purchase.attachment)
    wht_certificate = None
    if withholding_tax_certificate_ready(tenant):
        wht_certificate = WithholdingTaxCertificate.objects.filter(
            tenant=tenant, purchase=purchase,
        ).first()
    has_wht = bool(wht_certificate)

    # Explicit query flags from print options modal. Missing flag = not included.
    # Opening without any option params still shows the picker (no auto extras).
    has_option_params = ('attachment' in request.GET) or ('wht' in request.GET)
    include_attachment = request.GET.get('attachment') == '1'
    include_wht = request.GET.get('wht') == '1'
    if not has_option_params:
        # Legacy direct link: keep previous behavior (include attachment when present).
        include_attachment = has_attachment
        include_wht = False

    attachment_pages = _purchase_attachment_print_pages(purchase) if include_attachment else []
    wht_pages = _purchase_wht_print_pages(wht_certificate) if include_wht else []
    auto_print = request.GET.get('autoprint', '1' if has_option_params else '0') == '1'
    from .print_i18n import company_print_names
    ordered_by = ''
    user = getattr(request, 'user', None)
    if user and getattr(user, 'is_authenticated', False):
        ordered_by = (user.get_full_name() or '').strip() or getattr(user, 'username', '') or ''
    # Peak PurchaseOrder.pdf accent (hardcoded — do not use pale receipt pink).
    accent = '#e91e8c'
    items = list(purchase.items.all())
    context = {
        'purchase': purchase,
        'items': items,
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'accent_color': accent,
        'ordered_by': ordered_by,
        'thb': thb,
        'attachment_pages': attachment_pages,
        'wht_pages': wht_pages,
        'has_attachment': has_attachment,
        'has_wht': has_wht,
        'include_attachment': include_attachment,
        'include_wht': include_wht,
        'attachment_included': bool(attachment_pages),
        'wht_included': bool(wht_pages),
        'auto_print': auto_print,
        'wht_certificate': wht_certificate,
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
    }
    return render(request, 'accounting/print_purchase.html', context)



@transaction.atomic
def delete_purchase_view(request, purchase_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    purchase = get_object_or_404(Purchase, pk=purchase_id, tenant=tenant)
    if request.method == 'POST':
        result = _delete_purchase_document(tenant, purchase, user=request.user)
        if result.get('ok'):
            messages.success(
                request,
                f'ยกเลิกใบสั่งซื้อ {result["pur_no"]} แล้ว '
                '(รายการเสมือนถูกลบ — รายการที่โพสต์แล้วใช้ reverse entry ตามกรมสรรพากร)',
            )
        else:
            messages.error(request, result.get('error') or 'ยกเลิกไม่สำเร็จ')
    return tenant_redirect(request, 'accounting:purchases')


@never_cache
@transaction.atomic
def cancel_purchase_view(request, purchase_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    purchase = get_object_or_404(Purchase, pk=purchase_id, tenant=tenant)
    if request.method == 'POST':
        result = _cancel_purchase_document(tenant, purchase, user=request.user)
        if result.get('ok'):
            messages.success(
                request,
                f'ยกเลิกใบสั่งซื้อ {result["purchase"].pur_no} แล้ว '
                '(ลบสมุดเสมือน หรือ reverse รายการที่โพสต์แล้ว — เก็บเอกสารไว้เป็นประวัติ)',
            )
        else:
            messages.error(request, result.get('error') or 'ยกเลิกไม่สำเร็จ')
    return tenant_redirect(request, 'accounting:purchases')


def _resolve_cash_account(method, tenant):
    """Return account code for cash/bank based on payment method, using tenant's chart of accounts."""
    if method == 'เงินสด':
        keywords = ['เงินสด', 'cash']
    else:
        keywords = ['ธนาคาร', 'bank', 'เงินฝาก']
    for kw in keywords:
        acc = Account.objects.filter(tenant=tenant, type='asset', is_active=True, name__icontains=kw).first()
        if acc:
            return acc.code
    # Last resort fallback
    acc = Account.objects.filter(tenant=tenant, type='asset', is_active=True).first()
    return acc.code if acc else ('1100' if method == 'เงินสด' else '1110')


def _get_postable_accounts(tenant, *account_types):
    active_accounts = Account.objects.filter(tenant=tenant, type__in=account_types, is_active=True).order_by('code')
    parent_codes = active_accounts.exclude(parent='').values_list('parent', flat=True).distinct()
    return active_accounts.exclude(code__in=parent_codes)


def _default_payroll_expense_account(tenant, payment_type):
    preferred_codes = ['6201', '6001'] if payment_type == 'salary' else ['50011', '5001']
    for code in preferred_codes:
        if Account.objects.filter(tenant=tenant, code=code, is_active=True).exists():
            return code
    fallback_type = 'expense' if payment_type == 'salary' else 'cogs'
    account = _get_postable_accounts(tenant, fallback_type).first()
    return account.code if account else ('6001' if payment_type == 'salary' else '50011')


def _payroll_payment_amounts(payroll_payment, tenant):
    """Return gross, wht, ssf, net for a calculated payroll payment."""
    amount = Decimal(str(payroll_payment.amount or 0))
    wht = Decimal(str(payroll_payment.withholding_tax or 0))
    ssf = Decimal(str(payroll_payment.social_security_deduction or 0))
    if ssf <= 0:
        ssf = calc_employee_social_security(payroll_payment.employee, amount, tenant)
    net_pay = (amount - wht - ssf).quantize(Decimal('0.01'))
    return amount, wht, ssf, net_pay


def _post_payroll_payment_journal(tenant, payroll_payment, *, pay_date, cash_account_code, expense_account_code=None, job_order_id=None):
    """Post payroll payment journal and mark payment paid. Returns description."""
    pay_date = _parse_date_input(pay_date)
    if payroll_payment.is_paid:
        raise ValueError('รายการนี้จ่ายแล้ว')
    amount, wht, ssf, net_pay = _payroll_payment_amounts(payroll_payment, tenant)
    if net_pay < 0:
        raise ValueError('ยอดสุทธิติดลบ — ตรวจสอบภาษี/ประกันสังคม')
    expense_account = expense_account_code or _default_payroll_expense_account(tenant, payroll_payment.payment_type)
    cash_account_code = cash_account_code or _resolve_cash_account('โอนเงิน', tenant)
    wht_account_code = _resolve_wht_payable_account(tenant)
    ssf_account_code = _resolve_ssf_payable_account(tenant)
    if not expense_account or not cash_account_code:
        raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่ายและบัญชีจ่ายเงิน')
    if wht > 0 and not wht_account_code:
        raise ValueError('ไม่พบบัญชีภาษีหัก ณ ที่จ่ายค้างจ่าย')
    if ssf > 0 and not ssf_account_code:
        raise ValueError('ไม่พบบัญชีประกันสังคมรอนำส่ง')

    period = payroll_payment.period
    emp_name = payroll_payment.employee.name
    if payroll_payment.payment_type == 'salary':
        desc = f'จ่ายเงินเดือน {emp_name} {period.month}/{period.year}'
    else:
        desc = f'จ่ายค่าแรง {emp_name} {period.month}/{period.year}'

    lines = [
        (expense_account, desc, amount, Decimal('0.00')),
        (cash_account_code, desc, Decimal('0.00'), net_pay),
    ]
    if wht > 0:
        lines.append((wht_account_code, desc, Decimal('0.00'), wht))
    if ssf > 0:
        lines.append((ssf_account_code, desc, Decimal('0.00'), ssf))
    post_journal(pay_date, desc, lines, 'payroll', str(payroll_payment.id), tenant=tenant)
    payroll_payment.is_paid = True
    payroll_payment.save(update_fields=['is_paid'])

    if job_order_id:
        from .models import JobOrder
        from .cost_accounting import record_labor_job_cost
        job_order = JobOrder.objects.filter(pk=job_order_id, tenant=tenant).first()
        if job_order:
            record_labor_job_cost(
                tenant, job_order, pay_date, amount,
                description=desc, ref_type='payroll', ref_id=str(payroll_payment.id),
            )

    unpaid = PayrollPayment.objects.filter(tenant=tenant, period=period, is_paid=False).exists()
    if not unpaid and period.status != 'paid':
        period.status = 'paid'
        period.save(update_fields=['status'])
    return desc


def _find_liability_account(tenant, keywords, preferred_codes=None, exclude_keywords=None):
    accounts = Account.objects.filter(tenant=tenant, type='liability', is_active=True).order_by('code')
    if exclude_keywords:
        for word in exclude_keywords:
            accounts = accounts.exclude(name__icontains=word)
    for keyword in keywords:
        account = accounts.filter(name__icontains=keyword).first()
        if account:
            return account.code
    if preferred_codes:
        keyword_checks = [keyword.lower() for keyword in keywords]
        for code in preferred_codes:
            account = accounts.filter(code=code).first()
            if account and any(keyword in account.name.lower() for keyword in keyword_checks):
                return account.code
    return None


def _ensure_liability_account(tenant, keywords, default_name, preferred_codes, exclude_keywords=None):
    code = _find_liability_account(tenant, keywords, preferred_codes, exclude_keywords)
    if code:
        return code
    parent_code = '2200' if Account.objects.filter(tenant=tenant, code='2200').exists() else '2100'
    for candidate in preferred_codes:
        if not Account.objects.filter(tenant=tenant, code=candidate).exists():
            Account.objects.create(
                tenant=tenant,
                code=candidate,
                name=default_name,
                type='liability',
                normal='credit',
                parent=parent_code,
                is_active=True,
            )
            return candidate
    next_code = preferred_codes[-1]
    Account.objects.create(
        tenant=tenant,
        code=next_code,
        name=default_name,
        type='liability',
        normal='credit',
        parent=parent_code,
        is_active=True,
    )
    return next_code


def _resolve_wht_payable_account(tenant):
    return _ensure_liability_account(
        tenant,
        keywords=['ภาษีหัก ณ ที่จ่าย', 'หัก ณ ที่จ่ายค้าง', 'ภงด', 'withholding'],
        default_name='ภาษีหัก ณ ที่จ่ายค้างจ่าย',
        preferred_codes=['2202', '2210', '2105'],
        exclude_keywords=['รอเครดิต', 'ถูกหัก', 'ซื้อ'],
    )


def _resolve_ssf_payable_account(tenant):
    return _ensure_liability_account(
        tenant,
        keywords=['ประกันสังคม', 'social security'],
        default_name='ประกันสังคมรอนำส่ง',
        preferred_codes=['2204', '2211'],
        exclude_keywords=['ประกันผลงาน', 'ผลงาน'],
    )


def _resolve_account_code(tenant, preferred_codes, keywords=None, account_types=None, exclude_keywords=None):
    accounts = Account.objects.filter(tenant=tenant, is_active=True)
    if account_types:
        accounts = accounts.filter(type__in=account_types)
    if exclude_keywords:
        for word in exclude_keywords:
            accounts = accounts.exclude(name__icontains=word)
    if keywords:
        for keyword in keywords:
            match = accounts.filter(name__icontains=keyword).order_by('code').first()
            if match:
                return match.code
    for code in preferred_codes:
        if accounts.filter(code=code).exists():
            return code
    if account_types:
        fallback = _get_postable_accounts(tenant, *account_types).first()
        if fallback:
            return fallback.code
    raise ValueError(
        f'ไม่พบบัญชีที่ใช้ลงรายการ ({", ".join(preferred_codes)}) — กรุณาเพิ่มในผังบัญชีก่อน'
    )


def _resolve_ar_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['1201', '1200'],
        keywords=['ลูกหนี้การค้า', 'ลูกหนี้', 'accounts receivable'],
        account_types=['asset'],
    )


def _resolve_revenue_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['4001', '4100', '4000'],
        keywords=['รายได้จากการขาย', 'รายได้'],
        account_types=['revenue'],
    )


def _resolve_vat_output_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['2201', '2200'],
        keywords=['ภาษีมูลค่าเพิ่มขาย', 'ภาษีขายรอนำส่ง', 'ภาษีขาย'],
        account_types=['liability'],
        exclude_keywords=['ซื้อ', 'รอเครดิต'],
    )


def _resolve_cogs_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['5001', '5100', '5000'],
        keywords=['ต้นทุนขาย'],
        account_types=['cogs'],
    )


def _resolve_inventory_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['1301', '1300'],
        keywords=['สินค้าคงเหลือ', 'inventory'],
        account_types=['asset'],
        exclude_keywords=['ลูกหนี้', 'เงินสด', 'ธนาคาร'],
    )


def _resolve_ap_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['2101', '2100'],
        keywords=['เจ้าหนี้การค้า', 'เจ้าหนี้', 'accounts payable'],
        account_types=['liability'],
        exclude_keywords=['ภาษี', 'เงินเดือน', 'ประกัน', 'มัดจำ', 'รอนำส่ง'],
    )


def _resolve_vat_input_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['1401', '1133', '1600'],
        keywords=['ภาษีมูลค่าเพิ่มซื้อ', 'ภาษีซื้อ', 'vat input'],
        account_types=['asset'],
        exclude_keywords=['หัก ณ ที่จ่าย', 'ลูกหนี้', 'เงินสด'],
    )


def _resolve_purchase_expense_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['6211', '6103', '6005', '6006', '6007'],
        keywords=[
            'วัสดุสำนักงาน', 'เครื่องใช้สำนักงาน', 'อุปกรณ์สำนักงาน',
            'ค่าวัสดุ', 'ค่าใช้จ่าย', 'บริการ',
        ],
        account_types=['expense'],
    )


def _purchase_expense_debit_accounts(tenant):
    """Expense + office-supply/equipment assets for purchase debit picker."""
    accounts = list(_get_postable_accounts(tenant, 'expense', 'asset'))
    extra_kw = ('สำนักงาน', 'วัสดุ', 'เครื่องใช้', 'อุปกรณ์')
    exclude_kw = ('เงินสด', 'ธนาคาร', 'ลูกหนี้', 'ภาษีซื้อ', 'ภาษีมูลค่าเพิ่ม', 'มัดจำ')
    result = []
    for acc in accounts:
        name = acc.name or ''
        if acc.type == 'expense':
            result.append(acc)
            continue
        if acc.type == 'asset' and any(k in name for k in extra_kw) and not any(k in name for k in exclude_kw):
            result.append(acc)
    return result


def _resolve_other_expense_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['6007', '6006'],
        keywords=['ค่าใช้จ่ายอื่น', 'other expense'],
        account_types=['expense'],
        exclude_keywords=['ขาย', 'บริหาร', 'เสื่อม', 'เงินเดือน', 'บุคคลากร'],
    )


def _parse_receipt_transfer_fee(post_data, tenant, max_amount=None):
    """Parse transfer/bank fee fields from receipt forms."""
    try:
        other_fees = Decimal(str(post_data.get('other_fees') or '0')).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        other_fees = Decimal('0.00')
    if other_fees < 0:
        raise ValueError('ค่าธรรมเนียมต้องไม่ติดลบ')
    if max_amount is not None and other_fees > Decimal(str(max_amount)):
        raise ValueError('ค่าธรรมเนียมต้องไม่เกินยอดรับ')
    fee_label = (post_data.get('other_fee_type') or '').strip() or 'ค่าธรรมเนียมโอนเงิน'
    fee_account = None
    if other_fees > 0:
        fee_account = pick_account_code(
            tenant, 'journal_other_expense_account', post_data,
            _resolve_other_expense_account, ['expense'],
        )
        if not fee_account:
            raise ValueError('กรุณาเลือกบัญชีค่าธรรมเนียม (เช่น ค่าธรรมเนียมโอนเงิน)')
    return other_fees, fee_label, fee_account


def _apply_transfer_fee_to_lines(lines, other_fees, fee_account_code, fee_label, ref_no):
    """Split bank debit into net deposit + fee expense debit."""
    fee = Decimal(str(other_fees or 0)).quantize(Decimal('0.01'))
    if fee <= 0:
        return lines
    out = []
    adjusted = False
    for code, desc, debit, credit in lines:
        dr = Decimal(str(debit or 0))
        cr = Decimal(str(credit or 0))
        if not adjusted and dr > 0:
            if dr < fee:
                raise ValueError('ค่าธรรมเนียมมากกว่ายอดรับเข้าบัญชีเงินฝาก')
            out.append((code, desc, (dr - fee).quantize(Decimal('0.01')), cr))
            out.append((fee_account_code, f'{fee_label} {ref_no}', fee, Decimal('0.00')))
            adjusted = True
        else:
            out.append((code, desc, debit, credit))
    if not adjusted:
        raise ValueError('ไม่สามารถลงบัญชีค่าธรรมเนียมได้ — ไม่พบบรรทัดรับเงิน')
    return out


def _purchase_form_account_fields(tenant):
    expense_field = account_field(
        tenant, 'journal_expense_account', 'ค่าใช้จ่าย / วัสดุ / เครื่องใช้สำนักงาน (เดบิต)',
        ['expense'], _resolve_purchase_expense_account, 'service',
    )
    expense_field['accounts'] = _purchase_expense_debit_accounts(tenant)
    return [
        account_field(tenant, 'journal_inventory_account', 'สินค้าคงเหลือ (เดบิต)', ['asset'], _resolve_inventory_account, 'product'),
        expense_field,
        account_field(tenant, 'journal_vat_input_account', 'ภาษีซื้อ (เดบิต)', ['asset'], _resolve_vat_input_account, 'vat'),
        account_field(tenant, 'journal_credit_account', 'เจ้าหนี้ / จ่ายเงิน (เครดิต)', ['asset', 'liability'], _resolve_ap_account, 'credit'),
        account_field(
            tenant, 'journal_wht_payable_account', 'ภาษีหัก ณ ที่จ่ายค้างจ่าย (เครดิต)',
            ['liability'], _resolve_wht_payable_account, 'wht', required=False,
        ),
    ]


def _sales_form_account_fields(tenant):
    return [
        account_field(tenant, 'journal_debit_account', 'รับ / ลูกหนี้ (เดบิต)', ['asset'], _resolve_ar_account, 'debit'),
        account_field(tenant, 'journal_revenue_account', 'รายได้ (เครดิต)', ['revenue'], _resolve_revenue_account, 'revenue'),
        account_field(tenant, 'journal_vat_output_account', 'ภาษีขาย (เครดิต)', ['liability'], _resolve_vat_output_account, 'vat'),
        account_field(
            tenant, 'journal_wht_receivable_account', 'ภาษีหัก ณ ที่จ่ายรอเครดิต (เดบิต)',
            ['asset'], _resolve_wht_receivable_account, 'wht', required=False,
        ),
        account_field(
            tenant, 'journal_other_expense_account', 'ค่าใช้จ่ายอื่น ๆ (เดบิต)',
            ['expense'], _resolve_other_expense_account, 'fee', required=False,
        ),
        account_field(tenant, 'journal_cogs_account', 'ต้นทุนขาย (เดบิต)', ['cogs'], _resolve_cogs_account, 'cogs', required=False),
        account_field(tenant, 'journal_inventory_cogs_account', 'สินค้าคงเหลือ — COGS (เครดิต)', ['asset'], _resolve_inventory_account, 'cogs_inv', required=False),
    ]


def _resolve_sales_discount(post_data, subtotal_before_discount):
    """Return (discount_type, discount_percent, discount_baht) from sales form POST."""
    discount_type = (post_data.get('discount_type') or 'amount').strip()
    if discount_type not in ('amount', 'percent'):
        discount_type = 'amount'
    try:
        discount_input = Decimal(str(post_data.get('discount') or '0').replace(',', ''))
    except (InvalidOperation, ValueError, TypeError):
        discount_input = Decimal('0.00')
    if discount_input < 0:
        discount_input = Decimal('0.00')
    subtotal_before_discount = Decimal(str(subtotal_before_discount or 0))
    if discount_type == 'percent':
        if discount_input > Decimal('100'):
            discount_input = Decimal('100')
        discount_percent = discount_input.quantize(Decimal('0.01'))
        discount = (subtotal_before_discount * discount_percent / Decimal('100')).quantize(Decimal('0.01'))
    else:
        discount_percent = Decimal('0.00')
        discount = discount_input.quantize(Decimal('0.01'))
    if discount > subtotal_before_discount:
        discount = subtotal_before_discount
    return discount_type, discount_percent, discount


def _parse_sales_withholding(post_data, subtotal):
    """Return (withholding_amount, rate_or_none) from sales form POST data."""
    if post_data.get('use_wht') != 'on':
        return Decimal('0.00'), None
    rate_choice = (post_data.get('wht_rate_choice') or '').strip()
    if rate_choice == 'amount':
        raw = (post_data.get('wht_amount') or '').strip()
        if not raw:
            raise ValueError('กรุณาระบุจำนวนเงินภาษีหัก ณ ที่จ่าย')
        try:
            amt = Decimal(str(raw).replace(',', '')).quantize(Decimal('0.01'))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError('จำนวนเงินภาษีหัก ณ ที่จ่ายไม่ถูกต้อง')
        if amt < 0:
            raise ValueError('จำนวนเงินภาษีหัก ณ ที่จ่ายต้องไม่ติดลบ')
        return amt, None
    if rate_choice == 'custom':
        raw_rate = (post_data.get('wht_rate') or '').strip()
        if not raw_rate:
            raise ValueError('กรุณาระบุอัตราภาษีหัก ณ ที่จ่าย')
        try:
            rate = Decimal(str(raw_rate).replace(',', ''))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError('อัตราภาษีหัก ณ ที่จ่ายไม่ถูกต้อง')
    elif rate_choice:
        try:
            rate = Decimal(str(rate_choice).replace(',', ''))
        except (InvalidOperation, ValueError, TypeError):
            raise ValueError('อัตราภาษีหัก ณ ที่จ่ายไม่ถูกต้อง')
    else:
        raise ValueError('กรุณาเลือกอัตราหรือระบุจำนวนเงินภาษีหัก ณ ที่จ่าย')
    if rate <= 0:
        raise ValueError('อัตราภาษีหัก ณ ที่จ่ายต้องมากกว่า 0')
    amt = (subtotal * rate / Decimal('100')).quantize(Decimal('0.01'))
    return amt, rate


def _parse_sales_other_fees(post_data):
    raw = (post_data.get('other_fees') or '').strip()
    if not raw:
        return Decimal('0.00')
    amt = Decimal(raw).quantize(Decimal('0.01'))
    if amt < 0:
        raise ValueError('ค่าดำเนินการ/ค่าธรรมเนียมต้องไม่ติดลบ')
    return amt


def _resolve_wht_receivable_account(tenant):
    return _resolve_account_code(
        tenant,
        preferred_codes=['1402'],
        keywords=['หัก', 'รอเครดิต'],
        account_types=['asset'],
    )


def _payment_form_account_fields(tenant):
    return {
        'ar': account_field(tenant, 'journal_ar_account', 'ลูกหนี้การค้า (เครดิต)', ['asset'], _resolve_ar_account),
        'ap': account_field(tenant, 'journal_ap_account', 'เจ้าหนี้การค้า (เดบิต)', ['liability'], _resolve_ap_account),
        'wht_payable': account_field(
            tenant, 'journal_wht_payable_account', 'ภาษีหัก ณ ที่จ่ายรอนำส่ง (เดบิต)',
            ['liability'], _resolve_wht_payable_account, required=False,
        ),
        'wht_receivable': account_field(
            tenant, 'journal_wht_receivable_account', 'ภาษีหัก ณ ที่จ่ายรอเครดิต',
            ['asset'], _resolve_wht_receivable_account, required=False,
        ),
        'other_expense': account_field(
            tenant, 'journal_other_expense_account', 'ค่าใช้จ่ายอื่น ๆ (เดบิต)',
            ['expense'], _resolve_other_expense_account, required=False,
        ),
    }


def _ap_payment_account_names(tenant):
    """code → name map for AP payment journal preview."""
    names = {}
    for acc in _get_cash_bank_accounts(tenant):
        names[acc.code] = acc.name
    fields = _payment_form_account_fields(tenant)
    for key in ('ap', 'wht_payable', 'wht_receivable'):
        for acc in fields[key].get('accounts') or []:
            names[acc.code] = acc.name
    return names


def _create_ap_payment_from_request(request, tenant, *, redirect_name='accounting:payments'):
    """Create Payment + journal for an issued purchase; redirect back to redirect_name."""
    form = PaymentForm(request.POST)
    if not form.is_valid():
        messages.error(request, 'ข้อมูลจ่ายชำระไม่ถูกต้อง กรุณาตรวจสอบอีกครั้ง')
        if redirect_name == 'accounting:payments':
            return _payments_redirect(request)
        return tenant_redirect(request, redirect_name)
    try:
        purchase = get_object_or_404(Purchase, pk=form.cleaned_data['purchase_id'], tenant=tenant)
        if purchase.status == 'voided':
            raise ValueError(f'{purchase.pur_no} ถูกยกเลิกแล้ว')
        if purchase.status == 'paid':
            raise ValueError(f'{purchase.pur_no} ชำระแล้ว')
        proof_file = request.FILES.get('payment_proof') or request.FILES.get('attachment')
        if proof_file:
            ok, file_error = _validate_purchase_attachment(proof_file)
            if not ok:
                raise ValueError(file_error)
        payment = Payment.objects.create(
            tenant=tenant,
            pay_no=next_no('PAY', Payment, 'pay_no', tenant),
            pdate=form.cleaned_data['pdate'],
            purchase=purchase,
            supplier=purchase.supplier,
            amount=form.cleaned_data['amount'],
            method=form.cleaned_data['method'],
            note=form.cleaned_data['note'],
        )
        if proof_file:
            _apply_payment_attachment(payment, uploaded_file=proof_file)
            payment.save(update_fields=['attachment', 'attachment_name', 'attachment_content_type'])
        purchase.status = 'paid'
        purchase.payment_date = form.cleaned_data['pdate']
        purchase.save(update_fields=['status', 'payment_date'])
        cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(payment.method, tenant)
        ap_account = pick_account_code(tenant, 'journal_ap_account', request.POST, _resolve_ap_account, ['liability'])
        if not ap_account:
            raise ValueError('กรุณาเลือกบัญชีเจ้าหนี้การค้า')
        _wht_cert = purchase.withholdingtaxcertificate_set.first()
        _wht_amt = _wht_cert.withheld_amount if _wht_cert else Decimal('0.00')
        # ถ้าลง WHT ค้างจ่ายตอนสร้างใบสั่งจ้างแล้ว ไม่ต้องลงซ้ำตอนจ่ายชำระ
        if Decimal(str(purchase.withholding_tax or 0)) > 0:
            _wht_amt = Decimal('0.00')
        _pay_lines = [
            (ap_account, payment.pay_no, payment.amount, Decimal('0.00')),
            (cash_account, payment.pay_no, Decimal('0.00'), payment.amount),
        ]
        if _wht_amt > 0:
            wht_payable = pick_account_code(
                tenant, 'journal_wht_payable_account', request.POST, _resolve_wht_payable_account, ['liability'],
            )
            wht_receivable = pick_account_code(
                tenant, 'journal_wht_receivable_account', request.POST, _resolve_wht_receivable_account, ['asset'],
            )
            if not wht_payable or not wht_receivable:
                raise ValueError('กรุณาเลือกบัญชีภาษีหัก ณ ที่จ่าย')
            _pay_lines.append((wht_payable, payment.pay_no, _wht_amt, Decimal('0.00')))
            _pay_lines.append((wht_receivable, payment.pay_no, Decimal('0.00'), _wht_amt))
        payment.journal = post_journal(
            payment.pdate,
            f'จ่ายชำระ: {purchase.pur_no} | {payment.pay_no}',
            _pay_lines,
            'payment',
            payment.pay_no,
            tenant=tenant,
        )
        payment.save(update_fields=['journal'])
        messages.success(request, f'จ่ายชำระ {payment.pay_no} สำเร็จ — เปิดใบสำคัญจ่ายเงิน')
        query = {'back': 'purchases'} if redirect_name == 'accounting:purchases' else None
        if query:
            return tenant_redirect_with_query(request, 'accounting:payment_print', query, payment.id)
        return tenant_redirect(request, 'accounting:payment_print', payment.id)
    except ValueError as exc:
        messages.error(request, str(exc))
    if redirect_name == 'accounting:payments':
        return _payments_redirect(request)
    return tenant_redirect(request, redirect_name)


def _note_form_account_fields(tenant):
    return [
        account_field(tenant, 'journal_ar_account', 'ลูกหนี้การค้า', ['asset'], _resolve_ar_account),
        account_field(tenant, 'journal_revenue_account', 'รายได้', ['revenue'], _resolve_revenue_account),
        account_field(tenant, 'journal_vat_output_account', 'ภาษีขาย', ['liability'], _resolve_vat_output_account, required=False),
    ]


def _account_values_from_post(tenant, fields, post_data):
    values = {}
    resolvers = {
        'journal_debit_account': _resolve_ar_account,
        'journal_revenue_account': _resolve_revenue_account,
        'journal_vat_output_account': _resolve_vat_output_account,
        'journal_cogs_account': _resolve_cogs_account,
        'journal_inventory_cogs_account': _resolve_inventory_account,
        'journal_inventory_account': _resolve_inventory_account,
        'journal_expense_account': _resolve_purchase_expense_account,
        'journal_vat_input_account': _resolve_vat_input_account,
        'journal_credit_account': _resolve_ap_account,
        'journal_ar_account': _resolve_ar_account,
        'journal_ap_account': _resolve_ap_account,
        'journal_wht_payable_account': _resolve_wht_payable_account,
        'journal_wht_receivable_account': _resolve_wht_receivable_account,
        'journal_other_expense_account': _resolve_other_expense_account,
    }
    for field in fields:
        fname = field['field_name'] if isinstance(field, dict) else field.field_name
        types = field.get('account_types') if isinstance(field, dict) else field['account_types']
        resolver = resolvers.get(fname)
        values[fname] = pick_account_code(tenant, fname, post_data, resolver, types) or ''
    return values


def _purchase_amounts(purchase):
    product_gross = Decimal('0.00')
    service_gross = Decimal('0.00')
    for item in purchase.items.select_related('product'):
        amt = Decimal(str(item.amount or 0))
        if item.product and item.product.product_type == 'product':
            product_gross += amt
        else:
            # service, or non-stock (no product) → expense
            service_gross += amt
    gross = (product_gross + service_gross).quantize(Decimal('0.01'))
    subtotal = Decimal(str(purchase.subtotal or 0)).quantize(Decimal('0.01'))
    # Inclusive VAT stores line amounts as gross; scale back to ex-VAT subtotal.
    if gross > 0 and subtotal > 0 and abs(gross - subtotal) > Decimal('0.009'):
        product_subtotal = (product_gross * subtotal / gross).quantize(Decimal('0.01'))
        service_subtotal = (subtotal - product_subtotal).quantize(Decimal('0.01'))
        return product_subtotal, service_subtotal
    return product_gross.quantize(Decimal('0.01')), service_gross.quantize(Decimal('0.01'))


def _purchase_wht_amount(purchase):
    return Decimal(str(getattr(purchase, 'withholding_tax', 0) or 0)).quantize(Decimal('0.01'))


def _get_purchase_journal_plan(purchase):
    product_subtotal, service_subtotal = _purchase_amounts(purchase)
    is_immediate = purchase.status == 'paid'
    wht = _purchase_wht_amount(purchase)
    credit_amount = (Decimal(str(purchase.total or 0)) - wht).quantize(Decimal('0.01'))
    roles = []
    if product_subtotal > 0:
        roles.append({
            'key': 'inventory',
            'label': 'สินค้าคงเหลือ (เดบิต)',
            'amount': product_subtotal,
            'account_types': ['asset'],
            'field_name': 'journal_inventory_account',
        })
    if service_subtotal > 0:
        roles.append({
            'key': 'expense',
            'label': 'ค่าใช้จ่าย / วัสดุ / เครื่องใช้สำนักงาน (เดบิต)',
            'amount': service_subtotal,
            'account_types': ['expense', 'asset'],
            'field_name': 'journal_expense_account',
        })
    if purchase.vat > 0:
        roles.append({
            'key': 'vat_input',
            'label': 'ภาษีซื้อ (เดบิต)',
            'amount': purchase.vat,
            'account_types': ['asset'],
            'field_name': 'journal_vat_input_account',
        })
    roles.append({
        'key': 'credit',
        'label': 'เงินสด / ธนาคาร (เครดิต)' if is_immediate else 'เจ้าหนี้การค้า (เครดิต)',
        'amount': credit_amount,
        'account_types': ['asset'] if is_immediate else ['liability'],
        'field_name': 'journal_credit_account',
    })
    if wht > 0:
        roles.append({
            'key': 'wht_payable',
            'label': 'ภาษีหัก ณ ที่จ่ายค้างจ่าย (เครดิต)',
            'amount': wht,
            'account_types': ['liability'],
            'field_name': 'journal_wht_payable_account',
        })
    return roles


def _enrich_journal_roles_with_accounts(tenant, roles):
    type_set = set()
    for role in roles:
        type_set.update(role.get('account_types') or [])
    if any(role.get('key') == 'expense' for role in roles):
        type_set.update(['expense', 'asset'])
    accounts = list(_get_postable_accounts(tenant, *sorted(type_set))) if type_set else []
    expense_debit_accounts = (
        _purchase_expense_debit_accounts(tenant)
        if any(role.get('key') == 'expense' for role in roles) else []
    )
    enriched = []
    for role in roles:
        role_copy = dict(role)
        if role.get('key') == 'expense':
            role_copy['accounts'] = list(expense_debit_accounts)
        else:
            allowed = set(role['account_types'])
            role_copy['accounts'] = [acc for acc in accounts if acc.type in allowed]
        enriched.append(role_copy)
    return enriched


def _try_resolve_role_account(tenant, role_key, purchase=None, cash_account_code=None):
    try:
        if role_key == 'inventory':
            return _resolve_inventory_account(tenant)
        if role_key == 'expense':
            return _resolve_purchase_expense_account(tenant)
        if role_key == 'vat_input':
            return _resolve_vat_input_account(tenant)
        if role_key == 'credit':
            if purchase and purchase.status == 'paid':
                return cash_account_code or _resolve_cash_account('เงินสด', tenant)
            return _resolve_ap_account(tenant)
        if role_key == 'wht_payable':
            return _resolve_wht_payable_account(tenant)
    except ValueError:
        return None
    return None


def _resolve_purchase_journal_codes(tenant, purchase, post_data=None, cash_account_code=None):
    roles = _get_purchase_journal_plan(purchase)
    codes = {}
    missing_roles = []
    for role in roles:
        field = role['field_name']
        code = None
        manual = (post_data.get(field) if post_data else None) or ''
        manual = str(manual).strip()
        if manual and Account.objects.filter(tenant=tenant, code=manual, is_active=True).exists():
            codes[role['key']] = manual
            continue
        if role['key'] == 'credit' and purchase.status == 'paid' and cash_account_code:
            if Account.objects.filter(tenant=tenant, code=cash_account_code, is_active=True).exists():
                codes[role['key']] = cash_account_code
                continue
        code = _try_resolve_role_account(tenant, role['key'], purchase, cash_account_code)
        if code and Account.objects.filter(tenant=tenant, code=code, is_active=True).exists():
            codes[role['key']] = code
        else:
            missing_roles.append(role)
    return codes, missing_roles


def _build_purchase_journal_lines(purchase, codes):
    product_subtotal, service_subtotal = _purchase_amounts(purchase)
    wht = _purchase_wht_amount(purchase)
    vat = Decimal(str(purchase.vat or 0)).quantize(Decimal('0.01'))
    credit_amount = (Decimal(str(purchase.total or 0)) - wht).quantize(Decimal('0.01'))
    lines = []
    if product_subtotal > 0:
        lines.append((codes['inventory'], f'PO {purchase.pur_no}', product_subtotal, 0))
    if service_subtotal > 0:
        lines.append((codes['expense'], f'PO {purchase.pur_no}', service_subtotal, 0))
    if vat > 0:
        lines.append((codes['vat_input'], f'VAT {purchase.pur_no}', vat, 0))
    lines.append((codes['credit'], f'PO {purchase.pur_no}', 0, credit_amount))
    if wht > 0:
        lines.append((codes['wht_payable'], f'WHT {purchase.pur_no}', 0, wht))
    return lines


def _prepare_purchase_journal_picker(tenant, purchase, post_data=None, cash_account_code=None):
    roles = _get_purchase_journal_plan(purchase)
    codes, missing_roles = _resolve_purchase_journal_codes(tenant, purchase, post_data, cash_account_code)
    enriched = _enrich_journal_roles_with_accounts(tenant, roles)
    for role in enriched:
        suggested = codes.get(role['key'], '')
        role['suggested_code'] = suggested
        if suggested and not any(getattr(acc, 'code', '') == suggested for acc in role.get('accounts') or []):
            extra = Account.objects.filter(tenant=tenant, code=suggested, is_active=True).first()
            if extra:
                role['accounts'] = [extra, *(role.get('accounts') or [])]
    return enriched, missing_roles, codes


def _post_purchase_journal(tenant, purchase, post_data=None, cash_account_code=None, journal_date=None):
    roles, missing_roles, codes = _prepare_purchase_journal_picker(
        tenant, purchase, post_data, cash_account_code,
    )
    if missing_roles:
        return {'ok': False, 'roles': roles, 'purchase': purchase}
    lines = _build_purchase_journal_lines(purchase, codes)
    total_dr = sum((Decimal(str(line[2] or 0)) for line in lines), Decimal('0.00'))
    total_cr = sum((Decimal(str(line[3] or 0)) for line in lines), Decimal('0.00'))
    if total_dr != total_cr:
        return {
            'ok': False,
            'purchase': purchase,
            'error': f'ยอดเดบิต/เครดิตไม่เท่ากัน (Dr {total_dr} / Cr {total_cr}) กรุณาตรวจสอบ VAT และภาษีหัก ณ ที่จ่าย',
        }
    doc_label = Purchase.doc_kind_verb_for(getattr(purchase, 'doc_kind', ''))
    tax_no = (getattr(purchase, 'supplier_tax_invoice_no', '') or '').strip()
    tax_note = f' | ใบกำกับ {tax_no}' if tax_no else ''
    jdate = _parse_date_input(journal_date or purchase.supplier_tax_invoice_date or purchase.pdate)
    fx_note_text = ''
    if getattr(purchase, 'currency_id', None) and Decimal(str(purchase.exchange_rate or 1)) != Decimal('1'):
        from .currency_fx import fx_journal_note
        fx_note_text = fx_journal_note(
            purchase.currency,
            purchase.exchange_rate,
            purchase.foreign_total or purchase.total,
            purchase.total,
        )
    try:
        journal = post_journal(
            jdate,
            f'{doc_label}: {purchase.supplier.name} | {purchase.pur_no}{tax_note}',
            lines,
            'purchase',
            purchase.pur_no,
            tenant=tenant,
            fx_note=fx_note_text,
        )
    except (ValueError, IntegrityError) as exc:
        return {'ok': False, 'purchase': purchase, 'error': str(exc)}
    return {'ok': True, 'journal': journal}


def _build_sales_journal_lines(
    tenant, invoice, revenue_amount, debit_account=None, post_data=None, sale_mode='credit',
    withholding_tax=None, other_fees=None,
):
    wht = withholding_tax
    if wht is None:
        if post_data is not None:
            wht, _ = _parse_sales_withholding(post_data, revenue_amount)
        else:
            wht = getattr(invoice, 'withholding_tax', None) or Decimal('0.00')
    wht = (wht or Decimal('0.00')).quantize(Decimal('0.01'))
    fees = other_fees
    if fees is None:
        if post_data is not None:
            fees = _parse_sales_other_fees(post_data)
        else:
            fees = getattr(invoice, 'other_fees', None) or Decimal('0.00')
    fees = (fees or Decimal('0.00')).quantize(Decimal('0.01'))
    debit_total = (invoice.total - wht - fees).quantize(Decimal('0.01'))
    if post_data is not None:
        if sale_mode == 'cash':
            debit_resolver = lambda t: _resolve_cash_account('เงินสด', t)
        elif sale_mode == 'transfer':
            debit_resolver = lambda t: _resolve_cash_account('โอนเงิน', t)
        else:
            debit_resolver = _resolve_ar_account
        debit_account = pick_account_code(tenant, 'journal_debit_account', post_data, debit_resolver, ['asset'])
        revenue_account = pick_account_code(tenant, 'journal_revenue_account', post_data, _resolve_revenue_account, ['revenue'])
        if not debit_account or not revenue_account:
            raise ValueError('กรุณาเลือกบัญชีรับ/ลูกหนี้ และบัญชีรายได้')
        lines = [
            (debit_account, f'INV {invoice.inv_no}', debit_total, Decimal('0.00')),
            (revenue_account, f'INV {invoice.inv_no}', Decimal('0.00'), revenue_amount),
        ]
        if invoice.vat > 0:
            vat_account = pick_account_code(tenant, 'journal_vat_output_account', post_data, _resolve_vat_output_account, ['liability'])
            if not vat_account:
                raise ValueError('กรุณาเลือกบัญชีภาษีขาย')
            lines.append((vat_account, f'VAT {invoice.inv_no}', Decimal('0.00'), invoice.vat))
        if wht > 0:
            wht_account = pick_account_code(
                tenant, 'journal_wht_receivable_account', post_data, _resolve_wht_receivable_account, ['asset'],
            )
            if not wht_account:
                raise ValueError('กรุณาเลือกบัญชีภาษีหัก ณ ที่จ่ายรอเครดิต')
            lines.append((wht_account, f'WHT {invoice.inv_no}', wht, Decimal('0.00')))
        if fees > 0:
            fee_account = pick_account_code(
                tenant, 'journal_other_expense_account', post_data, _resolve_other_expense_account, ['expense'],
            )
            if not fee_account:
                raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่ายอื่น ๆ')
            lines.append((fee_account, f'Fee {invoice.inv_no}', fees, Decimal('0.00')))
        return lines
    ar_account = debit_account or _resolve_ar_account(tenant)
    revenue_account = _resolve_revenue_account(tenant)
    lines = [
        (ar_account, f'INV {invoice.inv_no}', debit_total, Decimal('0.00')),
        (revenue_account, f'INV {invoice.inv_no}', Decimal('0.00'), revenue_amount),
    ]
    if invoice.vat > 0:
        lines.append((_resolve_vat_output_account(tenant), f'VAT {invoice.inv_no}', Decimal('0.00'), invoice.vat))
    if wht > 0:
        lines.append((_resolve_wht_receivable_account(tenant), f'WHT {invoice.inv_no}', wht, Decimal('0.00')))
    if fees > 0:
        lines.append((_resolve_other_expense_account(tenant), f'Fee {invoice.inv_no}', fees, Decimal('0.00')))
    return lines


def _repost_invoice_journal(tenant, invoice):
    """Create journal for an invoice that was saved without a successful journal post."""
    if invoice.journal_id:
        raise ValueError(f'{invoice.inv_no} มีรายการบัญชีแล้ว')
    revenue_amount = (invoice.total - invoice.vat).quantize(Decimal('0.01'))
    lines = _build_sales_journal_lines(
        tenant,
        invoice,
        revenue_amount,
        withholding_tax=invoice.withholding_tax,
        other_fees=invoice.other_fees,
    )
    from .currency_fx import fx_journal_note
    fx_note_text = ''
    if getattr(invoice, 'currency_id', None) and Decimal(str(invoice.exchange_rate or 1)) != Decimal('1'):
        fx_note_text = fx_journal_note(
            invoice.currency, invoice.exchange_rate,
            invoice.foreign_total or invoice.total, invoice.total,
        )
    journal = post_journal(
        invoice.idate,
        f'ขาย: {invoice.customer.name} | {invoice.inv_no}',
        lines,
        'invoice',
        invoice.inv_no,
        tenant=tenant,
        fx_note=fx_note_text,
    )
    invoice.journal = journal
    invoice.save(update_fields=['journal'])
    return journal


def _repost_electricity_journal(tenant, bill):
    if bill.journal_id:
        raise ValueError(f'{bill.bill_no} มีรายการบัญชีแล้ว')
    lines = [
        ('6008', f'ค่าไฟฟ้า {bill.billing_period} ({bill.kwh} kWh)', bill.subtotal, 0),
    ]
    if bill.vat > 0:
        lines.append(('1401', f'VAT ค่าไฟฟ้า {bill.bill_no}', bill.vat, 0))
    lines.append((bill.payment_account or '2101', f'ค่าไฟฟ้า {bill.bill_no}', 0, bill.total))
    journal = post_journal(
        bill.bill_date,
        f'ค่าไฟฟ้า {bill.billing_period} | {bill.bill_no}',
        lines,
        'electricity',
        bill.bill_no,
        tenant=tenant,
    )
    bill.journal = journal
    bill.save(update_fields=['journal'])
    return journal


def _invoice_deductions_already_posted(invoice):
    """True when sale journal already booked WHT/fees and AR at net receivable."""
    if not invoice or not getattr(invoice, 'journal_id', None):
        return False
    wht = Decimal(str(getattr(invoice, 'withholding_tax', 0) or 0))
    fees = Decimal(str(getattr(invoice, 'other_fees', 0) or 0))
    return wht > 0 or fees > 0


def _build_receipt_journal_lines(
    tenant, receipt, cash_account=None, ar_account=None,
    wht_account=None, fee_account=None, fee_label='ค่าใช้จ่ายอื่น',
):
    """
    Build receipt journal lines.

    If the related invoice sale already booked WHT/fees (AR was set at net),
    only clear net AR against bank — do not post WHT/fees again.

    Otherwise post classic receipt lines:
    Dr bank (net) + Dr WHT + Dr fees / Cr AR (gross).
    """
    amount = Decimal(str(receipt.amount or 0))
    withholding_tax = Decimal(str(receipt.withholding_tax or 0))
    other_fees = Decimal(str(receipt.other_fees or 0))
    net_amount = (amount - withholding_tax - other_fees).quantize(Decimal('0.01'))
    cash_account = cash_account or _resolve_cash_account(receipt.method, tenant)
    ar_account = ar_account or _resolve_ar_account(tenant)
    already_posted = _invoice_deductions_already_posted(getattr(receipt, 'invoice', None))

    if already_posted:
        # Sale already: Dr AR(net) + Dr WHT + Dr fees. Receipt only clears AR(net).
        return [
            (cash_account, receipt.rec_no, net_amount, Decimal('0.00')),
            (ar_account, receipt.rec_no, Decimal('0.00'), net_amount),
        ]

    lines = [(cash_account, receipt.rec_no, net_amount, Decimal('0.00'))]
    if withholding_tax > 0:
        wht_account = wht_account or _resolve_wht_receivable_account(tenant)
        lines.append((wht_account, f'WHT {receipt.rec_no}', withholding_tax, Decimal('0.00')))
    if other_fees > 0:
        fee_account = fee_account or _resolve_other_expense_account(tenant)
        lines.append((fee_account, f'{fee_label} {receipt.rec_no}', other_fees, Decimal('0.00')))
    lines.append((ar_account, receipt.rec_no, Decimal('0.00'), amount))
    return lines


def _repost_receipt_journal(tenant, receipt):
    if receipt.journal_id:
        raise ValueError(f'{receipt.rec_no} มีรายการบัญชีแล้ว')
    lines = _build_receipt_journal_lines(tenant, receipt)
    inv_no = receipt.invoice.inv_no if receipt.invoice_id else receipt.rec_no
    journal = post_journal(
        receipt.rdate,
        f'รับชำระ: {inv_no} | {receipt.rec_no}',
        lines,
        'receipt',
        receipt.rec_no,
        tenant=tenant,
    )
    receipt.journal = journal
    receipt.save(update_fields=['journal'])
    return journal


def _repost_payment_journal(tenant, payment):
    if payment.journal_id:
        raise ValueError(f'{payment.pay_no} มีรายการบัญชีแล้ว')
    cash_account = _resolve_cash_account(payment.method, tenant)
    ap_account = _resolve_ap_account(tenant)
    amount = Decimal(str(payment.amount or 0))
    lines = [
        (ap_account, payment.pay_no, amount, Decimal('0.00')),
        (cash_account, payment.pay_no, Decimal('0.00'), amount),
    ]
    if payment.purchase_id:
        # ข้ามถ้าลง WHT ค้างจ่ายตอนสร้างใบสั่งจ้างแล้ว
        if Decimal(str(payment.purchase.withholding_tax or 0)) > 0:
            wht_amt = Decimal('0.00')
        else:
            wht_cert = payment.purchase.withholdingtaxcertificate_set.first()
            wht_amt = wht_cert.withheld_amount if wht_cert else Decimal('0.00')
        if wht_amt > 0:
            lines.append((_resolve_wht_payable_account(tenant), payment.pay_no, wht_amt, Decimal('0.00')))
            lines.append((_resolve_wht_receivable_account(tenant), payment.pay_no, Decimal('0.00'), wht_amt))
    pur_no = payment.purchase.pur_no if payment.purchase_id else payment.pay_no
    journal = post_journal(
        payment.pdate,
        f'จ่ายชำระ: {pur_no} | {payment.pay_no}',
        lines,
        'payment',
        payment.pay_no,
        tenant=tenant,
    )
    payment.journal = journal
    payment.save(update_fields=['journal'])
    return journal


def _ensure_deposit_account(tenant):
    """Ensure liability account 2205 exists and is active (reuse if inactive)."""
    account = Account.objects.filter(tenant=tenant, code='2205').first()
    if account:
        if not account.is_active:
            account.is_active = True
            account.save(update_fields=['is_active'])
        return '2205'
    parent_code = '2200' if Account.objects.filter(tenant=tenant, code='2200').exists() else '2100'
    Account.objects.create(
        tenant=tenant,
        code='2205',
        name='เงินมัดจำจากลูกค้า',
        type='liability',
        normal='credit',
        parent=parent_code,
        is_active=True,
    )
    return '2205'


def _invoice_deposit_applied_total(invoice):
    return (
        invoice.deposit_applications.aggregate(t=Sum('amount'))['t']
        or Decimal('0.00')
    )


def _ensure_deposit_receipt_for_invoice(invoice, tenant, rdate=None, journal=None):
    if invoice.receipt_set.exists():
        return invoice.receipt_set.first()
    deposit_total = _invoice_deposit_applied_total(invoice)
    if deposit_total <= 0 or deposit_total < invoice.total:
        return None
    applications = list(
        invoice.deposit_applications.select_related('deposit').order_by('adate', 'id')
    )
    if not applications:
        return None
    latest = applications[-1]
    dep_nos = ', '.join(app.deposit.dep_no for app in applications)
    return Receipt.objects.create(
        tenant=tenant,
        rec_no=next_no('REC', Receipt, 'rec_no', tenant),
        rdate=rdate or latest.adate,
        invoice=invoice,
        customer=invoice.customer,
        amount=deposit_total,
        method='มัดจำ',
        note=f'รับชำระจากเงินมัดจำ {dep_nos} | {invoice.inv_no}',
        journal=journal or latest.journal,
    )


def _reverse_lines_from_journal(journal):
    """Swap debit/credit of every line for a reversing entry."""
    lines = []
    for line in journal.lines.select_related('account').all().order_by('id'):
        lines.append((
            line.account.code,
            line.description or '',
            line.credit or Decimal('0.00'),
            line.debit or Decimal('0.00'),
        ))
    return lines


def _delete_unposted_journal(journal):
    if not journal or journal.is_posted:
        return False
    journal.lines.all().delete()
    journal.delete()
    return True


@transaction.atomic
def customer_deposits_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    reopen_create_modal = False
    create_form_data = {}
    try:
        deposit_account_code = _ensure_deposit_account(tenant)
    except Exception as exc:
        messages.error(request, f'ไม่สามารถเตรียมบัญชีเงินมัดจำ (2205) ได้: {exc}')
        deposit_account_code = '2205'

    if request.method == 'POST' and request.POST.get('action') == 'create_bank_account':
        try:
            account, status = _create_bank_deposit_account_from_post(request, tenant)
            if status == 'exists':
                messages.warning(request, f'มีบัญชี "{account.name}" อยู่แล้ว')
            else:
                messages.success(request, f'เพิ่มบัญชี {account.code} — {account.name} แล้ว')
            return _customer_deposits_redirect(request, {'cash_account': account.code})
        except ValueError as exc:
            messages.error(request, str(exc))
            return _customer_deposits_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'create_deposit':
        form = CustomerDepositForm(request.POST)
        create_form_data = {
            'customer_id': (request.POST.get('customer_id') or '').strip(),
            'ddate': (request.POST.get('ddate') or '').strip(),
            'method': (request.POST.get('method') or '').strip(),
            'amount': (request.POST.get('amount') or '').strip(),
            'document_title': (request.POST.get('document_title') or '').strip(),
            'description': (request.POST.get('description') or '').strip(),
            'note': (request.POST.get('note') or '').strip(),
            'cash_account_code': (request.POST.get('cash_account_code') or '').strip(),
        }
        if not form.is_valid():
            reopen_create_modal = True
            err_parts = []
            for field, errors in form.errors.items():
                field_label = {
                    'customer_id': 'ลูกค้า',
                    'ddate': 'วันที่รับ',
                    'method': 'วิธีรับเงิน',
                    'amount': 'จำนวนเงิน',
                    'document_title': 'ชื่อเอกสาร',
                    'description': 'รายละเอียด',
                    'note': 'หมายเหตุ',
                }.get(field, field)
                for err in errors:
                    err_parts.append(f'{field_label}: {err}')
            messages.error(request, 'ไม่สามารถบันทึกรับเงินมัดจำได้ — ' + (' · '.join(err_parts) or 'กรุณาตรวจสอบข้อมูล'))
        else:
            try:
                with transaction.atomic():
                    customer = get_object_or_404(Customer, pk=form.cleaned_data['customer_id'], tenant=tenant)
                    cash_account = (request.POST.get('cash_account_code') or '').strip() or _resolve_cash_account(
                        form.cleaned_data['method'], tenant,
                    )
                    if not cash_account or not Account.objects.filter(
                        tenant=tenant, code=cash_account, is_active=True,
                    ).exists():
                        raise ValueError('กรุณาเลือกบัญชีรับเงิน (เงินสด/ธนาคาร) ที่ถูกต้อง')
                    if not Account.objects.filter(tenant=tenant, code=deposit_account_code, is_active=True).exists():
                        deposit_account_code = _ensure_deposit_account(tenant)
                    dep_amount = form.cleaned_data['amount']
                    other_fees, fee_label, fee_account_code = _parse_receipt_transfer_fee(
                        request.POST, tenant, max_amount=dep_amount,
                    )
                    fee_acc = None
                    if other_fees > 0 and fee_account_code:
                        fee_acc = Account.objects.filter(
                            tenant=tenant, code=fee_account_code, is_active=True,
                        ).first()
                    deposit = CustomerDeposit.objects.create(
                        tenant=tenant,
                        dep_no=next_no('DEP', CustomerDeposit, 'dep_no', tenant),
                        ddate=form.cleaned_data['ddate'],
                        customer=customer,
                        amount=dep_amount,
                        method=form.cleaned_data['method'],
                        other_fees=other_fees,
                        other_fee_label=fee_label if other_fees > 0 else '',
                        fee_account=fee_acc,
                        document_title=(form.cleaned_data.get('document_title') or '').strip() or 'ใบรับเงินมัดจำ',
                        description=(form.cleaned_data.get('description') or '').strip(),
                        note=form.cleaned_data.get('note') or '',
                    )
                    lines = [
                        (cash_account, deposit.dep_no, dep_amount, Decimal('0.00')),
                        (deposit_account_code, deposit.dep_no, Decimal('0.00'), dep_amount),
                    ]
                    lines = _apply_transfer_fee_to_lines(
                        lines, other_fees, fee_account_code, fee_label, deposit.dep_no,
                    )
                    deposit.journal = post_journal(
                        deposit.ddate,
                        f'รับเงินมัดจำ: {customer.name} | {deposit.dep_no}',
                        lines,
                        'customer_deposit',
                        deposit.dep_no,
                        tenant=tenant,
                        user=request.user,
                    )
                    deposit.save(update_fields=['journal'])
                messages.success(
                    request,
                    f'บันทึกรับเงินมัดจำ {deposit.dep_no} สำเร็จ'
                    + ('' if deposit.journal.is_posted else f' (สมุดเสมือน {deposit.journal.entry_no} — กด Post เพื่อลงสมุดจริง)'),
                )
                return _customer_deposits_redirect(request)
            except Exception as exc:
                reopen_create_modal = True
                messages.error(request, f'บันทึกรับเงินมัดจำไม่สำเร็จ: {exc}')

    if request.method == 'POST' and request.POST.get('action') == 'apply_deposit':
        form = ApplyCustomerDepositForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    deposit = get_object_or_404(CustomerDeposit, pk=form.cleaned_data['deposit_id'], tenant=tenant)
                    invoice = get_object_or_404(Invoice, pk=form.cleaned_data['invoice_id'], tenant=tenant, status='issued')
                    if deposit.customer_id != invoice.customer_id:
                        raise ValueError('เงินมัดจำและใบกำกับต้องเป็นของลูกค้ารายเดียวกัน')
                    apply_amount = form.cleaned_data['amount'].quantize(Decimal('0.01'))
                    if apply_amount > deposit.balance:
                        raise ValueError(f'ยอดนำไปหักเกินยอดมัดจำคงเหลือ ({deposit.balance:,.2f} บาท)')
                    already_applied = _invoice_deposit_applied_total(invoice)
                    if already_applied + apply_amount > invoice.total:
                        remaining = (invoice.total - already_applied).quantize(Decimal('0.01'))
                        raise ValueError(f'ยอดนำไปหักเกินยอดใบกำกับคงเหลือ ({remaining:,.2f} บาท)')
                    ar_account = _resolve_ar_account(tenant) or '1201'
                    if not Account.objects.filter(tenant=tenant, code=ar_account, is_active=True).exists():
                        raise ValueError('ไม่พบบัญชีลูกหนี้การค้าสำหรับตัดมัดจำ')
                    journal = post_journal(
                        form.cleaned_data['adate'],
                        f'ตัดมัดจำเข้าใบกำกับ: {invoice.inv_no} | {deposit.dep_no}',
                        [
                            (deposit_account_code, deposit.dep_no, apply_amount, Decimal('0.00')),
                            (ar_account, deposit.dep_no, Decimal('0.00'), apply_amount),
                        ],
                        'deposit_apply',
                        deposit.dep_no,
                        tenant=tenant,
                        user=request.user,
                    )
                    CustomerDepositApplication.objects.create(
                        deposit=deposit,
                        invoice=invoice,
                        adate=form.cleaned_data['adate'],
                        amount=apply_amount,
                        journal=journal,
                    )
                    deposit.applied_amount = (deposit.applied_amount + apply_amount).quantize(Decimal('0.01'))
                    deposit.refresh_status()
                    deposit.save(update_fields=['applied_amount', 'status'])
                    applied_total = already_applied + apply_amount
                    if applied_total >= invoice.total:
                        invoice.status = 'paid'
                        invoice.payment_date = form.cleaned_data['adate']
                        invoice.save(update_fields=['status', 'payment_date'])
                        _ensure_deposit_receipt_for_invoice(invoice, tenant, form.cleaned_data['adate'], journal)
                messages.success(request, f'ตัดมัดจำ {apply_amount:,.2f} บาท เข้าใบกำกับ {invoice.inv_no} สำเร็จ')
                return _customer_deposits_redirect(request)
            except Exception as exc:
                messages.error(request, f'ตัดมัดจำไม่สำเร็จ: {exc}')
        else:
            messages.error(request, 'ข้อมูลตัดมัดจำไม่ครบ — กรุณาเลือกใบกำกับและจำนวนเงิน')
        return _customer_deposits_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'refund_deposit':
        form = RefundCustomerDepositForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    deposit = get_object_or_404(CustomerDeposit, pk=form.cleaned_data['deposit_id'], tenant=tenant)
                    refund_amount = form.cleaned_data['amount'].quantize(Decimal('0.01'))
                    if refund_amount > deposit.balance:
                        raise ValueError(f'ยอดคืนเงินเกินยอดมัดจำคงเหลือ ({deposit.balance:,.2f} บาท)')
                    cash_account = (request.POST.get('cash_account_code') or '').strip() or _resolve_cash_account(
                        form.cleaned_data['method'], tenant,
                    )
                    if not cash_account or not Account.objects.filter(
                        tenant=tenant, code=cash_account, is_active=True,
                    ).exists():
                        raise ValueError('กรุณาเลือกบัญชีจ่ายคืนเงินที่ถูกต้อง')
                    deposit.refund_journal = post_journal(
                        form.cleaned_data['rdate'],
                        f'คืนเงินมัดจำ: {deposit.customer.name} | {deposit.dep_no}',
                        [
                            (deposit_account_code, deposit.dep_no, refund_amount, Decimal('0.00')),
                            (cash_account, deposit.dep_no, Decimal('0.00'), refund_amount),
                        ],
                        'deposit_refund',
                        deposit.dep_no,
                        tenant=tenant,
                        user=request.user,
                    )
                    deposit.refunded_amount = (deposit.refunded_amount + refund_amount).quantize(Decimal('0.01'))
                    deposit.refresh_status()
                    deposit.save(update_fields=['refunded_amount', 'status', 'refund_journal'])
                messages.success(request, f'คืนเงินมัดจำ {refund_amount:,.2f} บาท ({deposit.dep_no}) สำเร็จ')
                return _customer_deposits_redirect(request)
            except Exception as exc:
                messages.error(request, f'คืนเงินมัดจำไม่สำเร็จ: {exc}')
        else:
            messages.error(request, 'ข้อมูลคืนเงินมัดจำไม่ครบถ้วน')
        return _customer_deposits_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'cancel_deposit':
        form = CancelCustomerDepositForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    deposit = get_object_or_404(
                        CustomerDeposit.objects.select_related('journal', 'customer'),
                        pk=form.cleaned_data['deposit_id'],
                        tenant=tenant,
                    )
                    if deposit.applications.exists():
                        raise ValueError('ไม่สามารถยกเลิกได้ เพราะมีการตัดมัดจำเข้าใบกำกับแล้ว — ให้ใช้คืนเงินแทน')
                    if not deposit.can_cancel:
                        raise ValueError('รายการนี้ยกเลิกไม่ได้ (ใช้ไปแล้ว / คืนเงินแล้ว / ยกเลิกแล้ว)')
                    cancel_note = (form.cleaned_data.get('note') or '').strip()
                    cancel_date = form.cleaned_data['cdate']
                    orig = deposit.journal
                    cancel_journal = None
                    extra_msg = ''
                    if orig and not orig.is_posted:
                        # Receive was only staged in virtual book — remove it
                        _delete_unposted_journal(orig)
                        deposit.journal = None
                        extra_msg = 'ลบรายการรับมัดจำในสมุดเสมือนแล้ว'
                    else:
                        if orig:
                            reverse_lines = _reverse_lines_from_journal(orig)
                        else:
                            cash_account = _resolve_cash_account(deposit.method, tenant)
                            reverse_lines = [
                                (deposit_account_code, deposit.dep_no, deposit.amount, Decimal('0.00')),
                                (cash_account, deposit.dep_no, Decimal('0.00'), deposit.amount),
                            ]
                        if not reverse_lines:
                            raise ValueError('ไม่พบรายการบัญชีของใบรับมัดจำสำหรับสร้างรายการกลับ')
                        cancel_journal = post_journal(
                            cancel_date,
                            f'ยกเลิกรับเงินมัดจำ: {deposit.customer.name} | {deposit.dep_no}',
                            reverse_lines,
                            'customer_deposit_cancel',
                            deposit.dep_no,
                            tenant=tenant,
                            user=request.user,
                            force_virtual=True,
                        )
                        deposit.refund_journal = cancel_journal
                        extra_msg = f'สร้างรายการกลับ {cancel_journal.entry_no} ในสมุดเสมือน — กด Post เพื่อลงสมุดจริง'
                    note_bits = [deposit.note.strip()] if deposit.note else []
                    note_bits.append(f'[ยกเลิก {cancel_date.isoformat()}]' + (f' {cancel_note}' if cancel_note else ''))
                    deposit.note = '\n'.join(bit for bit in note_bits if bit).strip()
                    deposit.status = 'cancelled'
                    deposit.save(update_fields=['journal', 'refund_journal', 'status', 'note'])
                messages.success(request, f'ยกเลิกรับเงินมัดจำ {deposit.dep_no} สำเร็จ — {extra_msg}')
                return _customer_deposits_redirect(request)
            except Exception as exc:
                messages.error(request, f'ยกเลิกรับเงินมัดจำไม่สำเร็จ: {exc}')
        else:
            messages.error(request, 'ข้อมูลยกเลิกมัดจำไม่ครบถ้วน')
        return _customer_deposits_redirect(request)

    filter_params = _list_date_filter_params(request)
    request.session['customer_deposits_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    all_deposits = CustomerDeposit.objects.filter(tenant=tenant).select_related('customer').prefetch_related('applications__invoice').order_by('-id')
    open_deposits = [deposit for deposit in all_deposits if deposit.balance > 0]
    deposits_qs = all_deposits
    if filter_params['filter_start']:
        deposits_qs = deposits_qs.filter(ddate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        deposits_qs = deposits_qs.filter(ddate__lte=filter_params['filter_end'])
    open_invoices = Invoice.objects.filter(tenant=tenant, status='issued').select_related('customer').order_by('due_date')
    customers = Customer.objects.filter(tenant=tenant).order_by('name')
    cash_accounts = _get_cash_bank_accounts(tenant)
    cash_only_accounts, bank_deposit_accounts = _cash_bank_account_groups(tenant)
    selected_cash_account = (request.GET.get('cash_account') or '').strip()
    context = {
        'section': 'customer_deposits',
        'deposits': deposits_qs[:500],
        'open_deposits': open_deposits,
        'open_invoices': open_invoices,
        'customers': customers,
        'cash_accounts': cash_accounts,
        'cash_bank_accounts': cash_accounts,
        'cash_only_accounts': cash_only_accounts,
        'bank_deposit_accounts': bank_deposit_accounts,
        'selected_cash_account': selected_cash_account,
        'thai_banks': THAI_BANK_CHOICES,
        'fee_account_field': _payment_form_account_fields(tenant)['other_expense'],
        'today': date.today(),
        'thb': thb,
        'reopen_create_modal': reopen_create_modal,
        'create_form_data': create_form_data,
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    }
    return render(request, 'accounting/customer_deposits.html', context)


def customer_deposit_print_view(request, deposit_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    deposit = get_object_or_404(
        CustomerDeposit.objects.select_related('customer'),
        pk=deposit_id,
        tenant=tenant,
    )
    back_url = f'/{tenant.slug}/customer-deposits/'
    company_settings = get_company_setting_safe(tenant)
    return render(request, 'accounting/customer_deposit_print.html', {
        'deposit': deposit,
        'thb': thb,
        'back_url': back_url,
        'company_settings': company_settings,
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
        'copy_labels': ['ต้นฉบับ', 'สำเนา'],
    })


def _ensure_vendor_deposit_account(tenant):
    """Ensure asset account 1403 exists and is active (reuse if inactive)."""
    account = Account.objects.filter(tenant=tenant, code='1403').first()
    if account:
        if not account.is_active:
            account.is_active = True
            account.save(update_fields=['is_active'])
        return '1403'
    parent_code = '1400' if Account.objects.filter(tenant=tenant, code='1400').exists() else '1100'
    Account.objects.create(
        tenant=tenant,
        code='1403',
        name='เงินมัดจำจ่าย',
        type='asset',
        normal='debit',
        parent=parent_code,
        is_active=True,
    )
    return '1403'


def _purchase_deposit_applied_total(purchase):
    return (
        purchase.deposit_applications.aggregate(t=Sum('amount'))['t']
        or Decimal('0.00')
    )


def _mark_purchase_paid_if_deposit_covers(purchase, payment_date=None):
    if purchase.status != 'issued':
        return False
    applied_total = _purchase_deposit_applied_total(purchase)
    payable = Decimal(str(getattr(purchase, 'net_payable', None) or purchase.total or 0))
    if applied_total >= payable:
        purchase.status = 'paid'
        purchase.payment_date = payment_date or date.today()
        purchase.save(update_fields=['status', 'payment_date'])
        return True
    return False


@transaction.atomic
def vendor_deposits_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    deposit_account_code = _ensure_vendor_deposit_account(tenant)

    if request.method == 'POST' and request.POST.get('action') == 'create_deposit':
        form = VendorDepositForm(request.POST)
        if form.is_valid():
            supplier = get_object_or_404(Supplier, pk=form.cleaned_data['supplier_id'], tenant=tenant)
            deposit = VendorDeposit.objects.create(
                tenant=tenant,
                dep_no=next_no('VDEP', VendorDeposit, 'dep_no', tenant),
                ddate=form.cleaned_data['ddate'],
                supplier=supplier,
                amount=form.cleaned_data['amount'],
                method=form.cleaned_data['method'],
                note=form.cleaned_data['note'],
            )
            cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(deposit.method, tenant)
            deposit.journal = post_journal(
                deposit.ddate,
                f'จ่ายเงินมัดจำ: {supplier.name} | {deposit.dep_no}',
                [
                    (deposit_account_code, deposit.dep_no, deposit.amount, Decimal('0.00')),
                    (cash_account, deposit.dep_no, Decimal('0.00'), deposit.amount),
                ],
                'vendor_deposit',
                deposit.dep_no,
                tenant=tenant,
            )
            deposit.save(update_fields=['journal'])
            messages.success(request, f'บันทึกจ่ายเงินมัดจำ {deposit.dep_no} สำเร็จ')
            return _vendor_deposits_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'apply_deposit':
        form = ApplyVendorDepositForm(request.POST)
        if form.is_valid():
            deposit = get_object_or_404(VendorDeposit, pk=form.cleaned_data['deposit_id'], tenant=tenant)
            purchase = get_object_or_404(Purchase, pk=form.cleaned_data['purchase_id'], tenant=tenant, status='issued')
            if deposit.supplier_id != purchase.supplier_id:
                messages.error(request, 'เงินมัดจำและใบซื้อต้องเป็นของผู้ขายรายเดียวกัน')
                return _vendor_deposits_redirect(request)
            apply_amount = form.cleaned_data['amount'].quantize(Decimal('0.01'))
            if apply_amount > deposit.balance:
                messages.error(request, f'ยอดนำไปหักเกินยอดมัดจำคงเหลือ ({deposit.balance:,.2f} บาท)')
                return _vendor_deposits_redirect(request)
            already_applied = _purchase_deposit_applied_total(purchase)
            payable = Decimal(str(getattr(purchase, 'net_payable', None) or purchase.total or 0))
            if already_applied + apply_amount > payable:
                remaining = (payable - already_applied).quantize(Decimal('0.01'))
                messages.error(request, f'ยอดนำไปหักเกินยอดใบซื้อคงเหลือ ({remaining:,.2f} บาท)')
                return _vendor_deposits_redirect(request)
            ap_account = pick_account_code(tenant, 'journal_ap_account', request.POST, _resolve_ap_account, ['liability']) or '2101'
            journal = post_journal(
                form.cleaned_data['adate'],
                f'ตัดมัดจำเข้าใบซื้อ: {purchase.pur_no} | {deposit.dep_no}',
                [
                    (ap_account, deposit.dep_no, apply_amount, Decimal('0.00')),
                    (deposit_account_code, deposit.dep_no, Decimal('0.00'), apply_amount),
                ],
                'vendor_deposit_apply',
                deposit.dep_no,
                tenant=tenant,
            )
            VendorDepositApplication.objects.create(
                deposit=deposit,
                purchase=purchase,
                adate=form.cleaned_data['adate'],
                amount=apply_amount,
                journal=journal,
            )
            deposit.applied_amount = (deposit.applied_amount + apply_amount).quantize(Decimal('0.01'))
            deposit.refresh_status()
            deposit.save(update_fields=['applied_amount', 'status'])
            _mark_purchase_paid_if_deposit_covers(purchase, form.cleaned_data['adate'])
            messages.success(request, f'ตัดมัดจำ {apply_amount:,.2f} บาท เข้าใบซื้อ {purchase.pur_no} สำเร็จ')
            return _vendor_deposits_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'refund_deposit':
        form = RefundVendorDepositForm(request.POST)
        if form.is_valid():
            deposit = get_object_or_404(VendorDeposit, pk=form.cleaned_data['deposit_id'], tenant=tenant)
            refund_amount = form.cleaned_data['amount'].quantize(Decimal('0.01'))
            if refund_amount > deposit.balance:
                messages.error(request, f'ยอดรับคืนเกินยอดมัดจำคงเหลือ ({deposit.balance:,.2f} บาท)')
                return _vendor_deposits_redirect(request)
            cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(form.cleaned_data['method'], tenant)
            deposit.refund_journal = post_journal(
                form.cleaned_data['rdate'],
                f'รับคืนเงินมัดจำ: {deposit.supplier.name} | {deposit.dep_no}',
                [
                    (cash_account, deposit.dep_no, refund_amount, Decimal('0.00')),
                    (deposit_account_code, deposit.dep_no, Decimal('0.00'), refund_amount),
                ],
                'vendor_deposit_refund',
                deposit.dep_no,
                tenant=tenant,
            )
            deposit.refunded_amount = (deposit.refunded_amount + refund_amount).quantize(Decimal('0.01'))
            deposit.refresh_status()
            deposit.save(update_fields=['refunded_amount', 'status', 'refund_journal'])
            messages.success(request, f'รับคืนเงินมัดจำ {refund_amount:,.2f} บาท ({deposit.dep_no}) สำเร็จ')
            return _vendor_deposits_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'cancel_deposit':
        form = CancelVendorDepositForm(request.POST)
        if form.is_valid():
            try:
                with transaction.atomic():
                    deposit = get_object_or_404(
                        VendorDeposit.objects.select_related('journal', 'supplier'),
                        pk=form.cleaned_data['deposit_id'],
                        tenant=tenant,
                    )
                    if deposit.applications.exists():
                        raise ValueError('ไม่สามารถยกเลิกได้ เพราะมีการตัดมัดจำเข้าใบซื้อแล้ว — ให้ใช้รับคืนเงินแทน')
                    if not deposit.can_cancel:
                        raise ValueError('รายการนี้ยกเลิกไม่ได้ (ใช้ไปแล้ว / รับคืนแล้ว / ยกเลิกแล้ว)')
                    cancel_note = (form.cleaned_data.get('note') or '').strip()
                    cancel_date = form.cleaned_data['cdate']
                    orig = deposit.journal
                    extra_msg = ''
                    if orig and not orig.is_posted:
                        _delete_unposted_journal(orig)
                        deposit.journal = None
                        extra_msg = 'ลบรายการจ่ายมัดจำในสมุดเสมือนแล้ว'
                    else:
                        if orig:
                            reverse_lines = _reverse_lines_from_journal(orig)
                        else:
                            cash_account = _resolve_cash_account(deposit.method, tenant)
                            reverse_lines = [
                                (cash_account, deposit.dep_no, deposit.amount, Decimal('0.00')),
                                (deposit_account_code, deposit.dep_no, Decimal('0.00'), deposit.amount),
                            ]
                        if not reverse_lines:
                            raise ValueError('ไม่พบรายการบัญชีของใบจ่ายมัดจำสำหรับสร้างรายการกลับ')
                        cancel_journal = post_journal(
                            cancel_date,
                            f'ยกเลิกจ่ายเงินมัดจำ: {deposit.supplier.name} | {deposit.dep_no}',
                            reverse_lines,
                            'vendor_deposit_cancel',
                            deposit.dep_no,
                            tenant=tenant,
                            user=request.user,
                            force_virtual=True,
                        )
                        deposit.refund_journal = cancel_journal
                        extra_msg = f'สร้างรายการกลับ {cancel_journal.entry_no} ในสมุดเสมือน — กด Post เพื่อลงสมุดจริง'
                    note_bits = [deposit.note.strip()] if deposit.note else []
                    note_bits.append(f'[ยกเลิก {cancel_date.isoformat()}]' + (f' {cancel_note}' if cancel_note else ''))
                    deposit.note = '\n'.join(bit for bit in note_bits if bit).strip()
                    deposit.status = 'cancelled'
                    deposit.save(update_fields=['journal', 'refund_journal', 'status', 'note'])
                messages.success(request, f'ยกเลิกจ่ายเงินมัดจำ {deposit.dep_no} สำเร็จ — {extra_msg}')
                return _vendor_deposits_redirect(request)
            except Exception as exc:
                messages.error(request, f'ยกเลิกจ่ายเงินมัดจำไม่สำเร็จ: {exc}')
        else:
            messages.error(request, 'ข้อมูลยกเลิกมัดจำไม่ครบถ้วน')
        return _vendor_deposits_redirect(request)

    filter_params = _list_date_filter_params(request)
    request.session['vendor_deposits_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    all_deposits = VendorDeposit.objects.filter(tenant=tenant).select_related('supplier').prefetch_related('applications__purchase').order_by('-id')
    open_deposits = [deposit for deposit in all_deposits if deposit.balance > 0]
    deposits_qs = all_deposits
    if filter_params['filter_start']:
        deposits_qs = deposits_qs.filter(ddate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        deposits_qs = deposits_qs.filter(ddate__lte=filter_params['filter_end'])
    for purchase in Purchase.objects.filter(tenant=tenant, status='issued', deposit_applications__isnull=False).distinct():
        _mark_purchase_paid_if_deposit_covers(purchase)
    open_purchases_list = Purchase.objects.filter(tenant=tenant, status='issued').select_related('supplier').order_by('due_date')
    suppliers = Supplier.objects.filter(tenant=tenant).order_by('name')
    context = {
        'section': 'vendor_deposits',
        'deposits': deposits_qs[:500],
        'open_deposits': open_deposits,
        'open_purchases': open_purchases_list,
        'suppliers': suppliers,
        'cash_accounts': Account.objects.filter(tenant=tenant, type='asset', is_active=True),
        'today': date.today(),
        'thb': thb,
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    }
    return render(request, 'accounting/vendor_deposits.html', context)


def vendor_deposit_print_view(request, deposit_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    deposit = get_object_or_404(
        VendorDeposit.objects.select_related('supplier'),
        pk=deposit_id,
        tenant=tenant,
    )
    back_url = f'/{tenant.slug}/vendor-deposits/'
    return render(request, 'accounting/vendor_deposit_print.html', {
        'deposit': deposit,
        'thb': thb,
        'back_url': back_url,
        'company_settings': get_company_setting_safe(tenant),
        'copy_labels': ['ต้นฉบับ', 'สำเนา'],
    })


@transaction.atomic
def payments_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if request.method == 'POST' and request.POST.get('action') == 'create_bank_account':
        try:
            account, status = _create_bank_deposit_account_from_post(request, tenant)
            if status == 'exists':
                messages.warning(request, f'มีบัญชี "{account.name}" อยู่แล้ว')
            else:
                messages.success(request, f'เพิ่มบัญชี {account.code} — {account.name} แล้ว')
            return _payments_redirect(request, {'cash_account': account.code})
        except ValueError as exc:
            messages.error(request, str(exc))
            return _payments_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'repost_receipt_journal':
        receipt = get_object_or_404(Receipt, pk=request.POST.get('receipt_id'), tenant=tenant)
        try:
            _repost_receipt_journal(tenant, receipt)
            messages.success(request, f'Reset ลงบัญชีใบเสร็จ {receipt.rec_no} สำเร็จ')
        except ValueError as exc:
            messages.error(request, str(exc))
        return _payments_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'repost_payment_journal':
        payment = get_object_or_404(Payment, pk=request.POST.get('payment_id'), tenant=tenant)
        try:
            _repost_payment_journal(tenant, payment)
            messages.success(request, f'Reset ลงบัญชีการจ่าย {payment.pay_no} สำเร็จ')
        except ValueError as exc:
            messages.error(request, str(exc))
        return _payments_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'create_receipt':
        form = ReceiptForm(request.POST)
        if form.is_valid():
            try:
                invoice = get_object_or_404(Invoice, pk=form.cleaned_data['invoice_id'], tenant=tenant)
                amount = form.cleaned_data['amount']
                withholding_tax = form.cleaned_data.get('withholding_tax') or Decimal('0.00')
                other_fees = form.cleaned_data.get('other_fees') or Decimal('0.00')
                if withholding_tax == 0 and invoice.withholding_tax:
                    withholding_tax = Decimal(str(invoice.withholding_tax))
                if other_fees == 0 and invoice.other_fees:
                    other_fees = Decimal(str(invoice.other_fees))
                if withholding_tax < 0 or other_fees < 0:
                    raise ValueError('ภาษีหัก ณ ที่จ่ายและค่าใช้จ่ายอื่นต้องไม่ติดลบ')
                if withholding_tax + other_fees > amount:
                    raise ValueError('ภาษีหัก ณ ที่จ่ายและค่าใช้จ่ายอื่นรวมกันต้องไม่เกินยอดรับชำระ')
                fee_type = (request.POST.get('other_fee_type') or '').strip()
                note = (form.cleaned_data.get('note') or '').strip()
                if other_fees > 0 and fee_type:
                    fee_note = f'{fee_type} {other_fees:,.2f}'
                    note = f'{note} | {fee_note}'.strip(' |') if note else fee_note
                net_amount = (amount - withholding_tax - other_fees).quantize(Decimal('0.01'))
                receipt = Receipt.objects.create(
                    tenant=tenant,
                    rec_no=next_no('REC', Receipt, 'rec_no', tenant),
                    rdate=form.cleaned_data['rdate'],
                    invoice=invoice,
                    customer=invoice.customer,
                    amount=amount,
                    withholding_tax=withholding_tax,
                    other_fees=other_fees,
                    method=form.cleaned_data['method'],
                    note=note,
                )
                invoice.status = 'paid'
                invoice.payment_date = form.cleaned_data['rdate']
                invoice.save(update_fields=['status', 'payment_date'])
                cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(receipt.method, tenant)
                ar_account = pick_account_code(tenant, 'journal_ar_account', request.POST, _resolve_ar_account, ['asset'])
                if not ar_account:
                    raise ValueError('กรุณาเลือกบัญชีลูกหนี้การค้า')
                already_posted = _invoice_deductions_already_posted(invoice)
                wht_receivable = None
                fee_account = None
                if not already_posted and withholding_tax > 0:
                    wht_receivable = pick_account_code(
                        tenant, 'journal_wht_receivable_account', request.POST,
                        _resolve_wht_receivable_account, ['asset'],
                    )
                    if not wht_receivable:
                        raise ValueError('กรุณาเลือกบัญชีภาษีหัก ณ ที่จ่ายรอเครดิต')
                if not already_posted and other_fees > 0:
                    fee_account = pick_account_code(
                        tenant, 'journal_other_expense_account', request.POST,
                        _resolve_other_expense_account, ['expense'],
                    )
                    if not fee_account:
                        raise ValueError('กรุณาเลือกบัญชีค่าใช้จ่ายอื่น ๆ')
                fee_label = fee_type or 'ค่าใช้จ่ายอื่น'
                lines = _build_receipt_journal_lines(
                    tenant, receipt,
                    cash_account=cash_account,
                    ar_account=ar_account,
                    wht_account=wht_receivable,
                    fee_account=fee_account,
                    fee_label=fee_label,
                )
                receipt.journal = post_journal(
                    receipt.rdate,
                    f'รับชำระ: {invoice.inv_no} | {receipt.rec_no}',
                    lines,
                    'receipt',
                    receipt.rec_no,
                    tenant=tenant,
                )
                receipt.save(update_fields=['journal'])
                try:
                    from .audit_trail import snapshot_receipt
                    log_document_tax_audit(
                        tenant=tenant,
                        user=request.user,
                        action='receipt.create',
                        obj=receipt,
                        object_type='Receipt',
                        after_data=snapshot_receipt(receipt),
                        request=request,
                        summary=f'สร้างใบเสร็จรับเงิน {receipt.rec_no}',
                    )
                except Exception:
                    pass
                messages.success(request, f'รับชำระ {receipt.rec_no} สำเร็จ — เปิดใบสำคัญรับเงิน')
                query = {'autoprint': '1', 'back': 'payments'}
                return tenant_redirect_with_query(
                    request, 'accounting:sales_receipt_voucher_print', query, receipt.id,
                )
            except ValueError as exc:
                messages.error(request, str(exc))
            return _payments_redirect(request)
        messages.error(request, 'ข้อมูลรับชำระไม่ถูกต้อง กรุณาตรวจสอบอีกครั้ง')
        return _payments_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'create_payment':
        return _create_ap_payment_from_request(request, tenant, redirect_name='accounting:payments')
    if request.method == 'POST' and request.POST.get('action') == 'pay_payroll':
        try:
            payroll_payment = get_object_or_404(PayrollPayment, pk=request.POST.get('payroll_payment_id'), tenant=tenant)
            pay_date = _parse_date_input(request.POST.get('pay_date'))
            desc = _post_payroll_payment_journal(
                tenant,
                payroll_payment,
                pay_date=pay_date,
                cash_account_code=request.POST.get('cash_account_code'),
                expense_account_code=request.POST.get('expense_account_code'),
                job_order_id=request.POST.get('job_order_id'),
            )
            messages.success(request, f'บันทึกการจ่าย {desc} สำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payments_redirect(request)

    if request.method == 'POST' and request.POST.get('action') == 'remit_wht':
        try:
            pp_ids = request.POST.getlist('pp_ids')
            pay_date = _parse_date_input(request.POST.get('pay_date'))
            cash_account_code = request.POST.get('cash_account_code') or _resolve_cash_account('โอนเงิน', tenant)
            wht_account_code = _resolve_wht_payable_account(tenant)
            pps = PayrollPayment.objects.filter(tenant=tenant, id__in=pp_ids, is_paid=True, wht_remitted=False)
            total_wht = sum(p.withholding_tax for p in pps)
            if total_wht > 0:
                desc = f'นำส่งภาษีหัก ณ ที่จ่าย {pay_date}'
                post_journal(pay_date, desc, [
                    (wht_account_code, desc, total_wht, Decimal('0.00')),
                    (cash_account_code, desc, Decimal('0.00'), total_wht),
                ], 'wht_remit', '', tenant=tenant)
                pps.update(wht_remitted=True)
                messages.success(request, f'นำส่งภาษี {total_wht:,.2f} บาท สำเร็จ')
            else:
                messages.warning(request, 'ไม่มีภาษีที่ต้องนำส่ง')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _payments_redirect(request)

    filter_params = _list_date_filter_params(request)
    request.session['payments_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    for purchase in Purchase.objects.filter(tenant=tenant, status='issued', deposit_applications__isnull=False).distinct():
        _mark_purchase_paid_if_deposit_covers(purchase)

    _purchases_qs = Purchase.objects.filter(tenant=tenant, status='issued').order_by('due_date').prefetch_related('withholdingtaxcertificate_set')
    open_purchases_data = []
    for _pur in _purchases_qs:
        _booked_wht = Decimal(str(_pur.withholding_tax or 0))
        _wht_cert = _pur.withholdingtaxcertificate_set.first()
        _cert_wht = _wht_cert.withheld_amount if _wht_cert else Decimal('0.00')
        _wht_amt = _booked_wht if _booked_wht > 0 else _cert_wht
        open_purchases_data.append({
            'obj': _pur,
            'wht_amount': _wht_amt,
            'net_amount': _pur.total - _wht_amt,
            'wht_payment_journal': Decimal('0.00') if _booked_wht > 0 else _cert_wht,
            'wht_already_booked': _booked_wht > 0,
            'subtotal': _pur.subtotal,
            'vat': _pur.vat,
        })
    pending_payroll = list(
        PayrollPayment.objects.filter(tenant=tenant, is_paid=False).select_related('employee', 'period').order_by('-calculation_date')
    )
    for pp in pending_payroll:
        pp.ssf_amount = Decimal(str(pp.social_security_deduction or 0))
        if pp.ssf_amount <= 0:
            pp.ssf_amount = calc_employee_social_security(pp.employee, pp.amount, tenant)
        pp.net_pay = (pp.amount - (pp.withholding_tax or Decimal('0.00')) - pp.ssf_amount).quantize(Decimal('0.01'))
    paid_payroll_qs = PayrollPayment.objects.filter(tenant=tenant, is_paid=True)
    if filter_params['filter_start']:
        paid_payroll_qs = paid_payroll_qs.filter(calculation_date__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        paid_payroll_qs = paid_payroll_qs.filter(calculation_date__lte=filter_params['filter_end'])
    paid_payroll = list(
        paid_payroll_qs.select_related('employee', 'period').order_by('-calculation_date')
    )
    for pp in paid_payroll:
        pp.ssf_amount = Decimal(str(pp.social_security_deduction or 0))
        if pp.ssf_amount <= 0:
            pp.ssf_amount = calc_employee_social_security(pp.employee, pp.amount, tenant)
        pp.net_pay = (pp.amount - (pp.withholding_tax or Decimal('0.00')) - pp.ssf_amount).quantize(Decimal('0.01'))

    from .cost_accounting import get_open_job_orders
    cash_accounts = _get_cash_bank_accounts(tenant)
    cash_only_accounts, bank_deposit_accounts = _cash_bank_account_groups(tenant)
    payments_qs = Payment.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        payments_qs = payments_qs.filter(pdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        payments_qs = payments_qs.filter(pdate__lte=filter_params['filter_end'])
    payments_list = list(
        payments_qs
        .select_related('purchase', 'supplier', 'journal')
        .order_by('-id')[:200]
    )
    wht_purchase_ids = set()
    if withholding_tax_certificate_ready(tenant):
        wht_purchase_ids = set(
            WithholdingTaxCertificate.objects.filter(
                tenant=tenant, purchase_id__isnull=False,
            ).values_list('purchase_id', flat=True)
        )
    for _pay in payments_list:
        _pur = _pay.purchase
        if _pay.attachment:
            _pay.has_attachment = True
            _pay.proof_name = _pay.attachment_name or 'หลักฐานการจ่ายเงิน'
        elif _pur and _pur.payment_proof:
            _pay.has_attachment = True
            _pay.proof_name = _pur.payment_proof_name or 'หลักฐานการจ่ายเงิน'
        else:
            _pay.has_attachment = bool(_pur and _pur.attachment)
            _pay.proof_name = (_pur.attachment_name if _pur and _pur.attachment else '') or 'ไฟล์แนบ'
        _pay.has_wht_certificate = bool(_pur and _pur.id in wht_purchase_ids)
    receipt_qs = Receipt.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        receipt_qs = receipt_qs.filter(rdate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        receipt_qs = receipt_qs.filter(rdate__lte=filter_params['filter_end'])
    context = {
        'section': 'payments',
        'open_invoices': Invoice.objects.filter(tenant=tenant, status='issued').order_by('due_date'),
        'open_purchases': open_purchases_data,
        'receipts': receipt_qs.order_by('-id')[:200],
        'payments': payments_list,
        'pending_payroll': pending_payroll,
        'paid_payroll': paid_payroll,
        'pending_wht': PayrollPayment.objects.filter(tenant=tenant, is_paid=True, wht_remitted=False, withholding_tax__gt=0).select_related('employee', 'period').order_by('-calculation_date'),
        'cash_accounts': cash_accounts,
        'cash_only_accounts': cash_only_accounts,
        'bank_deposit_accounts': bank_deposit_accounts,
        'payroll_expense_accounts': _get_postable_accounts(tenant, 'expense', 'cogs'),
        'today': date.today(),
        'thb': thb,
        'open_job_orders': get_open_job_orders(tenant),
        'payment_account_fields': _payment_form_account_fields(tenant),
        'payment_account_names_json': json.dumps(_ap_payment_account_names(tenant), ensure_ascii=False),
        'thai_banks': THAI_BANK_CHOICES,
        'selected_cash_account': request.GET.get('cash_account', ''),
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    }
    return render(request, 'accounting/payments.html', context)


INVENTORY_STOCK_SORT_FIELDS = {
    'code': 'รหัสสินค้า',
    'name': 'ชื่อสินค้า',
    'storage_location': 'สถานที่จัดเก็บ',
    'unit': 'หน่วย',
    'qty': 'คงเหลือ',
    'stock_value': 'มูลค่าสต็อค',
    'last_move_date': 'เคลื่อนไหวล่าสุด',
    'idle_days': 'วันไม่เคลื่อนไหว',
}


def _natural_sort_parts(text):
    text = (text or '').lower()
    parts = re.split(r'(\d+)', text)
    result = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            result.append((0, int(part)))
        else:
            result.append((1, part))
    return tuple(result) or ((1, ''),)


def _inventory_stock_row_sort_key(row, sort_key, sort_dir):
    product = row['product']
    if sort_key == 'code':
        return (_natural_sort_parts(product.code), _natural_sort_parts(product.name))
    if sort_key == 'name':
        return ((product.name or '').lower(), (product.code or '').lower())
    if sort_key == 'storage_location':
        return ((product.storage_location or '').lower(), (product.code or '').lower())
    if sort_key == 'unit':
        return ((product.unit or '').lower(), (product.code or '').lower())
    if sort_key == 'qty':
        return row['qty']
    if sort_key == 'stock_value':
        return row['stock_value']
    if sort_key == 'last_move_date':
        move_date = row['last_move_date']
        if sort_dir == 'desc':
            return (move_date is None, -(move_date.toordinal() if move_date else 0))
        return (move_date is None, move_date.toordinal() if move_date else 0)
    if sort_key == 'idle_days':
        idle_days = row['idle_days']
        if sort_dir == 'desc':
            return (0 if idle_days is None else 1, -(idle_days or 0))
        return (1 if idle_days is None else 0, idle_days or 0)
    return ((product.code or '').lower(), (product.name or '').lower())


def _build_inventory_stock_sort_links(code_query, location_query, sort_key, sort_dir):
    sort_links = {}
    for key in INVENTORY_STOCK_SORT_FIELDS:
        next_dir = 'desc' if sort_key == key and sort_dir == 'asc' else 'asc'
        params = {'sort': key, 'dir': next_dir}
        if code_query:
            params['stock_code'] = code_query
        if location_query:
            params['storage_location'] = location_query
        sort_links[key] = {
            'url': f'?{urlencode(params)}',
            'active': sort_key == key,
            'dir': sort_dir if sort_key == key else '',
            'next_dir': next_dir,
        }
    return sort_links


def build_inventory_stock_report(tenant, code_query='', location_query='', sort_key='code', sort_dir='asc'):
    code_query = (code_query or '').strip()
    location_query = (location_query or '').strip()
    if sort_key not in INVENTORY_STOCK_SORT_FIELDS:
        sort_key = 'code'
    if sort_dir not in {'asc', 'desc'}:
        sort_dir = 'asc'

    products_qs = Product.objects.filter(tenant=tenant, is_active=True).order_by('code')
    if code_query:
        products_qs = products_qs.filter(Q(code__icontains=code_query) | Q(name__icontains=code_query))
    if location_query:
        products_qs = products_qs.filter(storage_location__icontains=location_query)

    products = list(products_qs)
    product_ids = [product.id for product in products]
    last_move_map = {}
    if product_ids:
        move_rows = (
            StockMove.objects.filter(tenant=tenant, product_id__in=product_ids)
            .values('product_id')
            .annotate(last_move_date=Max('sdate'))
        )
        last_move_map = {row['product_id']: row['last_move_date'] for row in move_rows}

    today = date.today()
    detailed_rows = []
    non_moving_12 = []
    stale_24 = []
    aging_buckets = [
        {'key': '0_30', 'label': '0-30 วัน', 'min_days': 0, 'max_days': 30, 'qty': Decimal('0.00'), 'value': Decimal('0.00'), 'count': 0},
        {'key': '31_90', 'label': '31-90 วัน', 'min_days': 31, 'max_days': 90, 'qty': Decimal('0.00'), 'value': Decimal('0.00'), 'count': 0},
        {'key': '91_180', 'label': '91-180 วัน', 'min_days': 91, 'max_days': 180, 'qty': Decimal('0.00'), 'value': Decimal('0.00'), 'count': 0},
        {'key': '181_365', 'label': '181-365 วัน', 'min_days': 181, 'max_days': 365, 'qty': Decimal('0.00'), 'value': Decimal('0.00'), 'count': 0},
        {'key': '366_730', 'label': '366-730 วัน', 'min_days': 366, 'max_days': 730, 'qty': Decimal('0.00'), 'value': Decimal('0.00'), 'count': 0},
        {'key': '731_plus', 'label': 'มากกว่า 730 วัน', 'min_days': 731, 'max_days': None, 'qty': Decimal('0.00'), 'value': Decimal('0.00'), 'count': 0},
    ]
    stock_bucket_labels = [(bucket['key'], bucket['label']) for bucket in aging_buckets]
    stock_bucket_totals = {bucket['key']: Decimal('0.00') for bucket in aging_buckets}
    stock_summary_rows = []
    stock_detail_rows = []

    for product in products:
        qty = Decimal(product.qty or Decimal('0.00'))
        cost = Decimal(product.cost or Decimal('0.00'))
        stock_value = (qty * cost).quantize(Decimal('0.01'))
        last_move_date = last_move_map.get(product.id)
        if last_move_date:
            idle_days = (today - last_move_date).days
        else:
            idle_days = None
        row = {
            'product': product,
            'qty': qty,
            'stock_value': stock_value,
            'last_move_date': last_move_date,
            'idle_days': idle_days,
        }
        detailed_rows.append(row)

        if qty <= 0:
            continue

        if idle_days is None or idle_days >= 365:
            non_moving_12.append(row)
        if idle_days is None or idle_days >= 730:
            stale_24.append(row)

        bucket_days = idle_days if idle_days is not None else 99999
        row_bucket_key = None
        row_bucket_label = 'ไม่ระบุ'
        for bucket in aging_buckets:
            if bucket_days < bucket['min_days']:
                continue
            if bucket['max_days'] is not None and bucket_days > bucket['max_days']:
                continue
            bucket['qty'] += qty
            bucket['value'] += stock_value
            bucket['count'] += 1
            row_bucket_key = bucket['key']
            row_bucket_label = bucket['label']
            stock_bucket_totals[bucket['key']] += stock_value
            break

        row_buckets = {bucket['key']: Decimal('0.00') for bucket in aging_buckets}
        if row_bucket_key:
            row_buckets[row_bucket_key] = stock_value
        stock_summary_rows.append({
            'party_label': f'{product.code} — {product.name}',
            'buckets': row_buckets,
            'total': stock_value,
            'qty': qty,
            'storage_location': product.storage_location or '-',
        })
        stock_detail_rows.append({
            'doc_no': product.code,
            'party_label': product.name,
            'location': product.storage_location or '-',
            'bucket_label': row_bucket_label,
            'days_overdue': idle_days,
            'amount': stock_value,
            'qty': qty,
            'last_move_date': last_move_date,
        })

    key_func = lambda row: _inventory_stock_row_sort_key(row, sort_key, sort_dir)
    if sort_key in {'last_move_date', 'idle_days'}:
        detailed_rows.sort(key=key_func)
    else:
        detailed_rows.sort(key=key_func, reverse=(sort_dir == 'desc'))
    non_moving_12.sort(key=lambda row: row['idle_days'] if row['idle_days'] is not None else 99999, reverse=True)
    stale_24.sort(key=lambda row: row['idle_days'] if row['idle_days'] is not None else 99999, reverse=True)
    stock_summary_rows.sort(key=lambda row: row['party_label'])
    stock_detail_rows.sort(key=lambda row: row['days_overdue'] if row['days_overdue'] is not None else 99999, reverse=True)
    stock_grand_total = sum(stock_bucket_totals.values(), Decimal('0.00'))

    return {
        'stock_code': code_query,
        'storage_location_filter': location_query,
        'sort_key': sort_key,
        'sort_dir': sort_dir,
        'sort_links': _build_inventory_stock_sort_links(code_query, location_query, sort_key, sort_dir),
        'inventory_stock_rows': detailed_rows,
        'non_moving_12_rows': non_moving_12,
        'stale_24_rows': stale_24,
        'stock_aging_buckets': aging_buckets,
        'stock_bucket_labels': stock_bucket_labels,
        'stock_aging_report': {
            'bucket_totals': stock_bucket_totals,
            'summary_rows': stock_summary_rows,
            'detail_rows': stock_detail_rows,
            'grand_total': stock_grand_total,
        },
    }


def build_inventory_by_location_report(tenant, code_query='', warehouse_id='', include_zero=False):
    """Stock on-hand broken down by warehouse / Location."""
    from .warehouse_stock import ensure_default_warehouse

    code_query = (code_query or '').strip()
    warehouse_id = str(warehouse_id or '').strip()
    try:
        ensure_default_warehouse(tenant)
    except Exception:
        pass

    warehouses = list(
        Warehouse.objects.filter(tenant=tenant, is_active=True).order_by('sort_order', 'code')
    )
    balances_qs = (
        StockBalance.objects.filter(tenant=tenant, product__is_active=True, product__product_type='product')
        .select_related('product', 'warehouse')
        .order_by('warehouse__sort_order', 'warehouse__code', 'product__code')
    )
    if warehouse_id.isdigit():
        balances_qs = balances_qs.filter(warehouse_id=int(warehouse_id))
    if code_query:
        balances_qs = balances_qs.filter(
            Q(product__code__icontains=code_query) | Q(product__name__icontains=code_query)
        )
    if not include_zero:
        balances_qs = balances_qs.filter(qty__gt=0)

    rows = []
    location_totals = {}
    grand_qty = Decimal('0.00')
    grand_value = Decimal('0.00')

    for balance in balances_qs:
        product = balance.product
        warehouse = balance.warehouse
        qty = Decimal(balance.qty or Decimal('0.00'))
        cost = Decimal(product.cost or Decimal('0.00'))
        value = (qty * cost).quantize(Decimal('0.01'))
        row = {
            'warehouse': warehouse,
            'warehouse_code': warehouse.code if warehouse else '-',
            'warehouse_name': warehouse.name if warehouse else '-',
            'is_default': bool(warehouse and warehouse.is_default),
            'product': product,
            'qty': qty,
            'unit': product.unit or '',
            'cost': cost,
            'stock_value': value,
            'bin_location': product.storage_location or '',
        }
        rows.append(row)
        key = warehouse.id if warehouse else 0
        if key not in location_totals:
            location_totals[key] = {
                'warehouse': warehouse,
                'code': warehouse.code if warehouse else '-',
                'name': warehouse.name if warehouse else '-',
                'is_default': bool(warehouse and warehouse.is_default),
                'sku_count': 0,
                'qty': Decimal('0.00'),
                'value': Decimal('0.00'),
            }
        location_totals[key]['sku_count'] += 1
        location_totals[key]['qty'] += qty
        location_totals[key]['value'] += value
        grand_qty += qty
        grand_value += value

    summary_rows = sorted(
        location_totals.values(),
        key=lambda item: (0 if item.get('is_default') else 1, (item.get('code') or '').lower()),
    )

    return {
        'location_warehouses': warehouses,
        'location_warehouse_id': warehouse_id,
        'location_include_zero': include_zero,
        'location_stock_rows': rows,
        'location_summary_rows': summary_rows,
        'location_grand_qty': grand_qty,
        'location_grand_value': grand_value,
        'location_row_count': len(rows),
    }


def _resolve_report_compare_fy(request, current_fy):
    """Read compare year from POST/GET/session for financial statements."""
    tenant = request.tenant
    if request.method == 'POST' and request.POST.get('action') == 'set_compare_fy':
        raw = (request.POST.get('compare_fy_id') or '').strip()
        request.session['report_compare_fy_id'] = int(raw) if raw.isdigit() else ''
    get_raw = request.GET.get('compare_fy')
    if get_raw is not None:
        request.session['report_compare_fy_id'] = int(get_raw) if str(get_raw).isdigit() else ''
    stored = request.session.get('report_compare_fy_id', '')
    if stored == '' or stored is None:
        return None
    compare_id = int(stored) if str(stored).isdigit() else None
    if not compare_id:
        return None
    return resolve_compare_fiscal_year(tenant, current_fy, compare_id)


def reports_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        messages.error(request, 'รายงานการเงินเปิดได้เฉพาะ Tenant admin')
        return tenant_redirect(request, 'accounting:dashboard')
    if request.method == 'POST' and request.POST.get('action') == 'set_compare_fy':
        fy = request.session.get('fiscal_year_id')
        current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
        _resolve_report_compare_fy(request, current_fy)
        messages.success(request, 'อัปเดตปีเปรียบเทียบงบการเงินแล้ว')
        return tenant_redirect(request, 'accounting:reports')
    if request.method == 'POST' and request.POST.get('action') == 'set_report_mapping_mode':
        mode = request.POST.get('report_mapping_mode')
        request.session['report_mapping_mode'] = 'mapping' if mode == 'mapping' else 'default'
        label = 'Mapping ที่บันทึกไว้' if request.session['report_mapping_mode'] == 'mapping' else 'Default ที่ระบบแนะนำ'
        messages.success(request, f'เปลี่ยนรูปแบบรายงานเป็น {label} แล้ว')
        return tenant_redirect(request, 'accounting:reports')
    if request.method == 'POST' and request.POST.get('action') == 'save_report_mapping':
        try:
            valid_sections = {section['section']: section for section in REPORT_MAPPING_SECTIONS}
            FinancialStatementMapping.objects.filter(tenant=request.tenant).delete()
            account_map = {
                account.code: account
                for account in Account.objects.filter(tenant=request.tenant, is_active=True)
            }
            mappings = []
            for section_key, section in valid_sections.items():
                for account_code in request.POST.getlist(f'mapping_{section_key}'):
                    account = account_map.get(account_code)
                    if account and account.type in section['allowed_types']:
                        mappings.append(FinancialStatementMapping(
                            tenant=request.tenant,
                            statement=section['statement'],
                            section=section_key,
                            account=account,
                        ))
            FinancialStatementMapping.objects.bulk_create(mappings, ignore_conflicts=True)
            request.session['report_mapping_mode'] = 'mapping'
            messages.success(request, f'บันทึก mapping งบการเงินแล้ว ({len(mappings)} รายการ)')
        except ProgrammingError:
            messages.error(request, 'กรุณารัน python manage.py migrate ก่อนใช้งาน mapping งบการเงิน')
        return tenant_redirect(request, 'accounting:reports')
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report_mapping_mode = request.session.get('report_mapping_mode', 'mapping')
    use_report_mapping = report_mapping_mode == 'mapping'
    mapping_accounts, mapping_sections = report_mapping_form_sections(request.tenant)
    compare_fy_choices = list(
        FiscalYear.objects.filter(tenant=request.tenant).order_by('-start_date')
    )
    if current_fy:
        compare_fy_choices = [fy_row for fy_row in compare_fy_choices if fy_row.pk != current_fy.pk]
    context = {
        'section': 'reports',
        'current_fy': current_fy,
        **build_report_context(
            current_fy,
            tenant=request.tenant,
            use_mapping=use_report_mapping,
            compare_fy=compare_fy,
        ),
        'mapping_accounts': mapping_accounts,
        'mapping_sections': mapping_sections,
        'report_mapping_mode': report_mapping_mode,
        'use_report_mapping': use_report_mapping,
        'compare_fy_choices': compare_fy_choices,
        'selected_compare_fy_id': compare_fy.pk if compare_fy else '',
        'thb': thb,
    }
    return render(request, 'accounting/reports.html', context)


def dbd_xbrl_view(request):
    """หน้าเตรียม/ดาวน์โหลดไฟล์ XBRL ตามโครงสร้าง FSLI ของ DBD."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    from .permissions import user_has_feature_permission
    if not user_has_feature_permission(request.user, request.tenant, 'dbd_xbrl', 'view'):
        messages.error(request, 'แพ็กเกจปัจจุบันไม่มีฟีเจอร์สร้างไฟล์ XBRL (DBD)')
        return tenant_redirect(request, 'accounting:reports')
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report_mapping_mode = request.session.get('report_mapping_mode', 'mapping')
    use_report_mapping = report_mapping_mode == 'mapping'
    report = build_report_context(
        current_fy,
        tenant=request.tenant,
        use_mapping=use_report_mapping,
        compare_fy=compare_fy,
    )
    company = get_company_setting_safe(request.tenant)
    compare_fy_choices = list(
        FiscalYear.objects.filter(tenant=request.tenant).order_by('-start_date')
    )
    if current_fy:
        compare_fy_choices = [row for row in compare_fy_choices if row.pk != current_fy.pk]
    if request.method == 'POST' and request.POST.get('action') == 'set_compare_fy':
        _resolve_report_compare_fy(request, current_fy)
        messages.success(request, 'อัปเดตปีเปรียบเทียบแล้ว')
        return tenant_redirect(request, 'accounting:dbd_xbrl')
    return render(request, 'accounting/dbd_xbrl.html', {
        'section': 'dbd_xbrl',
        'current_fy': current_fy,
        'compare_fy': compare_fy,
        'compare_enabled': bool(compare_fy),
        'compare_fy_choices': compare_fy_choices,
        'selected_compare_fy_id': compare_fy.pk if compare_fy else '',
        'company': company,
        'taxonomy_variant': request.GET.get('taxonomy') or 'tfrs-npaes',
        'revenue': report.get('revenue'),
        'net_profit': report.get('net_profit'),
        'total_assets': report.get('total_assets'),
        'total_liabilities': report.get('total_liabilities'),
        'total_equity': report.get('total_equity'),
        'thb': thb,
    })


def export_dbd_xbrl_zip_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    from .permissions import user_has_feature_permission
    if not user_has_feature_permission(request.user, request.tenant, 'dbd_xbrl', 'view'):
        return HttpResponse('Forbidden — XBRL feature not in package', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    if not current_fy:
        messages.error(request, 'กรุณาเลือกปีงบประมาณก่อนสร้างไฟล์ XBRL')
        return tenant_redirect(request, 'accounting:dbd_xbrl')
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report = build_report_context(
        current_fy,
        tenant=request.tenant,
        use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping',
        compare_fy=compare_fy,
    )
    company = get_company_setting_safe(request.tenant)
    taxonomy = (request.GET.get('taxonomy') or 'tfrs-npaes').strip()
    if taxonomy not in {'tfrs-npaes', 'tfrs-npaes-ext', 'tfrs'}:
        taxonomy = 'tfrs-npaes'
    from .dbd_xbrl import build_dbd_xbrl_zip
    content = build_dbd_xbrl_zip(
        company_name=(getattr(company, 'company_name', None) or request.tenant.name or ''),
        tax_id=(getattr(company, 'tax_id', None) or ''),
        fiscal_year=current_fy,
        compare_fy=compare_fy,
        report=report,
        taxonomy_variant=taxonomy,
    )
    tax = (getattr(company, 'tax_id', None) or 'entity').replace('-', '')
    filename = f'DBD_XBRL_{tax}_{current_fy.year_label}.zip'
    return file_response(content, 'application/zip', filename)


def tax_reports_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    can_edit_layout = _user_can_edit_vat_pdf_layout(request.user)
    tax_month = (
        request.POST.get('tax_month')
        or request.GET.get('tax_month')
        or date.today().strftime('%Y-%m')
    )

    if request.method == 'POST' and request.POST.get('action') == 'save_vat_excess_bf':
        from .tax_month_close import save_vat_excess_brought_forward
        raw = (request.POST.get('vat_excess_brought_forward') or '0').strip().replace(',', '')
        try:
            amount = Decimal(raw)
        except (InvalidOperation, ValueError):
            messages.error(request, 'กรุณากรอกยอดภาษีที่ชำระเกินยกมาเป็นตัวเลข')
            return tenant_redirect_with_query(
                request, 'accounting:tax_reports', {'tax_month': tax_month},
            )
        try:
            year, month = [int(x) for x in tax_month.split('-')[:2]]
        except (TypeError, ValueError):
            year, month = date.today().year, date.today().month
        save_vat_excess_brought_forward(
            request.tenant, year, month, amount, manual=True,
        )
        messages.success(
            request,
            f'บันทึกภาษีที่ชำระเกินยกมา {amount:,.2f} บาท แล้ว — คำนวณยอดที่ต้องชำระใหม่แล้ว',
        )
        return tenant_redirect_with_query(
            request, 'accounting:tax_reports', {'tax_month': tax_month},
        )

    if request.method == 'POST' and request.POST.get('action') == 'reset_vat_excess_bf':
        from .tax_month_close import save_vat_excess_brought_forward
        try:
            year, month = [int(x) for x in tax_month.split('-')[:2]]
        except (TypeError, ValueError):
            year, month = date.today().year, date.today().month
        save_vat_excess_brought_forward(
            request.tenant, year, month, Decimal('0.00'), manual=False,
        )
        messages.success(request, 'ใช้ยอดภาษีชำระเกินยกมาจากเดือนก่อนอัตโนมัติแล้ว')
        return tenant_redirect_with_query(
            request, 'accounting:tax_reports', {'tax_month': tax_month},
        )

    if request.method == 'POST' and request.POST.get('action') == 'save_vat_pdf_layout':
        if not can_edit_layout:
            return HttpResponse('Forbidden — superuser only', status=403)
        try:
            save_vat_layouts_from_post(request.tenant, request.POST)
            messages.success(request, 'บันทึกตำแหน่งแบบฟอร์มภาษีซื้อ-ภาษีขายแล้ว (ใช้ร่วมทุกบริษัท)')
        except ValueError:
            messages.error(request, 'กรุณากรอกตำแหน่งเป็นตัวเลขเท่านั้น')
        return tenant_redirect_with_query(
            request,
            'accounting:tax_reports',
            {'tax_month': request.POST.get('tax_month') or date.today().strftime('%Y-%m')},
        )

    if request.method == 'POST' and request.POST.get('action') == 'reset_vat_pdf_layout':
        if not can_edit_layout:
            return HttpResponse('Forbidden — superuser only', status=403)
        reset_tenant_vat_layouts(request.tenant)
        messages.success(request, 'คืนค่าตำแหน่งแบบฟอร์มภาษีซื้อ-ภาษีขายเป็นค่าเริ่มต้นแล้ว (ใช้ร่วมทุกบริษัท)')
        return tenant_redirect_with_query(
            request,
            'accounting:tax_reports',
            {'tax_month': request.POST.get('tax_month') or date.today().strftime('%Y-%m')},
        )

    context = {
        'section': 'tax_reports',
        **build_monthly_vat_report(request.tenant, tax_month),
        'vat_layout_forms': build_vat_layout_forms() if can_edit_layout else [],
        'can_edit_vat_pdf_layout': can_edit_layout,
    }
    return render(request, 'accounting/tax_reports.html', context)


def wht_reports_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    month_from, month_to = _monthly_wht_range_params(request)
    wht_report = build_monthly_wht_report(request.tenant, month_from, month_to)
    from .tax_month_close import get_or_init_month_close
    start = wht_report['tax_period_start']
    month_close = get_or_init_month_close(request.tenant, start.year, start.month)

    context = {
        'section': 'wht_reports',
        **wht_report,
        'month_close': month_close,
        'wht_query': _monthly_wht_querystring(month_from, month_to),
    }
    return render(request, 'accounting/wht_reports.html', context)


def finance_hub_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    month = request.GET.get('tax_month') or date.today().strftime('%Y-%m')
    vat_report = build_monthly_vat_report(request.tenant, month)
    wht_report = build_monthly_wht_report(request.tenant, month)
    wht_total_withheld = (
        wht_report['pnd1_withheld_total']
        + wht_report['pnd2_withheld_total']
        + wht_report['pnd3_withheld_total']
        + wht_report['pnd53_withheld_total']
        + wht_report['pnd54_withheld_total']
    )
    from .tax_month_close import get_or_init_month_close
    start = vat_report['tax_period_start']
    month_close = get_or_init_month_close(request.tenant, start.year, start.month)

    context = {
        'section': 'finance_hub',
        'tax_month_value': month,
        'vat_report': vat_report,
        'wht_report': wht_report,
        'wht_total_withheld': wht_total_withheld,
        'month_close': month_close,
    }
    return render(request, 'accounting/finance_hub.html', context)


def tax_month_close_view(request):
    """Close monthly tax period: post VAT/WHT summaries to GL."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    month = (
        request.POST.get('tax_month')
        or request.GET.get('tax_month')
        or request.GET.get('month')
        or date.today().strftime('%Y-%m')
    )
    vat_report = build_monthly_vat_report(tenant, month)
    wht_report = build_monthly_wht_report(tenant, month)
    from .tax_month_close import close_tax_month, get_or_init_month_close
    start = vat_report['tax_period_start']
    month_close = get_or_init_month_close(tenant, start.year, start.month)

    if request.method == 'POST' and request.POST.get('action') == 'close_tax_month':
        try:
            month_close = close_tax_month(
                tenant=tenant,
                year=start.year,
                month=start.month,
                user=request.user,
                note=(request.POST.get('note') or '').strip(),
                remit_wht=request.POST.get('remit_wht') == 'on',
                post_vat=request.POST.get('post_vat', 'on') == 'on',
                vat_report=vat_report,
                wht_report=wht_report,
            )
            log_activity(
                tenant=tenant, user=request.user, category=CAT_DOCUMENT,
                action='journal.adjust', object_type='TaxMonthClose',
                object_id=month_close.pk, object_label=month_close.period_label,
                reason=(request.POST.get('note') or 'ปิดงวดภาษีรายเดือน'),
                detail=f'VAT net={month_close.net_vat} WHT={month_close.wht_total}',
                request=request,
            )
            messages.success(
                request,
                f'ปิดงวดภาษี {month_close.period_label} สำเร็จ — สรุปยอดเข้าบัญชีแยกประเภทแล้ว',
            )
            return tenant_redirect_with_query(
                request, 'accounting:tax_month_close_print', {'tax_month': month},
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        except Exception as exc:
            messages.error(request, f'ปิดงวดไม่สำเร็จ: {exc}')

    context = {
        'section': 'finance_hub',
        'tax_month_value': month,
        'vat_report': vat_report,
        'wht_report': wht_report,
        'month_close': month_close,
        'wht_total_withheld': (
            wht_report['pnd1_withheld_total']
            + wht_report['pnd2_withheld_total']
            + wht_report['pnd3_withheld_total']
            + wht_report['pnd53_withheld_total']
            + wht_report['pnd54_withheld_total']
        ),
    }
    return render(request, 'accounting/tax_month_close.html', context)


def tax_month_close_print_view(request):
    """Printable VAT + PND filing pack for a tax month."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    month = request.GET.get('tax_month') or request.GET.get('month') or date.today().strftime('%Y-%m')
    vat_report = build_monthly_vat_report(request.tenant, month)
    wht_report = build_monthly_wht_report(request.tenant, month)
    from .tax_month_close import get_or_init_month_close
    start = vat_report['tax_period_start']
    month_close = get_or_init_month_close(request.tenant, start.year, start.month)
    company = get_company_setting_safe(request.tenant)
    return render(request, 'accounting/tax_month_close_print.html', {
        'section': 'finance_hub',
        'tax_month_value': month,
        'vat_report': vat_report,
        'wht_report': wht_report,
        'month_close': month_close,
        'company_settings': company,
    })


def _build_inventory_reports_context(request):
    from .tax_compliance import build_goods_materials_report

    stock_code = request.GET.get('stock_code', '')
    goods_month = request.GET.get('goods_month') or ''
    return {
        'section': 'inventory_reports',
        'active_stock_tab': request.GET.get('tab', 'all'),
        'inventory_report_export_query': request.GET.urlencode(),
        **build_inventory_stock_report(
            request.tenant,
            code_query=stock_code,
            location_query=request.GET.get('storage_location', ''),
            sort_key=request.GET.get('sort', 'code'),
            sort_dir=request.GET.get('dir', 'asc'),
        ),
        **build_inventory_by_location_report(
            request.tenant,
            code_query=stock_code,
            warehouse_id=request.GET.get('warehouse_id', ''),
            include_zero=request.GET.get('include_zero') == '1',
        ),
        **build_goods_materials_report(
            request.tenant,
            month_value=goods_month or None,
        ),
    }


def inventory_reports_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    context = _build_inventory_reports_context(request)
    response = render(request, 'accounting/inventory_reports.html', context)
    response['Cache-Control'] = 'no-store'
    return response


def _excel_number(value):
    if value is None:
        return None
    try:
        return float(Decimal(value))
    except (InvalidOperation, TypeError, ValueError):
        return value


def _write_inventory_sheet(wb, title, headers, rows):
    from openpyxl.styles import Font, PatternFill

    ws = wb.create_sheet(title[:31])
    header_fill = PatternFill('solid', fgColor='1F4E78')
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = header_fill
    for row in rows:
        ws.append(row)
    ws.freeze_panes = 'A2'
    for col in ws.columns:
        max_len = 0
        col_letter = col[0].column_letter
        for cell in col:
            value = cell.value
            if value is None:
                continue
            max_len = max(max_len, len(str(value)))
            if isinstance(value, (int, float, Decimal)):
                cell.number_format = '#,##0.00'
        ws.column_dimensions[col_letter].width = min(max(max_len + 2, 10), 40)
    return ws


def export_inventory_reports_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)

    import openpyxl

    context = _build_inventory_reports_context(request)
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    _write_inventory_sheet(
        wb,
        'รายงานสินค้า',
        ['รหัสสินค้า', 'ชื่อสินค้า', 'สถานที่จัดเก็บ', 'หน่วย', 'คงเหลือ', 'มูลค่าสต็อค', 'เคลื่อนไหวล่าสุด', 'วันไม่เคลื่อนไหว'],
        [
            [
                row['product'].code,
                row['product'].name,
                row['product'].storage_location or '',
                row['product'].unit or '',
                _excel_number(row['qty']),
                _excel_number(row['stock_value']),
                row['last_move_date'],
                row['idle_days'] if row['idle_days'] is not None else '',
            ]
            for row in context['inventory_stock_rows']
        ],
    )

    _write_inventory_sheet(
        wb,
        'สต็อคตาม Location',
        ['คลัง', 'ชื่อคลัง', 'รหัสสินค้า', 'ชื่อสินค้า', 'ชั้น/ช่อง', 'หน่วย', 'คงเหลือ', 'ต้นทุน/หน่วย', 'มูลค่าสต็อค'],
        [
            [
                row['warehouse_code'],
                row['warehouse_name'],
                row['product'].code,
                row['product'].name,
                row['bin_location'] or '',
                row['unit'] or '',
                _excel_number(row['qty']),
                _excel_number(row['cost']),
                _excel_number(row['stock_value']),
            ]
            for row in context['location_stock_rows']
        ],
    )

    _write_inventory_sheet(
        wb,
        'สินค้าไม่เคลื่อนไหว',
        ['รหัสสินค้า', 'ชื่อสินค้า', 'สถานที่จัดเก็บ', 'คงเหลือ', 'วันไม่เคลื่อนไหว'],
        [
            [
                row['product'].code,
                row['product'].name,
                row['product'].storage_location or '',
                _excel_number(row['qty']),
                row['idle_days'] if row['idle_days'] is not None else 'ไม่เคยเคลื่อนไหว',
            ]
            for row in context['non_moving_12_rows']
        ],
    )

    _write_inventory_sheet(
        wb,
        'สินค้าค้างสต็อค',
        ['รหัสสินค้า', 'ชื่อสินค้า', 'สถานที่จัดเก็บ', 'คงเหลือ', 'วันไม่เคลื่อนไหว'],
        [
            [
                row['product'].code,
                row['product'].name,
                row['product'].storage_location or '',
                _excel_number(row['qty']),
                row['idle_days'] if row['idle_days'] is not None else 'ไม่เคยเคลื่อนไหว',
            ]
            for row in context['stale_24_rows']
        ],
    )

    aging_headers = ['สินค้า']
    aging_headers.extend(label for _, label in context['stock_bucket_labels'])
    aging_headers.extend(['รวม', 'คงเหลือ', 'สถานที่จัดเก็บ'])
    _write_inventory_sheet(
        wb,
        'สต็อค Aging',
        aging_headers,
        [
            [
                row['party_label'],
                *[_excel_number(row['buckets'].get(key)) for key, _ in context['stock_bucket_labels']],
                _excel_number(row['total']),
                _excel_number(row['qty']),
                row['storage_location'],
            ]
            for row in context['stock_aging_report']['summary_rows']
        ],
    )

    _write_inventory_sheet(
        wb,
        'Aging รายละเอียด',
        ['รหัสสินค้า', 'สินค้า', 'สถานที่จัดเก็บ', 'เคลื่อนไหวล่าสุด', 'ช่วงอายุ', 'วันไม่เคลื่อนไหว', 'คงเหลือ', 'มูลค่า'],
        [
            [
                row['doc_no'],
                row['party_label'],
                row['location'],
                row['last_move_date'],
                row['bucket_label'],
                row['days_overdue'] if row['days_overdue'] is not None else 'ไม่เคยเคลื่อนไหว',
                _excel_number(row['qty']),
                _excel_number(row['amount']),
            ]
            for row in context['stock_aging_report']['detail_rows']
        ],
    )

    _write_inventory_sheet(
        wb,
        'สินค้าและวัตถุดิบ',
        ['รหัสสินค้า', 'ชื่อสินค้า', 'หน่วย', 'ยกมา', 'รับเข้า', 'จ่ายออก', 'ปรับปรุง', 'คงเหลือ', 'มูลค่ายกมา', 'มูลค่ารับ', 'มูลค่าจ่าย', 'มูลค่าคงเหลือ'],
        [
            [
                row['code'],
                row['name'],
                row['unit'],
                _excel_number(row['opening_qty']),
                _excel_number(row['qty_in']),
                _excel_number(row['qty_out']),
                _excel_number(row['qty_adjust']),
                _excel_number(row['closing_qty']),
                _excel_number(row['opening_value']),
                _excel_number(row['value_in']),
                _excel_number(row['value_out']),
                _excel_number(row['closing_value']),
            ]
            for row in context['goods_materials_rows']
        ],
    )

    buf = io.BytesIO()
    wb.save(buf)
    filename = f'inventory_reports_{request.tenant.slug}_{date.today().isoformat()}.xlsx'
    return file_response(
        buf.getvalue(),
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        filename,
    )


def export_trial_balance_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    report = build_report_context(current_fy, tenant=request.tenant, use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping')
    content = export_trial_balance_excel(report['balances'], report['total_dr'], report['total_cr'])
    filename = f'trial_balance_{current_fy.year_label if current_fy else date.today()}.xlsx'
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


def export_trial_balance_pdf_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    report = build_report_context(current_fy, tenant=request.tenant, use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping')
    content = export_trial_balance_pdf(report['balances'], report['total_dr'], report['total_cr'])
    filename = f'trial_balance_{current_fy.year_label if current_fy else date.today()}.pdf'
    return file_response(content, 'application/pdf', filename)


def export_income_statement_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report = build_report_context(
        current_fy, tenant=request.tenant,
        use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping',
        compare_fy=compare_fy,
    )
    content = export_income_statement_excel(report)
    filename = f'income_statement_{current_fy.year_label if current_fy else date.today()}.xlsx'
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


def export_income_statement_pdf_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report = build_report_context(
        current_fy, tenant=request.tenant,
        use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping',
        compare_fy=compare_fy,
    )
    lines = [('รายได้รวม', report['revenue']), ('ต้นทุนขาย', report['cogs']), ('กำไรขั้นต้น', report['gross_profit']), ('ค่าใช้จ่าย', report['expenses'])]
    content = export_simple_statement_pdf('Income Statement — งบกำไรขาดทุน', lines, 'กำไรสุทธิ', report['net_profit'])
    filename = f'income_statement_{current_fy.year_label if current_fy else date.today()}.pdf'
    return file_response(content, 'application/pdf', filename)


def export_balance_sheet_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report = build_report_context(
        current_fy, tenant=request.tenant,
        use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping',
        compare_fy=compare_fy,
    )
    content = export_balance_sheet_excel(
        report['assets'], report['liabilities'], report['equity'], report['net_profit'],
        report['total_assets'], report['total_liabilities'], report['total_equity'],
        report=report,
    )
    filename = f'balance_sheet_{current_fy.year_label if current_fy else date.today()}.xlsx'
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


def export_proforma_balance_sheet_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    report = build_report_context(
        current_fy, tenant=request.tenant,
        use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping',
    )
    content = export_proforma_balance_sheet_excel({
        **report,
        'statement_title': 'งบดุลประมาณการ (เสมือนปิดงบ — ไม่บันทึกรายการบัญชี)',
    })
    filename = f'balance_sheet_proforma_{current_fy.year_label if current_fy else date.today()}.xlsx'
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


def export_balance_sheet_pdf_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    report = build_report_context(current_fy, tenant=request.tenant, use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping')
    lines = [('รวมสินทรัพย์', report['total_assets']), ('รวมหนี้สิน', report['total_liabilities']), ('รวมส่วนของผู้ถือหุ้น', report['total_equity'])]
    content = export_simple_statement_pdf('Balance Sheet — งบดุล', lines, 'รวมสินทรัพย์เทียบหนี้สินและทุน', report['total_assets'])
    filename = f'balance_sheet_{current_fy.year_label if current_fy else date.today()}.pdf'
    return file_response(content, 'application/pdf', filename)


def export_cash_flow_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    report = build_report_context(current_fy, tenant=request.tenant, use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping')
    content = export_cash_flow_excel(
        report['cash_accounts'],
        report['operating_cash_flow'],
        report['investing_cash_flow'],
        report['financing_cash_flow'],
        report['net_cash_flow'],
        report['total_cash'],
    )
    filename = f'cash_flow_{current_fy.year_label if current_fy else date.today()}.xlsx'
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


def _financial_ratios_report_for_export(request):
    fy = request.session.get('fiscal_year_id')
    current_fy = FiscalYear.objects.filter(pk=fy, tenant=request.tenant).first() if fy else FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()
    compare_fy = _resolve_report_compare_fy(request, current_fy)
    report = build_report_context(
        current_fy,
        tenant=request.tenant,
        use_mapping=request.session.get('report_mapping_mode', 'mapping') == 'mapping',
        compare_fy=compare_fy,
    )
    return current_fy, compare_fy, report


def export_financial_ratios_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    current_fy, compare_fy, report = _financial_ratios_report_for_export(request)
    content = export_financial_ratios_excel(
        report,
        fy_label=getattr(current_fy, 'year_label', None) or '',
        compare_label=getattr(compare_fy, 'year_label', None) or '',
    )
    filename = f'financial_ratios_{current_fy.year_label if current_fy else date.today()}.xlsx'
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


def export_financial_ratios_pdf_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)
    current_fy, compare_fy, report = _financial_ratios_report_for_export(request)
    company = get_company_setting_safe(request.tenant)
    content = export_financial_ratios_pdf(
        report,
        company_name=(getattr(company, 'company_name', None) or request.tenant.name or ''),
        fy_label=getattr(current_fy, 'year_label', None) or '',
        compare_label=getattr(compare_fy, 'year_label', None) or '',
    )
    filename = f'financial_ratios_{current_fy.year_label if current_fy else date.today()}.pdf'
    return file_response(content, 'application/pdf', filename)


def export_monthly_vat_excel_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, request.GET.get('month'))
    content = export_monthly_vat_excel(report)
    filename = f"monthly_vat_{report['tax_month_value']}.xlsx"
    return file_response(content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', filename)


VAT_SALES_FORM_PATH = settings.BASE_DIR / 'assets' / 'vat' / 'vat-202-01.pdf'
VAT_PURCHASE_FORM_PATH = settings.BASE_DIR / 'assets' / 'vat' / 'vat-202-02.pdf'


def export_monthly_sales_vat_pdf_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, request.GET.get('month'))
    content = export_vat_form_pdf(
        report,
        get_company_setting_safe(request.tenant),
        VAT_SALES_FORM_PATH,
        'sales',
        get_vat_layout('sales'),
    )
    filename = f"sales_vat_{report['tax_month_value']}.pdf"
    return file_response(content, 'application/pdf', filename)


def export_monthly_purchase_vat_pdf_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, request.GET.get('month'))
    content = export_vat_form_pdf(
        report,
        get_company_setting_safe(request.tenant),
        VAT_PURCHASE_FORM_PATH,
        'purchase',
        get_vat_layout('purchase'),
    )
    filename = f"purchase_vat_{report['tax_month_value']}.pdf"
    return file_response(content, 'application/pdf', filename)


def _monthly_vat_month_param(request):
    return request.GET.get('month') or request.GET.get('tax_month')


def export_rd_prep_vat_zip_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, _monthly_vat_month_param(request))
    content = export_rd_prep_vat_zip(report, get_company_setting_safe(request.tenant))
    filename = f"rdprep_vat_{report['tax_month_value']}.zip"
    return file_response(content, 'application/zip', filename)


def export_rd_prep_vat_summary_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, _monthly_vat_month_param(request))
    content = export_rd_prep_vat_summary_txt(report, get_company_setting_safe(request.tenant))
    filename = 'vat_summary_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_sales_vat_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, _monthly_vat_month_param(request))
    content = export_rd_prep_vat_txt(report, 'sales')
    filename = f"rdprep_sales_vat_{report['tax_month_value']}.txt"
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_purchase_vat_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, _monthly_vat_month_param(request))
    content = export_rd_prep_vat_txt(report, 'purchase')
    filename = f"rdprep_purchase_vat_{report['tax_month_value']}.txt"
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_sales_vat_csv_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, _monthly_vat_month_param(request))
    content = export_rd_prep_vat_csv(report, 'sales')
    filename = f"rdprep_sales_vat_{report['tax_month_value']}.csv"
    return file_response(content, 'text/csv; charset=utf-8', filename)


def export_rd_prep_purchase_vat_csv_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = build_monthly_vat_report(request.tenant, _monthly_vat_month_param(request))
    content = export_rd_prep_vat_csv(report, 'purchase')
    filename = f"rdprep_purchase_vat_{report['tax_month_value']}.csv"
    return file_response(content, 'text/csv; charset=utf-8', filename)


def _monthly_wht_month_param(request):
    """Backward-compatible single month (from)."""
    month_from, _month_to = _monthly_wht_range_params(request)
    return month_from


def _monthly_wht_range_params(request):
    """Return (month_from, month_to) as YYYY-MM strings."""
    month_from = (
        request.GET.get('tax_month_from')
        or request.GET.get('month_from')
        or request.GET.get('month')
        or request.GET.get('tax_month')
    )
    month_to = (
        request.GET.get('tax_month_to')
        or request.GET.get('month_to')
        or month_from
    )
    if not month_from:
        month_from = date.today().strftime('%Y-%m')
    if not month_to:
        month_to = month_from
    return month_from, month_to


def _monthly_wht_querystring(month_from, month_to=None):
    month_to = month_to or month_from
    from urllib.parse import urlencode
    return urlencode({
        'tax_month_from': month_from or '',
        'tax_month_to': month_to or month_from or '',
        'tax_month': month_from or '',
        'month': month_from or '',
    })


def _build_wht_report_from_request(request):
    month_from, month_to = _monthly_wht_range_params(request)
    return build_monthly_wht_report(request.tenant, month_from, month_to)


def export_rd_prep_wht_zip_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_wht_zip(report)
    filename = f"rdprep_wht_{report['tax_month_value']}.zip"
    return file_response(content, 'application/zip', filename)


def export_rd_prep_combined_zip_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    month_from, month_to = _monthly_wht_range_params(request)
    vat_report = build_monthly_vat_report(request.tenant, month_from)
    wht_report = build_monthly_wht_report(request.tenant, month_from, month_to)
    content = export_rd_prep_combined_zip(vat_report, wht_report, get_company_setting_safe(request.tenant))
    filename = f"rdprep_all_{wht_report['tax_month_value']}.zip"
    return file_response(content, 'application/zip', filename)


def export_rd_prep_pnd1_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_pnd1_txt(report)
    filename = 'pnd1_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_pnd1k_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_pnd1k_txt(report)
    filename = 'pnd1k_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_pnd2_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_pnd2_txt(report)
    filename = 'pnd2_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_pnd3_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_pnd3_txt(report)
    filename = 'pnd3_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_pnd53_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_pnd53_txt(report)
    filename = 'pnd53_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def export_rd_prep_pnd54_txt_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    report = _build_wht_report_from_request(request)
    content = export_rd_prep_pnd54_txt(report)
    filename = 'pnd54_rd_prep.txt'
    return file_response(content, 'text/plain; charset=utf-8', filename)


def get_company_setting_safe(tenant=None):
    try:
        qs = CompanySetting.objects
        if tenant:
            qs = qs.filter(tenant=tenant)
        return qs.first()
    except ProgrammingError:
        return None


def _print_accent_color(doc_type, company_settings):
    defaults = {
        'billing_note': '#FFFACD',
        'delivery_note': '#D2B48C',
        'tax_invoice': '#2495db',
        'abb_tax_invoice': '#1d4ed8',
        'receipt': '#FFC0CB',
        'receipt_voucher': '#059669',
        'payment': '#0d6efd',
        'payment_voucher': '#0d6efd',
    }
    if not company_settings:
        return defaults.get(doc_type, '#2495db')
    mapping = {
        'billing_note': company_settings.billing_note_color,
        'delivery_note': company_settings.delivery_note_color,
        'tax_invoice': company_settings.tax_invoice_color,
        'abb_tax_invoice': company_settings.tax_invoice_color or '#1d4ed8',
        'receipt': company_settings.receipt_color,
        'receipt_voucher': getattr(company_settings, 'receipt_voucher_color', None) or '#059669',
        'payment': getattr(company_settings, 'payment_voucher_color', None)
            or getattr(company_settings, 'vendor_deposit_color', None)
            or '#0d6efd',
        'payment_voucher': getattr(company_settings, 'payment_voucher_color', None)
            or getattr(company_settings, 'vendor_deposit_color', None)
            or '#0d6efd',
    }
    return mapping.get(doc_type) or defaults.get(doc_type, '#2495db')


def _sales_doc_print_back_url(request, tenant, default='sales'):
    back = (request.GET.get('back') or default or '').strip()
    if back == 'sales_history':
        return tenant_path(request, 'accounting:sales_history')
    if back == 'sales_receivables':
        return tenant_path(request, 'accounting:sales_receivables')
    if back == 'installments':
        return f'/{tenant.slug}/sales/installments/'
    if back == 'payments':
        return tenant_path(request, 'accounting:payments')
    return f'/{tenant.slug}/sales/'


def _invoice_print_context(request, tenant, invoice, doc_type):
    from .print_i18n import company_print_names, doc_title
    from .services import next_configured_no
    company_settings = get_company_setting_safe(tenant)
    if doc_type == 'delivery_note' and not (getattr(invoice, 'delivery_note_no', '') or '').strip():
        invoice.delivery_note_no = next_configured_no(
            tenant, 'delivery_note', Invoice, 'delivery_note_no',
            doc_date=getattr(invoice, 'idate', None),
        )
        invoice.save(update_fields=['delivery_note_no'])
    display_doc_no = (
        invoice.delivery_note_no
        if doc_type == 'delivery_note' and (getattr(invoice, 'delivery_note_no', '') or '').strip()
        else invoice.inv_no
    )
    items = list(invoice.items.select_related('product').order_by('id'))
    show_pricing = doc_type != 'delivery_note'
    show_amounts = show_pricing and (
        any((item.price or Decimal('0')) > 0 for item in items)
        or (invoice.total or Decimal('0')) > 0
    )
    show_qty_col = any((item.qty or Decimal('0')) > 0 for item in items)
    show_unit_col = any(
        bool((item.unit or '').strip())
        or (show_amounts and item.product_id and getattr(item.product, 'unit', ''))
        for item in items
    )
    print_signature = bool(getattr(invoice, 'print_signature', True))
    print_stamp = bool(getattr(invoice, 'print_stamp', True))
    return {
        'invoice': invoice,
        'display_doc_no': display_doc_no,
        'items': items,
        'thb': thb,
        'back_url': _sales_doc_print_back_url(request, tenant),
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'doc_type': doc_type,
        'doc_title_th': doc_title(doc_type, 'th'),
        'doc_title_en': doc_title(doc_type, 'en'),
        'accent_color': _print_accent_color(doc_type, company_settings),
        'show_pricing': show_pricing,
        'show_amounts': show_amounts,
        'show_qty_col': show_qty_col,
        'show_unit_col': show_unit_col,
        'show_doc_signature': bool(
            company_settings
            and company_settings.signature_image
            and print_signature
        ),
        'show_doc_stamp': bool(
            company_settings
            and company_settings.stamp_image
            and print_stamp
        ),
        'is_copy': request.GET.get('copy') == '1',
        'autoprint': request.GET.get('autoprint') == '1',
        'single_tax_copy': False,
        'copy_label': '',
        'copy_label_en': '',
    }


def withholding_tax_certificate_ready(tenant=None):
    try:
        WithholdingTaxCertificate._meta.get_field('certificate_no')
        return True
    except Exception:
        return False


def invoice_print_view(request, invoice_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    invoice = get_object_or_404(
        Invoice.objects.select_related('customer', 'salesperson').prefetch_related('items__product'),
        pk=invoice_id, tenant=tenant,
    )
    from .rd_compliance import mark_tax_original_print
    copy_label = mark_tax_original_print(
        invoice,
        count_field='tax_invoice_print_count',
        at_field='tax_invoice_original_printed_at',
    )
    ctx = _invoice_print_context(request, tenant, invoice, 'tax_invoice')
    ctx['single_tax_copy'] = True
    ctx['copy_label'] = copy_label
    ctx['copy_label_en'] = 'Original' if copy_label == 'ต้นฉบับ' else 'Copy'
    return render(request, 'accounting/invoice_print.html', ctx)


def abb_tax_invoice_print_view(request, invoice_id):
    """ใบกำกับภาษีอย่างย่อ — รูปแบบกระชับสำหรับขายปลีก/รับเงินสด."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    invoice = get_object_or_404(
        Invoice.objects.select_related('customer', 'salesperson').prefetch_related('items__product'),
        pk=invoice_id, tenant=tenant,
    )
    from .rd_compliance import mark_tax_original_print
    copy_label = mark_tax_original_print(
        invoice,
        count_field='tax_invoice_print_count',
        at_field='tax_invoice_original_printed_at',
    )
    ctx = _invoice_print_context(request, tenant, invoice, 'abb_tax_invoice')
    ctx['single_tax_copy'] = True
    ctx['copy_label'] = copy_label
    ctx['copy_label_en'] = 'Original' if copy_label == 'ต้นฉบับ' else 'Copy'
    ctx['back_url'] = tenant_path(request, 'accounting:sales_history')
    company_settings = ctx.get('company_settings')
    font_color = getattr(company_settings, 'pos_print_font_color', None) or '#000000'
    try:
        font_size = int(getattr(company_settings, 'pos_print_font_size', None) or 13)
    except (TypeError, ValueError):
        font_size = 13
    ctx['pos_print_font_color'] = font_color
    ctx['pos_print_font_size'] = max(10, min(20, font_size))
    return render(request, 'accounting/abb_tax_invoice_print.html', ctx)


def billing_note_print_view(request, invoice_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    invoice = get_object_or_404(Invoice.objects.select_related('customer').prefetch_related('items__product'), pk=invoice_id, tenant=tenant)
    return render(request, 'accounting/invoice_print.html', _invoice_print_context(request, tenant, invoice, 'billing_note'))


def delivery_note_print_view(request, invoice_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    invoice = get_object_or_404(Invoice.objects.select_related('customer').prefetch_related('items__product'), pk=invoice_id, tenant=tenant)
    return render(request, 'accounting/invoice_print.html', _invoice_print_context(request, tenant, invoice, 'delivery_note'))


def _build_warehouse_issue_slips(tenant, invoice):
    """Group stockable invoice items by warehouse for pick-list printing."""
    from .warehouse_stock import ensure_default_warehouse

    default_wh = invoice.warehouse or ensure_default_warehouse(tenant)
    groups = {}
    for item in invoice.items.select_related('product', 'warehouse').order_by('id'):
        product = item.product
        if product and getattr(product, 'product_type', 'product') != 'product':
            continue
        if (item.qty or Decimal('0')) <= 0:
            continue
        warehouse = item.warehouse or default_wh
        key = warehouse.id if warehouse else 0
        if key not in groups:
            groups[key] = {
                'warehouse': warehouse,
                'warehouse_label': (
                    f'{warehouse.code} — {warehouse.name}' if warehouse else 'ไม่ระบุคลัง'
                ),
                'warehouse_address': (warehouse.address if warehouse else '') or '',
                'items': [],
            }
        storage = ''
        if product:
            storage = (product.storage_location or '').strip()
        groups[key]['items'].append({
            'item': item,
            'product': product,
            'code': product.code if product else '',
            'name': item.description or (product.name if product else '—'),
            'unit': (item.unit or (product.unit if product else '') or '').strip(),
            'qty': item.qty,
            'storage_location': storage or '—',
        })

    slips = []
    for group in groups.values():
        group['items'].sort(key=lambda row: (
            (row['storage_location'] if row['storage_location'] != '—' else 'zzzz').lower(),
            (row['code'] or '').lower(),
            (row['name'] or '').lower(),
        ))
        slips.append(group)
    slips.sort(key=lambda slip: (
        (slip['warehouse'].code if slip['warehouse'] else 'zzzz').lower(),
        slip['warehouse'].id if slip['warehouse'] else 0,
    ))
    return slips


def warehouse_issue_print_view(request, invoice_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    invoice = get_object_or_404(
        Invoice.objects.select_related('customer', 'warehouse').prefetch_related('items__product', 'items__warehouse'),
        pk=invoice_id,
        tenant=tenant,
    )
    from .print_i18n import company_print_names, doc_title
    company_settings = get_company_setting_safe(tenant)
    slips = _build_warehouse_issue_slips(tenant, invoice)
    if not slips:
        messages.warning(request, f'{invoice.inv_no} ไม่มีรายการสินค้าคงคลังสำหรับพิมพ์ใบเบิกของ')
        return tenant_redirect(request, 'accounting:sales_history')
    return render(request, 'accounting/warehouse_issue_print.html', {
        'invoice': invoice,
        'slips': slips,
        'slip_count': len(slips),
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'doc_title_th': doc_title('warehouse_issue', 'th'),
        'doc_title_en': doc_title('warehouse_issue', 'en'),
        'accent_color': '#0f766e',
        'back_url': tenant_path(request, 'accounting:sales_history'),
        'today': date.today(),
    })


def receipt_print_view(request, receipt_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    receipt = get_object_or_404(
        Receipt.objects.select_related('invoice', 'customer').prefetch_related(
            'invoice__items__product',
            'invoice__deposit_applications__deposit',
            'allocations__invoice',
        ),
        pk=receipt_id,
        tenant=tenant,
    )
    is_copy = request.GET.get('copy') == '1'
    back_url = _sales_doc_print_back_url(request, tenant)
    deposit_applications = []
    deposit_total = Decimal('0.00')
    if receipt.invoice:
        deposit_applications = list(receipt.invoice.deposit_applications.select_related('deposit').order_by('adate', 'id'))
        deposit_total = sum((app.amount for app in deposit_applications), Decimal('0.00'))
    company_settings = get_company_setting_safe(tenant)
    withholding_tax = Decimal(str(receipt.withholding_tax or 0))
    other_fees = Decimal(str(receipt.other_fees or 0))
    # Fallback: ใบเสร็จเก่าที่ยังไม่ได้บันทึกค่าหัก — ใช้ค่าจากใบกำกับถ้ามี
    if receipt.invoice_id:
        if withholding_tax == 0 and receipt.invoice.withholding_tax:
            withholding_tax = Decimal(str(receipt.invoice.withholding_tax or 0))
        if other_fees == 0 and receipt.invoice.other_fees:
            other_fees = Decimal(str(receipt.invoice.other_fees or 0))
    net_received = (
        Decimal(str(receipt.amount or 0)) - withholding_tax - other_fees
    ).quantize(Decimal('0.01'))
    from .print_i18n import company_print_names, doc_title
    inv = receipt.invoice
    print_signature = bool(getattr(inv, 'print_signature', True)) if inv else True
    print_stamp = bool(getattr(inv, 'print_stamp', True)) if inv else True
    allocations = list(receipt.allocations.select_related('invoice').order_by('line_no', 'id'))
    is_combined = bool(receipt.is_combined) or len(allocations) > 1
    doc_key = 'combined_receipt' if is_combined else 'receipt'
    invoice_nos = ', '.join(
        a.invoice.inv_no for a in allocations if a.invoice_id
    ) if allocations else (receipt.invoice.inv_no if receipt.invoice_id else '-')
    return render(request, 'accounting/receipt_print.html', {
        'receipt': receipt,
        'thb': thb,
        'back_url': back_url,
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'doc_title_th': doc_title(doc_key, 'th'),
        'doc_title_en': doc_title(doc_key, 'en'),
        'accent_color': _print_accent_color('receipt', company_settings),
        'show_doc_signature': bool(
            company_settings and company_settings.signature_image and print_signature
        ),
        'show_doc_stamp': bool(
            company_settings and company_settings.stamp_image and print_stamp
        ),
        'is_copy': is_copy,
        'deposit_applications': deposit_applications,
        'deposit_total': deposit_total,
        'withholding_tax': withholding_tax,
        'other_fees': other_fees,
        'net_received': net_received,
        'allocations': allocations,
        'is_combined_receipt': is_combined,
        'invoice_nos': invoice_nos,
        'autoprint': request.GET.get('autoprint') == '1',
    })


def payment_print_view(request, payment_id):
    """ใบสำคัญจ่ายเงิน — แสดงรายการจ่ายหลังชำระเจ้าหนี้."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    payment = get_object_or_404(
        Payment.objects.select_related(
            'supplier', 'purchase', 'journal',
        ).prefetch_related(
            'purchase__items__product',
            'journal__lines__account',
        ),
        pk=payment_id,
        tenant=tenant,
    )
    purchase = payment.purchase
    booked_wht = Decimal(str(purchase.withholding_tax or 0)) if purchase else Decimal('0.00')
    cert_wht = Decimal('0.00')
    if purchase and withholding_tax_certificate_ready(tenant):
        cert = purchase.withholdingtaxcertificate_set.first()
        if cert:
            cert_wht = Decimal(str(cert.withheld_amount or 0))
    wht_amount = booked_wht if booked_wht > 0 else cert_wht

    payment_lines = []
    if purchase:
        kind_label = purchase.doc_kind_label
        desc = f'จ่ายชำระ {purchase.pur_no} ({kind_label})'
        if purchase.supplier_tax_invoice_no:
            desc += f' / ใบกำกับภาษี {purchase.supplier_tax_invoice_no}'
        supplier_name = payment.supplier.name if payment.supplier_id else ''
        if supplier_name:
            desc += f' — {supplier_name}'
        item_names = []
        for it in purchase.items.all()[:5]:
            name = (it.description or '').strip()
            if not name and it.product_id:
                name = it.product.name
            if name:
                item_names.append(name)
        if item_names:
            desc += ' · ' + ', '.join(item_names)
            if purchase.items.count() > 5:
                desc += ' …'
        payment_lines.append({'description': desc, 'amount': payment.amount})
    else:
        payment_lines.append({
            'description': payment.note or f'จ่ายชำระ {payment.pay_no}',
            'amount': payment.amount,
        })

    company_settings = get_company_setting_safe(tenant)
    back = (request.GET.get('back') or '').strip()
    if back == 'purchases':
        back_url = tenant_path(request, 'accounting:purchases')
    else:
        back_url = tenant_path(request, 'accounting:payments')

    proof_file = None
    proof_name = ''
    proof_ct = ''
    if payment.attachment:
        proof_file = payment.attachment
        proof_name = payment.attachment_name or Path(payment.attachment.name).name
        proof_ct = payment.attachment_content_type or ''
    elif purchase and purchase.payment_proof:
        proof_file = purchase.payment_proof
        proof_name = purchase.payment_proof_name or Path(purchase.payment_proof.name).name
        proof_ct = purchase.payment_proof_content_type or ''
    elif purchase and purchase.attachment:
        proof_file = purchase.attachment
        proof_name = purchase.attachment_name or Path(purchase.attachment.name).name
        proof_ct = purchase.attachment_content_type or ''
    has_attachment = bool(proof_file)
    wht_certificate = None
    if purchase and withholding_tax_certificate_ready(tenant):
        wht_certificate = WithholdingTaxCertificate.objects.filter(
            tenant=tenant, purchase=purchase,
        ).first()
    has_wht = bool(wht_certificate)

    # Optional extras — only when explicitly selected via query params
    has_option_params = ('attachment' in request.GET) or ('wht' in request.GET)
    include_attachment = request.GET.get('attachment') == '1'
    include_wht = request.GET.get('wht') == '1'
    attachment_pages = _file_attachment_print_pages(proof_file, proof_name, proof_ct) if include_attachment and proof_file else []
    wht_pages = _purchase_wht_print_pages(wht_certificate) if include_wht else []
    auto_print = request.GET.get('autoprint') == '1'

    method = (payment.method or '').strip()
    is_cash = method == 'เงินสด'
    is_transfer = method == 'โอนเงิน'
    is_cheque = method == 'เช็ค'
    supplier = payment.supplier
    payee_bank_type = ''
    if supplier and supplier.bank_account_type == 'saving':
        payee_bank_type = 'ออมทรัพย์'
    elif supplier and supplier.bank_account_type == 'current':
        payee_bank_type = 'กระแสรายวัน'

    return render(request, 'accounting/payment_print.html', {
        'payment': payment,
        'purchase': purchase,
        'wht_amount': wht_amount,
        'payment_lines': payment_lines,
        'company_settings': company_settings,
        'accent_color': _print_accent_color('payment', company_settings),
        'copy_labels': ['ต้นฉบับ', 'สำเนา'],
        'back_url': back_url,
        'back': back,
        'thb': thb,
        'has_attachment': has_attachment,
        'has_wht': has_wht,
        'include_attachment': include_attachment,
        'include_wht': include_wht,
        'attachment_pages': attachment_pages,
        'wht_pages': wht_pages,
        'attachment_included': bool(attachment_pages),
        'wht_included': bool(wht_pages),
        'wht_certificate': wht_certificate,
        'auto_print': auto_print,
        'has_option_params': has_option_params,
        'is_cash': is_cash,
        'is_transfer': is_transfer,
        'is_cheque': is_cheque,
        'payee_bank_name': (supplier.bank_name if supplier else '') or '',
        'payee_bank_account_name': (supplier.bank_account_name if supplier else '') or '',
        'payee_bank_account_number': (supplier.bank_account_number if supplier else '') or '',
        'payee_bank_account_type': payee_bank_type,
    })


def receipt_voucher_print_view(request, receipt_id):
    """ใบสำคัญรับเงิน — แสดงรายการรับหลังรับชำระลูกหนี้ (ครึ่ง A4)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    receipt = get_object_or_404(
        Receipt.objects.select_related(
            'customer', 'invoice', 'journal',
        ).prefetch_related(
            'invoice__items__product',
            'journal__lines__account',
        ),
        pk=receipt_id,
        tenant=tenant,
    )
    invoice = receipt.invoice
    wht_amount = Decimal(str(receipt.withholding_tax or 0))
    other_fees = Decimal(str(receipt.other_fees or 0))
    if invoice:
        if wht_amount == 0 and invoice.withholding_tax:
            wht_amount = Decimal(str(invoice.withholding_tax or 0))
        if other_fees == 0 and invoice.other_fees:
            other_fees = Decimal(str(invoice.other_fees or 0))
    net_received = (
        Decimal(str(receipt.amount or 0)) - wht_amount - other_fees
    ).quantize(Decimal('0.01'))

    receipt_lines = []
    if invoice:
        desc = f'รับชำระ {invoice.inv_no}'
        customer_name = receipt.customer.name if receipt.customer_id else ''
        if customer_name:
            desc += f' — {customer_name}'
        if invoice.project_name:
            desc += f' · {invoice.project_name}'
        item_names = []
        for it in invoice.items.all()[:5]:
            name = (it.description or '').strip()
            if not name and it.product_id:
                name = it.product.name
            if name:
                item_names.append(name)
        if item_names:
            desc += ' · ' + ', '.join(item_names)
            if invoice.items.count() > 5:
                desc += ' …'
        receipt_lines.append({'description': desc, 'amount': receipt.amount})
    else:
        receipt_lines.append({
            'description': receipt.note or f'รับชำระ {receipt.rec_no}',
            'amount': receipt.amount,
        })

    receive_account_label = ''
    cash_code = _cash_account_code_from_receipt_journal(receipt)
    if cash_code:
        acct = Account.objects.filter(tenant=tenant, code=cash_code).first()
        if acct:
            receive_account_label = f'{acct.code} {acct.name}'.strip()

    company_settings = get_company_setting_safe(tenant)
    back = (request.GET.get('back') or '').strip()
    if back == 'sales_history':
        back_url = tenant_path(request, 'accounting:sales_history')
    elif back == 'edit_receipt':
        back_url = tenant_path(request, 'accounting:edit_receipt', receipt_id=receipt.id)
    else:
        back_url = tenant_path(request, 'accounting:payments')

    method = (receipt.method or '').strip()
    is_cash = method == 'เงินสด'
    is_transfer = method == 'โอนเงิน'
    is_cheque = method == 'เช็ค'
    auto_print = request.GET.get('autoprint') == '1'

    from .print_i18n import company_print_names, doc_title
    return render(request, 'accounting/receipt_voucher_print.html', {
        'receipt': receipt,
        'invoice': invoice,
        'wht_amount': wht_amount,
        'other_fees': other_fees,
        'net_received': net_received,
        'receipt_lines': receipt_lines,
        'receive_account_label': receive_account_label,
        'company_settings': company_settings,
        'company_print': company_print_names(company_settings),
        'accent_color': _print_accent_color('receipt_voucher', company_settings),
        'doc_title_th': doc_title('receipt_voucher', 'th'),
        'doc_title_en': doc_title('receipt_voucher', 'en'),
        'show_doc_signature': bool(
            company_settings and company_settings.signature_image
        ),
        'show_doc_stamp': bool(
            company_settings and company_settings.stamp_image
        ),
        'copy_labels': ['ต้นฉบับ', 'สำเนา'],
        'back_url': back_url,
        'back': back,
        'thb': thb,
        'autoprint': auto_print,
        'is_cash': is_cash,
        'is_transfer': is_transfer,
        'is_cheque': is_cheque,
    })


def payroll_slip_print_view(request, payment_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    payment = get_object_or_404(
        PayrollPayment.objects.select_related('employee', 'period'),
        pk=payment_id,
        tenant=tenant,
    )
    company_settings = get_company_setting_safe(tenant)
    ssf_rate = get_tenant_social_security_rate(tenant)
    ssf_max = get_tenant_social_security_max(tenant)
    saved_ssf = payment.social_security_deduction or Decimal('0.00')
    ssf_amount = saved_ssf if saved_ssf > 0 else calc_employee_social_security(payment.employee, payment.amount, tenant)
    wht_amount = payment.withholding_tax or Decimal('0.00')
    net_pay = (payment.amount - wht_amount - ssf_amount).quantize(Decimal('0.01'))
    return render(request, 'accounting/payroll_slip_print.html', {
        'payment': payment,
        'company_settings': company_settings,
        'social_security_rate': ssf_rate,
        'social_security_max': ssf_max,
        'ssf_amount': ssf_amount,
        'wht_amount': wht_amount,
        'net_pay': net_pay,
        'thb': thb,
    })


@transaction.atomic
def sales_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    customer_form = CustomerForm()
    product_form = ProductForm(prefix='product')
    sales_preview = None
    open_product_modal = False
    open_customer_modal = False
    action = request.POST.get('action') if request.method == 'POST' else ''
    if request.method == 'POST' and action == 'create_customer':
        customer_form = CustomerForm(request.POST)
        if customer_form.is_valid():
            customer = customer_form.save(commit=False)
            customer.tenant = tenant
            customer.code = _next_contact_code(Customer, tenant, 'C')
            customer.save()
            messages.success(request, 'เพิ่มลูกค้าแล้ว')
            return tenant_redirect(request, 'accounting:sales')
        open_customer_modal = True
    if request.method == 'POST' and action == 'create_product':
        product_form = ProductForm(request.POST, request.FILES or None, prefix='product')
        if product_form.is_valid():
            product = product_form.save(commit=False)
            product.tenant = tenant
            product.save()
            messages.success(request, 'เพิ่มสินค้าแล้ว')
            return tenant_redirect(request, 'accounting:sales')
        open_product_modal = True
    if request.method == 'POST' and request.POST.get('action') == 'create_sale_preview':
        try:
            sales_preview = build_sales_preview(request.POST, tenant)
        except ValueError as exc:
            messages.error(request, str(exc))
    if request.method == 'POST' and request.POST.get('action') == 'create_sale_confirm':
        try:
            invoice, receipt = create_sales_invoice(request)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            if invoice is None:
                return tenant_redirect(request, 'accounting:sales')
            if receipt:
                messages.success(request, f'บันทึกรายการขาย {invoice.inv_no} และสร้างใบเสร็จ {receipt.rec_no} สำเร็จ')
            else:
                messages.success(request, f'บันทึกรายการขาย {invoice.inv_no} สำเร็จ')
            return tenant_redirect(request, 'accounting:sales')
    from .cost_accounting import get_open_job_orders
    from .warehouse_stock import list_active_warehouses
    from .currency_fx import list_currencies_for_forms

    base_currency, fx_currencies = list_currencies_for_forms(tenant)

    products = list(Product.objects.filter(tenant=tenant, is_active=True).order_by('code'))
    warehouses = list(list_active_warehouses(tenant))
    warehouse_meta = [
        {
            'id': str(wh.id),
            'code': wh.code,
            'name': wh.name,
            'is_default': bool(wh.is_default),
            'label': f'{wh.code} — {wh.name}' + (' (หลัก)' if wh.is_default else ''),
        }
        for wh in warehouses
    ]
    product_ids = [p.id for p in products]
    stock_by_product = {str(pid): {} for pid in product_ids}
    if product_ids:
        for bal in StockBalance.objects.filter(tenant=tenant, product_id__in=product_ids).select_related('warehouse'):
            stock_by_product.setdefault(str(bal.product_id), {})[str(bal.warehouse_id)] = str(bal.qty)
    context = {
        'section': 'sales',
        'customer_form': customer_form,
        'product_form': product_form,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': products,
        'warehouses': warehouses,
        'warehouse_meta_json': json.dumps(warehouse_meta, ensure_ascii=False),
        'product_stock_by_warehouse_json': json.dumps(stock_by_product, ensure_ascii=False),
        'sales_preview': sales_preview,
        'line_count': range(3),
        'thb': thb,
        'today': date.today(),
        'open_job_orders': get_open_job_orders(tenant),
        'sales_form_account_fields': _sales_form_account_fields(tenant),
        'open_product_modal': open_product_modal,
        'open_customer_modal': open_customer_modal,
        'product_units': ensure_tenant_product_units(tenant),
        'employees': Employee.objects.filter(tenant=tenant, is_active=True).order_by('emp_no', 'name'),
        'currencies': fx_currencies,
        'base_currency': base_currency,
    }
    return render(request, 'accounting/sales.html', context)


def _online_contact_redirect(request, tenant):
    """Fresh Market has a dedicated contact page; Editorial uses the home anchor."""
    setting = get_ecommerce_setting_safe(tenant)
    if getattr(setting, 'storefront_style', '') == 'fresh_market':
        return tenant_redirect(request, 'accounting:online_contact_page')
    return redirect(tenant_path(request, 'accounting:online_products') + '#contact')


def online_contact_submit_view(request):
    """Public E-Shop contact form → save + email tenant admins."""
    if request.method != 'POST':
        return tenant_redirect(request, 'accounting:online_products')
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    # Honeypot — obscure name so browsers do not autofill (do not use "website"/"company")
    if (request.POST.get('hp_leave_blank') or '').strip():
        messages.success(request, 'ส่งข้อความเรียบร้อยแล้ว ขอบคุณที่ติดต่อเรา')
        return _online_contact_redirect(request, tenant)

    name = (request.POST.get('name') or '').strip()[:120]
    email = (request.POST.get('email') or '').strip()[:254]
    phone = (request.POST.get('phone') or '').strip()[:40]
    subject = (request.POST.get('subject') or '').strip()[:200]
    message = (request.POST.get('message') or '').strip()[:4000]

    errors = []
    if not name:
        errors.append('กรุณาระบุชื่อ')
    if not email or '@' not in email:
        errors.append('กรุณาระบุอีเมลที่ถูกต้อง')
    if not message or len(message) < 5:
        errors.append('กรุณาระบุข้อความอย่างน้อย 5 ตัวอักษร')

    if errors:
        for err in errors:
            messages.error(request, err)
        return _online_contact_redirect(request, tenant)

    from .mail_notify import save_ecommerce_contact_message
    save_ecommerce_contact_message(
        tenant=tenant,
        name=name,
        email=email,
        phone=phone,
        subject=subject or 'ข้อความจากหน้าร้าน',
        message=message,
    )
    messages.success(
        request,
        'ส่งข้อความเรียบร้อยแล้ว — ทีมงานได้รับข้อความในระบบแล้วและจะติดต่อกลับ',
    )
    return _online_contact_redirect(request, tenant)


def online_about_view(request):
    """Standalone About page (Fresh Market style only)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    setting = get_ecommerce_setting_safe(tenant)
    if getattr(setting, 'storefront_style', '') != 'fresh_market':
        return redirect(tenant_path(request, 'accounting:online_products') + '#about')
    lang = _storefront_lang(request)
    services = []
    if setting and hasattr(setting, 'get_services'):
        services = setting.get_services(lang)
    flags = _online_feature_flags()
    product_count = _online_products_queryset(tenant).count()
    category_count = 0
    if flags['has_ecommerce_category']:
        category_count = EcommerceProductCategory.objects.filter(
            tenant=tenant, is_active=True,
        ).count()
    return render(request, 'accounting/online_about_fresh.html', _online_storefront_context(
        request,
        tenant,
        section='online_products',
        services=services,
        product_count=product_count,
        category_count=category_count,
    ))


def online_contact_page_view(request):
    """Standalone Contact page (Fresh Market style only)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    setting = get_ecommerce_setting_safe(tenant)
    if getattr(setting, 'storefront_style', '') != 'fresh_market':
        return redirect(tenant_path(request, 'accounting:online_products') + '#contact')
    return render(request, 'accounting/online_contact_fresh.html', _online_storefront_context(
        request,
        tenant,
        section='online_products',
    ))


def _image_url_or_blank(image):
    try:
        return image.url if image else ''
    except Exception:
        return ''


def _fresh_carousel_slides(setting, lang='th'):
    """Fresh Market carousel slides from its dedicated slide fields.

    Falls back to a single branded slide so the carousel is never an empty box.
    """
    slides = []
    if setting and hasattr(setting, 'get_carousel_slides'):
        for slide in setting.get_carousel_slides(lang):
            slides.append({
                'image_url': slide['image_url'],
                'title': slide['title'],
                'subtitle': slide['subtitle'],
                'cta_label': '',
            })
    if slides:
        slides[0]['cta_label'] = getattr(setting, 'display_hero_cta', '') or ''
        return slides
    return [{
        'image_url': '',
        'title': (
            getattr(setting, 'display_store_name', '')
            or getattr(setting, 'store_name', '')
            or 'E-Shop'
        ),
        'subtitle': getattr(setting, 'display_announcement', '') or '',
        'cta_label': getattr(setting, 'display_hero_cta', '') or '',
    }]


def _fresh_shop_categories(product_sections, category_banners):
    """Category cards, pairing each linked section with its banner image when available."""
    banner_images = {}
    for banner in category_banners:
        title = (banner.get('title') or '').strip().lower()
        image_url = _image_url_or_blank(banner.get('image'))
        if title and image_url:
            banner_images.setdefault(title, image_url)

    cards = []
    for section in product_sections:
        if not section.get('page_url'):
            continue
        title = (section.get('title') or '').strip()
        cards.append({
            'title': title or 'Shop',
            'eyebrow': section.get('eyebrow') or '',
            'url': section['page_url'],
            'image_url': banner_images.get(title.lower(), ''),
        })
    return cards


def online_products_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    flags = _online_feature_flags()
    order_fields = []
    if flags['has_online_sort_order']:
        order_fields.append('online_sort_order')
    order_fields.append('-id')
    products = list(_online_products_queryset(tenant, include_gallery=True).order_by(*order_fields))
    has_promo_price = flags['has_promo_price']
    ecommerce_setting = get_ecommerce_setting_safe(tenant)
    lang = _storefront_lang(request)
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    for product in products:
        base_unit_price = _online_product_unit_price(product)
        product.online_display_price = _online_price_breakdown(base_unit_price, Decimal('1'), vat_rate, vat_mode)['unit_total']
        product.normal_display_price = _online_price_breakdown(Decimal(product.price or Decimal('0.00')), Decimal('1'), vat_rate, vat_mode)['unit_total']
        product.has_promo_price = has_promo_price
        ordered = _online_product_images(product)
        product.primary_image = ordered[0]['image'] if ordered else None
        _annotate_storefront_product(request, product)

    product_sections = []
    if flags['has_ecommerce_category']:
        categories = _ensure_default_ecommerce_categories(tenant, ecommerce_setting)
        by_cat = {}
        uncategorized = []
        for product in products:
            cat_id = getattr(product, 'ecommerce_category_id', None)
            if cat_id:
                by_cat.setdefault(cat_id, []).append(product)
            else:
                uncategorized.append(product)
        for category in categories:
            product_sections.append({
                'id': category.id,
                'eyebrow': category.localized('eyebrow', lang),
                'title': category.localized('name', lang) or category.name,
                'products': by_cat.get(category.id, []),
                'page_url': tenant_path(request, 'accounting:online_category', category.id),
                'is_software': category.is_software,
            })
        if uncategorized:
            product_sections.append({
                'id': 0,
                'eyebrow': (ecommerce_setting.localized('featured_eyebrow', lang) if ecommerce_setting else '') or 'Shop',
                'title': (ecommerce_setting.localized('featured_title', lang) if ecommerce_setting else '') or 'All Products',
                'products': uncategorized,
                'page_url': '',
                'is_software': False,
            })
        if any(section['products'] for section in product_sections):
            product_sections = [s for s in product_sections if s['products']]
    if not product_sections:
        product_sections = [{
            'id': 0,
            'eyebrow': (ecommerce_setting.localized('featured_eyebrow', lang) if ecommerce_setting else '') or 'Les Archives',
            'title': (ecommerce_setting.localized('featured_title', lang) if ecommerce_setting else '') or 'Featured',
            'products': products,
            'page_url': '',
            'is_software': False,
        }]

    featured_products = products

    hero_image_url = ''
    if ecommerce_setting and getattr(ecommerce_setting, 'hero_image', None):
        try:
            if ecommerce_setting.hero_image:
                hero_image_url = ecommerce_setting.hero_image.url
        except Exception:
            hero_image_url = ''
    if not hero_image_url:
        for product in products:
            if product.image:
                hero_image_url = product.image.url
                break

    category_banners = []
    if ecommerce_setting and hasattr(ecommerce_setting, 'get_category_banners'):
        category_banners = ecommerce_setting.get_category_banners(lang)

    world_image_url = ''
    if ecommerce_setting and getattr(ecommerce_setting, 'world_image', None):
        try:
            if ecommerce_setting.world_image:
                world_image_url = ecommerce_setting.world_image.url
        except Exception:
            world_image_url = ''

    services = []
    if ecommerce_setting and hasattr(ecommerce_setting, 'get_services'):
        services = ecommerce_setting.get_services(lang)

    style = getattr(ecommerce_setting, 'storefront_style', 'editorial') or 'editorial'
    template_name = {
        'fresh_market': 'accounting/online_products_fresh.html',
        'software': 'accounting/online_products_software.html',
    }.get(style, 'accounting/online_products.html')
    carousel_slides = []
    shop_categories = []
    carousel_interval = 3000
    if style == 'fresh_market':
        carousel_slides = _fresh_carousel_slides(ecommerce_setting, lang)
        shop_categories = _fresh_shop_categories(product_sections, category_banners)
        carousel_interval = getattr(ecommerce_setting, 'carousel_interval_ms', 3000) or 3000

    storefront_blocks = []
    if style == 'software':
        try:
            from .storefront_builder import get_storefront_blocks, seed_software_home_blocks
            from .models import StorefrontBlock
            if not StorefrontBlock.objects.filter(
                tenant=tenant, storefront_style='software', page_key='home',
            ).exists():
                seed_software_home_blocks(tenant, ecommerce_setting)
            storefront_blocks = get_storefront_blocks(
                tenant, style='software', page_key='home', lang=lang, visible_only=True,
            )
        except Exception:
            storefront_blocks = []

    return render(request, template_name, _online_storefront_context(
        request,
        tenant,
        section='online_products',
        products=products,
        featured_products=featured_products,
        product_sections=product_sections,
        hero_image_url=hero_image_url,
        category_banners=category_banners,
        world_image_url=world_image_url,
        services=services,
        carousel_slides=carousel_slides,
        carousel_interval=carousel_interval,
        shop_categories=shop_categories,
        storefront_blocks=storefront_blocks,
        has_promo_price=has_promo_price,
        ecommerce_vat_mode=vat_mode,
        ecommerce_vat_rate_percent=(vat_rate * Decimal('100')).quantize(Decimal('0.01')),
    ))


def online_category_view(request, category_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    flags = _online_feature_flags()
    if not flags['has_ecommerce_category']:
        return tenant_redirect(request, 'accounting:online_products')
    category = get_object_or_404(
        EcommerceProductCategory, pk=category_id, tenant=tenant, is_active=True,
    )
    order_fields = []
    if flags['has_online_sort_order']:
        order_fields.append('online_sort_order')
    order_fields.append('id')
    products = list(
        _online_products_queryset(tenant, include_gallery=True)
        .filter(ecommerce_category=category)
        .order_by(*order_fields)
    )
    has_promo_price = flags['has_promo_price']
    ecommerce_setting = get_ecommerce_setting_safe(tenant)
    lang = _storefront_lang(request)
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    for product in products:
        base_unit_price = _online_product_unit_price(product)
        product.online_display_price = _online_price_breakdown(base_unit_price, Decimal('1'), vat_rate, vat_mode)['unit_total']
        product.normal_display_price = _online_price_breakdown(
            Decimal(product.price or Decimal('0.00')), Decimal('1'), vat_rate, vat_mode,
        )['unit_total']
        product.has_promo_price = has_promo_price
        ordered = _online_product_images(product)
        product.primary_image = ordered[0]['image'] if ordered else None
        _annotate_storefront_product(request, product)

    return render(request, 'accounting/online_category.html', _online_storefront_context(
        request,
        tenant,
        section='online_category',
        category=category,
        category_title=category.localized('name', lang) or category.name,
        category_eyebrow=category.localized('eyebrow', lang),
        products=products,
        has_promo_price=has_promo_price,
        ecommerce_vat_mode=vat_mode,
        ecommerce_vat_rate_percent=(vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        ecommerce_setting=ecommerce_setting,
    ))


def online_product_detail_view(request, product_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product = get_object_or_404(_online_products_queryset(tenant, include_gallery=True), pk=product_id)
    has_promo_price = _online_feature_flags()['has_promo_price']
    has_specs = _online_feature_flags()['has_specs']
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    unit_breakdown = _online_price_breakdown(_online_product_unit_price(product), Decimal('1'), vat_rate, vat_mode)
    product.online_display_price = unit_breakdown['unit_total']
    product.normal_display_price = _online_price_breakdown(Decimal(product.price or Decimal('0.00')), Decimal('1'), vat_rate, vat_mode)['unit_total']
    _annotate_storefront_product(request, product)
    return render(request, 'accounting/online_product_detail.html', _online_storefront_context(
        request,
        tenant,
        section='online_products',
        product=product,
        images=_online_product_image_files(product),
        has_promo_price=has_promo_price,
        product_specs=product.display_specs if has_specs else '',
        product_unit_ex_vat=unit_breakdown['unit_ex_vat'],
        product_unit_vat=unit_breakdown['unit_vat'],
        ecommerce_vat_mode=vat_mode,
        ecommerce_vat_rate_percent=(vat_rate * Decimal('100')).quantize(Decimal('0.01')),
    ))


def online_add_to_cart_view(request):
    if request.method != 'POST':
        return redirect('home')
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    product = get_object_or_404(_online_products_queryset(tenant), pk=request.POST.get('product_id'))
    qty = Decimal(request.POST.get('qty', '1') or '1')
    if qty <= 0:
        qty = Decimal('1')
    cart = _load_online_cart(request)
    current = Decimal(str(cart.get(str(product.id), '0') or '0'))
    cart[str(product.id)] = str((current + qty).quantize(Decimal('0.01')))
    _save_online_cart(request, cart)
    _localize_product(product, _storefront_lang(request))
    messages.success(request, f'เพิ่ม {product.display_name} ลงตะกร้าแล้ว')
    return tenant_redirect(request, 'accounting:online_cart')


def online_cart_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        cart = _load_online_cart(request)
        if action == 'update':
            remove_pid = (request.POST.get('remove_pid') or '').strip()
            if remove_pid and remove_pid in cart:
                del cart[remove_pid]
            for key, value in request.POST.items():
                if not key.startswith('qty_'):
                    continue
                pid = key.replace('qty_', '')
                if remove_pid and pid == remove_pid:
                    continue
                try:
                    qty = Decimal(value or '0')
                except Exception:
                    qty = Decimal('0')
                if qty > 0:
                    cart[pid] = str(qty.quantize(Decimal('0.01')))
                elif pid in cart:
                    del cart[pid]
            _save_online_cart(request, cart)
            messages.success(request, 'อัปเดตตะกร้าเรียบร้อย')
        elif action == 'clear':
            _clear_online_cart(request)
            messages.success(request, 'ล้างตะกร้าแล้ว')
        return tenant_redirect(request, 'accounting:online_cart')
    cart_rows, total = _build_cart_rows(tenant, _load_online_cart(request), request=request)
    subtotal_ex_vat = sum((row.get('line_ex_vat', Decimal('0.00')) for row in cart_rows), Decimal('0.00')).quantize(Decimal('0.01'))
    total_vat = sum((row.get('line_vat', Decimal('0.00')) for row in cart_rows), Decimal('0.00')).quantize(Decimal('0.01'))
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    return render(request, 'accounting/online_cart.html', _online_storefront_context(
        request,
        tenant,
        section='online_products',
        rows=cart_rows,
        total=total,
        subtotal_ex_vat=subtotal_ex_vat,
        total_vat=total_vat,
        ecommerce_vat_mode=vat_mode,
        ecommerce_vat_rate_percent=(vat_rate * Decimal('100')).quantize(Decimal('0.01')),
    ))


@transaction.atomic
def online_checkout_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    cart_rows, total = _build_cart_rows(tenant, _load_online_cart(request), request=request)
    subtotal_ex_vat = sum((row.get('line_ex_vat', Decimal('0.00')) for row in cart_rows), Decimal('0.00')).quantize(Decimal('0.01'))
    total_vat = sum((row.get('line_vat', Decimal('0.00')) for row in cart_rows), Decimal('0.00')).quantize(Decimal('0.01'))
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    if not cart_rows:
        messages.warning(request, 'ยังไม่มีสินค้าในตะกร้า')
        return tenant_redirect(request, 'accounting:online_products')
    if request.method == 'POST':
        customer_name = (request.POST.get('customer_name') or '').strip()
        customer_email = (request.POST.get('customer_email') or '').strip()
        customer_tax_id = (request.POST.get('customer_tax_id') or '').strip()
        customer_phone = (request.POST.get('customer_phone') or '').strip()
        customer_address = (request.POST.get('customer_address') or '').strip()
        note = (request.POST.get('note') or '').strip()
        if not customer_name:
            messages.error(request, 'กรุณาระบุชื่อ-นามสกุล')
            return tenant_redirect(request, 'accounting:online_checkout')
        if not customer_email:
            messages.error(request, 'กรุณาระบุอีเมล')
            return tenant_redirect(request, 'accounting:online_checkout')
        if not customer_phone:
            messages.error(request, 'กรุณาระบุเบอร์โทรศัพท์')
            return tenant_redirect(request, 'accounting:online_checkout')
        if not customer_address:
            messages.error(request, 'กรุณาระบุที่อยู่จัดส่ง')
            return tenant_redirect(request, 'accounting:online_checkout')
        from .consent import PURPOSE_CHECKOUT, PRIVACY_VERSION, record_consent, request_accepted
        if not request_accepted(request, 'accepted_privacy', 'consent_privacy'):
            messages.error(request, 'กรุณายอมรับประกาศความเป็นส่วนตัวก่อนยืนยันคำสั่งซื้อ')
            return tenant_redirect(request, 'accounting:online_checkout')
        order = OnlineOrder.objects.create(
            tenant=tenant,
            order_no=next_no('ONL', OnlineOrder, 'order_no', tenant),
            customer_name=customer_name,
            customer_email=customer_email,
            customer_tax_id=customer_tax_id,
            customer_phone=customer_phone,
            customer_address=customer_address,
            note=note,
            subtotal=total,
            total=total,
            status=OnlineOrder.STATUS_PENDING,
        )
        for row in cart_rows:
            product = row['product']
            OnlineOrderItem.objects.create(
                order=order,
                product=product,
                product_code=product.code,
                product_name=getattr(product, 'display_name', None) or product.name,
                unit=product.unit,
                qty=row['qty'],
                normal_price=row['normal_price'],
                promo_price=row['promo_price'],
                unit_price=row['unit_price'],
                amount=row['amount'],
            )
        record_consent(
            request,
            purpose=PURPOSE_CHECKOUT,
            granted=True,
            tenant=tenant,
            subject_name=customer_name,
            subject_email=customer_email,
            subject_phone=customer_phone,
            privacy_version=PRIVACY_VERSION,
            evidence='checkbox_checkout_privacy',
            related_object_type='online_order',
            related_object_id=str(order.pk),
            extra={'order_no': order.order_no},
        )
        _clear_online_cart(request)
        return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
    return render(request, 'accounting/online_checkout.html', _online_storefront_context(
        request,
        tenant,
        section='online_products',
        rows=cart_rows,
        total=total,
        subtotal_ex_vat=subtotal_ex_vat,
        total_vat=total_vat,
        ecommerce_vat_mode=vat_mode,
        ecommerce_vat_rate_percent=(vat_rate * Decimal('100')).quantize(Decimal('0.01')),
    ))


def _online_order_amount_breakdown(order, tenant):
    """Split online order total into revenue (ex VAT) and output VAT."""
    vat_mode = _get_ecommerce_vat_mode(tenant)
    vat_rate = _get_ecommerce_vat_rate(tenant)
    payment_total = Decimal(order.total or Decimal('0.00')).quantize(Decimal('0.01'))
    subtotal_ex_vat = Decimal('0.00')
    payment_vat = Decimal('0.00')
    for order_item in order.items.all():
        bd = _online_price_breakdown(order_item.unit_price, order_item.qty, vat_rate, vat_mode)
        subtotal_ex_vat += bd['line_ex_vat']
        payment_vat += bd['line_vat']
    subtotal_ex_vat = subtotal_ex_vat.quantize(Decimal('0.01'))
    payment_vat = payment_vat.quantize(Decimal('0.01'))
    # Keep cash = order.total; absorb rounding into revenue so journal balances.
    if (subtotal_ex_vat + payment_vat) != payment_total:
        subtotal_ex_vat = (payment_total - payment_vat).quantize(Decimal('0.01'))
    return {
        'vat_mode': vat_mode,
        'vat_rate': vat_rate,
        'vat_rate_percent': (vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        'payment_subtotal_ex_vat': subtotal_ex_vat,
        'payment_vat': payment_vat,
        'payment_total': payment_total,
    }


def _online_sale_account_fields(tenant, *, include_vat=False, include_cogs=False):
    fields = [
        account_field(
            tenant,
            'journal_debit_account',
            'รับเงิน / ธนาคาร (เดบิต)',
            ['asset'],
            lambda t: _resolve_cash_account('โอนเงิน', t),
            'debit',
        ),
        account_field(
            tenant,
            'journal_revenue_account',
            'รายได้ (เครดิต)',
            ['revenue'],
            _resolve_revenue_account,
            'revenue',
        ),
    ]
    if include_vat:
        fields.append(
            account_field(
                tenant,
                'journal_vat_output_account',
                'ภาษีขาย (เครดิต)',
                ['liability'],
                _resolve_vat_output_account,
                'vat',
            )
        )
    if include_cogs:
        fields.extend([
            account_field(
                tenant,
                'journal_cogs_account',
                'ต้นทุนขาย (เดบิต)',
                ['cogs'],
                _resolve_cogs_account,
                'cogs',
                required=False,
            ),
            account_field(
                tenant,
                'journal_inventory_cogs_account',
                'สินค้าคงเหลือ — COGS (เครดิต)',
                ['asset'],
                _resolve_inventory_account,
                'cogs_inv',
                required=False,
            ),
        ])
    return fields


def _pick_online_sale_accounts(tenant, post_data, *, include_vat=False, include_cogs=False):
    cash_code = pick_account_code(
        tenant,
        'journal_debit_account',
        post_data,
        lambda t: _resolve_cash_account('โอนเงิน', t),
        ['asset'],
    )
    revenue_code = pick_account_code(
        tenant, 'journal_revenue_account', post_data, _resolve_revenue_account, ['revenue'],
    )
    if not cash_code or not revenue_code:
        raise ValueError('กรุณาเลือกบัญชีรับเงิน และบัญชีรายได้')
    vat_code = None
    if include_vat:
        vat_code = pick_account_code(
            tenant, 'journal_vat_output_account', post_data, _resolve_vat_output_account, ['liability'],
        )
        if not vat_code:
            raise ValueError('กรุณาเลือกบัญชีภาษีขาย')
    cogs_code = None
    inventory_code = None
    if include_cogs:
        cogs_code = pick_account_code(
            tenant, 'journal_cogs_account', post_data, _resolve_cogs_account, ['cogs'],
        )
        inventory_code = pick_account_code(
            tenant, 'journal_inventory_cogs_account', post_data, _resolve_inventory_account, ['asset'],
        )
        if not cogs_code or not inventory_code:
            raise ValueError('กรุณาเลือกบัญชีต้นทุนขาย และสินค้าคงเหลือ')
    return {
        'cash_code': cash_code,
        'revenue_code': revenue_code,
        'vat_code': vat_code,
        'cogs_code': cogs_code,
        'inventory_code': inventory_code,
    }


def _build_online_sale_journal_lines(order, amounts, accounts, stock_total_cost):
    lines = [
        (accounts['cash_code'], 'รับชำระออนไลน์', amounts['payment_total'], Decimal('0.00')),
        (accounts['revenue_code'], f'รายได้ {order.order_no}', Decimal('0.00'), amounts['payment_subtotal_ex_vat']),
    ]
    if amounts['payment_vat'] > 0 and accounts.get('vat_code'):
        lines.append(
            (accounts['vat_code'], f'VAT {order.order_no}', Decimal('0.00'), amounts['payment_vat'])
        )
    if stock_total_cost > 0 and accounts.get('cogs_code') and accounts.get('inventory_code'):
        lines.extend([
            (accounts['cogs_code'], f'ต้นทุน {order.order_no}', stock_total_cost, Decimal('0.00')),
            (accounts['inventory_code'], f'ตัดสต็อก {order.order_no}', Decimal('0.00'), stock_total_cost),
        ])
    return lines


def _online_order_stock_preview(order):
    stock_total_cost = Decimal('0.00')
    item_rows = []
    stock_rows = []
    for order_item in order.items.all():
        item_rows.append({
            'product_code': order_item.product_code,
            'product_name': order_item.product_name,
            'qty': order_item.qty,
            'unit': order_item.unit,
            'unit_price': order_item.unit_price,
            'amount': order_item.amount,
        })
        product = order_item.product
        if product and product.product_type == 'product':
            qty_value = Decimal(order_item.qty or 0)
            before_qty = product.qty or Decimal('0.00')
            stock_rows.append({
                'product': product,
                'qty': qty_value,
                'before_qty': before_qty,
                'after_qty': before_qty - qty_value,
            })
            stock_total_cost += (
                qty_value * Decimal(product.cost or Decimal('0.00'))
            ).quantize(Decimal('0.01'))
    return item_rows, stock_rows, stock_total_cost


def _journal_lines_for_display(tenant, lines_raw):
    journal_lines = []
    for code, desc, dr, cr in lines_raw:
        acc = Account.objects.filter(tenant=tenant, code=code).first()
        journal_lines.append({
            'account_code': code,
            'account_name': acc.name if acc else code,
            'description': desc,
            'debit': dr,
            'credit': cr,
        })
    return journal_lines


@transaction.atomic
def _post_approved_online_order(order, tenant, user, post_data=None):
    """Create invoice, receipt, journal, and stock moves for an approved online order."""
    if order.status == OnlineOrder.STATUS_CANCELLED:
        raise ValueError('ออเดอร์นี้ถูกยกเลิกแล้ว ไม่สามารถอนุมัติได้')
    if order.status == OnlineOrder.STATUS_APPROVED and order.approved_invoice_id:
        return order.approved_invoice
    amounts = _online_order_amount_breakdown(order, tenant)
    _item_rows, _stock_rows, stock_total_cost = _online_order_stock_preview(order)
    include_vat = amounts['payment_vat'] > 0
    include_cogs = stock_total_cost > 0
    accounts = _pick_online_sale_accounts(
        tenant, post_data, include_vat=include_vat, include_cogs=include_cogs,
    )
    customer_code = f'ONL-{Customer.objects.filter(tenant=tenant).count() + 1:04d}'
    customer = Customer.objects.create(
        tenant=tenant,
        code=customer_code,
        name=order.customer_name[:255] or 'Online Customer',
        phone=order.customer_phone,
        address=order.customer_address,
    )
    today = date.today()
    invoice = Invoice.objects.create(
        tenant=tenant,
        inv_no=next_no('INV', Invoice, 'inv_no', tenant),
        delivery_note_no=next_no('DN', Invoice, 'delivery_note_no', tenant),
        idate=today,
        due_date=today,
        customer=customer,
        subtotal=amounts['payment_subtotal_ex_vat'],
        discount=Decimal('0.00'),
        vat=amounts['payment_vat'],
        total=amounts['payment_total'],
        status='paid',
        note=f'Online order {order.order_no}',
    )
    for order_item in order.items.all():
        InvoiceItem.objects.create(
            invoice=invoice,
            product=order_item.product,
            description=order_item.product_name,
            unit=order_item.unit or (order_item.product.unit if order_item.product_id else ''),
            qty=order_item.qty,
            price=order_item.unit_price,
            amount=order_item.amount,
            line_no='',
        )
        if order_item.product.product_type == 'product':
            _stock_out(
                tenant,
                order_item.product,
                order_item.qty,
                today,
                cost=order_item.product.cost or Decimal('0.00'),
                ref_type='online_sale',
                ref_id=order.order_no,
                note=f'Online sale {order.order_no}',
                allow_negative=True,
            )
    receipt = Receipt.objects.create(
        tenant=tenant,
        rec_no=next_no('REC', Receipt, 'rec_no', tenant),
        rdate=today,
        invoice=invoice,
        customer=customer,
        amount=amounts['payment_total'],
        method='โอนเงิน',
        note=f'รับชำระออนไลน์ {order.order_no}',
    )
    journal_lines = _build_online_sale_journal_lines(order, amounts, accounts, stock_total_cost)
    journal = post_journal(
        today,
        f'ขายออนไลน์ {order.order_no}',
        journal_lines,
        'online_sale',
        order.order_no,
        tenant=tenant,
    )
    if order.payment_slip:
        _attach_online_payment_slip_to_journal(journal, order)
    invoice.journal = journal
    invoice.save(update_fields=['journal'])
    receipt.journal = journal
    receipt.save(update_fields=['journal'])
    order.status = OnlineOrder.STATUS_APPROVED
    order.approved_at = timezone.now()
    order.approved_by = user if user and user.is_authenticated else None
    order.approved_invoice = invoice
    order.save(update_fields=['status', 'approved_at', 'approved_by', 'approved_invoice'])
    try:
        from .audit_trail import snapshot_invoice, snapshot_receipt
        log_document_tax_audit(
            tenant=tenant,
            user=user,
            action='invoice.create',
            obj=invoice,
            object_type='Invoice',
            after_data=snapshot_invoice(invoice),
            summary=f'สร้างใบกำกับจากออเดอร์ออนไลน์ {order.order_no} → {invoice.inv_no}',
        )
        log_document_tax_audit(
            tenant=tenant,
            user=user,
            action='receipt.create',
            obj=receipt,
            object_type='Receipt',
            after_data=snapshot_receipt(receipt),
            summary=f'สร้างใบเสร็จจากออเดอร์ออนไลน์ {order.order_no} → {receipt.rec_no}',
        )
    except Exception:
        pass
    return invoice


def _attach_online_payment_slip_to_journal(journal, order):
    """Copy online-order transfer slip onto the posted journal as the attachment."""
    from django.core.files.base import ContentFile

    slip = order.payment_slip
    if not slip:
        return None
    original_name = Path(slip.name).name
    safe_name = get_valid_filename(original_name) or f'slip_{order.order_no}.jpg'
    # Prefer a clear transfer-slip filename on the journal attachment.
    stem = Path(safe_name).stem
    suffix = Path(safe_name).suffix.lower() or '.jpg'
    attach_name = f'สลิปโอนเงิน_{order.order_no}_{stem}{suffix}'
    content_type = ''
    lower = suffix.lower()
    if lower in {'.jpg', '.jpeg'}:
        content_type = 'image/jpeg'
    elif lower == '.png':
        content_type = 'image/png'
    elif lower == '.gif':
        content_type = 'image/gif'
    elif lower == '.webp':
        content_type = 'image/webp'
    elif lower == '.pdf':
        content_type = 'application/pdf'
    slip.open('rb')
    try:
        file_bytes = slip.read()
    finally:
        slip.close()
    attachment = JournalAttachment(
        journal=journal,
        original_name=attach_name,
        content_type=content_type,
    )
    attachment.file.save(attach_name, ContentFile(file_bytes), save=True)
    return attachment


def build_online_order_approve_preview(order, tenant, post_data=None):
    """Build journal/stock preview before posting an online sale."""
    today = date.today()
    amounts = _online_order_amount_breakdown(order, tenant)
    item_rows, stock_rows, stock_total_cost = _online_order_stock_preview(order)
    include_vat = amounts['payment_vat'] > 0
    include_cogs = stock_total_cost > 0
    account_fields = _online_sale_account_fields(
        tenant, include_vat=include_vat, include_cogs=include_cogs,
    )
    if post_data:
        for field in account_fields:
            selected = (post_data.get(field['field_name']) or '').strip()
            if selected:
                field['suggested_code'] = selected
    accounts = _pick_online_sale_accounts(
        tenant, post_data, include_vat=include_vat, include_cogs=include_cogs,
    )
    lines_raw = _build_online_sale_journal_lines(order, amounts, accounts, stock_total_cost)
    payment_slip_url = ''
    payment_slip_name = ''
    if order.payment_slip:
        try:
            payment_slip_url = order.payment_slip.url
            payment_slip_name = Path(order.payment_slip.name).name
        except Exception:
            payment_slip_url = ''
            payment_slip_name = ''
    return {
        'order': order,
        'post_date': today,
        'items': item_rows,
        'stock_rows': stock_rows,
        'journal_lines': _journal_lines_for_display(tenant, lines_raw),
        'account_fields': account_fields,
        'stock_total_cost': stock_total_cost,
        'payment_subtotal_ex_vat': amounts['payment_subtotal_ex_vat'],
        'payment_vat': amounts['payment_vat'],
        'payment_total': amounts['payment_total'],
        'vat_mode': amounts['vat_mode'],
        'vat_rate_percent': amounts['vat_rate_percent'],
        'journal_description': f'ขายออนไลน์ {order.order_no}',
        'payment_slip_url': payment_slip_url,
        'payment_slip_name': payment_slip_name,
        'has_payment_slip': bool(payment_slip_url),
    }


def _can_approve_online_order(user, tenant):
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if is_tenant_admin_user(user, tenant):
        return True
    from .permissions import user_has_feature_permission
    return user_has_feature_permission(user, tenant, 'ecommerce', 'update')


def _cancel_online_order(order, note=''):
    if order.status == OnlineOrder.STATUS_APPROVED and order.approved_invoice_id:
        raise ValueError(f'อนุมัติแล้ว (ใบกำกับ {order.approved_invoice.inv_no}) ยกเลิกไม่ได้')
    if order.status == OnlineOrder.STATUS_CANCELLED:
        return order
    extra = (note or '').strip()
    order.status = OnlineOrder.STATUS_CANCELLED
    update_fields = ['status']
    if extra:
        order.payment_note = extra
        update_fields.append('payment_note')
    order.save(update_fields=update_fields)
    return order


@transaction.atomic
def online_payment_view(request, order_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    order = get_object_or_404(
        OnlineOrder.objects.prefetch_related('items__product'),
        pk=order_id,
        tenant=tenant,
    )
    approve_preview = None
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'cancel_order':
            if not _can_approve_online_order(request.user, tenant):
                messages.error(request, 'เฉพาะผู้มีสิทธิ์ Ecommerce เท่านั้นที่ยกเลิกออเดอร์ได้')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            try:
                _cancel_online_order(order, request.POST.get('payment_note') or '')
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            messages.success(request, f'ยกเลิกออเดอร์ {order.order_no} แล้ว')
            return tenant_redirect(request, 'accounting:online_orders')
        if action == 'mark_for_approval':
            if order.status == OnlineOrder.STATUS_CANCELLED:
                messages.error(request, 'ออเดอร์นี้ถูกยกเลิกแล้ว')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            order.status = OnlineOrder.STATUS_PENDING_APPROVAL
            order.payment_note = (request.POST.get('payment_note') or '').strip()
            order.save(update_fields=['status', 'payment_note'])
            messages.success(request, f'ส่งออเดอร์ {order.order_no} เพื่อรออนุมัติแล้ว — ร้านจะตรวจสลิปแล้วบันทึกขาย')
            return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
        if action == 'upload_payment_slip':
            if order.status == OnlineOrder.STATUS_CANCELLED:
                messages.error(request, 'ออเดอร์นี้ถูกยกเลิกแล้ว')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            slip = request.FILES.get('payment_slip')
            if not slip:
                messages.error(request, 'กรุณาเลือกไฟล์สลิปโอนเงิน')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            order.payment_slip = slip
            payment_note = (request.POST.get('payment_note') or '').strip()
            if payment_note:
                order.payment_note = payment_note
            if order.status == OnlineOrder.STATUS_PENDING:
                order.status = OnlineOrder.STATUS_PENDING_APPROVAL
            order.save(update_fields=['payment_slip', 'payment_note', 'status'])
            try:
                from .mail_notify import notify_online_order_slip_uploaded
                mailed = notify_online_order_slip_uploaded(order=order, tenant=tenant, request=request)
            except Exception:
                mailed = False
                import logging
                logging.getLogger(__name__).exception(
                    'Online order slip email failed for %s', order.order_no,
                )
            if mailed:
                messages.success(
                    request,
                    f'ส่งสลิปออเดอร์ {order.order_no} แล้ว รอร้านอนุมัติ — ยังไม่ลงประวัติการขายจนกว่าจะอนุมัติ',
                )
            else:
                messages.success(
                    request,
                    f'ส่งสลิปออเดอร์ {order.order_no} แล้ว รอร้านอนุมัติ (ส่งอีเมลไม่สำเร็จ — ตรวจสอบการตั้งค่าอีเมล)',
                )
            from .permissions import user_has_feature_permission
            if request.user.is_authenticated and user_has_feature_permission(
                request.user, tenant, 'ecommerce', 'view',
            ):
                return tenant_redirect(request, 'accounting:online_orders')
            return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
        if action in ('approve_order_preview', 'approve_order'):
            if not _can_approve_online_order(request.user, tenant):
                messages.error(request, 'เฉพาะ Tenant Admin เท่านั้นที่อนุมัติและบันทึกขายได้')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            if order.status == OnlineOrder.STATUS_CANCELLED:
                messages.error(request, 'ออเดอร์นี้ถูกยกเลิกแล้ว ไม่สามารถอนุมัติได้')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            if order.status == OnlineOrder.STATUS_APPROVED and order.approved_invoice_id:
                messages.info(request, f'อนุมัติแล้ว (ใบกำกับ {order.approved_invoice.inv_no})')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            try:
                approve_preview = build_online_order_approve_preview(order, tenant, request.POST)
            except ValueError as exc:
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
        if action == 'approve_order_confirm':
            if not _can_approve_online_order(request.user, tenant):
                messages.error(request, 'เฉพาะ Tenant Admin เท่านั้นที่อนุมัติและบันทึกขายได้')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            if order.status == OnlineOrder.STATUS_CANCELLED:
                messages.error(request, 'ออเดอร์นี้ถูกยกเลิกแล้ว ไม่สามารถอนุมัติได้')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            if order.status == OnlineOrder.STATUS_APPROVED and order.approved_invoice_id:
                messages.info(request, f'อนุมัติแล้ว (ใบกำกับ {order.approved_invoice.inv_no})')
                return tenant_redirect(request, 'accounting:online_payment', order_id=order.id)
            try:
                invoice = _post_approved_online_order(order, tenant, request.user, request.POST)
            except ValueError as exc:
                messages.error(request, str(exc))
                try:
                    approve_preview = build_online_order_approve_preview(order, tenant, request.POST)
                except ValueError:
                    approve_preview = None
                # Fall through to re-render modal with selected accounts
            else:
                messages.success(request, f'อนุมัติออเดอร์แล้ว และบันทึกขายเป็น {invoice.inv_no}')
                return tenant_redirect(request, 'accounting:dashboard')
    amounts = _online_order_amount_breakdown(order, tenant)
    vat_mode = amounts['vat_mode']
    vat_rate = amounts['vat_rate']
    payment_total = amounts['payment_total']
    payment_subtotal_ex_vat = amounts['payment_subtotal_ex_vat']
    payment_vat = amounts['payment_vat']

    qr_data_uri = ''
    qr_image_url = ''
    qr_error = ''
    ecommerce_setting = get_ecommerce_setting_safe(tenant)
    if ecommerce_setting and getattr(ecommerce_setting, 'promptpay_qr_image', None):
        try:
            if ecommerce_setting.promptpay_qr_image:
                qr_image_url = ecommerce_setting.promptpay_qr_image.url
        except Exception:
            qr_image_url = ''
    promptpay_id, promptpay_account_name = _resolve_promptpay_for_online_payment(tenant)
    if qr_image_url:
        pass
    elif promptpay_id and order.total > 0:
        try:
            qr_data_uri = promptpay_qr_data_uri(promptpay_id, order.total)
        except Exception as exc:
            qr_error = str(exc)
    else:
        qr_error = 'ยังไม่ได้ตั้งค่า PromptPay Mobile/QR ใน Ecommerce Settings'
    return render(request, 'accounting/online_payment.html', _online_storefront_context(
        request,
        tenant,
        section='online_products',
        order=order,
        qr_data_uri=qr_data_uri,
        qr_image_url=qr_image_url,
        qr_error=qr_error,
        promptpay_account_name=promptpay_account_name,
        ecommerce_vat_mode=vat_mode,
        ecommerce_vat_rate_percent=(vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        payment_subtotal_ex_vat=payment_subtotal_ex_vat,
        payment_vat=payment_vat,
        payment_total=payment_total,
        approve_preview=approve_preview,
        can_approve_online_order=_can_approve_online_order(request.user, tenant),
    ))


def online_orders_admin_view(request):
    """Back-office list of ecommerce orders waiting for payment proof / approval."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if request.method == 'POST' and (request.POST.get('action') or '').strip() == 'cancel_order':
        if not _can_approve_online_order(request.user, tenant):
            messages.error(request, 'เฉพาะผู้มีสิทธิ์ Ecommerce เท่านั้นที่ยกเลิกออเดอร์ได้')
            return tenant_redirect(request, 'accounting:online_orders')
        order = get_object_or_404(OnlineOrder, pk=request.POST.get('order_id'), tenant=tenant)
        try:
            _cancel_online_order(order, request.POST.get('payment_note') or '')
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            messages.success(request, f'ยกเลิกออเดอร์ {order.order_no} แล้ว')
        return tenant_redirect(request, 'accounting:online_orders')
    status_filter = (request.GET.get('status') or 'open').strip()
    allowed = {
        'open',
        OnlineOrder.STATUS_PENDING,
        OnlineOrder.STATUS_PENDING_APPROVAL,
        OnlineOrder.STATUS_APPROVED,
        OnlineOrder.STATUS_CANCELLED,
        'all',
    }
    if status_filter not in allowed:
        status_filter = 'open'
    orders = OnlineOrder.objects.filter(tenant=tenant).prefetch_related('items').select_related(
        'approved_invoice', 'approved_by',
    )
    if status_filter == 'open':
        orders = orders.filter(
            status__in=[OnlineOrder.STATUS_PENDING, OnlineOrder.STATUS_PENDING_APPROVAL],
        )
    elif status_filter != 'all':
        orders = orders.filter(status=status_filter)
    orders = orders.annotate(
        _status_rank=Case(
            When(status=OnlineOrder.STATUS_PENDING_APPROVAL, then=Value(0)),
            When(status=OnlineOrder.STATUS_PENDING, then=Value(1)),
            default=Value(2),
            output_field=IntegerField(),
        ),
    ).order_by('_status_rank', '-created_at', '-id')
    pending_approval = OnlineOrder.objects.filter(
        tenant=tenant, status=OnlineOrder.STATUS_PENDING_APPROVAL,
    ).count()
    waiting_payment = OnlineOrder.objects.filter(
        tenant=tenant, status=OnlineOrder.STATUS_PENDING,
    ).count()
    return render(request, 'accounting/online_orders.html', {
        'section': 'online_orders',
        'orders': orders[:300],
        'status_filter': status_filter,
        'pending_approval': pending_approval,
        'waiting_payment': waiting_payment,
        'can_approve_online_order': _can_approve_online_order(request.user, tenant),
        'thb': thb,
    })


def ecommerce_inbox_view(request):
    """In-house inbox for E-Shop contact messages (tenant admin / ecommerce users)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    from .models import EcommerceContactMessage

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'mark_all_read':
            updated = EcommerceContactMessage.objects.filter(tenant=tenant, is_read=False).update(is_read=True)
            messages.success(request, f'ทำเครื่องหมายอ่านแล้วทั้งหมด ({updated} รายการ)')
            return tenant_redirect(request, 'accounting:ecommerce_inbox')

        msg = get_object_or_404(
            EcommerceContactMessage, pk=request.POST.get('message_id'), tenant=tenant,
        )
        if action == 'mark_read':
            msg.is_read = True
            msg.save(update_fields=['is_read'])
            messages.success(request, 'ทำเครื่องหมายว่าอ่านแล้ว')
        elif action == 'mark_unread':
            msg.is_read = False
            msg.save(update_fields=['is_read'])
            messages.success(request, 'ทำเครื่องหมายว่ายังไม่ได้อ่าน')
        elif action == 'delete':
            msg.delete()
            messages.success(request, 'ลบข้อความแล้ว')
        return tenant_redirect(request, 'accounting:ecommerce_inbox')

    filter_mode = (request.GET.get('filter') or 'all').strip().lower()
    qs = EcommerceContactMessage.objects.filter(tenant=tenant).order_by('-created_at', '-id')
    if filter_mode == 'unread':
        qs = qs.filter(is_read=False)
    elif filter_mode == 'read':
        qs = qs.filter(is_read=True)
    rows = list(qs[:200])
    unread = EcommerceContactMessage.objects.filter(tenant=tenant, is_read=False).count()
    return render(request, 'accounting/ecommerce_inbox.html', {
        'section': 'ecommerce_inbox',
        'rows': rows,
        'unread': unread,
        'filter_mode': filter_mode,
        'ecommerce_setting': get_ecommerce_setting_safe(tenant),
    })


def _ecommerce_style_setting(tenant, style, *, create=False):
    """Return one tenant/style configuration, optionally cloning the current style."""
    setting = EcommerceSetting.objects.filter(
        tenant=tenant,
        storefront_style=style,
    ).first()
    if setting or not create:
        return setting

    source = None if style == 'software' else get_ecommerce_setting_safe(tenant)
    setting = EcommerceSetting(tenant=tenant, storefront_style=style)
    if source:
        excluded = {'id', 'tenant', 'tenant_id', 'storefront_style', 'is_active_style', 'updated_at'}
        for field in EcommerceSetting._meta.concrete_fields:
            if field.name not in excluded:
                setattr(setting, field.name, getattr(source, field.name))
    setting.save()
    return setting


def ecommerce_settings_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    valid_styles = {value for value, _label in EcommerceSetting.STOREFRONT_STYLE_CHOICES}
    active_setting = get_ecommerce_setting_safe(tenant)
    edit_style = (
        request.POST.get('edit_style')
        or request.GET.get('style')
        or (active_setting.storefront_style if active_setting else 'editorial')
    ).strip()
    if edit_style not in valid_styles:
        edit_style = 'editorial'
    setting = _ecommerce_style_setting(tenant, edit_style)
    if setting is None:
        setting = EcommerceSetting(tenant=tenant, storefront_style=edit_style)
    flags = _online_feature_flags()

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'activate_style':
            target = _ecommerce_style_setting(tenant, edit_style, create=True)
            EcommerceSetting.objects.filter(tenant=tenant).update(is_active_style=False)
            target.is_active_style = True
            target.save(update_fields=['is_active_style'])
            messages.success(request, f'เปิดใช้งานรูปแบบ {target.get_storefront_style_display()} แล้ว')
            return tenant_redirect_with_query(
                request,
                'accounting:ecommerce_settings',
                {'style': edit_style},
            )
        if action == 'mark_contact_read':
            from .models import EcommerceContactMessage
            msg_row = EcommerceContactMessage.objects.filter(
                tenant=tenant, pk=request.POST.get('message_id'),
            ).first()
            if msg_row:
                msg_row.is_read = True
                msg_row.save(update_fields=['is_read'])
                messages.success(request, 'ทำเครื่องหมายอ่านแล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_inbox')
        if action == 'save_category' and flags['has_ecommerce_category']:
            category_id = (request.POST.get('category_id') or '').strip()
            name = (request.POST.get('name') or '').strip()
            name_en = (request.POST.get('name_en') or '').strip()
            eyebrow = (request.POST.get('eyebrow') or '').strip()
            eyebrow_en = (request.POST.get('eyebrow_en') or '').strip()
            try:
                sort_order = max(1, int(request.POST.get('sort_order') or 1))
            except (TypeError, ValueError):
                sort_order = 1
            if not name and not name_en:
                messages.error(request, 'กรุณาระบุชื่อหมวดสินค้า (ไทยหรือ EN)')
                return tenant_redirect(request, 'accounting:ecommerce_settings')
            if category_id:
                category = get_object_or_404(EcommerceProductCategory, pk=category_id, tenant=tenant)
            else:
                category = EcommerceProductCategory(tenant=tenant)
            category.name = name or name_en
            category.name_en = name_en
            category.eyebrow = eyebrow
            category.eyebrow_en = eyebrow_en
            category.sort_order = sort_order
            category.is_active = True
            category.save()
            messages.success(request, f'บันทึกหมวด “{category.name}” แล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_settings')
        if action == 'delete_category' and flags['has_ecommerce_category']:
            category = get_object_or_404(
                EcommerceProductCategory, pk=request.POST.get('category_id'), tenant=tenant,
            )
            Product.objects.filter(tenant=tenant, ecommerce_category=category).update(ecommerce_category=None)
            category.delete()
            messages.success(request, 'ลบหมวดสินค้าแล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_settings')

        form = EcommerceSettingForm(
            request.POST, request.FILES, instance=setting, storefront_style=edit_style,
        )
        if form.is_valid():
            obj = form.save(commit=False)
            obj.tenant = tenant
            obj.storefront_style = edit_style
            if not EcommerceSetting.objects.filter(tenant=tenant, is_active_style=True).exists():
                obj.is_active_style = True
            obj.save()
            messages.success(request, f'บันทึกตั้งค่า {obj.get_storefront_style_display()} แล้ว')
            return tenant_redirect_with_query(
                request,
                'accounting:ecommerce_settings',
                {'style': edit_style},
            )
        messages.error(request, 'บันทึกไม่สำเร็จ กรุณาตรวจสอบข้อมูล')
    else:
        form = EcommerceSettingForm(instance=setting, storefront_style=edit_style)

    category_groups = []
    if flags['has_ecommerce_category']:
        categories = _ensure_default_ecommerce_categories(tenant, setting if setting.pk else None)
        products = list(
            Product.objects.filter(tenant=tenant, is_active=True, product_type='product')
            .select_related('ecommerce_category')
            .order_by('code')
        )
        if flags['has_online_visible']:
            # keep all online-managed products visible in settings groups
            pass
        by_cat = {}
        uncategorized = []
        for product in products:
            if flags['has_online_visible'] and not getattr(product, 'online_visible', True):
                continue
            if product.ecommerce_category_id:
                by_cat.setdefault(product.ecommerce_category_id, []).append(product)
            else:
                uncategorized.append(product)
        for category in categories:
            category_groups.append({
                'category': category,
                'products': by_cat.get(category.id, []),
            })
        if uncategorized:
            category_groups.append({
                'category': None,
                'products': uncategorized,
            })

    contact_messages = []
    try:
        from .models import EcommerceContactMessage
        contact_messages = list(
            EcommerceContactMessage.objects.filter(tenant=tenant).order_by('-created_at')[:5]
        )
        contact_unread = EcommerceContactMessage.objects.filter(tenant=tenant, is_read=False).count()
    except Exception:
        contact_messages = []
        contact_unread = 0

    carousel_slide_fields = []
    if edit_style == 'fresh_market':
        for idx in range(1, 4):
            carousel_slide_fields.append({
                'number': idx,
                'order': form[f'carousel_{idx}_order'],
                'image': form[f'carousel_{idx}_image'],
                'title': form[f'carousel_{idx}_title'],
                'title_en': form[f'carousel_{idx}_title_en'],
                'subtitle': form[f'carousel_{idx}_subtitle'],
                'subtitle_en': form[f'carousel_{idx}_subtitle_en'],
                'current_image': getattr(setting, f'carousel_{idx}_image', None),
            })

    return render(request, 'accounting/ecommerce_settings.html', {
        'section': 'ecommerce_settings',
        'form': form,
        'edit_style': edit_style,
        'carousel_slide_fields': carousel_slide_fields,
        'active_style': (
            active_setting.storefront_style if active_setting else 'editorial'
        ),
        'category_groups': category_groups,
        'has_ecommerce_category': flags['has_ecommerce_category'],
        'contact_messages': contact_messages,
        'contact_unread': contact_unread,
    })


def ecommerce_products_manage_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    flags = _online_feature_flags()

    def _to_decimal(value, default='0'):
        try:
            return Decimal(str(value or default))
        except Exception:
            return Decimal(default)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'create_product':
            code = (request.POST.get('code') or '').strip()
            if not code:
                code = f"EP{Product.objects.filter(tenant=tenant).count() + 1:04d}"
            existing = Product.objects.filter(tenant=tenant, code=code).first()
            if existing:
                product = existing
            else:
                product = Product(
                    tenant=tenant,
                    code=code,
                    product_type='product',
                    cost=Decimal('0.00'),
                    qty=Decimal('0.00'),
                    online_visible=True if flags['has_online_visible'] else getattr(Product, 'online_visible', True),
                )
            product.name = (request.POST.get('name') or '').strip()
            product.name_en = (request.POST.get('name_en') or '').strip()
            if not product.name and product.name_en:
                product.name = product.name_en
            product.description = (request.POST.get('description') or '').strip()
            product.description_en = (request.POST.get('description_en') or '').strip()
            product.price = _to_decimal(request.POST.get('price'), '0.00')
            if flags['has_specs']:
                product.specs = (request.POST.get('specs') or '').strip()
                product.specs_en = (request.POST.get('specs_en') or '').strip()
            if flags['has_promo_price']:
                product.promo_price = _to_decimal(request.POST.get('promo_price'), '0.00')
            if flags['has_online_visible']:
                # Checked by default on the create form; unchecked means intentionally hidden.
                product.online_visible = request.POST.get('online_visible') == 'on'
            if flags['has_ecommerce_category']:
                product.ecommerce_category = _resolve_ecommerce_category(
                    tenant, request.POST.get('ecommerce_category_id'),
                )
            if flags['has_online_link']:
                product.online_link_url = (request.POST.get('online_link_url') or '').strip()
                product.online_link_label = (request.POST.get('online_link_label') or '').strip()
                product.online_link_label_en = (request.POST.get('online_link_label_en') or '').strip()
            if flags['has_online_show_cart']:
                product.online_show_cart = request.POST.get('online_show_cart') == 'on'
            if flags['has_online_sort_order']:
                product.online_sort_order = _parse_positive_int(
                    request.POST.get('online_sort_order'),
                    getattr(product, 'online_sort_order', 0) or 0,
                )
            if flags['has_image_sort_order']:
                product.image_sort_order = _parse_positive_int(request.POST.get('image_1_order'), 0)
            image_1 = request.FILES.get('image_1')
            if image_1:
                product.image = image_1
            if not product.name:
                messages.error(request, 'กรุณาระบุชื่อสินค้า (ไทยหรือ EN)')
                return tenant_redirect(request, 'accounting:ecommerce_products_manage')
            try:
                product.save()
            except Exception as exc:
                messages.error(request, f'บันทึกสินค้าไม่สำเร็จ: {exc}')
                return tenant_redirect(request, 'accounting:ecommerce_products_manage')
            if flags['has_gallery']:
                gallery_uploads = [
                    (request.FILES.get('image_2'), _parse_positive_int(request.POST.get('image_2_order'), 1)),
                    (request.FILES.get('image_3'), _parse_positive_int(request.POST.get('image_3_order'), 2)),
                ]
                for uploaded, sort_order in gallery_uploads:
                    if uploaded:
                        ProductImage.objects.create(
                            tenant=tenant,
                            product=product,
                            image=uploaded,
                            sort_order=sort_order,
                        )
            if existing:
                messages.success(request, f'เขียนทับสินค้า Ecommerce {product.code} แล้ว')
            else:
                messages.success(request, f'เพิ่มสินค้า Ecommerce {product.code} แล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_products_manage')
        if action == 'update_product':
            product = get_object_or_404(Product, pk=request.POST.get('product_id'), tenant=tenant)
            product.name = (request.POST.get('name') or product.name).strip()
            product.name_en = (request.POST.get('name_en') or '').strip()
            product.description = (request.POST.get('description') or '').strip()
            product.description_en = (request.POST.get('description_en') or '').strip()
            product.price = _to_decimal(request.POST.get('price'), str(product.price or '0.00'))
            if flags['has_promo_price']:
                product.promo_price = _to_decimal(request.POST.get('promo_price'), '0.00')
            if flags['has_specs']:
                product.specs = (request.POST.get('specs') or '').strip()
                product.specs_en = (request.POST.get('specs_en') or '').strip()
            if flags['has_online_visible']:
                product.online_visible = request.POST.get('online_visible') == 'on'
            if flags['has_ecommerce_category']:
                product.ecommerce_category = _resolve_ecommerce_category(
                    tenant, request.POST.get('ecommerce_category_id'),
                )
            if flags['has_online_link']:
                product.online_link_url = (request.POST.get('online_link_url') or '').strip()
                product.online_link_label = (request.POST.get('online_link_label') or '').strip()
                product.online_link_label_en = (request.POST.get('online_link_label_en') or '').strip()
            if flags['has_online_show_cart']:
                product.online_show_cart = request.POST.get('online_show_cart') == 'on'
            if flags['has_online_sort_order']:
                product.online_sort_order = _parse_positive_int(
                    request.POST.get('online_sort_order'),
                    getattr(product, 'online_sort_order', 0) or 0,
                )
            image_1 = request.FILES.get('image_1')
            if image_1:
                product.image = image_1
                if flags['has_image_sort_order'] and 'image_1_order' in request.POST and 'main_image_order' not in request.POST:
                    product.image_sort_order = _parse_positive_int(request.POST.get('image_1_order'), 0)
            _apply_product_image_orders(product, request.POST)
            product.save()
            if flags['has_gallery']:
                if request.POST.get('reset_images') == 'on':
                    product.gallery_images.all().delete()
                for field_name, order_name, default_order in (
                    ('image_2', 'image_2_order', 1),
                    ('image_3', 'image_3_order', 2),
                ):
                    uploaded = request.FILES.get(field_name)
                    if uploaded:
                        ProductImage.objects.create(
                            tenant=tenant,
                            product=product,
                            image=uploaded,
                            sort_order=_parse_positive_int(request.POST.get(order_name), default_order),
                        )
            messages.success(request, f'อัปเดตสินค้า {product.code} แล้ว')
            return tenant_redirect(request, 'accounting:ecommerce_products_manage')

    order_fields = []
    if flags['has_online_sort_order']:
        order_fields.append('online_sort_order')
    order_fields.append('id')
    products = list(_online_products_queryset(tenant, include_gallery=True).order_by(*order_fields))
    stock_products = Product.objects.filter(tenant=tenant, is_active=True).order_by('code')
    for product in products:
        product.online_display_price = _online_product_unit_price(product)
        product.ordered_images = _online_product_images(product)
        primary = product.ordered_images[0]['image'] if product.ordered_images else None
        product.primary_image = primary
    ecommerce_categories = []
    category_page_urls = {}
    if flags['has_ecommerce_category']:
        ecommerce_categories = _ensure_default_ecommerce_categories(tenant, get_ecommerce_setting_safe(tenant))
        for cat in ecommerce_categories:
            category_page_urls[str(cat.id)] = {
                'url': tenant_path(request, 'accounting:online_category', cat.id),
                'label': cat.name,
                'is_software': cat.is_software,
            }
    return render(request, 'accounting/ecommerce_products_manage.html', {
        'section': 'ecommerce_products_manage',
        'products': products,
        'ecommerce_setting': get_ecommerce_setting_safe(tenant),
        'ecommerce_categories': ecommerce_categories,
        'category_page_urls_json': json.dumps(category_page_urls, ensure_ascii=False),
        'has_promo_price': flags['has_promo_price'],
        'has_specs': flags['has_specs'],
        'has_online_visible': flags['has_online_visible'],
        'has_ecommerce_category': flags['has_ecommerce_category'],
        'has_online_sort_order': flags['has_online_sort_order'],
        'has_image_sort_order': flags['has_image_sort_order'],
        'has_online_link': flags['has_online_link'],
        'has_online_show_cart': flags['has_online_show_cart'],
        'has_gallery': flags['has_gallery'],
        'stock_products': stock_products,
        'thb': thb,
    })


def sales_history_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if request.method == 'POST' and request.POST.get('action') == 'create_bank_account':
        try:
            account, status = _create_bank_deposit_account_from_post(request, tenant)
            if status == 'exists':
                messages.warning(request, f'มีบัญชี "{account.name}" อยู่แล้ว')
            else:
                messages.success(request, f'เพิ่มบัญชี {account.code} — {account.name} แล้ว')
            return _sales_history_redirect(request, {'cash_account': account.code})
        except ValueError as exc:
            messages.error(request, str(exc))
            return _sales_history_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'repost_invoice_journal':
        invoice = get_object_or_404(Invoice, pk=request.POST.get('invoice_id'), tenant=tenant)
        try:
            _repost_invoice_journal(tenant, invoice)
            messages.success(request, f'Reset ลงบัญชี {invoice.inv_no} สำเร็จ')
        except ValueError as exc:
            messages.error(request, str(exc))
        return _sales_history_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'repost_receipt_journal':
        receipt = get_object_or_404(Receipt, pk=request.POST.get('receipt_id'), tenant=tenant)
        try:
            _repost_receipt_journal(tenant, receipt)
            messages.success(request, f'Reset ลงบัญชีใบเสร็จ {receipt.rec_no} สำเร็จ')
        except ValueError as exc:
            messages.error(request, str(exc))
        return _sales_history_redirect(request)
    if request.method == 'POST' and request.POST.get('action') == 'delete_invoice':
        try:
            invoice = get_object_or_404(Invoice, pk=request.POST.get('invoice_id'), tenant=tenant)
            reason = (request.POST.get('void_reason') or '').strip()
            result = _void_invoice_document(
                tenant, invoice, user=request.user, reason=reason,
            )
            if result.get('ok'):
                messages.success(
                    request,
                    f'ยกเลิกใบกำกับภาษี {result["invoice"].inv_no} แล้ว '
                    '(สร้าง reverse entry / ย้อนสต็อก — เก็บเอกสารไว้ตามประกาศกรมสรรพากรฉบับที่ 89)',
                )
            else:
                messages.error(request, result.get('error') or 'ยกเลิกไม่สำเร็จ')
        except Exception as exc:
            messages.error(request, f'เกิดข้อผิดพลาด: {str(exc)}')
        return _sales_history_redirect(request)
    
    if request.method == 'POST' and request.POST.get('action') == 'create_receipt':
        try:
            invoice = get_object_or_404(Invoice, pk=request.POST.get('invoice_id'), tenant=tenant)
            rdate = request.POST.get('rdate')
            method = request.POST.get('method', 'โอนเงิน')
            amount = Decimal(request.POST.get('amount', '0') or '0')
            withholding_tax = Decimal(request.POST.get('withholding_tax', '0') or '0')
            other_fees = Decimal(request.POST.get('other_fees', '0') or '0')
            fee_type = (request.POST.get('other_fee_type') or '').strip()
            note = (request.POST.get('note') or '').strip()
            if amount <= 0:
                amount = Decimal(str(invoice.total or 0))
            # ถ้าฟอร์มยังเป็น 0 แต่ใบกำกับมีค่าหัก ณ ที่จ่าย/ค่าธรรมเนียม ให้ใช้ค่าจากใบกำกับ
            if withholding_tax == 0 and invoice.withholding_tax:
                withholding_tax = Decimal(str(invoice.withholding_tax))
            if other_fees == 0 and invoice.other_fees:
                other_fees = Decimal(str(invoice.other_fees))
            if withholding_tax < 0 or other_fees < 0:
                raise ValueError('ภาษีหัก ณ ที่จ่ายและค่าใช้จ่ายอื่นต้องไม่ติดลบ')
            if withholding_tax + other_fees > amount:
                raise ValueError('ภาษีหัก ณ ที่จ่ายและค่าใช้จ่ายอื่นรวมกันต้องไม่เกินยอดรับชำระ')
            if other_fees > 0 and fee_type:
                fee_note = f'{fee_type} {other_fees:,.2f}'
                note = f'{note} | {fee_note}'.strip(' |') if note else fee_note
            note_full = f'รับชำระจากการขาย {invoice.inv_no}. {note}' if note else f'รับชำระจากการขาย {invoice.inv_no}'

            receipt = Receipt.objects.create(
                tenant=tenant,
                rec_no=next_no('REC', Receipt, 'rec_no', tenant),
                rdate=rdate,
                invoice=invoice,
                customer=invoice.customer,
                amount=amount,
                withholding_tax=withholding_tax,
                other_fees=other_fees,
                method=method,
                note=note_full,
            )

            cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(method, tenant)
            if not Account.objects.filter(tenant=tenant, code=cash_account, is_active=True).exists():
                raise ValueError('กรุณาเลือกบัญชีธนาคารที่รับโอนเงิน')
            fee_label = fee_type or 'ค่าใช้จ่ายอื่น'
            fee_account = None
            if other_fees > 0:
                fee_account = pick_account_code(
                    tenant, 'journal_other_expense_account', request.POST,
                    _resolve_other_expense_account, ['expense'],
                )
                if not fee_account:
                    raise ValueError('กรุณาเลือกบัญชีค่าธรรมเนียม (เช่น ค่าธรรมเนียมโอนเงิน)')
            lines = _build_receipt_journal_lines(
                tenant, receipt,
                cash_account=cash_account,
                fee_label=fee_label,
                fee_account=fee_account,
            )

            journal = post_journal(
                rdate,
                f'รับชำระ: {invoice.customer.name} | {receipt.rec_no}',
                lines,
                'receipt',
                receipt.rec_no,
                tenant=tenant,
            )
            receipt.journal = journal
            receipt.save(update_fields=['journal'])

            invoice.status = 'paid'
            invoice.payment_date = rdate
            invoice.save(update_fields=['status', 'payment_date'])

            try:
                from .audit_trail import snapshot_receipt
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='receipt.create',
                    obj=receipt,
                    object_type='Receipt',
                    after_data=snapshot_receipt(receipt),
                    request=request,
                    summary=f'สร้างใบเสร็จรับเงิน {receipt.rec_no}',
                )
            except Exception:
                pass

            messages.success(request, f'บันทึกการรับชำระ {receipt.rec_no} สำเร็จ — เปิดใบสำคัญรับเงิน')
            query = {'autoprint': '1', 'back': 'sales_history'}
            return tenant_redirect_with_query(
                request, 'accounting:sales_receipt_voucher_print', query, receipt.id,
            )
        except ValueError as exc:
            messages.error(request, str(exc))
        return _sales_history_redirect(request)
    
    filter_params = _list_date_filter_params(request)
    stored_filter = request.session.get('sales_history_filter') or {}
    sort_by, sort_dir, sort_field = _sales_history_sort_params(request, stored_filter)
    request.session['sales_history_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'sort_by': sort_by,
        'sort_dir': sort_dir,
    }

    paid_via_deposit = Invoice.objects.filter(
        tenant=tenant,
        status='paid',
        deposit_applications__isnull=False,
    ).distinct()
    for invoice in paid_via_deposit:
        if not invoice.receipt_set.exists():
            _ensure_deposit_receipt_for_invoice(invoice, tenant)

    invoice_qs = Invoice.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        invoice_qs = invoice_qs.filter(idate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        invoice_qs = invoice_qs.filter(idate__lte=filter_params['filter_end'])
    sort_prefix = '-' if sort_dir == 'desc' else ''
    sales_invoices = invoice_qs.select_related('customer', 'currency').prefetch_related(
        'items__product', 'receipt_set', 'deposit_applications__deposit',
    ).order_by(f'{sort_prefix}{sort_field}', f'{sort_prefix}id')[:200]
    cash_only_accounts, bank_deposit_accounts = _cash_bank_account_groups(tenant)
    selected_cash_account = request.GET.get('cash_account', '')
    sort_query = urlencode({
        key: value for key, value in {
            'date_filter': filter_params['date_filter'],
            'start_date': filter_params['start_date'],
            'end_date': filter_params['end_date'],
            'cash_account': selected_cash_account,
        }.items() if value
    })
    context = {
        'section': 'sales_history',
        'sales_invoices': sales_invoices,
        'withholding_tax_ready': withholding_tax_certificate_ready(tenant),
        'cash_accounts': _get_cash_bank_accounts(tenant),
        'cash_only_accounts': cash_only_accounts,
        'bank_deposit_accounts': bank_deposit_accounts,
        'payment_account_fields': _payment_form_account_fields(tenant),
        'thai_banks': THAI_BANK_CHOICES,
        'selected_cash_account': selected_cash_account,
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
        'sort_by': sort_by,
        'sort_dir': sort_dir,
        'sort_query': sort_query,
        'pending_online_orders': list(
            OnlineOrder.objects.filter(
                tenant=tenant,
                status__in=[OnlineOrder.STATUS_PENDING, OnlineOrder.STATUS_PENDING_APPROVAL],
            ).order_by('-created_at', '-id')[:30]
        ),
        'thb': thb,
    }
    return render(request, 'accounting/sales_history.html', context)


def sales_receivables_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    if request.method == 'POST':
        from . import combined_docs_views
        action = request.POST.get('action')
        if action == 'create_combined_billing_note':
            return combined_docs_views.create_combined_billing_note(request)
        if action == 'create_combined_receipt':
            return combined_docs_views.create_combined_receipt(request)

    from .combined_docs_views import _invoice_outstanding, invoice_paid_amount, receivables_context_extras

    invoices = (
        Invoice.objects.filter(tenant=tenant)
        .exclude(status='voided')
        .select_related('customer')
        .prefetch_related('receipt_set', 'receipt_allocations')
        .order_by('due_date', 'idate', 'id')
    )

    receivable_rows = []
    total_amount_sum = Decimal('0.00')
    paid_amount_sum = Decimal('0.00')
    outstanding_sum = Decimal('0.00')
    today = date.today()
    for invoice in invoices:
        total_amount = Decimal(invoice.total or Decimal('0.00'))
        outstanding_amount = _invoice_outstanding(invoice)
        if outstanding_amount <= 0:
            continue
        paid_amount = invoice_paid_amount(invoice)
        days_overdue = (today - invoice.due_date).days if invoice.due_date else None
        receivable_rows.append({
            'invoice': invoice,
            'total_amount': total_amount,
            'paid_amount': paid_amount,
            'outstanding_amount': outstanding_amount,
            'days_overdue': days_overdue if days_overdue is not None and days_overdue > 0 else 0,
            'customer_id': invoice.customer_id or 0,
        })
        total_amount_sum += total_amount
        paid_amount_sum += paid_amount
        outstanding_sum += outstanding_amount

    context = {
        'section': 'sales_receivables',
        'receivable_rows': receivable_rows,
        'total_amount_sum': total_amount_sum,
        'paid_amount_sum': paid_amount_sum,
        'outstanding_sum': outstanding_sum,
        'today': today,
        'thb': thb,
        'payment_methods': PAYMENT_METHODS,
    }
    context.update(receivables_context_extras(tenant))
    return render(request, 'accounting/sales_receivables.html', context)


def edit_invoice_view(request, invoice_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)
    invoice = get_object_or_404(
        Invoice.objects.select_related('customer', 'salesperson', 'journal').prefetch_related('items__product'),
        pk=invoice_id, tenant=tenant
    )
    from .rd_compliance import GL_LOCK_MESSAGE, document_gl_locked, require_editor_for_post
    if document_gl_locked(invoice):
        messages.error(request, GL_LOCK_MESSAGE + ' สำหรับใบกำกับนี้ให้ออกใบลดหนี้หรือใบเพิ่มหนี้')
        return tenant_redirect(request, 'accounting:sales_history')
    if request.method == 'POST':
        editor_block = require_editor_for_post(request)
        if editor_block:
            messages.error(request, editor_block)
            return tenant_redirect(request, 'accounting:edit_invoice', invoice_id=invoice_id)

    if request.method == 'POST':
        from .audit_trail import snapshot_invoice
        before = snapshot_invoice(invoice)
        customer = get_object_or_404(Customer, pk=request.POST.get('customer_id'), tenant=tenant)
        idate = request.POST.get('idate')
        due_date = request.POST.get('due_date')
        use_vat = request.POST.get('use_vat') == 'on'
        from .tax_compliance import resolve_document_use_vat
        use_vat = resolve_document_use_vat(tenant, use_vat)
        vat_type = request.POST.get('vat_type', 'exclusive')
        note = request.POST.get('note', '')
        project_name = (request.POST.get('project_name') or '').strip()
        reference_doc = (request.POST.get('reference_doc') or '').strip()
        print_signature = request.POST.get('print_signature') == 'on'
        print_stamp = request.POST.get('print_stamp') == 'on'
        salesperson = None
        salesperson_id = request.POST.get('salesperson_id') or ''
        if salesperson_id:
            salesperson = get_object_or_404(Employee, pk=salesperson_id, tenant=tenant)
        product_ids = request.POST.getlist('product_id')
        line_nos = request.POST.getlist('line_no')
        descriptions = request.POST.getlist('item_description')
        units = request.POST.getlist('unit')
        qtys = request.POST.getlist('qty')
        prices = request.POST.getlist('price')
        
        # Calculate new totals
        subtotal_before_discount = Decimal('0.00')
        item_rows = []
        for product_id, line_no, line_desc, unit, qty, price in zip(product_ids, line_nos, descriptions, units, qtys, prices):
            line_no_val = (line_no or '').strip()
            line_desc = (line_desc or '').strip()
            unit_val = (unit or '').strip()
            product = None
            if product_id:
                product = get_object_or_404(Product, pk=product_id, tenant=tenant)
            qty_value = Decimal(qty or '0')
            price_value = Decimal(price or '0')
            if not product and not line_desc and qty_value == 0 and price_value == 0 and not line_no_val:
                continue
            if not line_desc and product:
                line_desc = product.name
                if not unit_val:
                    unit_val = (product.unit or '').strip()
            if not product and not line_desc:
                messages.error(request, 'กรุณากรอกรายละเอียดเมื่อไม่ผูกสินค้า')
                return tenant_redirect(request, 'accounting:edit_invoice', invoice_id=invoice_id)
            amount = (qty_value * price_value) if price_value else Decimal('0.00')
            subtotal_before_discount += amount
            item_rows.append((product, line_no_val, line_desc, unit_val, qty_value, price_value, amount))
        
        if not item_rows:
            messages.error(request, 'กรุณาเพิ่มรายการอย่างน้อย 1 รายการ')
            return tenant_redirect(request, 'accounting:edit_invoice', invoice_id=invoice_id)
        discount_type, discount_percent, discount = _resolve_sales_discount(
            request.POST, subtotal_before_discount,
        )
        subtotal = subtotal_before_discount - discount
        if use_vat:
            if vat_type == 'exclusive':
                vat = subtotal * vat_rate
                total = subtotal + vat
            else:  # inclusive
                total = subtotal
                vat = total - (total / (1 + vat_rate))
                subtotal = total - vat
        else:
            vat = Decimal('0.00')
            total = subtotal
        
        # Update invoice
        old_items = list(invoice.items.all())
        
        # Revert stock for old items
        _reverse_ref_stock_moves(tenant, 'sale', invoice.inv_no)
        _reverse_ref_stock_moves(tenant, 'invoice', invoice.inv_no)
        
        # Update invoice fields
        invoice.customer = customer
        invoice.idate = idate
        invoice.due_date = due_date
        invoice.subtotal = subtotal
        invoice.discount = discount
        invoice.discount_type = discount_type
        invoice.discount_percent = discount_percent
        invoice.vat = vat
        invoice.total = total
        invoice.project_name = project_name
        invoice.reference_doc = reference_doc
        invoice.salesperson = salesperson
        invoice.print_signature = print_signature
        invoice.print_stamp = print_stamp
        invoice.note = note
        invoice.save()
        
        # Delete old items
        invoice.items.all().delete()
        
        # Create new items and update stock
        for product, line_no_val, line_desc, unit_val, qty_value, price_value, amount in item_rows:
            InvoiceItem.objects.create(
                invoice=invoice, product=product, line_no=line_no_val, description=line_desc,
                unit=unit_val, qty=qty_value, price=price_value, amount=amount
            )
            if product and product.product_type == 'product' and qty_value > 0:
                _stock_out(
                    tenant, product, qty_value, idate, cost=product.cost,
                    ref_type='sale', ref_id=invoice.inv_no,
                )
        
        # Update journal: reverse รายการเดิมแล้วสร้างใหม่ (RD89 ห้ามลบไร้ร่องรอย)
        if invoice.journal_id:
            old_j = invoice.journal
            invoice.journal = None
            invoice.save(update_fields=['journal'])
            if getattr(old_j, 'is_posted', True):
                _void_journal_with_reverse(tenant, old_j, reverse_date=date.today())
            else:
                old_j.delete()
        for cogs_j in list(Journal.objects.filter(tenant=tenant, ref_type='cogs', ref_id=invoice.inv_no)):
            if getattr(cogs_j, 'is_posted', True):
                _void_journal_with_reverse(tenant, cogs_j, reverse_date=date.today())
            else:
                cogs_j.delete()
        
        lines = _build_sales_journal_lines(tenant, invoice, subtotal, post_data=request.POST, sale_mode='credit')
        try:
            journal = post_journal(idate, f'ขาย: {customer.name} | {invoice.inv_no}', lines, 'invoice', invoice.inv_no, tenant=tenant)
            invoice.journal = journal
            invoice.save(update_fields=['journal'])
            cogs_total = sum(
                (row[0].cost or Decimal('0.00')) * row[4]
                for row in item_rows
                if row[0] and row[0].product_type == 'product' and row[4] > 0
            )
            if cogs_total > 0:
                cogs_code = pick_account_code(tenant, 'journal_cogs_account', request.POST, _resolve_cogs_account, ['cogs'])
                inv_code = pick_account_code(tenant, 'journal_inventory_cogs_account', request.POST, _resolve_inventory_account, ['asset'])
                if not cogs_code or not inv_code:
                    raise ValueError('กรุณาเลือกบัญชีต้นทุนขายและสินค้าคงเหลือ')
                post_journal(idate, f'ต้นทุนขาย: {invoice.inv_no}', [
                    (cogs_code, '', cogs_total, Decimal('0.00')),
                    (inv_code, '', Decimal('0.00'), cogs_total),
                ], 'cogs', invoice.inv_no, tenant=tenant)
        except ValueError as e:
            try:
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='invoice.edit',
                    obj=invoice,
                    object_type='Invoice',
                    before_data=before,
                    after_data=snapshot_invoice(invoice),
                    request=request,
                    summary=f'แก้ไขใบกำกับภาษี {invoice.inv_no}',
                )
            except Exception:
                pass
            messages.warning(request, f'แก้ไขใบกำกับ {invoice.inv_no} สำเร็จ แต่บันทึกบัญชีไม่ครบ: {e}')
            return tenant_redirect(request, 'accounting:sales_history')
        try:
            log_document_tax_audit(
                tenant=tenant,
                user=request.user,
                action='invoice.edit',
                obj=invoice,
                object_type='Invoice',
                before_data=before,
                after_data=snapshot_invoice(invoice),
                request=request,
                summary=f'แก้ไขใบกำกับภาษี {invoice.inv_no}',
            )
        except Exception:
            pass
        messages.success(request, f'แก้ไขใบกำกับ {invoice.inv_no} สำเร็จ')
        return tenant_redirect(request, 'accounting:sales_history')
    
    context = {
        'section': 'sales_history',
        'invoice': invoice,
        'customers': Customer.objects.filter(tenant=tenant).order_by('name'),
        'products': Product.objects.filter(tenant=tenant, is_active=True).order_by('code'),
        'product_units': ensure_tenant_product_units(tenant),
        'employees': Employee.objects.filter(tenant=tenant, is_active=True).order_by('emp_no', 'name'),
        'today': date.today(),
        'thb': thb,
        'vat_type': 'inclusive' if invoice.vat > 0 and invoice.subtotal > 0 and invoice.total <= invoice.subtotal else 'exclusive',
        'sales_form_account_fields': _sales_form_account_fields(tenant),
    }
    return render(request, 'accounting/edit_invoice.html', context)


def _cash_account_code_from_receipt_journal(receipt):
    """Best-effort: cash/bank account from existing receipt journal debit line."""
    if not receipt or not receipt.journal_id:
        return ''
    line = (
        receipt.journal.lines.filter(debit__gt=0)
        .select_related('account')
        .order_by('id')
        .first()
    )
    return line.account.code if line and line.account_id else ''


def edit_receipt_view(request, receipt_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    receipt = get_object_or_404(
        Receipt.objects.select_related('invoice', 'customer', 'journal'),
        pk=receipt_id,
        tenant=tenant,
    )
    cash_only_accounts, bank_deposit_accounts = _cash_bank_account_groups(tenant)
    selected_cash = _cash_account_code_from_receipt_journal(receipt)

    from .rd_compliance import GL_LOCK_MESSAGE, document_gl_locked, require_editor_for_post
    if document_gl_locked(receipt):
        messages.error(request, GL_LOCK_MESSAGE)
        return tenant_redirect(request, 'accounting:sales_history')

    if request.method == 'POST':
        editor_block = require_editor_for_post(request)
        if editor_block:
            messages.error(request, editor_block)
            return tenant_redirect(request, 'accounting:edit_receipt', receipt_id=receipt_id)
        from .audit_trail import snapshot_receipt
        before = snapshot_receipt(receipt)
        rdate = request.POST.get('rdate')
        method = request.POST.get('method') or receipt.method
        note = (request.POST.get('note') or '').strip()
        project_name = (request.POST.get('project_name') or '').strip()
        reference_doc = (request.POST.get('reference_doc') or '').strip()
        try:
            amount = Decimal(request.POST.get('amount', '0') or '0')
            withholding_tax = Decimal(request.POST.get('withholding_tax', '0') or '0')
            other_fees = Decimal(request.POST.get('other_fees', '0') or '0')
        except Exception:
            messages.error(request, 'จำนวนเงินไม่ถูกต้อง')
            return tenant_redirect(request, 'accounting:edit_receipt', receipt_id=receipt_id)
        if amount <= 0:
            messages.error(request, 'ยอดรับชำระต้องมากกว่า 0')
            return tenant_redirect(request, 'accounting:edit_receipt', receipt_id=receipt_id)
        if withholding_tax < 0 or other_fees < 0:
            messages.error(request, 'ภาษีหัก ณ ที่จ่ายและค่าใช้จ่ายอื่นต้องไม่ติดลบ')
            return tenant_redirect(request, 'accounting:edit_receipt', receipt_id=receipt_id)
        if withholding_tax + other_fees > amount:
            messages.error(request, 'ภาษีหัก ณ ที่จ่ายและค่าใช้จ่ายอื่นรวมกันต้องไม่เกินยอดรับชำระ')
            return tenant_redirect(request, 'accounting:edit_receipt', receipt_id=receipt_id)
        cash_account = request.POST.get('cash_account_code') or _resolve_cash_account(method, tenant)
        if not Account.objects.filter(tenant=tenant, code=cash_account, is_active=True).exists():
            messages.error(request, 'กรุณาเลือกบัญชีเงินสด/ธนาคารที่รับชำระ')
            return tenant_redirect(request, 'accounting:edit_receipt', receipt_id=receipt_id)

        receipt.rdate = rdate
        receipt.method = method
        receipt.amount = amount
        receipt.withholding_tax = withholding_tax
        receipt.other_fees = other_fees
        receipt.project_name = project_name
        receipt.reference_doc = reference_doc
        receipt.note = note
        receipt.save()

        # Rebuild journal: reverse รายการเดิมแล้วสร้างใหม่ (RD89)
        if receipt.journal_id:
            old_journal = receipt.journal
            receipt.journal = None
            receipt.save(update_fields=['journal'])
            if getattr(old_journal, 'is_posted', True):
                _void_journal_with_reverse(tenant, old_journal, reverse_date=date.today())
            else:
                old_journal.delete()
        try:
            lines = _build_receipt_journal_lines(
                tenant, receipt, cash_account=cash_account,
            )
            inv_label = receipt.invoice.inv_no if receipt.invoice_id else receipt.rec_no
            customer_name = receipt.customer.name if receipt.customer_id else inv_label
            journal = post_journal(
                rdate,
                f'รับชำระ: {customer_name} | {receipt.rec_no}',
                lines,
                'receipt',
                receipt.rec_no,
                tenant=tenant,
            )
            receipt.journal = journal
            receipt.save(update_fields=['journal'])
        except ValueError as exc:
            try:
                log_document_tax_audit(
                    tenant=tenant,
                    user=request.user,
                    action='receipt.edit',
                    obj=receipt,
                    object_type='Receipt',
                    before_data=before,
                    after_data=snapshot_receipt(receipt),
                    request=request,
                    summary=f'แก้ไขใบเสร็จรับเงิน {receipt.rec_no}',
                )
            except Exception:
                pass
            messages.warning(request, f'แก้ไขใบเสร็จ {receipt.rec_no} สำเร็จ แต่บันทึกบัญชีไม่ครบ: {exc}')
            return tenant_redirect(request, 'accounting:sales_history')

        if receipt.invoice_id:
            invoice = receipt.invoice
            invoice.status = 'paid'
            invoice.payment_date = rdate
            # Keep invoice project/reference in sync if receipt fields filled
            update_fields = ['status', 'payment_date']
            if project_name and not (invoice.project_name or '').strip():
                invoice.project_name = project_name
                update_fields.append('project_name')
            if reference_doc and not (invoice.reference_doc or '').strip():
                invoice.reference_doc = reference_doc
                update_fields.append('reference_doc')
            invoice.save(update_fields=update_fields)

        try:
            log_document_tax_audit(
                tenant=tenant,
                user=request.user,
                action='receipt.edit',
                obj=receipt,
                object_type='Receipt',
                before_data=before,
                after_data=snapshot_receipt(receipt),
                request=request,
                summary=f'แก้ไขใบเสร็จรับเงิน {receipt.rec_no}',
            )
        except Exception:
            pass
        messages.success(request, f'แก้ไขใบเสร็จรับเงิน {receipt.rec_no} สำเร็จ')
        return tenant_redirect(request, 'accounting:sales_history')

    # Prefill project/reference from invoice when receipt fields empty
    display_project = receipt.project_name or (
        receipt.invoice.project_name if receipt.invoice_id else ''
    )
    display_reference = receipt.reference_doc or (
        receipt.invoice.reference_doc if receipt.invoice_id else ''
    )
    context = {
        'section': 'sales_history',
        'receipt': receipt,
        'invoice': receipt.invoice,
        'display_project': display_project,
        'display_reference': display_reference,
        'cash_only_accounts': cash_only_accounts,
        'bank_deposit_accounts': bank_deposit_accounts,
        'selected_cash_account': selected_cash,
        'payment_methods': [m[0] for m in PAYMENT_METHODS if m[0] != 'มัดจำ'],
        'thb': thb,
    }
    return render(request, 'accounting/edit_receipt.html', context)


def withholding_tax_certificate_form_view(request, receipt_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if not withholding_tax_certificate_ready(tenant):
        messages.error(request, 'กรุณารัน migrate ก่อนใช้งานใบหัก ณ ที่จ่าย')
        return tenant_redirect(request, 'accounting:sales_history')
    receipt = get_object_or_404(Receipt.objects.select_related('invoice', 'customer'), pk=receipt_id, tenant=tenant)
    certificate = WithholdingTaxCertificate.objects.filter(receipt=receipt, tenant=tenant).first()

    if request.method == 'POST':
        from .audit_trail import snapshot_wht
        before = snapshot_wht(certificate) if certificate else None
        is_edit = certificate is not None
        form = WithholdingTaxCertificateForm(request.POST, instance=certificate, tenant=tenant)
        if form.is_valid():
            try:
                certificate = form.save(commit=False)
                certificate.tenant = tenant
                certificate.receipt = receipt
                if not certificate.certificate_no:
                    certificate.certificate_no = next_wht_certificate_no(tenant, certificate.certificate_date)
                certificate.save()
                try:
                    log_document_tax_audit(
                        tenant=tenant,
                        user=request.user,
                        action='wht.edit' if is_edit else 'wht.create',
                        obj=certificate,
                        object_type='WithholdingTaxCertificate',
                        before_data=before,
                        after_data=snapshot_wht(certificate),
                        request=request,
                        summary=(
                            f'{"แก้ไข" if is_edit else "สร้าง"}หนังสือรับรองหัก ณ ที่จ่าย '
                            f'{certificate.certificate_no}'
                        ),
                    )
                except Exception:
                    pass
                messages.success(request, f'บันทึกใบหัก ณ ที่จ่าย {certificate.certificate_no} สำเร็จ')
                return tenant_redirect(request, 'accounting:sales_history')
            except Exception as exc:
                messages.error(request, f'บันทึกไม่สำเร็จ: {exc}')
        else:
            reasons = form.error_summary()
            messages.error(
                request,
                'บันทึกไม่สำเร็จ — กรุณาแก้ไข: ' + (' · '.join(reasons) if reasons else 'ข้อมูลไม่ถูกต้อง'),
            )
    else:
        cs = get_company_setting_safe(tenant)
        initial = {
            'certificate_date': receipt.rdate,
            'certificate_no': (
                certificate.certificate_no if certificate
                else next_wht_certificate_no(tenant, receipt.rdate)
            ),
            'gross_amount': receipt.amount,
            'withheld_amount': receipt.withholding_tax,
            'payer_name': receipt.customer.name if receipt.customer else '',
            'payer_tax_id': receipt.customer.tax_id if receipt.customer else '',
            'payer_address': receipt.customer.address if receipt.customer else '',
            'payee_name': cs.company_name if cs else '',
            'payee_tax_id': cs.tax_id if cs else '',
            'payee_address': cs.address if cs else '',
            'tax_rate': Decimal('3.00') if receipt.amount else Decimal('0.00'),
            'show_signature': bool(cs and cs.show_signature_on_docs),
            'show_stamp': bool(cs and cs.show_stamp_on_docs),
        }
        form = WithholdingTaxCertificateForm(
            instance=certificate,
            initial=initial if not certificate else None,
            tenant=tenant,
        )
        if certificate:
            form.fields['certificate_no'].initial = certificate.certificate_no

    return render(request, 'accounting/withholding_tax_certificate_form.html', {
        'section': 'sales_history',
        'receipt': receipt,
        'certificate': certificate,
        'form': form,
        'company_settings': get_company_setting_safe(tenant),
        'suggested_wht_no': next_wht_certificate_no(tenant, receipt.rdate),
        **_wht_suppliers_form_context(tenant),
    })


def wht_next_certificate_no_view(request):
    """JSON: next mm-xxx for the given certificate_date (YYYY-MM-DD)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return JsonResponse({'error': 'tenant'}, status=404)
    raw = (request.GET.get('date') or '').strip()
    try:
        cert_date = date.fromisoformat(raw)
    except ValueError:
        cert_date = date.today()
    return JsonResponse({
        'certificate_no': next_wht_certificate_no(request.tenant, cert_date),
        'date': cert_date.isoformat(),
    })


def purchase_withholding_tax_view(request, purchase_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if not withholding_tax_certificate_ready(tenant):
        messages.error(request, 'กรุณารัน migrate ก่อนใช้งานใบหัก ณ ที่จ่าย')
        return tenant_redirect(request, 'accounting:purchases')
    purchase = get_object_or_404(Purchase.objects.select_related('supplier'), pk=purchase_id, tenant=tenant)
    certificate = WithholdingTaxCertificate.objects.filter(purchase=purchase, tenant=tenant).first()

    if request.method == 'POST':
        from .audit_trail import snapshot_wht
        before = snapshot_wht(certificate) if certificate else None
        is_edit = certificate is not None
        form = WithholdingTaxCertificateForm(request.POST, instance=certificate, tenant=tenant)
        if form.is_valid():
            try:
                cert = form.save(commit=False)
                cert.tenant = tenant
                cert.purchase = purchase
                cert.receipt = None
                if not cert.certificate_no:
                    cert.certificate_no = next_wht_certificate_no(tenant, cert.certificate_date)
                cert.save()
                try:
                    log_document_tax_audit(
                        tenant=tenant,
                        user=request.user,
                        action='wht.edit' if is_edit else 'wht.create',
                        obj=cert,
                        object_type='WithholdingTaxCertificate',
                        before_data=before,
                        after_data=snapshot_wht(cert),
                        request=request,
                        summary=(
                            f'{"แก้ไข" if is_edit else "สร้าง"}หนังสือรับรองหัก ณ ที่จ่าย '
                            f'{cert.certificate_no}'
                        ),
                    )
                except Exception:
                    pass
                messages.success(request, f'บันทึกใบหัก ณ ที่จ่าย {cert.certificate_no} สำเร็จ')
                return tenant_redirect(request, 'accounting:purchases')
            except Exception as exc:
                messages.error(request, f'บันทึกไม่สำเร็จ: {exc}')
        else:
            reasons = form.error_summary()
            messages.error(
                request,
                'บันทึกไม่สำเร็จ — กรุณาแก้ไข: ' + (' · '.join(reasons) if reasons else 'ข้อมูลไม่ถูกต้อง'),
            )
    else:
        cs = get_company_setting_safe(tenant)
        initial = {
            'certificate_date': purchase.pdate,
            'payment_date': purchase.pdate,
            'form_type': 'pnd3',
            'certificate_no': (
                certificate.certificate_no if certificate
                else next_wht_certificate_no(tenant, purchase.pdate)
            ),
            'gross_amount': purchase.total,
            'withheld_amount': Decimal(str(purchase.withholding_tax or 0)) or Decimal('0.00'),
            'payer_name': cs.company_name if cs else '',
            'payer_tax_id': cs.tax_id if cs else '',
            'payer_address': cs.address if cs else '',
            'payee_name': purchase.supplier.name,
            'payee_tax_id': purchase.supplier.tax_id if purchase.supplier.tax_id else '',
            'payee_address': purchase.supplier.address if purchase.supplier.address else '',
            'tax_rate': Decimal('3.00'),
            'payer_condition': 'withhold',
            'show_signature': bool(cs and cs.show_signature_on_docs),
            'show_stamp': bool(cs and cs.show_stamp_on_docs),
        }
        if not certificate and purchase.supplier_id:
            initial['form_type'] = _guess_wht_form_type_for_supplier(purchase.supplier)
        form = WithholdingTaxCertificateForm(
            instance=certificate,
            initial=initial if not certificate else None,
            tenant=tenant,
        )
        if certificate:
            form.fields['certificate_no'].initial = certificate.certificate_no

    return render(request, 'accounting/withholding_tax_certificate_form.html', {
        'section': 'purchases',
        'purchase': purchase,
        'certificate': certificate,
        'form': form,
        'company_settings': get_company_setting_safe(tenant),
        'suggested_wht_no': next_wht_certificate_no(tenant, purchase.pdate),
        **_wht_suppliers_form_context(tenant, purchase.supplier_id),
    })


def _wht_print_error_redirect(request, certificate=None):
    """Prefer returning to WHT report / purchase form over sales history."""
    referer = (request.META.get('HTTP_REFERER') or '').strip()
    if referer and request.get_host() in referer:
        return redirect(referer)
    if certificate and getattr(certificate, 'payment_voucher_id', None):
        return tenant_redirect(
            request, 'accounting:payment_voucher_withholding_tax', certificate.payment_voucher_id,
        )
    if certificate and getattr(certificate, 'purchase_id', None):
        return tenant_redirect(request, 'accounting:purchase_withholding_tax', certificate.purchase_id)
    return tenant_redirect(request, 'accounting:wht_reports')


def withholding_tax_certificate_print_view(request, certificate_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    if not withholding_tax_certificate_ready(tenant):
        messages.error(request, 'กรุณารัน migrate ก่อนใช้งานใบหัก ณ ที่จ่าย')
        return _wht_print_error_redirect(request)
    certificate = get_object_or_404(
        WithholdingTaxCertificate.objects.select_related(
            'receipt__invoice', 'receipt__customer', 'purchase', 'payment_voucher',
        ),
        pk=certificate_id,
        tenant=tenant,
    )
    try:
        from .exports import WHT_EXPORT_REV, _ensure_hashlib_md5_compat, export_wht_certificate_pdf
        _ensure_hashlib_md5_compat()
        pdf_bytes = export_wht_certificate_pdf(certificate)
    except ImportError as exc:
        messages.error(
            request,
            f'พิมพ์ใบหัก ณ ที่จ่ายไม่สำเร็จ (ขาดโมดูลหรือ exports.py เก่า): {exc}',
        )
        return _wht_print_error_redirect(request, certificate)
    except FileNotFoundError:
        messages.error(request, 'ไม่พบแบบฟอร์มใบหัก ณ ที่จ่าย (assets/wht/wht_form_blank.pdf)')
        return _wht_print_error_redirect(request, certificate)
    except Exception as exc:
        rev = ''
        try:
            from .exports import WHT_EXPORT_REV as _rev
            rev = f' [{_rev}]'
        except Exception:
            rev = ' [exports-rev-missing]'
        messages.error(request, f'พิมพ์ใบหัก ณ ที่จ่ายไม่สำเร็จ{rev}: {exc}')
        return _wht_print_error_redirect(request, certificate)
    response = HttpResponse(pdf_bytes, content_type='application/pdf')
    filename = f'{certificate.certificate_no or "wht"}.pdf'
    # Default to attachment so browser downloads instead of opening a viewer tab
    disposition = 'inline' if request.GET.get('inline') else 'attachment'
    response['Content-Disposition'] = f'{disposition}; filename="{filename}"'
    return response


def build_sales_preview(post_data, tenant=None):
    from .warehouse_stock import get_warehouse_for_tenant, warehouse_qty

    customer = get_object_or_404(Customer, pk=post_data.get('customer_id'), tenant=tenant) if tenant else get_object_or_404(Customer, pk=post_data.get('customer_id'))
    sale_date = post_data.get('idate')
    due_date = post_data.get('due_date') or sale_date
    use_vat = post_data.get('use_vat') == 'on'
    vat_type = post_data.get('vat_type', 'exclusive')
    note = post_data.get('note', '')
    sale_mode = post_data.get('sale_mode', 'credit')
    project_name = (post_data.get('project_name') or '').strip()
    reference_doc = (post_data.get('reference_doc') or '').strip()
    print_signature = post_data.get('print_signature') == 'on'
    print_stamp = post_data.get('print_stamp') == 'on'
    salesperson = None
    salesperson_id = post_data.get('salesperson_id') or ''
    if salesperson_id:
        salesperson = get_object_or_404(Employee, pk=salesperson_id, tenant=tenant) if tenant else get_object_or_404(Employee, pk=salesperson_id)
    product_ids = post_data.getlist('product_id')
    descriptions = post_data.getlist('item_description')
    qtys = post_data.getlist('qty')
    prices = post_data.getlist('price')
    units = post_data.getlist('item_unit')
    if not units:
        units = post_data.getlist('unit')
    item_warehouse_ids = post_data.getlist('item_warehouse_id')
    subtotal_before_discount = Decimal('0.00')
    vat_rate = get_tenant_vat_rate(tenant)
    default_warehouse = get_warehouse_for_tenant(tenant, post_data.get('warehouse_id')) if tenant else None
    item_rows = []
    stock_rows = []
    row_count = max(len(product_ids), len(descriptions), len(qtys), len(prices))
    for idx in range(row_count):
        product_id = product_ids[idx] if idx < len(product_ids) else ''
        qty_value = Decimal((qtys[idx] if idx < len(qtys) else '0') or '0')
        price_value = Decimal((prices[idx] if idx < len(prices) else '0') or '0')
        line_desc = ((descriptions[idx] if idx < len(descriptions) else '') or '').strip()
        unit_val = ((units[idx] if idx < len(units) else '') or '').strip()
        if qty_value <= 0:
            continue
        product = None
        if product_id:
            product = get_object_or_404(Product, pk=product_id, tenant=tenant) if tenant else get_object_or_404(Product, pk=product_id)
        if not product and not line_desc:
            continue
        if not line_desc and product:
            line_desc = product.name
        if not line_desc:
            raise ValueError('กรุณากรอกรายละเอียดเมื่อไม่ผูกสินค้า')
        if not unit_val and product:
            unit_val = (product.unit or '').strip()
        if vat_type == 'inclusive' and use_vat:
            net_price = price_value / (Decimal('1') + vat_rate)
            amount = qty_value * net_price
        else:
            amount = qty_value * price_value
        subtotal_before_discount += amount
        line_warehouse = None
        if product and getattr(product, 'product_type', 'product') == 'product' and tenant:
            line_wh_id = item_warehouse_ids[idx] if idx < len(item_warehouse_ids) else ''
            line_warehouse = get_warehouse_for_tenant(
                tenant, line_wh_id or (default_warehouse.id if default_warehouse else None),
            )
        item_rows.append({
            'product': product,
            'description': line_desc,
            'unit': unit_val,
            'qty': qty_value,
            'price': price_value,
            'amount': amount,
            'warehouse': line_warehouse,
            'warehouse_id': line_warehouse.id if line_warehouse else '',
            'location_label': (
                f'{line_warehouse.code} — {line_warehouse.name}' if line_warehouse else 'ไม่ตัดสต็อค'
            ),
        })
        if product and getattr(product, 'product_type', 'product') == 'product':
            if line_warehouse:
                before_qty = warehouse_qty(tenant, product, line_warehouse)
                location_label = f'{line_warehouse.code} — {line_warehouse.name}'
            else:
                before_qty = product.qty or Decimal('0.00')
                location_label = '—'
            stock_rows.append({
                'product': product,
                'qty': qty_value,
                'before_qty': before_qty,
                'after_qty': before_qty - qty_value,
                'location_label': location_label,
            })
    if not item_rows:
        raise ValueError('กรุณาเลือกรายการสินค้าหรือกรอกรายละเอียดอย่างน้อย 1 รายการ')
    warehouse = next((row.get('warehouse') for row in item_rows if row.get('warehouse')), default_warehouse)
    discount_type, discount_percent, discount = _resolve_sales_discount(
        post_data, subtotal_before_discount,
    )
    discount_input = Decimal(str(post_data.get('discount') or '0').replace(',', '') or '0')
    if discount_input < 0:
        discount_input = Decimal('0.00')
    subtotal = subtotal_before_discount - discount
    vat = subtotal * vat_rate if use_vat else Decimal('0.00')
    total = subtotal + vat
    withholding_tax, wht_rate = _parse_sales_withholding(post_data, subtotal)
    other_fees = _parse_sales_other_fees(post_data)
    if withholding_tax + other_fees > total:
        raise ValueError('ภาษีหัก ณ ที่จ่ายและค่าธรรมเนียมรวมกันต้องไม่เกินยอดรวมใบกำกับ')
    use_wht = post_data.get('use_wht') == 'on'
    wht_rate_choice = post_data.get('wht_rate_choice', '')
    wht_amount_input = post_data.get('wht_amount', '')
    wht_rate_input = post_data.get('wht_rate', '')
    other_fees_input = post_data.get('other_fees', '')
    net_receivable = (total - withholding_tax - other_fees).quantize(Decimal('0.01'))
    fake_invoice = type(
        'PreviewInvoice', (),
        {
            'inv_no': 'PREVIEW', 'total': total, 'vat': vat,
            'withholding_tax': withholding_tax, 'other_fees': other_fees,
        },
    )()
    lines_raw = _build_sales_journal_lines(
        tenant, fake_invoice, subtotal, post_data=post_data, sale_mode=sale_mode,
        withholding_tax=withholding_tax, other_fees=other_fees,
    )
    journal_lines = []
    for code, desc, dr, cr in lines_raw:
        acc = Account.objects.filter(tenant=tenant, code=code).first()
        journal_lines.append({
            'account_code': code,
            'account_name': acc.name if acc else code,
            'debit': dr,
            'credit': cr,
        })
    account_values = _account_values_from_post(tenant, _sales_form_account_fields(tenant), post_data)
    return {
        'customer': customer,
        'sale_date': sale_date,
        'due_date': due_date,
        'discount': discount,
        'discount_type': discount_type,
        'discount_percent': discount_percent,
        'discount_input': discount_input,
        'use_vat': use_vat,
        'note': note,
        'project_name': project_name,
        'reference_doc': reference_doc,
        'print_signature': print_signature,
        'print_stamp': print_stamp,
        'salesperson': salesperson,
        'salesperson_id': salesperson.id if salesperson else '',
        'salesperson_label': (
            f'{salesperson.emp_no} — {salesperson.name}' if salesperson else ''
        ),
        'sale_mode': sale_mode,
        'sale_mode_label': {'credit': 'ขายเชื่อ', 'cash': 'ขายสด', 'transfer': 'โอนเงิน'}.get(sale_mode, sale_mode),
        'warehouse': warehouse,
        'warehouse_id': warehouse.id if warehouse else (default_warehouse.id if default_warehouse else ''),
        'warehouse_label': f'{warehouse.code} — {warehouse.name}' if warehouse else '',
        'items': item_rows,
        'stock_rows': stock_rows,
        'subtotal_before_discount': subtotal_before_discount,
        'subtotal': subtotal,
        'vat': vat,
        'total': total,
        'use_wht': use_wht,
        'withholding_tax': withholding_tax,
        'wht_rate': wht_rate,
        'wht_rate_choice': wht_rate_choice,
        'wht_amount_input': wht_amount_input,
        'wht_rate_input': wht_rate_input,
        'other_fees': other_fees,
        'other_fees_input': other_fees_input,
        'net_receivable': net_receivable,
        'journal_lines': journal_lines,
        'vat_type': vat_type,
        'account_values': account_values,
        'job_order_id': post_data.get('job_order_id', ''),
    }


def _serialize_credit_debit_invoice_option(inv):
    return {
        'value': str(inv.id),
        'text': f'{inv.inv_no} — {inv.customer.name} ({inv.idate:%d/%m/%Y})',
        'inv_no': inv.inv_no,
        'customer_id': str(inv.customer_id),
        'customer_name': inv.customer.name,
        'idate': inv.idate.isoformat(),
        'items': [
            {
                'description': item.description or (item.product.name if item.product_id else ''),
                'qty': str(item.qty or Decimal('0')),
                'price': str(item.price or Decimal('0')),
                'amount': str(item.amount or Decimal('0')),
                'unit': (item.unit or (item.product.unit if item.product_id else '') or '').strip(),
                'product_code': item.product.code if item.product_id else '',
                'product_name': item.product.name if item.product_id else '',
            }
            for item in inv.items.all()
        ],
    }


def credit_debit_invoice_search_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return JsonResponse({'results': []}, status=404)
    query = (request.GET.get('q') or '').strip()
    invoices_qs = (
        Invoice.objects.filter(tenant=request.tenant)
        .select_related('customer')
        .prefetch_related('items__product')
        .order_by('-id')
    )
    if query:
        invoices_qs = invoices_qs.filter(
            Q(inv_no__icontains=query)
            | Q(customer__name__icontains=query)
            | Q(reference_doc__icontains=query)
        )
    invoices = list(invoices_qs[:30])
    return JsonResponse({
        'results': [_serialize_credit_debit_invoice_option(inv) for inv in invoices],
    })


@transaction.atomic
def credit_debit_notes_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant
    vat_rate = get_tenant_vat_rate(tenant)

    if request.method == 'POST':
        from .rd_compliance import require_editor_for_post
        editor_block = require_editor_for_post(request)
        if editor_block:
            messages.error(request, editor_block)
            return _credit_debit_notes_redirect(request)
        note_type = request.POST.get('note_type', 'credit')
        customer_id = request.POST.get('customer_id')
        ndate = request.POST.get('ndate')
        ref_invoice_id = request.POST.get('ref_invoice_id') or None
        reason = (request.POST.get('reason') or '').strip()
        doc_name = 'ใบลดหนี้' if note_type == 'credit' else 'ใบเพิ่มหนี้'
        if not reason:
            messages.error(
                request,
                f'กรุณาระบุสาเหตุการออก{doc_name} ตามมาตรา 86/9 และ 86/10 แห่งประมวลรัษฎากร '
                'หากไม่ระบุ ระบบจะไม่บันทึกเอกสาร',
            )
            return _credit_debit_notes_redirect(request)
        if not ref_invoice_id:
            messages.error(request, f'{doc_name}ต้องอ้างอิงเลขที่และวันที่ใบกำกับภาษีเดิม')
            return _credit_debit_notes_redirect(request)
        use_vat = request.POST.get('use_vat') == 'on'
        from .tax_compliance import resolve_document_use_vat
        use_vat = resolve_document_use_vat(tenant, use_vat)
        vat_type = request.POST.get('vat_type', 'exclusive')
        descriptions = request.POST.getlist('description')
        qtys = request.POST.getlist('qty')
        prices = request.POST.getlist('price')

        customer = get_object_or_404(Customer, pk=customer_id, tenant=tenant)
        ref_invoice = Invoice.objects.filter(pk=ref_invoice_id, tenant=tenant).first() if ref_invoice_id else None
        if ref_invoice is None:
            messages.error(request, f'{doc_name}ต้องอ้างอิงใบกำกับภาษีเดิมที่อยู่ในระบบ')
            return _credit_debit_notes_redirect(request)

        gross = Decimal('0.00')
        item_rows = []
        for desc, qty, price in zip(descriptions, qtys, prices):
            if not desc.strip():
                continue
            qty_val = Decimal(qty or '0')
            price_val = Decimal(price or '0')
            amount = qty_val * price_val
            gross += amount
            item_rows.append((desc, qty_val, price_val, amount))

        if use_vat:
            if vat_type == 'inclusive':
                total = gross
                vat = (total * vat_rate / (1 + vat_rate)).quantize(Decimal('0.01'))
                subtotal = total - vat
            else:
                subtotal = gross
                vat = (subtotal * vat_rate).quantize(Decimal('0.01'))
                total = subtotal + vat
        else:
            subtotal = gross
            vat = Decimal('0.00')
            total = gross

        prefix = 'CN' if note_type == 'credit' else 'DN'
        note_no = next_no(prefix, CreditDebitNote, 'note_no', tenant)

        note = CreditDebitNote.objects.create(
            tenant=tenant, note_no=note_no, note_type=note_type,
            ndate=ndate, customer=customer, ref_invoice=ref_invoice,
            reason=reason, subtotal=subtotal, vat=vat, total=total,
            ref_inv_no=ref_invoice.inv_no,
            ref_inv_date=ref_invoice.idate,
            ref_subtotal=(ref_invoice.subtotal or Decimal('0.00')) - (ref_invoice.discount or Decimal('0.00')),
            ref_vat=ref_invoice.vat or Decimal('0.00'),
            ref_total=ref_invoice.total or Decimal('0.00'),
        )
        for desc, qty_val, price_val, amount in item_rows:
            CreditDebitNoteItem.objects.create(note=note, description=desc, qty=qty_val, price=price_val, amount=amount)

        ar_account = pick_account_code(tenant, 'journal_ar_account', request.POST, _resolve_ar_account, ['asset'])
        revenue_account = pick_account_code(tenant, 'journal_revenue_account', request.POST, _resolve_revenue_account, ['revenue'])
        vat_account = pick_account_code(tenant, 'journal_vat_output_account', request.POST, _resolve_vat_output_account, ['liability']) if vat > 0 else None
        if not ar_account or not revenue_account or (vat > 0 and not vat_account):
            messages.error(request, 'กรุณาเลือกบัญชีลูกหนี้ รายได้ และภาษีขายให้ครบ')
            return _credit_debit_notes_redirect(request)

        if note_type == 'credit':
            lines = [
                (revenue_account, f'CN {note_no}', subtotal, Decimal('0.00')),
                (ar_account, f'CN {note_no}', Decimal('0.00'), total),
            ]
            if vat > 0:
                lines.insert(1, (vat_account, f'VAT CN {note_no}', vat, Decimal('0.00')))
        else:
            lines = [
                (ar_account, f'DN {note_no}', total, Decimal('0.00')),
                (revenue_account, f'DN {note_no}', Decimal('0.00'), subtotal),
            ]
            if vat > 0:
                lines.insert(1, (vat_account, f'VAT DN {note_no}', Decimal('0.00'), vat))

        desc_label = f"{'เครดิตโน้ต' if note_type == 'credit' else 'เดบิตโน้ต'}: {customer.name} | {note_no}"
        journal = post_journal(ndate, desc_label, lines, ref_type=note_type, ref_id=str(note.id), tenant=tenant)
        note.journal = journal
        note.save(update_fields=['journal'])

        try:
            from .audit_trail import snapshot_credit_debit_note
            log_document_tax_audit(
                tenant=tenant,
                user=request.user,
                action='credit_debit.create',
                obj=note,
                object_type='CreditDebitNote',
                after_data=snapshot_credit_debit_note(note),
                request=request,
                reason=reason,
                summary=f'สร้าง{note.get_note_type_display()} {note_no}',
            )
        except Exception:
            pass

        messages.success(request, f'บันทึก {note.get_note_type_display()} {note_no} สำเร็จ')
        return _credit_debit_notes_redirect(request)

    filter_params = _list_date_filter_params(request)
    request.session['credit_debit_notes_filter'] = {
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
    }

    notes_qs = CreditDebitNote.objects.filter(tenant=tenant)
    if filter_params['filter_start']:
        notes_qs = notes_qs.filter(ndate__gte=filter_params['filter_start'])
    if filter_params['filter_end']:
        notes_qs = notes_qs.filter(ndate__lte=filter_params['filter_end'])
    notes = notes_qs.select_related('customer', 'ref_invoice').order_by('-id')
    customers = Customer.objects.filter(tenant=tenant).order_by('name')
    invoices = list(
        Invoice.objects.filter(tenant=tenant)
        .select_related('customer')
        .prefetch_related('items__product')
        .order_by('-id')[:100]
    )
    invoice_items_map = {}
    for inv in invoices:
        invoice_items_map[str(inv.id)] = _serialize_credit_debit_invoice_option(inv)
    return render(request, 'accounting/credit_debit_notes.html', {
        'section': 'credit_debit_notes',
        'notes': notes,
        'customers': customers,
        'invoices': invoices,
        'invoice_items_json': json.dumps(invoice_items_map, ensure_ascii=False),
        'today': date.today(),
        'note_form_account_fields': _note_form_account_fields(tenant),
        'vat_rate': vat_rate,
        'vat_rate_percent': (vat_rate * Decimal('100')).quantize(Decimal('0.01')),
        'date_filter': filter_params['date_filter'],
        'start_date': filter_params['start_date'],
        'end_date': filter_params['end_date'],
        'filter_start': filter_params['filter_start'],
        'filter_end': filter_params['filter_end'],
    })


def credit_debit_note_print_view(request, note_id):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    note = get_object_or_404(CreditDebitNote, pk=note_id, tenant=request.tenant)
    from .rd_compliance import mark_tax_original_print
    copy_label = mark_tax_original_print(
        note, count_field='print_count', at_field='original_printed_at',
    )
    items = note.items.all()
    company_settings = CompanySetting.objects.filter(tenant=request.tenant).first()
    doc_title = 'ใบลดหนี้' if note.note_type == 'credit' else 'ใบเพิ่มหนี้'
    ref_subtotal = note.ref_subtotal or Decimal('0.00')
    ref_vat = note.ref_vat or Decimal('0.00')
    if note.note_type == 'credit':
        correct_subtotal = ref_subtotal - (note.subtotal or Decimal('0.00'))
        correct_vat = ref_vat - (note.vat or Decimal('0.00'))
    else:
        correct_subtotal = ref_subtotal + (note.subtotal or Decimal('0.00'))
        correct_vat = ref_vat + (note.vat or Decimal('0.00'))
    return render(request, 'accounting/credit_debit_note_print.html', {
        'note': note,
        'items': items,
        'company_settings': company_settings,
        'doc_title': doc_title,
        'copy_label': copy_label,
        'ref_subtotal': ref_subtotal,
        'ref_vat': ref_vat,
        'correct_subtotal': correct_subtotal,
        'correct_vat': correct_vat,
        'value_diff': (note.subtotal or Decimal('0.00')),
        'vat_diff': (note.vat or Decimal('0.00')),
    })
