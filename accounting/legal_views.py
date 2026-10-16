"""Public legal pages: PDPA privacy notice and terms of service."""

from pathlib import Path

from django.http import FileResponse, Http404, HttpResponse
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


def _download_app_document(field_file, *, fallback_name: str, generated_pdf=None):
    if field_file:
        try:
            handle = field_file.open('rb')
        except FileNotFoundError as exc:
            raise Http404('ไม่พบไฟล์บนเซิร์ฟเวอร์') from exc
        raw_name = Path(getattr(field_file, 'name', '') or '').name or fallback_name
        filename = get_valid_filename(raw_name) or fallback_name
        return FileResponse(handle, as_attachment=True, filename=filename)
    if generated_pdf:
        resp = HttpResponse(generated_pdf, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{fallback_name}"'
        return resp
    raise Http404('ยังไม่มีไฟล์ให้ดาวน์โหลด')


@require_GET
def manual_pdpa_download(request):
    """ดาวน์โหลดคู่มือ PDPA เป็น PDF."""
    from .legal_pdf import build_manual_pdpa_pdf

    try:
        pdf = build_manual_pdpa_pdf()
    except FileNotFoundError as exc:
        raise Http404('ไม่พบคู่มือ PDPA') from exc
    except Exception as exc:
        raise Http404(f'สร้าง PDF ไม่สำเร็จ: {exc}') from exc
    resp = HttpResponse(pdf, content_type='application/pdf')
    resp['Content-Disposition'] = 'attachment; filename="biz-flow-pdpa-manual-v1.0.pdf"'
    return resp


@require_GET
def manual_pdpa_html_download(request):
    """ดาวน์โหลดคู่มือ PDPA ฉบับ HTML."""
    from django.conf import settings

    manual_path = settings.BASE_DIR / 'manual_pdpa.html'
    if not manual_path.exists():
        raise Http404('ไม่พบคู่มือ PDPA')
    return FileResponse(
        open(manual_path, 'rb'),
        as_attachment=True,
        filename='biz-flow-pdpa-manual-v1.0.html',
        content_type='text/html; charset=utf-8',
    )


@require_GET
def manual_pdpa_view(request):
    """คู่มือ PDPA — สาธารณะ (ไม่ต้อง login)."""
    from django.conf import settings
    manual_path = settings.BASE_DIR / 'manual_pdpa.html'
    if not manual_path.exists():
        raise Http404('ไม่พบคู่มือ PDPA')
    return FileResponse(
        open(manual_path, 'rb'),
        content_type='text/html; charset=utf-8',
    )


@require_GET
def privacy_notice_view(request):
    """ประกาศความเป็นส่วนตัวตาม พ.ร.บ.คุ้มครองข้อมูลส่วนบุคคล พ.ศ. 2562"""
    return render(request, 'accounting/legal_privacy.html', {
        'section': 'privacy',
        **_legal_context(),
    })


@require_GET
def privacy_document_download(request):
    from .legal_pdf import build_privacy_pdf

    app = AppSetting.get_singleton()
    ctx = _legal_context()
    version = ctx.get('privacy_version', '1.0')
    return _download_app_document(
        getattr(app, 'privacy_document', None),
        fallback_name=f'privacy-notice-v{version}.pdf',
        generated_pdf=build_privacy_pdf(ctx),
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
    from .legal_pdf import build_terms_pdf

    app = AppSetting.get_singleton()
    ctx = _legal_context()
    version = ctx.get('terms_version', '1.0')
    return _download_app_document(
        getattr(app, 'terms_document', None),
        fallback_name=f'terms-of-service-v{version}.pdf',
        generated_pdf=build_terms_pdf(ctx),
    )


@require_GET
def dpa_notice_view(request):
    """ข้อตกลงประมวลผลข้อมูล (DPA) + รายชื่อผู้ประมวลผลภายนอก"""
    return render(request, 'accounting/legal_dpa.html', {
        'section': 'dpa',
        'processors': external_processors(),
        **_legal_context(),
    })


@require_GET
def sla_notice_view(request):
    """SLA สำรองข้อมูล กู้คืน และการคืนข้อมูลเมื่อยกเลิกบริการ"""
    return render(request, 'accounting/legal_sla.html', {
        'section': 'sla',
        **_legal_context(),
    })
