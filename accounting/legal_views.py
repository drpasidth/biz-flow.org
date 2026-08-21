"""Public legal pages: PDPA privacy notice and terms of service."""

from django.shortcuts import render
from django.views.decorators.http import require_GET

from .contact_views import _contact_context
from .models import AppSetting
from .consent import legal_versions
from .processors import external_processors


def _legal_context():
    app = AppSetting.get_singleton()
    ctx = _contact_context(app)
    company = ctx.get('company_name') or (app.app_title or 'Biz-Flow').strip()
    # PDPA contact: prefer public contact email, then notify_email
    pdpa_email = ctx.get('contact_email') or ''
    versions = legal_versions()
    ctx.update({
        'app_title': (app.app_title or 'Biz-Flow').strip(),
        'controller_name': company,
        'controller_address': ctx.get('company_address') or '',
        'controller_tax_id': ctx.get('company_tax_id') or '',
        'pdpa_email': pdpa_email,
        'pdpa_phone': ctx.get('contact_phone') or '',
        'pdpa_line': ctx.get('contact_line') or '',
        'pdpa_line_url': ctx.get('contact_line_url') or '',
        'pdpa_hours': ctx.get('contact_hours') or '',
        'dpa_version': versions.get('dpa_version', '1.0'),
        'dpa_effective_date': versions.get('dpa_effective_date', versions.get('privacy_effective_date', '')),
        **versions,
    })
    return ctx


@require_GET
def privacy_notice_view(request):
    """ประกาศความเป็นส่วนตัวตาม พ.ร.บ.คุ้มครองข้อมูลส่วนบุคคล พ.ศ. 2562"""
    return render(request, 'accounting/legal_privacy.html', {
        'section': 'privacy',
        **_legal_context(),
    })


@require_GET
def terms_of_service_view(request):
    """เงื่อนไขการใช้บริการ Biz-Flow"""
    return render(request, 'accounting/legal_terms.html', {
        'section': 'terms',
        **_legal_context(),
    })


@require_GET
def dpa_notice_view(request):
    """ข้อตกลงประมวลผลข้อมูล (DPA) + รายชื่อผู้ประมวลผลภายนอก"""
    return render(request, 'accounting/legal_dpa.html', {
        'section': 'dpa',
        'processors': external_processors(),
        **_legal_context(),
    })
