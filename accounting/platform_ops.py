"""Superuser platform operations: back up all tenants, restore one tenant from a backup pack."""
from __future__ import annotations

import json
import logging
import shutil
import threading
import uuid
import zipfile
from pathlib import Path

from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)

MAX_RESTORE_UPLOAD_BYTES = 2 * 1024 * 1024 * 1024  # 2 GB
STALE_AFTER_HOURS = 6


def restore_upload_dir() -> Path:
    path = Path(settings.MEDIA_ROOT) / 'tenant_backups' / '_restore_uploads'
    path.mkdir(parents=True, exist_ok=True)
    return path


def _username(user) -> str:
    if user is not None and getattr(user, 'is_authenticated', False):
        return (getattr(user, 'username', '') or '')[:150]
    return ''


# ---------------------------------------------------------------------------
# Backup all tenants
# ---------------------------------------------------------------------------

def start_platform_backup(*, user, include_media: bool = True, delivery: str = 'server'):
    """Create a batch and back up every tenant one after another in a background thread.

    delivery: 'server' keep packs on the server, 'download' hand them over as one ZIP (server copies
    are removed once that download completes), 'both' keep on the server and offer the ZIP too.
    """
    from .activity_log import CAT_BACKUP, log_activity
    from .models import PlatformBackupBatch, Tenant, TenantBackupLog

    if delivery not in PlatformBackupBatch.Delivery.values:
        delivery = PlatformBackupBatch.Delivery.SERVER
    tenants = list(Tenant.objects.order_by('slug'))
    batch = PlatformBackupBatch.objects.create(
        created_by=user if getattr(user, 'pk', None) else None,
        created_by_username=_username(user),
        include_media=include_media,
        delivery=delivery,
        total_tenants=len(tenants),
        status=PlatformBackupBatch.Status.RUNNING if tenants else PlatformBackupBatch.Status.FAILED,
    )
    if not tenants:
        batch.finished_at = timezone.now()
        batch.save(update_fields=['finished_at'])
        return batch

    log_ids = []
    for tenant in tenants:
        log = TenantBackupLog.objects.create(
            tenant=tenant,
            trigger=TenantBackupLog.Trigger.PLATFORM,
            status=TenantBackupLog.Status.QUEUED,
            requested_by=user if getattr(user, 'pk', None) else None,
            requested_by_username=_username(user),
            include_media=include_media,
            batch=batch,
            scope_summary=(
                'Superuser: สำรองทุก Tenant — SQL + ไฟล์แนบ + activity log + tax audit trail'
                if include_media else
                'Superuser: สำรองทุก Tenant — SQL + activity log + tax audit trail (ไม่รวม media)'
            ),
        )
        log_ids.append(log.pk)
        log_activity(
            tenant=tenant, user=user, category=CAT_BACKUP, action='backup.platform_start',
            summary=f'Superuser เริ่มสำรองทุก Tenant (batch #{batch.pk})',
            object_type='TenantBackupLog', object_id=log.pk, object_label=tenant.slug,
            detail=f'include_media={include_media}', write_tax_audit=False,
        )

    thread = threading.Thread(
        target=_run_platform_batch, args=(batch.pk, log_ids), daemon=True, name=f'platform-backup-{batch.pk}',
    )
    thread.start()
    return batch


def _run_platform_batch(batch_id: int, log_ids: list[int]) -> None:
    from .models import PlatformBackupBatch, TenantBackupLog
    from .tenant_backup_pack import _run_backup_job

    close_old_connections()
    try:
        done = failed = 0
        for log_id in log_ids:
            try:
                _run_backup_job(log_id)  # sequential: one tenant at a time
            except Exception:  # noqa: BLE001
                logger.exception('platform backup: job crashed log_id=%s', log_id)
            close_old_connections()
            status = TenantBackupLog.objects.filter(pk=log_id).values_list('status', flat=True).first()
            if status == TenantBackupLog.Status.SUCCESS:
                done += 1
            else:
                failed += 1
            PlatformBackupBatch.objects.filter(pk=batch_id).update(done_count=done, failed_count=failed)
        if failed == 0:
            final = PlatformBackupBatch.Status.SUCCESS
        elif done == 0:
            final = PlatformBackupBatch.Status.FAILED
        else:
            final = PlatformBackupBatch.Status.PARTIAL
        PlatformBackupBatch.objects.filter(pk=batch_id).update(
            status=final, finished_at=timezone.now(), done_count=done, failed_count=failed,
        )
    except Exception:  # noqa: BLE001
        logger.exception('platform backup batch failed batch_id=%s', batch_id)
        PlatformBackupBatch.objects.filter(pk=batch_id).update(
            status=PlatformBackupBatch.Status.FAILED, finished_at=timezone.now(),
        )
    finally:
        close_old_connections()


def batch_tmp_dir() -> Path:
    """Scratch folder for the combined ZIP; falls back to the system temp dir if not writable.

    (A directory created by another OS user, e.g. root from a shell, would otherwise break
    downloads for the web server user.)
    """
    import os
    import tempfile

    path = Path(settings.MEDIA_ROOT) / 'tenant_backups' / '_batch_zip_tmp'
    try:
        path.mkdir(parents=True, exist_ok=True)
        if os.access(path, os.W_OK | os.X_OK):
            return path
    except OSError:
        pass
    logger.warning('batch zip tmp dir %s is not writable; using system temp dir', path)
    fallback = Path(tempfile.gettempdir()) / 'bizflow_batch_zip_tmp'
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


class BatchZipError(Exception):
    """The batch ZIP cannot be produced (nothing left on the server, still running, ...)."""


class _BatchZipStream:
    """File-like wrapper streamed to the browser.

    When the whole ZIP has been read (the client got every byte) and purge is requested, the
    per-tenant packs of that batch are removed from the server. An aborted download purges nothing.
    It deliberately has no fileno(), so the WSGI server must read through read() and we see EOF.
    """

    def __init__(self, path: Path, *, batch_id: int, log_ids: list[int], purge: bool):
        self.name = str(path)
        self._path = path
        self._fh = path.open('rb')
        self._batch_id, self._log_ids, self._purge = batch_id, log_ids, purge
        self._complete = False
        self._closed = False

    def read(self, size=-1):
        data = self._fh.read(size)
        if not data:
            self._complete = True
        return data

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self._fh.close()
        finally:
            try:
                self._path.unlink()
            except OSError:
                pass
        try:
            close_old_connections()
            mark_batch_downloaded(self._batch_id, self._log_ids, purge=self._purge and self._complete,
                                  completed=self._complete)
        except Exception:  # noqa: BLE001
            logger.exception('batch download bookkeeping failed batch_id=%s', self._batch_id)


def build_batch_zip(batch):
    """Zip every successful pack of the batch (stored, no recompression) into a temp file.

    Returns (zip_path, [log ids included], download_filename).
    """
    from .models import PlatformBackupBatch, TenantBackupLog
    from .tenant_backup_pack import resolve_backup_file

    if batch.status == PlatformBackupBatch.Status.RUNNING:
        raise BatchZipError('การสำรองยังไม่เสร็จ — รอให้เสร็จก่อน')
    entries = []
    for log in TenantBackupLog.objects.filter(
        batch=batch, status=TenantBackupLog.Status.SUCCESS,
    ).select_related('tenant').order_by('tenant__slug'):
        src = resolve_backup_file(log)
        if src:
            entries.append((log, src))
    if not entries:
        raise BatchZipError('ไม่มีไฟล์สำรองเหลือบน Server สำหรับชุดนี้ (อาจดาวน์โหลดและลบไปแล้ว)')

    stamp = timezone.localtime(batch.created_at).strftime('%Y%m%d_%H%M%S')
    download_name = f'biz-flow_all_tenants_backup_{stamp}_batch{batch.pk}.zip'
    tmp_path = batch_tmp_dir() / f'batch{batch.pk}_{uuid.uuid4().hex}.zip'
    manifest = {
        'batch_id': batch.pk,
        'created_at': batch.created_at.isoformat(),
        'include_media': batch.include_media,
        'tenants': [],
    }
    try:
        with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
            for log, src in entries:
                arcname = f'{log.tenant.slug}/{log.filename or src.name}'
                zf.write(src, arcname)
                manifest['tenants'].append({
                    'slug': log.tenant.slug, 'name': log.tenant.name, 'file': arcname,
                    'size_bytes': log.size_bytes, 'sha256': log.sha256, 'backup_log_id': log.pk,
                })
            zf.writestr('BATCH_MANIFEST.json', json.dumps(manifest, ensure_ascii=False, indent=2))
            zf.writestr(
                'README_BATCH.txt',
                'Backup ทุก Tenant (Biz-Flow)\n'
                'แต่ละโฟลเดอร์คือ Tenant หนึ่งราย ภายในเป็น Backup pack (.zip) ที่ใช้กู้คืนได้ที่หน้า Superuser Panel\n'
                'ตรวจความครบถ้วนด้วย sha256 ใน BATCH_MANIFEST.json\n',
            )
    except Exception:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        raise
    return tmp_path, [log.pk for log, _ in entries], download_name


def mark_batch_downloaded(batch_id: int, log_ids: list[int], *, purge: bool, completed: bool) -> None:
    """Record a finished ZIP download; for 'download' delivery remove the server copies."""
    from .models import PlatformBackupBatch, TenantBackupLog
    from .tenant_backup_pack import resolve_backup_file

    if not completed:
        return
    batch = PlatformBackupBatch.objects.filter(pk=batch_id).first()
    if not batch:
        return
    update = {'downloaded_at': timezone.now()}
    if purge and batch.delivery == PlatformBackupBatch.Delivery.DOWNLOAD:
        for log in TenantBackupLog.objects.filter(pk__in=log_ids):
            path = resolve_backup_file(log)
            if path:
                try:
                    path.unlink()
                except OSError:
                    logger.warning('could not remove backup copy %s', path)
                    continue
            note = ' | สำเนาบน Server ถูกลบหลังดาวน์โหลด ZIP สำเร็จ'
            TenantBackupLog.objects.filter(pk=log.pk).update(
                relative_path='', scope_summary=(log.scope_summary or '') + note,
            )
        update['server_copies_removed'] = True
    PlatformBackupBatch.objects.filter(pk=batch_id).update(**update)


def open_batch_download(batch):
    """Build the ZIP and return (stream, download_name) ready for FileResponse."""
    from .models import PlatformBackupBatch

    path, log_ids, name = build_batch_zip(batch)
    purge = batch.delivery == PlatformBackupBatch.Delivery.DOWNLOAD
    return _BatchZipStream(path, batch_id=batch.pk, log_ids=log_ids, purge=purge), name


def cleanup_stale_batch_zips(max_age_hours: int = 2) -> None:
    """Remove temp ZIPs left behind by a crashed worker."""
    import time
    cutoff = time.time() - max_age_hours * 3600
    for path in batch_tmp_dir().glob('*.zip'):
        try:
            if path.stat().st_mtime < cutoff:
                path.unlink()
        except OSError:
            pass


def expire_stale_jobs() -> None:
    """Mark jobs left 'running' by a server restart as failed so the panel never hangs."""
    from datetime import timedelta
    from .models import PlatformBackupBatch, TenantRestoreLog

    cleanup_stale_batch_zips()
    cutoff = timezone.now() - timedelta(hours=STALE_AFTER_HOURS)
    PlatformBackupBatch.objects.filter(
        status=PlatformBackupBatch.Status.RUNNING, created_at__lt=cutoff,
    ).update(status=PlatformBackupBatch.Status.FAILED, finished_at=timezone.now())
    TenantRestoreLog.objects.filter(
        status__in=[TenantRestoreLog.Status.QUEUED, TenantRestoreLog.Status.RUNNING], created_at__lt=cutoff,
    ).update(
        status=TenantRestoreLog.Status.FAILED, finished_at=timezone.now(),
        error_message='งานค้างจากการ restart เซิร์ฟเวอร์ (หมดเวลา)',
    )


# ---------------------------------------------------------------------------
# Restore one tenant
# ---------------------------------------------------------------------------

class RestoreSourceError(ValueError):
    pass


def save_restore_upload(upload) -> Path:
    """Persist an uploaded .zip/.sql to a private temp location; returns its path."""
    name = (upload.name or '').lower()
    if name.endswith('.zip'):
        suffix = '.zip'
    elif name.endswith('.sql'):
        suffix = '.sql'
    else:
        raise RestoreSourceError('รองรับเฉพาะไฟล์ .zip (Backup pack) หรือ .sql')
    if upload.size and upload.size > MAX_RESTORE_UPLOAD_BYTES:
        raise RestoreSourceError('ไฟล์ใหญ่เกินกำหนด (สูงสุด 2 GB)')
    dest = restore_upload_dir() / f'{uuid.uuid4().hex}{suffix}'
    with dest.open('wb') as fh:
        for chunk in upload.chunks():
            fh.write(chunk)
    return dest


def _read_sql_from_zip(zf: zipfile.ZipFile) -> tuple[str, dict]:
    from .tenant_backup_pack import PACK_FORMAT

    names = zf.namelist()
    manifest = {}
    if 'MANIFEST.json' in names:
        try:
            manifest = json.loads(zf.read('MANIFEST.json').decode('utf-8'))
        except (ValueError, UnicodeDecodeError) as exc:
            raise RestoreSourceError('MANIFEST.json ในไฟล์ ZIP อ่านไม่ได้') from exc
    if manifest.get('format') and manifest.get('format') != PACK_FORMAT:
        raise RestoreSourceError('ไฟล์ ZIP นี้ไม่ใช่ Backup pack ของระบบ')
    sql_names = [n for n in names if n.startswith('data/') and n.lower().endswith('.sql')]
    if not sql_names:
        raise RestoreSourceError('ไม่พบไฟล์ data/*.sql ใน Backup pack')
    raw = zf.read(sql_names[0])
    try:
        return raw.decode('utf-8'), manifest
    except UnicodeDecodeError:
        return raw.decode('utf-8-sig'), manifest


def _restore_media(zf: zipfile.ZipFile) -> int:
    """Copy media/<path> from the pack into MEDIA_ROOT (never outside it, never clobber same-size files)."""
    media_root = Path(settings.MEDIA_ROOT).resolve()
    restored = 0
    for info in zf.infolist():
        if info.is_dir() or not info.filename.startswith('media/'):
            continue
        rel = info.filename[len('media/'):].replace('\\', '/')
        if not rel or rel.startswith('/') or '..' in rel.split('/'):
            continue
        dest = (media_root / rel).resolve()
        try:
            dest.relative_to(media_root)
        except ValueError:
            continue
        if dest.is_file() and dest.stat().st_size == info.file_size:
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        with zf.open(info) as src, dest.open('wb') as out:
            shutil.copyfileobj(src, out)
        restored += 1
    return restored


def start_tenant_restore(
    *, tenant, user, source_backup_log=None, upload_path: Path | None = None,
    upload_name: str = '', restore_media: bool = True,
):
    """Queue a restore of ``tenant`` and run it in a background thread."""
    from .activity_log import CAT_BACKUP, log_activity
    from .models import TenantRestoreLog

    if source_backup_log is not None:
        kind = TenantRestoreLog.SourceKind.BACKUP_LOG
        source_name = source_backup_log.filename
        source_slug = source_backup_log.tenant.slug
    else:
        kind = TenantRestoreLog.SourceKind.UPLOAD
        source_name = upload_name or (upload_path.name if upload_path else '')
        source_slug = ''

    log = TenantRestoreLog.objects.create(
        tenant=tenant,
        requested_by=user if getattr(user, 'pk', None) else None,
        requested_by_username=_username(user),
        source_kind=kind,
        source_backup_log=source_backup_log,
        source_filename=source_name[:255],
        source_tenant_slug=source_slug,
        upload_path=str(upload_path) if upload_path else '',
        restore_media=restore_media,
    )
    log_activity(
        tenant=tenant, user=user, category=CAT_BACKUP, action='backup.restore_start',
        summary=f'Superuser เริ่มกู้คืนข้อมูล Tenant จาก {source_name}',
        object_type='TenantRestoreLog', object_id=log.pk, object_label=tenant.slug,
        detail=f'source={kind} restore_media={restore_media}', write_tax_audit=False,
    )
    thread = threading.Thread(target=_run_restore, args=(log.pk,), daemon=True, name=f'tenant-restore-{log.pk}')
    thread.start()
    return log


def _run_restore(log_id: int) -> None:
    close_old_connections()
    from .activity_log import CAT_BACKUP, log_activity
    from .models import TenantBackupLog, TenantRestoreLog
    from .tenant_backup_pack import build_tenant_backup_pack, resolve_backup_file
    from .tenant_sql_backup import TenantBackupError, import_tenant_sql

    try:
        log = TenantRestoreLog.objects.select_related('tenant', 'source_backup_log', 'requested_by').get(pk=log_id)
    except TenantRestoreLog.DoesNotExist:
        return
    tenant = log.tenant
    user = log.requested_by
    upload_path = Path(log.upload_path) if log.upload_path else None
    log.status = TenantRestoreLog.Status.RUNNING
    log.started_at = timezone.now()
    log.save(update_fields=['status', 'started_at'])

    try:
        # 1) open the source and validate it BEFORE touching any data
        if log.source_kind == TenantRestoreLog.SourceKind.BACKUP_LOG:
            src = resolve_backup_file(log.source_backup_log) if log.source_backup_log_id else None
            if not src:
                raise RestoreSourceError('ไม่พบไฟล์สำรองบนเซิร์ฟเวอร์ (อาจถูกลบตามนโยบายเก็บไฟล์)')
        else:
            src = upload_path
            if not src or not src.is_file():
                raise RestoreSourceError('ไม่พบไฟล์ที่อัปโหลด')

        zf = None
        if src.suffix.lower() == '.zip':
            if not zipfile.is_zipfile(src):
                raise RestoreSourceError('ไฟล์ ZIP ไม่ถูกต้อง')
            zf = zipfile.ZipFile(src)
            sql_text, manifest = _read_sql_from_zip(zf)
        else:
            raw = src.read_bytes()
            try:
                sql_text = raw.decode('utf-8')
            except UnicodeDecodeError:
                sql_text = raw.decode('utf-8-sig')
            manifest = {}
        from .tenant_sql_backup import _parse_header
        from .tenant_sql_backup import BACKUP_FORMAT
        header = _parse_header(sql_text)
        if header.get('format') != BACKUP_FORMAT:
            raise RestoreSourceError('ไฟล์นี้ไม่ใช่ SQL backup ของระบบ')
        log.source_tenant_slug = (header.get('tenant_slug') or manifest.get('tenant_slug') or log.source_tenant_slug)[:100]
        log.save(update_fields=['source_tenant_slug'])

        # 2) safety net: full backup of the current data first; abort if it cannot be made
        pre = TenantBackupLog.objects.create(
            tenant=tenant, trigger=TenantBackupLog.Trigger.PRE_RESTORE,
            status=TenantBackupLog.Status.RUNNING, started_at=timezone.now(),
            requested_by=user if getattr(user, 'pk', None) else None,
            requested_by_username=log.requested_by_username, include_media=False,
            scope_summary='สำรองอัตโนมัติก่อนกู้คืนข้อมูล (ไม่รวม media)',
        )
        try:
            path, pre_manifest = build_tenant_backup_pack(tenant, include_media=False)
            pre.status = TenantBackupLog.Status.SUCCESS
            pre.finished_at = timezone.now()
            pre.filename = path.name
            pre.relative_path = str(path.relative_to(Path(settings.MEDIA_ROOT))).replace('\\', '/')
            pre.size_bytes = int(pre_manifest.get('size_bytes') or path.stat().st_size)
            pre.sha256 = pre_manifest.get('sha256') or ''
            pre.manifest = pre_manifest
            pre.save()
        except Exception as exc:  # noqa: BLE001
            pre.status = TenantBackupLog.Status.FAILED
            pre.finished_at = timezone.now()
            pre.error_message = str(exc)[:2000]
            pre.save(update_fields=['status', 'finished_at', 'error_message'])
            raise RestoreSourceError(f'สำรองข้อมูลปัจจุบันก่อนกู้คืนไม่สำเร็จ จึงยกเลิกการกู้คืน: {exc}') from exc
        log.pre_restore_backup = pre
        log.save(update_fields=['pre_restore_backup'])

        # 3) restore (atomic: wipe + insert in one transaction, rolls back on error)
        result = import_tenant_sql(tenant, sql_text, wipe_first=True)
        log.inserted_rows = int(result.get('inserted_rows') or 0)
        try:  # the backup's user profiles replace the current ones; keep superusers able to administer
            from .services import ensure_superusers_are_tenant_admins
            ensure_superusers_are_tenant_admins(tenants=[tenant])
        except Exception:  # noqa: BLE001
            logger.exception('ensure_superusers_are_tenant_admins failed after restore')

        # 4) media files
        if log.restore_media and zf is not None:
            log.media_restored = _restore_media(zf)
        if zf is not None:
            zf.close()

        log.status = TenantRestoreLog.Status.SUCCESS
        log.finished_at = timezone.now()
        log.save()
        log_activity(
            tenant=tenant, user=user, category=CAT_BACKUP, action='backup.restore_done',
            summary=f'กู้คืนข้อมูล Tenant สำเร็จจาก {log.source_filename}',
            object_type='TenantRestoreLog', object_id=log.pk, object_label=tenant.slug,
            detail=f'rows={log.inserted_rows} media={log.media_restored} pre_restore_backup={pre.filename}',
            write_tax_audit=False,
        )
    except (RestoreSourceError, TenantBackupError) as exc:
        _fail_restore(log, str(exc))
    except Exception as exc:  # noqa: BLE001
        logger.exception('tenant restore failed log_id=%s', log_id)
        _fail_restore(log, f'{type(exc).__name__}: {exc}')
    finally:
        if upload_path and upload_path.is_file():
            try:
                upload_path.unlink()
            except OSError:
                pass
        close_old_connections()


def _fail_restore(log, message: str) -> None:
    from .activity_log import CAT_BACKUP, log_activity
    from .models import TenantRestoreLog

    log.status = TenantRestoreLog.Status.FAILED
    log.finished_at = timezone.now()
    log.error_message = message[:2000]
    log.save(update_fields=['status', 'finished_at', 'error_message'])
    try:
        log_activity(
            tenant=log.tenant, user=log.requested_by, category=CAT_BACKUP, action='backup.restore_fail',
            summary='กู้คืนข้อมูล Tenant ไม่สำเร็จ', object_type='TenantRestoreLog', object_id=log.pk,
            object_label=log.tenant.slug, detail=message[:2000], write_tax_audit=False,
        )
    except Exception:  # noqa: BLE001
        logger.exception('could not write restore failure activity log')
