"""Feature-based CRUD permissions per tenant user."""

from django.core.cache import cache

PERM_ACTIONS = ('view', 'create', 'update', 'delete')

FEATURES = [
    ('dashboard', 'Dashboard', 'home'),
    ('company_settings', 'ตั้งค่าบริษัท', 'settings'),
    ('fiscal_years', 'ปีงบประมาณ', 'settings'),
    ('accounts', 'ผังบัญชี', 'settings'),
    ('currencies', 'สกุลเงิน / อัตราแลกเปลี่ยน', 'settings'),
    ('fixed_assets', 'ทะเบียนสินทรัพย์', 'settings'),
    ('journals', 'บันทึกรายการ', 'journals'),
    ('virtual_journals', 'สมุดรายวันเสมือน', 'journals'),
    ('auto_journal', 'บันทึกอัตโนมัติ', 'journals'),
    ('ai_assistant', 'AI Assistant', 'journals'),
    ('ai_ocr_journal', 'AI-OCR อ่านใบเสร็จ/ใบกำกับ', 'journals'),
    ('contacts', 'ลูกค้า/คู่ค้า', 'contacts'),
    ('inventory', 'สต็อคสินค้า', 'contacts'),
    ('inventory_reports', 'รายงานสินค้า', 'contacts'),
    ('sales', 'การขาย', 'sales'),
    ('ecommerce', 'Ecommerce', 'sales'),
    ('purchases', 'การซื้อ', 'purchases'),
    ('electricity_bills', 'ค่าไฟฟ้า', 'purchases'),
    ('payments', 'รับ-จ่ายชำระ', 'finance'),
    ('customer_deposits', 'เงินมัดจำลูกค้า', 'finance'),
    ('vendor_deposits', 'จ่ายเงินมัดจำ', 'finance'),
    ('petty_cash', 'เงินสดย่อย', 'finance'),
    ('bank_reconciliation', 'งบกระทบยอดธนาคาร', 'finance'),
    ('payment_vouchers', 'ใบสำคัญจ่าย', 'finance'),
    ('receipt_vouchers', 'ใบสำคัญรับ', 'finance'),
    ('payroll', 'ค่าจ้าง', 'finance'),
    ('finance_hub', 'ศูนย์การเงินและภาษี', 'finance'),
    ('tax_reports', 'รายงานภาษีซื้อ-ขาย', 'finance'),
    ('etax_ereceipt', 'e-Tax Invoice / e-Receipt', 'finance'),
    ('wht_reports', 'ภาษีหัก ณ ที่จ่าย', 'finance'),
    ('audit_trail', 'Audit Trail (กรมสรรพากร)', 'finance'),
    ('reports', 'งบการเงิน', 'reports'),
    ('auditor_pack', 'สรุปรายงานผู้ตรวจสอบ', 'reports'),
    ('dbd_xbrl', 'สร้างไฟล์ XBRL (DBD)', 'reports'),
    ('business_analysis', 'รายงานวิเคราะห์ธุรกิจ', 'reports'),
    ('job_costing', 'ต้นทุนการผลิต', 'costing'),
]

FEATURE_KEYS = {key for key, _label, _group in FEATURES}

# Default feature keys for each package code (used when seeding)
DEFAULT_PACKAGE_FEATURES = {
    'starter': [
        'dashboard', 'company_settings', 'fiscal_years', 'accounts',
        'journals', 'contacts', 'sales', 'purchases', 'reports',
    ],
    'business': [
        'dashboard', 'company_settings', 'fiscal_years', 'accounts', 'fixed_assets',
        'journals', 'virtual_journals', 'auto_journal', 'ai_assistant', 'contacts', 'inventory', 'inventory_reports',
        'sales', 'purchases', 'electricity_bills', 'payments', 'customer_deposits',
        'ecommerce',
        'vendor_deposits', 'petty_cash', 'bank_reconciliation', 'payment_vouchers', 'receipt_vouchers', 'payroll', 'finance_hub', 'tax_reports', 'etax_ereceipt', 'wht_reports', 'audit_trail',
        'reports', 'dbd_xbrl', 'business_analysis', 'currencies',
    ],
    'enterprise': sorted(FEATURE_KEYS),
}

FEATURE_GROUPS = [
    ('home', 'หน้าหลัก'),
    ('settings', 'ตั้งค่า'),
    ('journals', 'บันทึกบัญชี'),
    ('contacts', 'ลูกค้า & สินค้า'),
    ('sales', 'การขาย'),
    ('purchases', 'การซื้อ'),
    ('finance', 'การเงิน'),
    ('costing', 'ต้นทุนการผลิต'),
    ('reports', 'รายงาน'),
]

URL_FEATURE_MAP = {
    'accounting:dashboard': 'dashboard',
    'accounting:dashboard_charts_api': 'dashboard',
    'accounting:company_settings': 'company_settings',
    'accounting:custom_menu': 'company_settings',
    'accounting:company_settings_export_sql': 'company_settings',
    'accounting:company_settings_import_sql': 'company_settings',
    'accounting:tenant_backup': 'company_settings',
    'accounting:tenant_backup_export': 'company_settings',
    'accounting:tenant_backup_status': 'company_settings',
    'accounting:tenant_backup_download': 'company_settings',
    'accounting:tenant_backup_evidence': 'company_settings',
    'accounting:dsar_rights': 'company_settings',
    'accounting:fiscal_years': 'fiscal_years',
    'accounting:clear_transactions': 'fiscal_years',
    'accounting:reset_tenant_data': 'fiscal_years',
    'accounting:accounts': 'accounts',
    'accounting:currencies': 'currencies',
    'accounting:export_chart_of_accounts_template': 'accounts',
    'accounting:export_chart_of_accounts': 'accounts',
    'accounting:export_account_ledger_excel': 'accounts',
    'accounting:export_account_ledger_pdf': 'accounts',
    'accounting:fixed_assets': 'fixed_assets',
    'accounting:journals': 'journals',
    'accounting:virtual_journals': 'virtual_journals',
    'accounting:journal_attach_qr': 'journals',
    'accounting:journal_mobile_attach': 'journals',
    'accounting:export_journal_entry_excel': 'journals',
    'accounting:export_journal_entry_pdf': 'journals',
    'accounting:auto_journal': 'auto_journal',
    'accounting:contacts': 'contacts',
    'accounting:export_contacts_excel': 'contacts',
    'accounting:inventory': 'inventory',
    'accounting:inventory_product_detail': 'inventory',
    'accounting:inventory_product_detail_pdf': 'inventory',
    'accounting:inventory_product_detail_qr': 'inventory',
    'accounting:export_products_excel': 'inventory',
    'accounting:delete_product': 'inventory',
    'accounting:export_stock_moves_excel': 'inventory',
    'accounting:stock_issue_receive': 'inventory',
    'accounting:inventory_reports': 'inventory_reports',
    'accounting:sales': 'sales',
    'accounting:ecommerce_settings': 'ecommerce',
    'accounting:ecommerce_layout_builder': 'ecommerce',
    'accounting:ecommerce_inbox': 'ecommerce',
    'accounting:online_orders': 'ecommerce',
    'accounting:ecommerce_products_manage': 'ecommerce',
    'accounting:ecommerce_sales_report': 'ecommerce',
    'accounting:online_products': 'ecommerce',
    'accounting:online_contact_submit': 'ecommerce',
    'accounting:online_category': 'ecommerce',
    'accounting:online_product_detail': 'ecommerce',
    'accounting:online_add_to_cart': 'ecommerce',
    'accounting:online_cart': 'ecommerce',
    'accounting:online_checkout': 'ecommerce',
    'accounting:online_payment': 'ecommerce',
    'accounting:sales_receivables': 'sales',
    'accounting:installment_plans': 'sales',
    'accounting:installment_plan_detail': 'sales',
    'accounting:sales_history': 'sales',
    'accounting:edit_invoice': 'sales',
    'accounting:edit_receipt': 'sales',
    'accounting:withholding_tax_certificate_form': 'sales',
    'accounting:withholding_tax_certificate_print': ('sales', 'purchases', 'wht_reports'),
    'accounting:wht_next_certificate_no': ('sales', 'purchases', 'wht_reports'),
    'accounting:invoice_print': 'sales',
    'accounting:abb_tax_invoice_print': 'sales',
    'accounting:billing_note_print': 'sales',
    'accounting:combined_billing_note_print': 'sales',
    'accounting:delivery_note_print': 'sales',
    'accounting:warehouse_issue_print': 'sales',
    'accounting:receipt_print': 'sales',
    'accounting:sales_receipt_voucher_print': ('sales', 'payments'),
    'accounting:quotations': 'sales',
    'accounting:edit_quotation': 'sales',
    'accounting:duplicate_quotation': 'sales',
    'accounting:convert_quotation_to_invoice': 'sales',
    'accounting:convert_quotation_to_sales_order': 'sales',
    'accounting:quotation_print': 'sales',
    'accounting:sales_orders': 'sales',
    'accounting:sales_order_detail': 'sales',
    'accounting:sales_order_print': 'sales',
    'accounting:create_delivery_note_from_so': 'sales',
    'accounting:convert_sales_order_to_invoice': 'sales',
    'accounting:delivery_notes': 'sales',
    'accounting:delivery_note_detail': 'sales',
    'accounting:delivery_note_print_standalone': 'sales',
    'accounting:stock_issue_dn_list': 'inventory',
    'accounting:delivery_note_issue': 'inventory',
    'accounting:delivery_note_issue_slip': 'inventory',
    'accounting:goods_receipts': 'purchases',
    'accounting:create_grn_from_purchase': 'purchases',
    'accounting:goods_receipt_detail': 'purchases',
    'accounting:goods_receipt_print': 'purchases',
    'accounting:credit_debit_notes': 'sales',
    'accounting:credit_debit_note_print': 'sales',
    'accounting:purchases': 'purchases',
    'accounting:purchase_orders': 'purchases',
    'accounting:duplicate_purchase_order': 'purchases',
    'accounting:edit_purchase': 'purchases',
    'accounting:print_purchase': 'purchases',
    'accounting:delete_purchase': 'purchases',
    'accounting:cancel_purchase': 'purchases',
    'accounting:purchase_withholding_tax': 'purchases',
    'accounting:electricity_bills': 'electricity_bills',
    'accounting:export_electricity_bill_pdf': 'electricity_bills',
    'accounting:payments': 'payments',
    'accounting:payment_print': 'payments',
    'accounting:customer_deposits': 'customer_deposits',
    'accounting:customer_deposit_print': 'customer_deposits',
    'accounting:vendor_deposits': 'vendor_deposits',
    'accounting:vendor_deposit_print': 'vendor_deposits',
    'accounting:petty_cash': 'petty_cash',
    'accounting:petty_cash_voucher_print': 'petty_cash',
    'accounting:petty_cash_voucher_edit_qr': 'petty_cash',
    'accounting:bank_reconciliation': 'bank_reconciliation',
    'accounting:bank_recon_detail': 'bank_reconciliation',
    'accounting:payment_vouchers': 'payment_vouchers',
    'accounting:payment_voucher_print': 'payment_vouchers',
    'accounting:payment_voucher_edit_qr': 'payment_vouchers',
    'accounting:payment_voucher_attach_qr': 'payment_vouchers',
    'accounting:payment_voucher_withholding_tax': 'payment_vouchers',
    'accounting:receipt_vouchers': 'receipt_vouchers',
    'accounting:receipt_voucher_print': 'receipt_vouchers',
    'accounting:receipt_voucher_edit_qr': 'receipt_vouchers',
    'accounting:receipt_voucher_attach_qr': 'receipt_vouchers',
    'accounting:payroll': 'payroll',
    'accounting:payroll_slip_print': 'payroll',
    'accounting:finance_hub': 'finance_hub',
    'accounting:tax_month_close': 'finance_hub',
    'accounting:tax_month_close_print': 'finance_hub',
    'accounting:tax_reports': 'tax_reports',
    'accounting:etax_documents': 'etax_ereceipt',
    'accounting:etax_download_xml': 'etax_ereceipt',
    'accounting:etax_download_pdf': 'etax_ereceipt',
    'accounting:etax_preview': 'etax_ereceipt',
    'accounting:wht_reports': 'wht_reports',
    'accounting:audit_trail': 'audit_trail',
    'accounting:export_rd_prep_vat_zip': 'tax_reports',
    'accounting:export_rd_prep_vat_summary_txt': 'tax_reports',
    'accounting:export_rd_prep_sales_vat_txt': 'tax_reports',
    'accounting:export_rd_prep_purchase_vat_txt': 'tax_reports',
    'accounting:export_rd_prep_sales_vat_csv': 'tax_reports',
    'accounting:export_rd_prep_purchase_vat_csv': 'tax_reports',
    'accounting:export_monthly_vat_excel': 'tax_reports',
    'accounting:export_monthly_sales_vat_pdf': 'tax_reports',
    'accounting:export_monthly_purchase_vat_pdf': 'tax_reports',
    'accounting:export_rd_prep_wht_zip': 'wht_reports',
    'accounting:export_rd_prep_combined_zip': 'finance_hub',
    'accounting:export_rd_prep_pnd1_txt': 'wht_reports',
    'accounting:export_rd_prep_pnd1k_txt': 'wht_reports',
    'accounting:export_rd_prep_pnd2_txt': 'wht_reports',
    'accounting:export_rd_prep_pnd3_txt': 'wht_reports',
    'accounting:export_rd_prep_pnd53_txt': 'wht_reports',
    'accounting:export_rd_prep_pnd54_txt': 'wht_reports',
    'accounting:reports': 'reports',
    'accounting:auditor_pack': 'auditor_pack',
    'accounting:export_auditor_pack_zip': 'auditor_pack',
    'accounting:dbd_xbrl': 'dbd_xbrl',
    'accounting:export_dbd_xbrl_zip': 'dbd_xbrl',
    'accounting:export_trial_balance_excel': 'reports',
    'accounting:export_trial_balance_pdf': 'reports',
    'accounting:export_income_statement_excel': 'reports',
    'accounting:export_income_statement_pdf': 'reports',
    'accounting:export_balance_sheet_excel': 'reports',
    'accounting:export_balance_sheet_pdf': 'reports',
    'accounting:export_proforma_balance_sheet_excel': 'reports',
    'accounting:export_cash_flow_excel': 'reports',
    'accounting:export_financial_ratios_excel': 'reports',
    'accounting:export_financial_ratios_pdf': 'reports',
    'accounting:business_analysis': 'business_analysis',
    'accounting:sales_analysis': 'business_analysis',
    'accounting:ar_aging': 'business_analysis',
    'accounting:ap_aging': 'business_analysis',
    'accounting:budget_analysis': 'business_analysis',
    'accounting:job_orders': 'job_costing',
    'accounting:job_order_detail': 'job_costing',
    'accounting:job_order_print': 'job_costing',
    'accounting:delete_job_order': 'job_costing',
    'accounting:overhead_pools': 'job_costing',
    'accounting:overhead_allocate': 'job_costing',
    'accounting:job_cost_report': 'job_costing',
    'accounting:export_job_cost_report_pdf': 'job_costing',
    'accounting:ai_chat': 'ai_assistant',
    'accounting:ai_post_journal': 'ai_assistant',
    'accounting:ai_ocr_journal': 'ai_ocr_journal',
    'accounting:ai_ocr_journal_qr': 'ai_ocr_journal',
    'accounting:ai_ocr_journal_api': 'ai_ocr_journal',
    'accounting:ai_ocr_saved_file': 'ai_ocr_journal',
}

EXEMPT_URL_NAMES = {
    'accounting:select_fiscal_year',
    'accounting:manual_accounting',
    'accounting:manual_accounting_docx',
    'accounting:manual_pdpa_tenant',
    'accounting:manual_pdpa_download_tenant',
    'accounting:manual_pdpa_html_download_tenant',
    'accounting:user_management',
    'accounting:activity_log',
    'accounting:tenant_backup',
    'accounting:tenant_backup_export',
    'accounting:tenant_backup_status',
    'accounting:tenant_backup_download',
    'accounting:tenant_backup_evidence',
    'accounting:set_language',
    'accounting:document_download',
    'accounting:document_file_download',
    'accounting:document_upload',
    'accounting:app_version',
    'accounting:support_feedback',
    'accounting:package_renew',
    'accounting:package_payment',
    'accounting:package_payment_slip',
    'accounting:package_quotation_request',
    'accounting:package_quotation_preview',
    'accounting:package_quotation_confirm',
    'accounting:package_quotation_print',
    # Public E-Shop storefront (guests + logged-in staff must always access)
    'accounting:online_products',
    'accounting:online_about',
    'accounting:online_contact_page',
    'accounting:online_contact_submit',
    'accounting:online_category',
    'accounting:online_product_detail',
    'accounting:online_add_to_cart',
    'accounting:online_cart',
    'accounting:online_checkout',
    'accounting:online_payment',
}

NAV_FEATURE_MAP = {
    'dashboard': 'dashboard',
    'company_settings': 'company_settings',
    'custom_menu': 'company_settings',
    'fiscal_years': 'fiscal_years',
    'accounts': 'accounts',
    'currencies': 'currencies',
    'fixed_assets': 'fixed_assets',
    'journals': 'journals',
    'virtual_journals': 'virtual_journals',
    'auto_journal': 'auto_journal',
    'ai_ocr_journal': 'ai_ocr_journal',
    'contacts': 'contacts',
    'inventory': 'inventory',
    'stock_issue_receive': 'inventory',
    'inventory_reports': 'inventory_reports',
    'sales': 'sales',
    'ecommerce_settings': 'ecommerce',
    'ecommerce_layout_builder': 'ecommerce',
    'ecommerce_inbox': 'ecommerce',
    'online_orders': 'ecommerce',
    'ecommerce_sales_report': 'ecommerce',
    'sales_receivables': 'sales',
    'installment_plans': 'sales',
    'quotations': 'sales',
    'sales_orders': 'sales',
    'delivery_notes': 'sales',
    'sales_history': 'sales',
    'credit_debit_notes': 'sales',
    'tax_reports': 'tax_reports',
    'etax_documents': 'etax_ereceipt',
    'purchases': 'purchases',
    'purchase_orders': 'purchases',
    'goods_receipts': 'purchases',
    'electricity_bills': 'electricity_bills',
    'job_orders': 'job_costing',
    'overhead_pools': 'job_costing',
    'overhead_allocate': 'job_costing',
    'finance_hub': 'finance_hub',
    'payments': 'payments',
    'customer_deposits': 'customer_deposits',
    'vendor_deposits': 'vendor_deposits',
    'petty_cash': 'petty_cash',
    'bank_reconciliation': 'bank_reconciliation',
    'payment_vouchers': 'payment_vouchers',
    'receipt_vouchers': 'receipt_vouchers',
    'payroll': 'payroll',
    'wht_reports': 'wht_reports',
    'audit_trail': 'audit_trail',
    'business_analysis': 'business_analysis',
    'sales_analysis': 'business_analysis',
    'ar_aging': 'business_analysis',
    'ap_aging': 'business_analysis',
    'budget_analysis': 'business_analysis',
    'reports': 'reports',
    'auditor_pack': 'auditor_pack',
    'dbd_xbrl': 'dbd_xbrl',
    'job_cost_report': 'job_costing',
}


def _cache_key(user_id, tenant_id):
    return f'feature_perms:{tenant_id}:{user_id}'


def invalidate_user_permissions(user, tenant):
    if not user or not tenant:
        return
    cache.delete(_cache_key(user.pk, tenant.pk))


def invalidate_tenant_permissions(tenant):
    if not tenant:
        return
    for profile in tenant.user_profiles.select_related('user').all():
        invalidate_user_permissions(profile.user, tenant)


def provision_user_package_permissions(tenant, user, *, overwrite_empty=False):
    """Grant CRUD permissions for all features included in the tenant package."""
    from .models import UserFeaturePermission, UserProfile
    from .services import is_tenant_admin_user

    if not tenant or not user or not getattr(user, 'is_authenticated', False):
        return
    if is_tenant_admin_user(user, tenant):
        return
    # Refuse to create permission rows for users with no membership on this tenant.
    if not user.is_superuser and not UserProfile.objects.filter(user=user, tenant=tenant).exists():
        return

    allowed = tenant.enabled_feature_keys()
    rows = list(UserFeaturePermission.objects.filter(tenant=tenant, user=user))
    if not rows:
        overwrite_empty = True
    elif overwrite_empty and not any(row.can_view for row in rows if row.feature_key in allowed):
        UserFeaturePermission.objects.filter(tenant=tenant, user=user).delete()
        rows = []
        overwrite_empty = True

    if not overwrite_empty:
        existing = {row.feature_key for row in rows}
        missing = [key for key in allowed if key not in existing]
        if missing:
            UserFeaturePermission.objects.bulk_create([
                UserFeaturePermission(
                    tenant=tenant,
                    user=user,
                    feature_key=key,
                    can_view=True,
                    can_create=True,
                    can_update=True,
                    can_delete=True,
                )
                for key in missing
            ])
        UserFeaturePermission.objects.filter(tenant=tenant, user=user).exclude(feature_key__in=allowed).delete()
        invalidate_user_permissions(user, tenant)
        return

    UserFeaturePermission.objects.filter(tenant=tenant, user=user).delete()
    UserFeaturePermission.objects.bulk_create([
        UserFeaturePermission(
            tenant=tenant,
            user=user,
            feature_key=key,
            can_view=True,
            can_create=True,
            can_update=True,
            can_delete=True,
        )
        for key in allowed
    ])
    invalidate_user_permissions(user, tenant)


def sync_tenant_package_permissions(tenant):
    """Ensure every non-admin user has permissions for all package features."""
    if not tenant:
        return
    for profile in tenant.user_profiles.select_related('user').all():
        if profile.role == 'tenant_admin':
            continue
        provision_user_package_permissions(tenant, profile.user, overwrite_empty=False)


def get_tenant_package_features(tenant):
    """Feature keys allowed by the tenant's package (and trial status)."""
    if not tenant:
        return set(FEATURE_KEYS)
    return tenant.enabled_feature_keys()


def load_user_permissions(user, tenant):
    from .models import UserFeaturePermission, UserProfile
    from .services import is_tenant_admin_user

    if not user or not getattr(user, 'is_authenticated', False) or not tenant:
        return {}

    package_features = get_tenant_package_features(tenant)

    if is_tenant_admin_user(user, tenant):
        return {
            key: {f'can_{action}': True for action in PERM_ACTIONS}
            for key in package_features
        }

    # Never auto-provision permissions for users who are not members of this tenant.
    if not UserProfile.objects.filter(user=user, tenant=tenant).exists():
        return {}

    if not UserFeaturePermission.objects.filter(tenant=tenant, user=user).exists():
        provision_user_package_permissions(tenant, user, overwrite_empty=True)

    cached = cache.get(_cache_key(user.pk, tenant.pk))
    # แคชที่ยังไม่มีฟีเจอร์ใหม่ของแพ็กเกจ (เช่นเพิ่งเพิ่มฟีเจอร์) ต้องคำนวณใหม่ทันที
    if cached is not None and not (set(package_features) - set(cached)):
        return {key: perms for key, perms in cached.items() if key in package_features}

    rows = UserFeaturePermission.objects.filter(tenant=tenant, user=user)
    existing_keys = {row.feature_key for row in rows}
    missing_keys = [key for key in package_features if key not in existing_keys]
    if missing_keys:
        UserFeaturePermission.objects.bulk_create([
            UserFeaturePermission(
                tenant=tenant,
                user=user,
                feature_key=key,
                can_view=True,
                can_create=True,
                can_update=True,
                can_delete=True,
            )
            for key in missing_keys
        ])
        rows = UserFeaturePermission.objects.filter(tenant=tenant, user=user)
    perms = {}
    for row in rows:
        if row.feature_key not in package_features:
            continue
        perms[row.feature_key] = {
            'can_view': row.can_view,
            'can_create': row.can_create,
            'can_update': row.can_update,
            'can_delete': row.can_delete,
        }
    cache.set(_cache_key(user.pk, tenant.pk), perms, timeout=300)
    return perms


def user_has_feature_permission(user, tenant, feature_key, action='view'):
    from .services import is_tenant_admin_user

    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if feature_key not in get_tenant_package_features(tenant):
        return False
    if is_tenant_admin_user(user, tenant):
        return True
    if action not in PERM_ACTIONS:
        action = 'view'
    perms = load_user_permissions(user, tenant)
    feature = perms.get(feature_key)
    if not feature:
        return feature_key == 'dashboard' and action == 'view'
    return bool(feature.get(f'can_{action}', False))


def resolve_request_action(request, url_name=''):
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return 'view'
    action = (request.POST.get('action') or '').strip().lower()
    url_name = (url_name or '').lower()
    if url_name == 'ai_ocr_journal':
        if request.POST.get('delete_saved') == '1':
            return 'delete'
        return 'create'
    if url_name == 'ai_ocr_journal_api':
        return 'create'
    if 'delete' in action or 'delete' in url_name:
        return 'delete'
    if action.startswith('edit_') or action.startswith('update_') or 'edit' in url_name:
        return 'update'
    if action.startswith('add_') or action.startswith('create_') or action in {'create', 'save'}:
        return 'create'
    if request.method == 'POST':
        for key in request.POST:
            if key.endswith('_id') and request.POST.get(key):
                return 'update'
        return 'create'
    return 'view'


def resolve_url_feature(request):
    match = getattr(request, 'resolver_match', None)
    if not match or not match.url_name:
        return None
    namespace = match.namespace or 'accounting'
    full_name = f'{namespace}:{match.url_name}'
    if full_name in EXEMPT_URL_NAMES:
        return None
    return URL_FEATURE_MAP.get(full_name)


def features_by_group(lang=None, allowed_keys=None):
    from .ui_i18n import get_current_language, translate
    lang = lang or get_current_language()
    allowed = set(allowed_keys) if allowed_keys is not None else FEATURE_KEYS
    grouped = {group_key: [] for group_key, _label in FEATURE_GROUPS}
    labels = {group_key: translate(f'feat.group.{group_key}', lang) for group_key, _ in FEATURE_GROUPS}
    for key, _label, group in FEATURES:
        if key not in allowed:
            continue
        grouped.setdefault(group, []).append({
            'key': key,
            'label': translate(f'feat.{key}', lang),
        })
    return grouped, labels


def ordered_feature_labels(keys):
    """Thai labels for enabled feature keys, in FEATURES order (skip dashboard)."""
    wanted = set(keys or [])
    labels = []
    for key, label, _group in FEATURES:
        if key == 'dashboard':
            continue
        if key in wanted:
            labels.append(label)
    return labels


def public_feature_lines(package, previous=None):
    """
    Card bullets for homepage / renew: features from settings.
    Higher packages show only extras vs the previous (sort_order) package.
    Superuser can overwrite the card text per package.
    """
    if package and getattr(package, 'overwrite_public_highlights', False):
        custom = [str(line).strip() for line in (package.highlight_features or []) if str(line).strip()]
        if custom:
            return '', custom
    keys = package.enabled_feature_keys() if package else set()
    if previous is not None:
        extra_keys = []
        prev_keys = previous.enabled_feature_keys()
        for key, _label, _group in FEATURES:
            if key == 'dashboard':
                continue
            if key in keys and key not in prev_keys:
                extra_keys.append(key)
        extra_labels = ordered_feature_labels(extra_keys)
        if extra_labels:
            intro = f'เหมือนชุด {previous.name} เพิ่มเติม:'
            return intro, extra_labels
        intro = f'ฟีเจอร์ครบเหมือนชุด {previous.name}'
        return intro, []
    return '', ordered_feature_labels(keys)


def attach_public_feature_lines(packages):
    """Set public_feature_intro / public_feature_items on each package (in sort order)."""
    prev = None
    for pkg in packages or []:
        intro, items = public_feature_lines(pkg, previous=prev)
        pkg.public_feature_intro = intro
        pkg.public_feature_items = items
        prev = pkg
    return packages


def sync_all_package_public_highlights():
    """Rewrite highlight_features from feature_keys so stored copy matches settings."""
    from .models import Package
    packages = list(Package.objects.filter(is_active=True).order_by('sort_order', 'id'))
    prev = None
    for pkg in packages:
        if getattr(pkg, 'overwrite_public_highlights', False):
            prev = pkg
            continue
        intro, items = public_feature_lines(pkg, previous=prev)
        lines = ([intro] + items) if intro else list(items)
        if list(pkg.highlight_features or []) != lines:
            Package.objects.filter(pk=pkg.pk).update(highlight_features=lines)
            pkg.highlight_features = lines
        prev = pkg
    return packages


def build_package_compare_matrix(packages, *, current_package=None):
    """
    Build comparison table data for Home / renew pages.

    Returns dict with compare_packages, compare_meta_rows, compare_feature_groups.
    """
    packages = list(packages or [])
    current_id = getattr(current_package, 'id', None)
    columns = []
    enabled_by_pkg = {}
    for pkg in packages:
        keys = pkg.enabled_feature_keys()
        enabled_by_pkg[pkg.id] = keys
        period_days = pkg.billing_period_days()
        if pkg.is_free_tier:
            period_label = f'ทดลอง {period_days} วัน'
            price_display = pkg.display_price_label()
        else:
            period_label = f'{period_days} วัน / ปี'
            price_display = pkg.display_price_label()
        columns.append({
            'package': pkg,
            'is_current': current_id is not None and pkg.id == current_id,
            'is_featured': bool(pkg.is_featured),
            'price_display': price_display,
            'users_display': f'{pkg.effective_max_users()} คน',
            'period_display': period_label,
            'feature_count': len(keys),
        })

    def _cells(getter):
        return [
            {
                'text': getter(col),
                'is_featured': col['is_featured'],
                'is_current': col['is_current'],
            }
            for col in columns
        ]

    meta_rows = [
        {'key': 'price', 'label': 'ราคา', 'cells': _cells(lambda c: c['price_display'])},
        {'key': 'users', 'label': 'ผู้ใช้สูงสุด', 'cells': _cells(lambda c: c['users_display'])},
        {'key': 'period', 'label': 'ระยะเวลาใช้งาน', 'cells': _cells(lambda c: c['period_display'])},
        {
            'key': 'feature_count',
            'label': 'จำนวนฟีเจอร์',
            'cells': _cells(lambda c: str(c['feature_count'])),
        },
    ]

    feature_groups = []
    for group_key, group_label in FEATURE_GROUPS:
        features = []
        for key, label, group in FEATURES:
            if group != group_key:
                continue
            features.append({
                'key': key,
                'label': label,
                'cells': [
                    {
                        'included': key in enabled_by_pkg[pkg.id],
                        'is_featured': col['is_featured'],
                        'is_current': col['is_current'],
                    }
                    for pkg, col in zip(packages, columns)
                ],
            })
        if features:
            feature_groups.append({
                'key': group_key,
                'label': group_label,
                'features': features,
            })

    return {
        'compare_packages': columns,
        'compare_meta_rows': meta_rows,
        'compare_feature_groups': feature_groups,
        'compare_current_package_id': current_id,
    }
