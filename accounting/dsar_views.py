"""Tenant-admin DSAR tool: search, export JSON, erase/anonymize (tax retain)."""

from __future__ import annotations

import json

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from .activity_log import CAT_USER, log_activity
from .consent import PURPOSE_DSAR_ERASE, PURPOSE_DSAR_EXPORT, record_consent
from .dsar import build_export_package, erase_subject, export_package_json, search_subjects
from .permission_middleware import tenant_admin_required
from .views import tenant_redirect, tenant_redirect_with_query


def _tenant_or_404(request):
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return None, HttpResponse('Tenant not found', status=404)
    return tenant, None


@tenant_admin_required
@require_http_methods(['GET', 'POST'])
def dsar_rights_view(request):
    """Search data subjects and fulfill export / erase requests."""
    tenant, err = _tenant_or_404(request)
    if err:
        return err

    query = (request.GET.get('q') or request.POST.get('q') or '').strip()
    results = search_subjects(tenant, query) if query else []
    preview_json = ''
    preview_kind = (request.GET.get('kind') or '').strip()
    preview_id = request.GET.get('id') or ''

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        kind = (request.POST.get('kind') or '').strip()
        try:
            object_id = int(request.POST.get('object_id') or 0)
        except (TypeError, ValueError):
            object_id = 0
        confirm = (request.POST.get('confirm_erase') or '').strip() == '1'

        if action == 'export' and kind and object_id:
            try:
                package = build_export_package(tenant, kind, object_id)
                content = json.dumps(package, ensure_ascii=False, indent=2, default=str).encode('utf-8')
            except Exception as exc:
                messages.error(request, f'ส่งออกไม่สำเร็จ: {exc}')
                return tenant_redirect_with_query(
                    request, 'accounting:dsar_rights', {'q': query},
                )
            record_consent(
                request,
                purpose=PURPOSE_DSAR_EXPORT,
                granted=True,
                tenant=tenant,
                evidence=f'dsar_export:{kind}:{object_id}',
                related_object_type=kind,
                related_object_id=str(object_id),
            )
            log_activity(
                tenant=tenant,
                user=request.user,
                category=CAT_USER,
                action='pdpa.dsar_export',
                object_type=kind,
                object_id=object_id,
                object_label=f'{kind}#{object_id}',
                detail='export personal data package',
                request=request,
            )
            try:
                from .security_monitor import count_export_package_records, note_pii_export
                note_pii_export(
                    request=request,
                    tenant=tenant,
                    user=request.user,
                    record_count=count_export_package_records(package),
                    source=f'dsar_export:{kind}',
                    detail={'kind': kind, 'object_id': object_id},
                )
            except Exception:
                pass
            filename = f'pdpa-export-{tenant.slug}-{kind}-{object_id}.json'
            response = HttpResponse(content, content_type='application/json; charset=utf-8')
            response['Content-Disposition'] = f'attachment; filename="{filename}"'
            return response

        if action == 'erase' and kind and object_id:
            if not confirm:
                messages.error(request, 'กรุณายืนยันการลบ/ปกปิดข้อมูลก่อนดำเนินการ')
                return tenant_redirect_with_query(
                    request, 'accounting:dsar_rights',
                    {'q': query, 'kind': kind, 'id': str(object_id)},
                )
            try:
                summary = erase_subject(tenant, kind, object_id)
            except Exception as exc:
                messages.error(request, f'ลบ/ปกปิดไม่สำเร็จ: {exc}')
                return tenant_redirect_with_query(
                    request, 'accounting:dsar_rights', {'q': query},
                )
            record_consent(
                request,
                purpose=PURPOSE_DSAR_ERASE,
                granted=True,
                tenant=tenant,
                evidence=f'dsar_erase:{kind}:{object_id}:{summary.get("mode")}',
                related_object_type=kind,
                related_object_id=str(object_id),
                extra=summary,
            )
            log_activity(
                tenant=tenant,
                user=request.user,
                category=CAT_USER,
                action='pdpa.dsar_erase',
                object_type=kind,
                object_id=object_id,
                object_label=f'{kind}#{object_id}',
                detail=summary.get('message') or summary.get('mode'),
                request=request,
            )
            messages.success(request, summary.get('message') or 'ดำเนินการแล้ว')
            return tenant_redirect_with_query(
                request, 'accounting:dsar_rights', {'q': query},
            )

        messages.error(request, 'คำสั่งไม่ถูกต้อง')
        return tenant_redirect(request, 'accounting:dsar_rights')

    if preview_kind and preview_id:
        try:
            preview = build_export_package(tenant, preview_kind, int(preview_id))
            preview_json = json.dumps(preview, ensure_ascii=False, indent=2, default=str)
        except Exception:
            preview_json = ''
            messages.warning(request, 'ไม่พบข้อมูลสำหรับแสดงตัวอย่าง')

    return render(request, 'accounting/dsar_rights.html', {
        'section': 'company_settings',
        'query': query,
        'results': results,
        'preview_json': preview_json,
        'preview_kind': preview_kind,
        'preview_id': preview_id,
    })
