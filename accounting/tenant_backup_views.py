"""Tenant self-service backup pack UI: export, schedule, backup log."""
from __future__ import annotations

from datetime import time as dt_time

from django.contrib import messages
from django.http import FileResponse, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import TenantBackupLog, TenantBackupSchedule
from .permission_middleware import tenant_admin_required
from .services import is_tenant_admin_user
from .tenant_backup_pack import (
    compute_next_run,
    content_disposition_zip,
    resolve_backup_file,
    start_backup_job,
)
from .views import tenant_redirect


def _require_tenant_admin(request):
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return None, HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, tenant):
        return None, HttpResponseForbidden('เฉพาะ Tenant Admin เท่านั้น')
    return tenant, None


@tenant_admin_required
@require_http_methods(['GET', 'POST'])
def tenant_backup_hub_view(request):
    """Main page: export buttons, schedule form, backup log table."""
    tenant = request.tenant
    schedule, _ = TenantBackupSchedule.objects.get_or_create(
        tenant=tenant,
        defaults={
            'enabled': False,
            'frequency': TenantBackupSchedule.Frequency.WEEKLY,
            'weekday': 1,
            'day_of_month': 1,
            'schedule_time': dt_time(2, 0),
            'keep_copies': 7,
            'include_media': True,
        },
    )

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'save_schedule':
            enabled = request.POST.get('enabled') == '1'
            frequency = (request.POST.get('frequency') or '').strip()
            if frequency not in dict(TenantBackupSchedule.Frequency.choices):
                frequency = TenantBackupSchedule.Frequency.WEEKLY
            try:
                weekday = int(request.POST.get('weekday') or 1)
            except (TypeError, ValueError):
                weekday = 1
            weekday = min(max(weekday, 1), 7)
            try:
                day_of_month = int(request.POST.get('day_of_month') or 1)
            except (TypeError, ValueError):
                day_of_month = 1
            day_of_month = min(max(day_of_month, 1), 28)
            time_raw = (request.POST.get('schedule_time') or '02:00').strip()
            try:
                hh, mm = time_raw.split(':')[:2]
                schedule_time = dt_time(int(hh), int(mm))
            except (ValueError, TypeError):
                schedule_time = dt_time(2, 0)
            try:
                keep_copies = int(request.POST.get('keep_copies') or 7)
            except (TypeError, ValueError):
                keep_copies = 7
            keep_copies = min(max(keep_copies, 1), 60)
            include_media = request.POST.get('include_media') == '1'

            schedule.enabled = enabled
            schedule.frequency = frequency
            schedule.weekday = weekday
            schedule.day_of_month = day_of_month
            schedule.schedule_time = schedule_time
            schedule.keep_copies = keep_copies
            schedule.include_media = include_media
            schedule.updated_by = request.user
            schedule.next_run_at = compute_next_run(schedule) if enabled else None
            schedule.save()

            from .activity_log import CAT_BACKUP, log_activity
            log_activity(
                tenant=tenant,
                user=request.user,
                category=CAT_BACKUP,
                action='backup.schedule_update',
                summary='อัปเดตกำหนดเวลา export อัตโนมัติ',
                object_type='TenantBackupSchedule',
                object_id=schedule.pk,
                object_label=tenant.slug,
                detail=(
                    f'enabled={enabled} frequency={frequency} '
                    f'time={schedule_time} keep={keep_copies} media={include_media}'
                ),
                request=request,
                write_tax_audit=False,
            )
            messages.success(request, 'บันทึกกำหนดเวลาสำรองข้อมูลแล้ว')
            return tenant_redirect(request, 'accounting:tenant_backup')

        if action == 'export_now':
            include_media = request.POST.get('include_media') == '1'
            log = start_backup_job(
                tenant=tenant,
                user=request.user,
                trigger=TenantBackupLog.Trigger.MANUAL,
                include_media=include_media,
            )
            messages.success(
                request,
                f'เริ่มสำรองข้อมูลแล้ว (#{log.pk}) — รอสถานะสำเร็จแล้วดาวน์โหลดจาก Backup log',
            )
            return tenant_redirect(request, 'accounting:tenant_backup')

    logs = TenantBackupLog.objects.filter(tenant=tenant).order_by('-created_at', '-id')[:50]
    return render(request, 'accounting/tenant_backup.html', {
        'section': 'tenant_backup',
        'schedule': schedule,
        'logs': logs,
        'weekday_choices': [
            (1, 'จันทร์'), (2, 'อังคาร'), (3, 'พุธ'), (4, 'พฤหัสบดี'),
            (5, 'ศุกร์'), (6, 'เสาร์'), (7, 'อาทิตย์'),
        ],
    })


@tenant_admin_required
@require_POST
def tenant_backup_export_start_view(request):
    tenant, err = _require_tenant_admin(request)
    if err:
        return err
    include_media = request.POST.get('include_media', '1') == '1'
    log = start_backup_job(
        tenant=tenant,
        user=request.user,
        trigger=TenantBackupLog.Trigger.MANUAL,
        include_media=include_media,
    )
    if request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'ok': True, 'log_id': log.pk, 'status': log.status})
    messages.success(request, f'เริ่มสำรองข้อมูลแล้ว (#{log.pk})')
    return tenant_redirect(request, 'accounting:tenant_backup')


@tenant_admin_required
@require_GET
def tenant_backup_status_view(request, log_id):
    tenant, err = _require_tenant_admin(request)
    if err:
        return err
    log = get_object_or_404(TenantBackupLog, pk=log_id, tenant=tenant)
    return JsonResponse({
        'ok': True,
        'id': log.pk,
        'status': log.status,
        'filename': log.filename,
        'size_bytes': log.size_bytes,
        'sha256': log.sha256,
        'error_message': log.error_message,
        'finished_at': log.finished_at.isoformat() if log.finished_at else '',
        'download_ready': bool(
            log.status == TenantBackupLog.Status.SUCCESS and resolve_backup_file(log)
        ),
    })


@tenant_admin_required
@require_GET
def tenant_backup_download_view(request, log_id):
    tenant, err = _require_tenant_admin(request)
    if err:
        return err
    log = get_object_or_404(TenantBackupLog, pk=log_id, tenant=tenant)
    if log.status != TenantBackupLog.Status.SUCCESS:
        messages.error(request, 'ไฟล์สำรองยังไม่พร้อมดาวน์โหลด')
        return tenant_redirect(request, 'accounting:tenant_backup')
    path = resolve_backup_file(log)
    if not path:
        messages.error(request, 'ไม่พบไฟล์สำรองบนเซิร์ฟเวอร์')
        return tenant_redirect(request, 'accounting:tenant_backup')
    log.download_count = (log.download_count or 0) + 1
    log.save(update_fields=['download_count'])
    response = FileResponse(path.open('rb'), as_attachment=True, filename=log.filename or path.name)
    response['Content-Type'] = 'application/zip'
    response['Content-Disposition'] = content_disposition_zip(log.filename or path.name)
    return response


@tenant_admin_required
@require_GET
def tenant_backup_evidence_view(request, log_id):
    """Printable backup evidence page for auditors."""
    tenant, err = _require_tenant_admin(request)
    if err:
        return err
    log = get_object_or_404(TenantBackupLog, pk=log_id, tenant=tenant)
    return render(request, 'accounting/tenant_backup_evidence.html', {
        'section': 'tenant_backup',
        'log': log,
        'tenant': tenant,
    })
