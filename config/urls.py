from django.conf import settings
from django.contrib import admin
from django.contrib.auth.views import redirect_to_login
from django.http import Http404, HttpResponseForbidden
from django.urls import path, include, re_path
from django.views.static import serve

from accounting.views import (
    tenants_view,
    tenant_export_sql_view,
    tenant_import_sql_view,
    login_view,
    logout_view,
    home_view,
    session_keep_alive_view,
)
from accounting.package_views import packages_view
from accounting.superadmin_views import (
    platform_panel_view,
    platform_status_view,
    platform_backup_download_view,
    platform_batch_download_view,
)
from accounting.contact_views import contact_view, contact_messages_admin_view
from accounting.legal_views import (
    privacy_notice_view,
    privacy_document_download,
    terms_of_service_view,
    terms_document_download,
    dpa_notice_view,
    sla_notice_view,
    manual_pdpa_view,
    manual_pdpa_download,
    manual_pdpa_html_download,
)
from accounting.security_views import (
    security_incidents_platform_view,
    security_escalation_candidates_api,
    security_escalation_run_api,
    accept_login_ip_view,
)
from accounting.package_payment_views import package_payments_admin_view
from accounting.applicant_views import package_applicants_view, package_applicant_detail_view
from accounting.registration_views import (
    register_trial_view,
    register_google_view,
    google_oauth_callback_view,
    google_oauth_setup_view,
    complete_registration_view,
)
from accounting.two_factor_views import login_2fa_view, two_factor_qr_view, two_factor_setup_view
from accounting.security_utils import user_belongs_to_tenant


def protected_media_serve(request, path):
    """Serve uploads: public storefront assets only; everything else requires auth + membership."""
    normalized = (path or '').replace('\\', '/').lstrip('/')
    if not normalized or '..' in normalized.split('/'):
        raise Http404('Not found')

    public_prefixes = getattr(settings, 'PUBLIC_MEDIA_PREFIXES', ('products/', 'ecommerce/'))
    is_public = any(normalized.startswith(prefix) for prefix in public_prefixes)

    # Company branding is stored as company_logos/file.png (no tenant slug in path).
    # Logged-in users may load these for settings / print / topbar previews.
    branding_roots = ('company_logos/', 'company_signatures/', 'company_stamps/')
    is_branding = any(normalized.startswith(prefix) for prefix in branding_roots)

    if not is_public:
        user = getattr(request, 'user', None)
        if not user or not user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        if is_branding:
            return serve(request, path, document_root=settings.MEDIA_ROOT)
        if not user.is_superuser:
            parts = normalized.split('/')
            tenant_slug = parts[1] if len(parts) >= 2 else ''
            sensitive_roots = {
                'journals', 'purchases', 'electricity_bills', 'payment_vouchers',
                'petty_cash', 'ai_ocr', 'online_orders', 'package_slips',
            }
            if parts and parts[0] in sensitive_roots and tenant_slug:
                from accounting.models import Tenant
                tenant = Tenant.objects.filter(slug=tenant_slug, is_active=True).first()
                if not tenant or not user_belongs_to_tenant(user, tenant):
                    return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึงไฟล์นี้')
            elif parts and parts[0] in sensitive_roots:
                return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึงไฟล์นี้')

    return serve(request, path, document_root=settings.MEDIA_ROOT)


_admin_path = getattr(settings, 'ADMIN_URL', 'admin/').lstrip('/')

urlpatterns = [
    path(_admin_path, admin.site.urls),
    path('tenants/', tenants_view, name='tenants'),
    path('tenants/<int:tenant_id>/export-sql/', tenant_export_sql_view, name='tenant_export_sql'),
    path('tenants/<int:tenant_id>/import-sql/', tenant_import_sql_view, name='tenant_import_sql'),
    path('platform/', platform_panel_view, name='platform_panel'),
    path('platform/status.json', platform_status_view, name='platform_status'),
    path('platform/backups/<int:log_id>/download/', platform_backup_download_view, name='platform_backup_download'),
    path('platform/batches/<int:batch_id>/download/', platform_batch_download_view, name='platform_batch_download'),
    path('packages/', packages_view, name='packages'),
    path('package-payments/', package_payments_admin_view, name='package_payments_admin'),
    path('applicants/', package_applicants_view, name='package_applicants'),
    path('applicants/<int:applicant_id>/', package_applicant_detail_view, name='package_applicant_detail'),
    path('contact/', contact_view, name='contact'),
    path('contact-messages/', contact_messages_admin_view, name='contact_messages_admin'),
    path('privacy/', privacy_notice_view, name='privacy_notice'),
    path('privacy/download/', privacy_document_download, name='privacy_document_download'),
    path('terms/', terms_of_service_view, name='terms_of_service'),
    path('terms/download/', terms_document_download, name='terms_document_download'),
    path('dpa/', dpa_notice_view, name='dpa_notice'),
    path('sla/', sla_notice_view, name='sla_notice'),
    path('manual-pdpa/', manual_pdpa_view, name='manual_pdpa'),
    path('manual-pdpa/download/', manual_pdpa_download, name='manual_pdpa_download'),
    path('manual-pdpa/download.html', manual_pdpa_html_download, name='manual_pdpa_html_download'),
    path('security/incidents/', security_incidents_platform_view, name='security_incidents_platform'),
    path('security/incidents/accept-ip/<path:token>/', accept_login_ip_view, name='security_accept_login_ip'),
    path('security/incidents/poll.json', security_escalation_candidates_api, name='security_escalation_poll'),
    path('security/incidents/escalate-poll/', security_escalation_run_api, name='security_escalation_run'),
    path('login/', login_view, name='login'),
    path('login/2fa/', login_2fa_view, name='login_2fa'),
    path('security/2fa/', two_factor_setup_view, name='two_factor_setup'),
    path('security/2fa/qr.png', two_factor_qr_view, name='two_factor_qr'),
    path('logout/', logout_view, name='logout'),
    path('session/keep-alive/', session_keep_alive_view, name='session_keep_alive'),
    path('register/trial/', register_trial_view, name='register_trial'),
    path('register/complete/', complete_registration_view, name='register_complete'),
    path('register/google/callback/', google_oauth_callback_view, name='google_oauth_callback'),
    path('register/google/setup/', google_oauth_setup_view, name='google_oauth_setup'),
    path('register/google/', register_google_view, name='register_google'),
    path('', home_view, name='home'),
    path('', include('accounting.urls')),
    re_path(r'^media/(?P<path>.*)$', protected_media_serve, name='protected_media'),
]
