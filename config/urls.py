from django.conf import settings
from django.contrib import admin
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
from accounting.contact_views import contact_view, contact_messages_admin_view
from accounting.package_payment_views import package_payments_admin_view
from accounting.applicant_views import package_applicants_view, package_applicant_detail_view
from accounting.registration_views import (
    register_trial_view,
    register_google_view,
    google_oauth_callback_view,
    complete_registration_view,
)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('tenants/', tenants_view, name='tenants'),
    path('tenants/<int:tenant_id>/export-sql/', tenant_export_sql_view, name='tenant_export_sql'),
    path('tenants/<int:tenant_id>/import-sql/', tenant_import_sql_view, name='tenant_import_sql'),
    path('packages/', packages_view, name='packages'),
    path('package-payments/', package_payments_admin_view, name='package_payments_admin'),
    path('applicants/', package_applicants_view, name='package_applicants'),
    path('applicants/<int:applicant_id>/', package_applicant_detail_view, name='package_applicant_detail'),
    path('contact/', contact_view, name='contact'),
    path('contact-messages/', contact_messages_admin_view, name='contact_messages_admin'),
    path('login/', login_view, name='login'),
    path('logout/', logout_view, name='logout'),
    path('session/keep-alive/', session_keep_alive_view, name='session_keep_alive'),
    path('register/trial/', register_trial_view, name='register_trial'),
    path('register/complete/', complete_registration_view, name='register_complete'),
    path('register/google/callback/', google_oauth_callback_view, name='google_oauth_callback'),
    path('register/google/', register_google_view, name='register_google'),
    path('', home_view, name='home'),
    path('', include('accounting.urls')),
    # Serve uploads even when DEBUG=False (gunicorn has no nginx for /media/)
    re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
]
