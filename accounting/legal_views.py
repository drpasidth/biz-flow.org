"""Public legal pages: PDPA privacy notice and terms of service."""

from pathlib import Path

from django.http import FileResponse, Http404
from django.shortcuts import render
from django.utils.text import get_valid_filename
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
        'privacy_document': getattr(app, 'privacy_document', None),
        'terms_document': getattr(app, 'terms_document', None),
        **versions,
    })
    return ctx


def _download_app_document(field_file, *, fallback_name: str):
    if not field_file:
        raise Http404('ยังไม่มีไฟล์ให้ดาวน์โหลด')
    try:
        handle = field_file.open('rb')
    except FileNotFoundError as exc:
        raise Http404('ไม่พบไฟล์บนเซิร์ฟเวอร์') from exc
    raw_name = Path(getattr(field_file, 'name', '') or '').name or fallback_name
    filename = get_valid_filename(raw_name) or fallback_name
    return FileResponse(handle, as_attachment=True, filename=filename)


@require_GET
def privacy_notice_view(request):
    """ประกาศความเป็นส่วนตัวตาม พ.ร.บ.คุ้มครองข้อมูลส่วนบุคคล พ.ศ. 2562"""
    return render(request, 'accounting/legal_privacy.html', {
        'section': 'privacy',
        **_legal_context(),
    })


@require_GET
def privacy_document_download(request):
    app = AppSetting.get_singleton()
    return _download_app_document(
        getattr(app, 'privacy_document', None),
        fallback_name='privacy-notice.pdf',
    )


@require_GET
def terms_of_service_view(request):
    """เงื่อนไขการใช้บริการ Biz-Flow"""
    return render(request, 'accounting/legal_terms.html', {
        'section': 'terms',
        **_legal_context(),
    })


@require_GET
def terms_document_download(request):
    app = AppSetting.get_singleton()
    return _download_app_document(
        getattr(app, 'terms_document', None),
        fallback_name='terms-of-service.pdf',
    )


@require_GET
def dpa_notice_view(request):
    """ข้อตกลงประมวลผลข้อมูล (DPA) + รายชื่อผู้ประมวลผลภายนอก"""
    return render(request, 'accounting/legal_dpa.html', {
        'section': 'dpa',
        'processors': external_processors(),
        **_legal_context(),
    })
