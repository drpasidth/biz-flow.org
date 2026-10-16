"""Sidebar nav registry and Custom Menu (show/hide built-in items)."""
from __future__ import annotations

from .permissions import NAV_FEATURE_MAP, user_has_feature_permission
from .services import is_tenant_admin_member

# Groups and items matching templates/accounting/base.html
SIDEBAR_GROUPS = (
    {
        'key': 'home',
        'label_key': 'nav.group.home',
        'items': (
            {'key': 'dashboard', 'label_key': 'nav.dashboard'},
        ),
    },
    {
        'key': 'settings',
        'label_key': 'nav.group.settings',
        'items': (
            {'key': 'user_management', 'label_key': 'nav.user_management', 'admin_only': True},
            {'key': 'activity_log', 'label_key': 'nav.activity_log', 'admin_only': True},
            {'key': 'tenant_backup', 'label_key': 'nav.tenant_backup', 'admin_only': True},
            {'key': 'security_incidents', 'label_key': 'nav.security_incidents', 'superuser_only': True},
            {'key': 'audit_trail', 'label_key': 'nav.audit_trail', 'audit_trail': True},
            {'key': 'company_settings', 'label_key': 'nav.company_settings'},
            {'key': 'custom_menu', 'label_key': 'nav.custom_menu', 'admin_only': True},
            {'key': 'accounts', 'label_key': 'nav.accounts'},
            {'key': 'currencies', 'label_key': 'nav.currencies'},
            {'key': 'fixed_assets', 'label_key': 'nav.fixed_assets'},
        ),
    },
    {
        'key': 'journals',
        'label_key': 'nav.group.journals',
        'items': (
            {'key': 'journals', 'label_key': 'nav.journals'},
            {'key': 'virtual_journals', 'label_key': 'nav.virtual_journals'},
            {'key': 'auto_journal', 'label_key': 'nav.auto_journal'},
            {'key': 'ai_ocr_journal', 'label_key': 'nav.ai_ocr_journal'},
        ),
    },
    {
        'key': 'contacts',
        'label_key': 'nav.group.contacts',
        'items': (
            {'key': 'contacts', 'label_key': 'nav.contacts'},
            {'key': 'inventory', 'label_key': 'nav.inventory'},
            {'key': 'stock_issue_receive', 'label_key': 'nav.stock_issue_receive'},
            {'key': 'inventory_reports', 'label_key': 'nav.inventory_reports'},
        ),
    },
    {
        'key': 'sales',
        'label_key': 'nav.group.sales',
        'items': (
            {'key': 'sales', 'label_key': 'nav.sales'},
            {'key': 'sales_receivables', 'label_key': 'nav.sales_receivables'},
            {'key': 'installment_plans', 'label_key': 'nav.installment_plans'},
            {'key': 'quotations', 'label_key': 'nav.quotations'},
            {'key': 'sales_orders', 'label_key': 'nav.sales_orders'},
            {'key': 'delivery_notes', 'label_key': 'nav.delivery_notes'},
            {'key': 'sales_history', 'label_key': 'nav.sales_history'},
            {'key': 'online_orders_sales', 'label_key': 'nav.online_orders', 'perm_key': 'ecommerce_settings'},
            {'key': 'credit_debit_notes', 'label_key': 'nav.credit_debit_notes'},
            {'key': 'tax_reports_sales', 'label_key': 'nav.tax_reports_sales', 'perm_key': 'tax_reports'},
        ),
    },
    {
        'key': 'ecommerce',
        'label_key': 'nav.group.ecommerce',
        'group_perm_key': 'ecommerce_settings',
        'items': (
            {'key': 'online_orders', 'label_key': 'nav.online_orders', 'perm_key': 'ecommerce_settings'},
            {'key': 'ecommerce_settings', 'label_key': 'nav.ecommerce_settings', 'perm_key': 'ecommerce_settings'},
            {'key': 'ecommerce_inbox', 'label_key': 'nav.ecommerce_inbox', 'perm_key': 'ecommerce_settings'},
            {'key': 'ecommerce_products_manage', 'label_key': 'nav.ecommerce_products', 'perm_key': 'ecommerce_settings'},
            {'key': 'ecommerce_sales_report', 'label_key': 'nav.ecommerce_sales_report', 'perm_key': 'ecommerce_settings'},
            {'key': 'online_products_home', 'label_key': 'nav.ecommerce_home', 'perm_key': 'ecommerce_settings'},
        ),
    },
    {
        'key': 'purchases',
        'label_key': 'nav.group.purchases',
        'items': (
            {'key': 'purchase_orders', 'label_key': 'nav.purchase_orders'},
            {'key': 'goods_receipts', 'label_key': 'nav.goods_receipts'},
            {'key': 'purchases', 'label_key': 'nav.purchases'},
            {'key': 'purchase_history', 'label_key': 'nav.purchase_history', 'perm_key': 'purchases'},
            {'key': 'electricity_bills', 'label_key': 'nav.electricity_bills'},
            {'key': 'tax_reports_purchase', 'label_key': 'nav.tax_reports_purchase', 'perm_key': 'tax_reports'},
        ),
    },
    {
        'key': 'costing',
        'label_key': 'nav.group.costing',
        'items': (
            {'key': 'job_orders', 'label_key': 'nav.job_orders'},
            {'key': 'overhead_pools', 'label_key': 'nav.overhead_pools'},
            {'key': 'overhead_allocate', 'label_key': 'nav.overhead_allocate'},
        ),
    },
    {
        'key': 'finance',
        'label_key': 'nav.group.finance',
        'items': (
            {'key': 'finance_hub', 'label_key': 'nav.finance_hub'},
            {'key': 'payments', 'label_key': 'nav.payments'},
            {'key': 'customer_deposits', 'label_key': 'nav.customer_deposits'},
            {'key': 'vendor_deposits', 'label_key': 'nav.vendor_deposits'},
            {'key': 'petty_cash', 'label_key': 'nav.petty_cash'},
            {'key': 'bank_reconciliation', 'label_key': 'nav.bank_reconciliation'},
            {'key': 'payment_vouchers', 'label_key': 'nav.payment_vouchers'},
            {'key': 'receipt_vouchers', 'label_key': 'nav.receipt_vouchers'},
            {'key': 'payroll', 'label_key': 'nav.payroll'},
            {'key': 'wht_reports', 'label_key': 'nav.wht_reports'},
            {'key': 'etax_documents', 'label_key': 'nav.etax_documents'},
        ),
    },
    {
        'key': 'reports',
        'label_key': 'nav.group.reports',
        'items': (
            {'key': 'business_analysis', 'label_key': 'nav.business_analysis'},
            {'key': 'sales_analysis', 'label_key': 'nav.sales_analysis'},
            {'key': 'ar_aging', 'label_key': 'nav.ar_aging'},
            {'key': 'ap_aging', 'label_key': 'nav.ap_aging'},
            {'key': 'budget_analysis', 'label_key': 'nav.budget_analysis'},
            {'key': 'reports', 'label_key': 'nav.reports'},
            {'key': 'system_flowchart', 'label_key': 'nav.system_flowchart', 'always': True},
            {'key': 'auditor_pack', 'label_key': 'nav.auditor_pack'},
            {'key': 'dbd_xbrl', 'label_key': 'nav.dbd_xbrl'},
            {'key': 'job_cost_report', 'label_key': 'nav.job_cost_report'},
            {'key': 'manual', 'label_key': 'nav.manual', 'always': True},
            {'key': 'manual_word', 'label_key': 'nav.manual_word', 'always': True},
        ),
    },
    {
        'key': 'documents',
        'label_key': 'nav.group.documents',
        'superuser_only': True,
        'items': (
            {'key': 'document_download', 'label_key': 'nav.doc_download', 'superuser_only': True},
            {'key': 'document_upload', 'label_key': 'nav.doc_upload', 'superuser_only': True},
            {'key': 'app_version', 'label_key': 'nav.app_version', 'superuser_only': True},
        ),
    },
)


def all_sidebar_item_keys():
    keys = []
    for group in SIDEBAR_GROUPS:
        for item in group['items']:
            keys.append(item['key'])
    return keys


def _item_perm_key(item):
    return item.get('perm_key') or item['key']


def user_can_see_sidebar_item(request, tenant, item, nav_can=None):
    """Whether user would see this item before Custom Menu hiding."""
    user = request.user
    if item.get('superuser_only'):
        return user.is_superuser
    if item.get('admin_only'):
        return is_tenant_admin_member(user, tenant)
    if item.get('audit_trail'):
        nc = nav_can or {}
        return is_tenant_admin_member(user, tenant) or nc.get('audit_trail') or nc.get('tax_reports')
    if item.get('always'):
        return True
    perm_key = _item_perm_key(item)
    feature_key = NAV_FEATURE_MAP.get(perm_key, perm_key)
    return user_has_feature_permission(user, tenant, feature_key, 'view')


def sidebar_groups_for_user(request, tenant, nav_can):
    """Groups/items the current user may configure (permission-aware)."""
    from .ui_i18n import get_request_language, nav_label, translate
    lang = get_request_language(request)
    groups = []
    for group in SIDEBAR_GROUPS:
        if group.get('superuser_only') and not request.user.is_superuser:
            continue
        if group.get('group_perm_key'):
            pk = group['group_perm_key']
            if not nav_can.get(pk):
                continue
        visible_items = []
        for item in group['items']:
            if not user_can_see_sidebar_item(request, tenant, item, nav_can):
                continue
            visible_items.append({
                'key': item['key'],
                'label': nav_label(item['label_key'], lang),
            })
        if not visible_items:
            continue
        groups.append({
            'key': group['key'],
            'label': translate(group['label_key'], lang),
            'items': visible_items,
        })
    return groups


def apply_sidebar_customization(nav_can, company_setting, request, tenant):
    """Extend nav_can for special keys and apply hidden list."""
    user = request.user
    hidden = set()
    customized = False
    if company_setting:
        customized = bool(getattr(company_setting, 'sidebar_menu_customized', False))
        if customized:
            hidden = set(getattr(company_setting, 'sidebar_hidden_nav_keys', None) or [])

    # Pseudo keys used in base.html
    nav_can['user_management'] = is_tenant_admin_member(user, tenant)
    nav_can['activity_log'] = is_tenant_admin_member(user, tenant)
    nav_can['tenant_backup'] = is_tenant_admin_member(user, tenant)
    nav_can['custom_menu'] = is_tenant_admin_member(user, tenant)
    nav_can['security_incidents'] = user.is_superuser
    nav_can['document_download'] = user.is_superuser
    nav_can['document_upload'] = user.is_superuser
    nav_can['app_version'] = user.is_superuser
    nav_can['system_flowchart'] = True
    nav_can['manual'] = True
    nav_can['manual_word'] = True
    nav_can['online_orders_sales'] = nav_can.get('ecommerce_settings', False)
    nav_can['online_orders'] = nav_can.get('ecommerce_settings', False)
    nav_can['ecommerce_inbox'] = nav_can.get('ecommerce_settings', False)
    nav_can['ecommerce_products_manage'] = nav_can.get('ecommerce_settings', False)
    nav_can['ecommerce_sales_report'] = nav_can.get('ecommerce_settings', False)
    nav_can['online_products_home'] = nav_can.get('ecommerce_settings', False)
    nav_can['purchase_history'] = nav_can.get('purchases', False)
    nav_can['tax_reports_sales'] = nav_can.get('tax_reports', False)
    nav_can['tax_reports_purchase'] = nav_can.get('tax_reports', False)
    nav_can['audit_trail'] = (
        is_tenant_admin_member(user, tenant)
        or nav_can.get('audit_trail')
        or nav_can.get('tax_reports')
    )

    if customized:
        for key in hidden:
            nav_can[key] = False

    return customized, hidden
