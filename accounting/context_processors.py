from pathlib import Path

from django.conf import settings
from django.db import ProgrammingError

from .models import AppVersion, AppSetting, CompanySetting, FiscalYear, Tenant
from .date_display import get_format_meta
from .permissions import NAV_FEATURE_MAP, load_user_permissions, user_has_feature_permission
from .services import is_tenant_admin_member as user_is_tenant_admin_member, is_tenant_admin_user


DEFAULT_WEB_THEME = {
    'theme_preset': 'classic',
    'sidebar_color': '#17385d',
    'sidebar_text_color': '#ffffff',
    'screen_background_color': '#f4f7fb',
    'panel_background_color': '#ffffff',
    'primary_color': '#17385d',
    'table_header_color': '#17385d',
    'accent_color': '#ffc107',
}


def fiscal_year(request):
    tenant = getattr(request, 'tenant', None)
    fy_id = request.session.get('fiscal_year_id')
    current_fy = None
    company_setting = None
    current_app_version = None
    web_theme = DEFAULT_WEB_THEME.copy()
    if fy_id:
        try:
            current_fy = FiscalYear.objects.get(pk=fy_id, tenant=tenant) if tenant else FiscalYear.objects.get(pk=fy_id)
        except FiscalYear.DoesNotExist:
            pass
    if current_fy is None:
        current_fy = FiscalYear.objects.filter(is_active=True, tenant=tenant).first() if tenant else FiscalYear.objects.filter(is_active=True).first()
    fiscal_years = FiscalYear.objects.filter(tenant=tenant).order_by('-start_date') if tenant else FiscalYear.objects.order_by('-start_date')
    try:
        if tenant:
            company_setting = CompanySetting.objects.filter(tenant=tenant).first()
        if company_setting is None:
            company_setting = CompanySetting.objects.filter(tenant__isnull=True).first()
        if company_setting:
            web_theme.update({
                'theme_preset': company_setting.theme_preset,
                'sidebar_color': company_setting.sidebar_color,
                'sidebar_text_color': company_setting.sidebar_text_color,
                'screen_background_color': company_setting.screen_background_color,
                'panel_background_color': company_setting.panel_background_color,
                'primary_color': company_setting.primary_color,
                'table_header_color': company_setting.table_header_color,
                'accent_color': company_setting.accent_color,
            })
    except (ProgrammingError, Exception):
        company_setting = None
    try:
        current_app_version = AppVersion.objects.filter(is_current=True).first()
        if current_app_version is None:
            current_app_version = AppVersion.objects.order_by('-release_date', '-id').first()
    except (ProgrammingError, Exception):
        current_app_version = None
    ai_advisor_icon = getattr(company_setting, 'ai_advisor_icon', 'ai') or 'ai'
    is_tenant_admin = bool(tenant and request.user.is_authenticated and is_tenant_admin_user(request.user, tenant))
    is_tenant_admin_member = bool(tenant and request.user.is_authenticated and user_is_tenant_admin_member(request.user, tenant))
    feature_permissions = load_user_permissions(request.user, tenant) if tenant and request.user.is_authenticated else {}
    if tenant and request.user.is_authenticated:
        nav_can = {
            nav_key: user_has_feature_permission(request.user, tenant, feature_key, 'view')
            for nav_key, feature_key in NAV_FEATURE_MAP.items()
        }
    else:
        nav_can = {nav_key: False for nav_key in NAV_FEATURE_MAP}
    app_title = 'Managerial Accounting'
    app_subtitle = 'Management Accounting System'
    rd_software_notice = ''
    show_rd_software_notice = True
    try:
        from .ui_i18n import get_request_language
        app_setting = AppSetting.get_singleton()
        branding = app_setting.branding(get_request_language(request))
        app_title = branding['title']
        app_subtitle = branding['subtitle']
        show_rd_software_notice = bool(getattr(app_setting, 'show_rd_software_notice', True))
        rd_software_notice = (getattr(app_setting, 'rd_software_notice', None) or '').strip()
    except (ProgrammingError, Exception):
        pass
    if not show_rd_software_notice:
        rd_software_notice = ''
    elif not rd_software_notice:
        rd_software_notice = (
            'ซอฟต์แวร์นี้พัฒนาโดยห้างหุ้นส่วนจำกัด พีเอส อีโวลูชั่น '
            '(PS Evolution Limited Partnership) เป็นซอฟต์แวร์ตามมาตรฐานซอฟต์แวร์เพื่อภาษีสรรพากร '
            'ของกรมสรรพากร ชนิด ก. สำหรับรายงานภาษีขาย รายงานภาษีซื้อ และรายงานสินค้าและวัตถุดิบ ตามมาตรา 87'
        )
    staff_access = {'read_count': 0, 'record_count': 0, 'edit_count': 0, 'current_level': ''}
    editor_password_set = False
    editor_session_ok = False
    if tenant and request.user.is_authenticated:
        try:
            from .rd_compliance import editor_password_is_set, editor_session_ok as _editor_ok, staff_access_summary
            staff_access = staff_access_summary(tenant, request.user)
            editor_password_set = editor_password_is_set(request.user, tenant)
            editor_session_ok = _editor_ok(request)
        except (ProgrammingError, Exception):
            pass
    pending_payment = None
    if tenant:
        try:
            from .models import PackagePayment
            pending_payment = (
                PackagePayment.objects.filter(
                    tenant=tenant,
                    status=PackagePayment.STATUS_PENDING_APPROVAL,
                )
                .select_related('package')
                .order_by('-submitted_at', '-id')
                .first()
            )
        except (ProgrammingError, Exception):
            pending_payment = None
    ecommerce_inbox_unread = 0
    ecommerce_orders_pending = 0
    if tenant and request.user.is_authenticated:
        try:
            from .models import EcommerceContactMessage, OnlineOrder
            ecommerce_inbox_unread = EcommerceContactMessage.objects.filter(
                tenant=tenant, is_read=False,
            ).count()
            ecommerce_orders_pending = OnlineOrder.objects.filter(
                tenant=tenant,
                status=OnlineOrder.STATUS_PENDING_APPROVAL,
            ).count()
        except (ProgrammingError, Exception):
            ecommerce_inbox_unread = 0
            ecommerce_orders_pending = 0
    virtual_journal_enabled = bool(
        company_setting and getattr(company_setting, 'virtual_journal_enabled', False)
    )
    virtual_journal_pending = 0
    virtual_journal_stale = 0
    virtual_journal_badge_tone = ''
    from .services import VIRTUAL_JOURNAL_STALE_DAYS, is_virtual_journal_enabled
    if tenant and is_virtual_journal_enabled(tenant):
        try:
            from datetime import timedelta
            from django.utils import timezone
            from .models import Journal
            pending_qs = Journal.objects.filter(tenant=tenant, is_posted=False)
            virtual_journal_pending = pending_qs.count()
            # เตือนเมื่อวันที่เอกสาร (jdate) ค้างในสมุดเสมือนเกินกำหนด
            stale_cutoff = timezone.localdate() - timedelta(days=VIRTUAL_JOURNAL_STALE_DAYS)
            virtual_journal_stale = pending_qs.filter(jdate__lte=stale_cutoff).count()
            if virtual_journal_pending:
                if virtual_journal_stale >= virtual_journal_pending:
                    virtual_journal_badge_tone = 'danger'
                elif virtual_journal_stale == 0:
                    virtual_journal_badge_tone = 'warning'
                else:
                    virtual_journal_badge_tone = 'mixed'
        except (ProgrammingError, Exception):
            virtual_journal_pending = 0
            virtual_journal_stale = 0
            virtual_journal_badge_tone = ''
    show_virtual_journals_nav = bool(nav_can.get('virtual_journals'))
    date_format_meta = get_format_meta(
        getattr(company_setting, 'date_display_format', None) if company_setting else None
    )
    sidebar_menu_customized = False
    sidebar_hidden_keys = frozenset()
    if tenant and request.user.is_authenticated:
        try:
            from .sidebar_menu import apply_sidebar_customization
            sidebar_menu_customized, sidebar_hidden_keys = apply_sidebar_customization(
                nav_can, company_setting, request, tenant,
            )
        except (ProgrammingError, Exception):
            sidebar_menu_customized = False
            sidebar_hidden_keys = frozenset()
    return {
        'current_tenant': tenant,
        'current_fy': current_fy,
        'all_fiscal_years': fiscal_years,
        'current_company_setting': company_setting,
        'current_app_version': current_app_version,
        'web_theme': web_theme,
        'ai_advisor_icon': ai_advisor_icon,
        'is_tenant_admin': is_tenant_admin,
        'is_tenant_admin_member': is_tenant_admin_member,
        'feature_permissions': feature_permissions,
        'nav_can': nav_can,
        'app_title': app_title,
        'app_subtitle': app_subtitle,
        'rd_software_notice': rd_software_notice,
        'staff_access': staff_access,
        'editor_password_set': editor_password_set,
        'editor_session_ok': editor_session_ok,
        'tenant_package': getattr(tenant, 'package', None) if tenant else None,
        'tenant_package_entitled': tenant.is_package_entitled if tenant else True,
        'tenant_trial_ends_at': getattr(tenant, 'trial_ends_at', None) if tenant else None,
        'tenant_package_days_left': tenant.days_until_package_expiry() if tenant else None,
        'tenant_package_lock_at': tenant.package_lock_at() if tenant else None,
        'tenant_package_in_grace': tenant.is_in_package_grace_period() if tenant else False,
        'tenant_package_locked': tenant.is_package_locked() if tenant else False,
        'tenant_needs_expiry_warning': tenant.needs_expiry_warning() if tenant else False,
        'ecommerce_inbox_unread': ecommerce_inbox_unread,
        'ecommerce_orders_pending': ecommerce_orders_pending,
        'virtual_journal_enabled': virtual_journal_enabled,
        'virtual_journal_pending': virtual_journal_pending,
        'virtual_journal_stale': virtual_journal_stale,
        'virtual_journal_badge_tone': virtual_journal_badge_tone,
        'virtual_journal_stale_days': VIRTUAL_JOURNAL_STALE_DAYS,
        'show_virtual_journals_nav': show_virtual_journals_nav,
        'tenant_pending_payment': pending_payment,
        'tenant_date_format_label': date_format_meta['label'],
        'tenant_date_format_example': date_format_meta['example'],
        'tenant_date_input_placeholder': date_format_meta['placeholder'],
        'admin_url_path': getattr(settings, 'ADMIN_URL', 'admin/').lstrip('/'),
        'sidebar_menu_customized': sidebar_menu_customized,
        'sidebar_hidden_keys': sidebar_hidden_keys,
    }


def quick_tutorials(request):
    tutorials = []
    ai_chat_setting = None
    ai_chat_accounts = []
    ai_chat_chart_name = ''
    ai_chat_chart_key = ''
    coa_needs_ai_resync = False
    ai_chat_configured = False
    try:
        from .models import Account, QuickTutorial
        from .coa_ai_sync import coa_ai_sync_status
        from .ai_chat_config import resolve_ai_chat_config
        tutorials = list(QuickTutorial.objects.filter(is_active=True).order_by('sort_order', 'id'))
        ai_chat_configured = resolve_ai_chat_config().is_configured
        tenant = getattr(request, 'tenant', None)
        if tenant:
            ai_chat_accounts = list(
                Account.objects.filter(tenant=tenant, is_active=True)
                .order_by('code')
                .values('code', 'name', 'type', 'normal')
            )
            tenant_key = getattr(tenant, 'slug', '') or str(tenant.pk)
            selection_path = settings.MEDIA_ROOT / 'chart_of_accounts' / 'selections' / f'{tenant_key}.txt'
            if selection_path.exists():
                selected_name = selection_path.read_text(encoding='utf-8').strip()
                chart_path = settings.MEDIA_ROOT / 'chart_of_accounts' / Path(selected_name).name
                if selected_name and chart_path.exists():
                    ai_chat_chart_name = Path(selected_name).name
                    ai_chat_chart_key = Path(selected_name).stem
            coa_needs_ai_resync = bool(coa_ai_sync_status(tenant).get('needs_resync'))
    except (ProgrammingError, Exception):
        pass
    ai_assistant_allowed = False
    ai_ocr_handoff_mobile_url = ''
    ai_ocr_handoff_qr_url = ''
    tenant = getattr(request, 'tenant', None)
    if tenant and getattr(request, 'user', None) and request.user.is_authenticated:
        ai_assistant_allowed = user_has_feature_permission(
            request.user, tenant, 'ai_assistant', 'view',
        )
        if user_has_feature_permission(request.user, tenant, 'ai_ocr_journal', 'view'):
            from django.urls import reverse
            mobile_base = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
            ocr_path = reverse('accounting:ai_ocr_journal')
            ai_ocr_handoff_mobile_url = f'{mobile_base}/{tenant.slug}{ocr_path}?open=upload'
            ai_ocr_handoff_qr_url = f'/{tenant.slug}{reverse("accounting:ai_ocr_journal_qr")}'
    return {
        'quick_tutorials': tutorials,
        'ai_chat_enabled': ai_chat_configured,
        'ai_chat_accounts': ai_chat_accounts,
        'ai_chat_chart_name': ai_chat_chart_name,
        'ai_chat_chart_key': ai_chat_chart_key,
        'ai_assistant_allowed': ai_assistant_allowed,
        'ai_ocr_handoff_mobile_url': ai_ocr_handoff_mobile_url,
        'ai_ocr_handoff_qr_url': ai_ocr_handoff_qr_url,
        'coa_needs_ai_resync': coa_needs_ai_resync,
    }


def ui_language(request):
    from .ui_i18n import get_request_language
    return {'ui_language': get_request_language(request)}
