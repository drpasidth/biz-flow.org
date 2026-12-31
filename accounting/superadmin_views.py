"""Superuser platform panel: GitHub code repository + logbook, backup all tenants, restore a tenant."""
from __future__ import annotations

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET

from .models import (
    CodeVersion, GitHubPushLog, PlatformBackupBatch, Tenant, TenantBackupLog, TenantRestoreLog,
)


def _is_superuser(request) -> bool:
    return bool(request.user.is_authenticated and request.user.is_superuser)


def _active_jobs() -> bool:
    return (
        PlatformBackupBatch.objects.filter(status=PlatformBackupBatch.Status.RUNNING).exists()
        or TenantRestoreLog.objects.filter(
            status__in=[TenantRestoreLog.Status.QUEUED, TenantRestoreLog.Status.RUNNING]
        ).exists()
    )


def platform_panel_view(request):
    if not request.user.is_authenticated:
        return redirect('login')
    if not request.user.is_superuser:
        return HttpResponseForbidden('เฉพาะ Superuser')

    from .platform_ops import (
        RestoreSourceError, expire_stale_jobs, save_restore_upload, start_platform_backup,
        start_tenant_restore,
    )
    from .tenant_backup_pack import resolve_backup_file

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()

        if action == 'push_github':
            from .github_repo import push_code_to_github
            result = push_code_to_github(
                commit_message=(request.POST.get('commit_message') or '').strip()[:300],
                triggered_by=request.user,
            )
            (messages.success if result.ok else messages.error)(request, result.summary)
            return redirect('platform_panel')

        if action == 'create_version':
            from .github_repo import create_code_version
            result = create_code_version(
                version=(request.POST.get('version') or '').strip(),
                notes=(request.POST.get('notes') or '').strip(),
                push_code_first=request.POST.get('push_code_first') == '1',
                triggered_by=request.user,
            )
            (messages.success if result.ok else messages.error)(request, result.summary)
            return redirect('platform_panel')

        if action == 'backup_all':
            if PlatformBackupBatch.objects.filter(status=PlatformBackupBatch.Status.RUNNING).exists():
                messages.warning(request, 'มีการสำรองทุก Tenant กำลังทำงานอยู่ — รอให้เสร็จก่อน')
                return redirect('platform_panel')
            delivery = (request.POST.get('delivery') or 'server').strip()
            batch = start_platform_backup(
                user=request.user, include_media=request.POST.get('include_media') == '1', delivery=delivery,
            )
            where = {
                PlatformBackupBatch.Delivery.SERVER: 'เก็บไว้บน Server',
                PlatformBackupBatch.Delivery.DOWNLOAD: 'ดาวน์โหลดเป็น ZIP เมื่อเสร็จ',
                PlatformBackupBatch.Delivery.BOTH: 'เก็บบน Server และดาวน์โหลด ZIP เมื่อเสร็จ',
            }.get(batch.delivery, '')
            messages.success(
                request,
                f'เริ่มสำรองข้อมูลทุก Tenant แล้ว (batch #{batch.pk}, {batch.total_tenants} Tenant) — {where}',
            )
            return redirect('platform_panel')

        if action == 'restore':
            return _handle_restore(request, RestoreSourceError, save_restore_upload, start_tenant_restore, resolve_backup_file)

        messages.error(request, 'คำสั่งไม่ถูกต้อง')
        return redirect('platform_panel')

    expire_stale_jobs()

    from .github_repo import get_recent_commits, get_repo_status, list_versions, suggest_next_version
    repo_status = get_repo_status()
    versions = list_versions(50)
    tenants = list(Tenant.objects.order_by('slug'))
    latest_by_tenant = {}
    for log in TenantBackupLog.objects.filter(status=TenantBackupLog.Status.SUCCESS).order_by('-created_at', '-id'):
        latest_by_tenant.setdefault(log.tenant_id, log)
    tenant_rows = []
    for tenant in tenants:
        log = latest_by_tenant.get(tenant.pk)
        tenant_rows.append({
            'tenant': tenant,
            'last_backup': log,
            'downloadable': bool(log and resolve_backup_file(log)),
        })

    restore_choices = []
    for log in TenantBackupLog.objects.filter(status=TenantBackupLog.Status.SUCCESS).select_related('tenant').order_by('-created_at', '-id')[:150]:
        if resolve_backup_file(log):
            restore_choices.append(log)

    batches = list(PlatformBackupBatch.objects.select_related('created_by')[:15])
    for b in batches:
        b.zip_available = (
            b.status != PlatformBackupBatch.Status.RUNNING and not b.server_copies_removed and b.done_count > 0
        )
    return render(request, 'accounting/platform_panel.html', {
        'repo_status': repo_status,
        'commits': get_recent_commits(20),
        'versions': versions,
        'next_version': suggest_next_version(versions),
        'version_logs': CodeVersion.objects.select_related('created_by')[:50],
        'github_logs': GitHubPushLog.objects.select_related('triggered_by')[:50],
        'github_token_configured': bool(getattr(settings, 'GITHUB_TOKEN', '')),
        'github_target_branch': getattr(settings, 'GITHUB_BRANCH', '') or repo_status.get('branch') or 'main',
        'tenant_rows': tenant_rows,
        'batches': batches,
        'pending_download': next((
            b for b in batches
            if b.delivery in (PlatformBackupBatch.Delivery.DOWNLOAD, PlatformBackupBatch.Delivery.BOTH)
            and b.downloaded_at is None
            and b.zip_available
            and b.status in (PlatformBackupBatch.Status.SUCCESS, PlatformBackupBatch.Status.PARTIAL)
        ), None),
        'restore_choices': restore_choices,
        'restore_logs': TenantRestoreLog.objects.select_related('tenant', 'pre_restore_backup')[:30],
        'tenants': tenants,
        'has_active_jobs': _active_jobs(),
    })


def _handle_restore(request, RestoreSourceError, save_restore_upload, start_tenant_restore, resolve_backup_file):
    tenant = Tenant.objects.filter(pk=request.POST.get('tenant_id') or 0).first()
    if not tenant:
        messages.error(request, 'กรุณาเลือก Tenant ที่ต้องการกู้คืน')
        return redirect('platform_panel')
    if (request.POST.get('confirm_slug') or '').strip() != tenant.slug:
        messages.error(
            request,
            f'ยืนยันไม่ถูกต้อง — พิมพ์ slug "{tenant.slug}" เพื่อยืนยันการกู้คืน (ข้อมูลปัจจุบันของ Tenant จะถูกแทนที่)',
        )
        return redirect('platform_panel')
    if TenantRestoreLog.objects.filter(
        tenant=tenant, status__in=[TenantRestoreLog.Status.QUEUED, TenantRestoreLog.Status.RUNNING],
    ).exists():
        messages.warning(request, f'Tenant {tenant.slug} กำลังกู้คืนอยู่แล้ว')
        return redirect('platform_panel')

    restore_media = request.POST.get('restore_media') == '1'
    source = (request.POST.get('source') or '').strip()
    if source == 'upload':
        upload = request.FILES.get('backup_file')
        if not upload:
            messages.error(request, 'กรุณาเลือกไฟล์ .zip หรือ .sql')
            return redirect('platform_panel')
        try:
            path = save_restore_upload(upload)
        except RestoreSourceError as exc:
            messages.error(request, str(exc))
            return redirect('platform_panel')
        log = start_tenant_restore(
            tenant=tenant, user=request.user, upload_path=path,
            upload_name=upload.name or '', restore_media=restore_media,
        )
    else:
        src = TenantBackupLog.objects.select_related('tenant').filter(
            pk=request.POST.get('backup_log_id') or 0, status=TenantBackupLog.Status.SUCCESS,
        ).first()
        if not src or not resolve_backup_file(src):
            messages.error(request, 'ไม่พบไฟล์สำรองที่เลือกบนเซิร์ฟเวอร์')
            return redirect('platform_panel')
        log = start_tenant_restore(
            tenant=tenant, user=request.user, source_backup_log=src, restore_media=restore_media,
        )
    messages.success(
        request,
        f'เริ่มกู้คืน Tenant {tenant.slug} แล้ว (#{log.pk}) — ระบบจะสำรองข้อมูลปัจจุบันก่อนแล้วจึงกู้คืน ดูสถานะในตาราง Restore log',
    )
    return redirect('platform_panel')


@require_GET
def platform_status_view(request):
    if not _is_superuser(request):
        return JsonResponse({'ok': False}, status=403)
    from .platform_ops import expire_stale_jobs
    expire_stale_jobs()
    return JsonResponse({'ok': True, 'active': _active_jobs()})


@require_GET
def platform_batch_download_view(request, batch_id):
    """Download every tenant pack of one 'Backup all' run as a single ZIP."""
    if not _is_superuser(request):
        return HttpResponseForbidden('เฉพาะ Superuser')
    from .platform_ops import BatchZipError, open_batch_download
    from .tenant_backup_pack import content_disposition_zip
    batch = get_object_or_404(PlatformBackupBatch, pk=batch_id)
    try:
        stream, name = open_batch_download(batch)
    except BatchZipError as exc:
        messages.error(request, str(exc))
        return redirect('platform_panel')
    except Exception:  # noqa: BLE001 - never show a bare 500; the backups on the server are untouched
        import logging
        logging.getLogger(__name__).exception('platform batch zip failed batch_id=%s', batch_id)
        messages.error(request, 'สร้างไฟล์ ZIP ไม่สำเร็จ — ไฟล์สำรองบน Server ยังอยู่ครบ (ดูรายละเอียดใน log ของเซิร์ฟเวอร์)')
        return redirect('platform_panel')
    try:
        from .security_monitor import note_sql_export
        note_sql_export(request=request, tenant=None, user=request.user, source='platform_batch_download')
    except Exception:
        pass
    response = FileResponse(stream, as_attachment=True, filename=name)
    response['Content-Type'] = 'application/zip'
    response['Content-Disposition'] = content_disposition_zip(name)
    return response


@require_GET
def platform_backup_download_view(request, log_id):
    if not _is_superuser(request):
        return HttpResponseForbidden('เฉพาะ Superuser')
    from .tenant_backup_pack import content_disposition_zip, resolve_backup_file
    log = get_object_or_404(TenantBackupLog.objects.select_related('tenant'), pk=log_id)
    if log.status != TenantBackupLog.Status.SUCCESS:
        raise Http404('ไฟล์สำรองยังไม่พร้อม')
    path = resolve_backup_file(log)
    if not path:
        raise Http404('ไม่พบไฟล์สำรองบนเซิร์ฟเวอร์')
    log.download_count = (log.download_count or 0) + 1
    log.save(update_fields=['download_count'])
    try:
        from .security_monitor import note_sql_export
        note_sql_export(request=request, tenant=log.tenant, user=request.user, source='platform_backup_download')
    except Exception:
        pass
    response = FileResponse(path.open('rb'), as_attachment=True, filename=log.filename or path.name)
    response['Content-Type'] = 'application/zip'
    response['Content-Disposition'] = content_disposition_zip(log.filename or path.name)
    return response
