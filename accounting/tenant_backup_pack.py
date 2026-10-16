"""
Tenant self-service backup pack (ZIP).

Package contents:
  - data/{tenant}_backup.sql          — full tenant SQL (existing exporter)
  - media/…                           — attachments / logos / proofs (optional)
  - logs/activity_log.json            — TenantActivityLog (approval / change evidence)
  - logs/tax_audit_trail.json         — TaxAuditTrail (document version / change history)
  - MANIFEST.json                     — counts, hashes, scope for auditors
  - README_BACKUP.txt                 — Thai restore / SLA pointers
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from django.conf import settings
from django.core.files.storage import default_storage
from django.db import close_old_connections
from django.utils import timezone

logger = logging.getLogger(__name__)

PACK_FORMAT = 'ACCOUNTING2_TENANT_BACKUP_PACK'
PACK_VERSION = 1

# (model_label, tenant_filter_path, file_field_names)
MEDIA_SOURCES = (
    ('accounting.JournalAttachment', 'journal__tenant', ('file',)),
    ('accounting.Purchase', 'tenant', ('attachment', 'payment_proof')),
    ('accounting.Payment', 'tenant', ('attachment',)),
    ('accounting.ElectricityBill', 'tenant', ('bill_file',)),
    ('accounting.CompanySetting', 'tenant', ('logo', 'signature_image', 'stamp_image')),
    ('accounting.Product', 'tenant', ('image',)),
    ('accounting.ProductImage', 'tenant', ('image',)),
    ('accounting.OnlineOrder', 'tenant', ('payment_slip',)),
    ('accounting.EcommerceSetting', 'tenant', (
        'logo', 'promptpay_qr_image', 'hero_image',
        'banner_1_image', 'banner_2_image', 'banner_3_image', 'banner_4_image',
        'promo_1_image', 'promo_2_image',
        'carousel_1_image', 'carousel_2_image', 'carousel_3_image',
        'world_image',
    )),
    ('accounting.PackagePayment', 'tenant', ('slip',)),
)


def backup_pack_dir(tenant) -> Path:
    root = Path(settings.MEDIA_ROOT) / 'tenant_backups' / str(tenant.slug)
    root.mkdir(parents=True, exist_ok=True)
    return root


def pack_filename(tenant, when: datetime | None = None) -> str:
    when = when or timezone.localtime()
    stamp = when.strftime('%Y%m%d_%H%M%S')
    raw = (getattr(tenant, 'name', None) or tenant.slug or 'tenant').strip()
    safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]', '', raw)
    safe = re.sub(r'\s+', '_', safe).strip('._') or tenant.slug
    return f'{safe}_tenant_pack_{stamp}.zip'


def content_disposition_zip(filename: str) -> str:
    from urllib.parse import quote
    ascii_name = filename.encode('ascii', 'ignore').decode().strip('._') or 'tenant_backup.zip'
    if not ascii_name.lower().endswith('.zip'):
        ascii_name = 'tenant_backup.zip'
    encoded = quote(filename, safe='')
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def _json_default(obj: Any):
    if isinstance(obj, datetime):
        return obj.isoformat()
    if hasattr(obj, 'isoformat'):
        return obj.isoformat()
    return str(obj)


def _serialize_qs(qs, fields: list[str] | None = None) -> list[dict]:
    rows = []
    for obj in qs.iterator(chunk_size=200):
        if fields:
            data = {f: getattr(obj, f, None) for f in fields}
        else:
            data = {}
            for f in obj._meta.fields:
                data[f.name] = getattr(obj, f.name)
        # Normalize FKs to ids
        for key, val in list(data.items()):
            if hasattr(val, 'pk') and not isinstance(val, (str, int, float, bool, type(None))):
                data[key] = val.pk
        rows.append(data)
    return rows


def collect_media_entries(tenant) -> list[tuple[str, Path]]:
    """Return list of (arcname under media/, absolute Path)."""
    from django.apps import apps

    seen: set[str] = set()
    entries: list[tuple[str, Path]] = []
    for label, filter_path, field_names in MEDIA_SOURCES:
        try:
            model = apps.get_model(label)
        except LookupError:
            continue
        qs = model.objects.filter(**{filter_path: tenant})
        for obj in qs.iterator(chunk_size=100):
            for fname in field_names:
                field = getattr(obj, fname, None)
                if not field or not getattr(field, 'name', None):
                    continue
                name = field.name.replace('\\', '/')
                if name in seen:
                    continue
                try:
                    if hasattr(field, 'path'):
                        path = Path(field.path)
                    else:
                        path = Path(settings.MEDIA_ROOT) / name
                    if not path.is_file():
                        # Try storage path
                        if default_storage.exists(name):
                            path = Path(default_storage.path(name))
                        else:
                            continue
                except Exception:
                    continue
                if not path.is_file():
                    continue
                seen.add(name)
                entries.append((name, path))
    return entries


def build_manifest(tenant, *, include_media: bool, media_count: int, sql_bytes: int, log_counts: dict) -> dict:
    return {
        'format': PACK_FORMAT,
        'version': PACK_VERSION,
        'created_at': timezone.now().isoformat(),
        'tenant_id': tenant.pk,
        'tenant_slug': tenant.slug,
        'tenant_name': tenant.name,
        'include_media': include_media,
        'counts': {
            'media_files': media_count,
            'sql_bytes': sql_bytes,
            **log_counts,
        },
        'scope_th': (
            'ชุดสำรองข้อมูล Tenant ครบชุด: เอกสารทางธุรกิจ (SQL), '
            'ไฟล์แนบ/สื่อ, บันทึกกิจกรรม (รวมเหตุการณ์อนุมัติ/เปลี่ยนแปลง), '
            'และ Audit Trail / ประวัติการแก้ไขเอกสารภาษี-บัญชี'
        ),
        'scope_en': (
            'Full tenant backup pack: business documents (SQL), media/attachments, '
            'activity log (including approval/change events), and tax/GL audit trail'
        ),
        'sla_url': '/sla/',
        'dpa_url': '/dpa/',
    }


def build_readme(tenant, manifest: dict) -> str:
    return (
        f"Biz-Flow Tenant Backup Pack\n"
        f"============================\n"
        f"Tenant: {tenant.name} ({tenant.slug})\n"
        f"Created: {manifest.get('created_at')}\n"
        f"Format: {PACK_FORMAT} v{PACK_VERSION}\n\n"
        f"เนื้อหาในไฟล์ ZIP\n"
        f"-----------------\n"
        f"1) data/*.sql — ข้อมูลธุรกิจทั้งหมดของ Tenant (นำเข้าได้ที่ตั้งค่าบริษัท → Import SQL)\n"
        f"2) media/ — ไฟล์แนบ สลิป โลโก้ ฯลฯ (คัดลอกกลับไปที่ MEDIA ของเซิร์ฟเวอร์เมื่อกู้คืน)\n"
        f"3) logs/activity_log.json — บันทึกกิจกรรมผู้ใช้ / การอนุมัติ / การเปลี่ยนแปลง\n"
        f"4) logs/tax_audit_trail.json — ประวัติเวอร์ชัน/การแก้ไขเอกสารภาษีและบัญชี\n"
        f"5) MANIFEST.json — สรุปขอบเขตและจำนวนรายการ (ใช้เป็นหลักฐานกับผู้ตรวจประเมิน)\n\n"
        f"ความรับผิดชอบและ SLA\n"
        f"--------------------\n"
        f"- ลูกค้า (Controller ของข้อมูลใน Tenant): รับผิดชอบ export ตามกำหนดเวลาและเก็บสำเนานอกระบบ\n"
        f"- ผู้ให้บริการ (Processor): สำรองระดับแพลตฟอร์มตาม /sla/ และประมวลผลตาม /dpa/\n"
        f"- เมื่อยกเลิกบริการ: ดาวน์โหลดชุดสำรองภายในระยะเวลาใน SLA แล้วระบบลบข้อมูลสำรองตามนโยบาย\n"
    )


def build_tenant_backup_pack(tenant, *, include_media: bool = True) -> tuple[Path, dict]:
    """Build ZIP on disk under media/tenant_backups/<slug>/. Returns (path, manifest)."""
    from .models import TaxAuditTrail, TenantActivityLog
    from .tenant_sql_backup import backup_filename, export_tenant_sql

    dest_dir = backup_pack_dir(tenant)
    filename = pack_filename(tenant)
    dest = dest_dir / filename

    sql_text = export_tenant_sql(tenant)
    sql_bytes = len(sql_text.encode('utf-8'))
    sql_name = backup_filename(tenant)

    activity_qs = TenantActivityLog.objects.filter(tenant=tenant).order_by('id')
    audit_qs = TaxAuditTrail.objects.filter(tenant=tenant).order_by('id')
    activity_rows = _serialize_qs(activity_qs)
    audit_rows = _serialize_qs(audit_qs)
    media_entries = collect_media_entries(tenant) if include_media else []

    log_counts = {
        'activity_log_rows': len(activity_rows),
        'tax_audit_trail_rows': len(audit_rows),
    }
    manifest = build_manifest(
        tenant,
        include_media=include_media,
        media_count=len(media_entries),
        sql_bytes=sql_bytes,
        log_counts=log_counts,
    )
    readme = build_readme(tenant, manifest)

    hasher = hashlib.sha256()
    with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f'data/{sql_name}', sql_text)
        zf.writestr(
            'logs/activity_log.json',
            json.dumps(activity_rows, ensure_ascii=False, indent=2, default=_json_default),
        )
        zf.writestr(
            'logs/tax_audit_trail.json',
            json.dumps(audit_rows, ensure_ascii=False, indent=2, default=_json_default),
        )
        zf.writestr('MANIFEST.json', json.dumps(manifest, ensure_ascii=False, indent=2))
        zf.writestr('README_BACKUP.txt', readme)
        for arc_rel, path in media_entries:
            arcname = f'media/{arc_rel}'
            try:
                zf.write(path, arcname)
            except OSError as exc:
                logger.warning('skip media %s: %s', path, exc)

    with dest.open('rb') as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b''):
            hasher.update(chunk)

    manifest['sha256'] = hasher.hexdigest()
    manifest['filename'] = filename
    manifest['size_bytes'] = dest.stat().st_size
    # Rewrite manifest inside zip with sha256 — append sidecar next to zip
    sidecar = dest.with_suffix('.manifest.json')
    sidecar.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    return dest, manifest


def prune_old_backups(tenant, keep: int) -> int:
    keep = max(int(keep or 1), 1)
    folder = backup_pack_dir(tenant)
    files = sorted(folder.glob('*_tenant_pack_*.zip'), key=lambda p: p.stat().st_mtime, reverse=True)
    removed = 0
    for path in files[keep:]:
        try:
            path.unlink(missing_ok=True)
            path.with_suffix('.manifest.json').unlink(missing_ok=True)
            removed += 1
        except OSError:
            pass
    # Also mark DB rows without file
    from .models import TenantBackupLog
    keep_names = {p.name for p in files[:keep]}
    stale = TenantBackupLog.objects.filter(
        tenant=tenant,
        status=TenantBackupLog.Status.SUCCESS,
    ).exclude(filename__in=keep_names)
    for row in stale:
        if row.relative_path:
            full = Path(settings.MEDIA_ROOT) / row.relative_path
            if not full.is_file():
                row.relative_path = ''
                row.save(update_fields=['relative_path'])
    return removed


def compute_next_run(schedule, *, now=None):
    """Return timezone-aware next run datetime from schedule settings."""
    now = timezone.localtime(now or timezone.now())
    t = schedule.schedule_time or datetime.strptime('02:00', '%H:%M').time()

    def combine(day):
        naive = datetime.combine(day, t)
        return timezone.make_aware(naive, timezone.get_current_timezone()) if timezone.is_naive(naive) else naive

    freq = schedule.frequency
    if freq == schedule.Frequency.DAILY:
        candidate = combine(now.date())
        if candidate > now:
            return candidate
        return combine(now.date() + timedelta(days=1))

    if freq == schedule.Frequency.WEEKLY:
        weekday = int(schedule.weekday or now.isoweekday())
        weekday = min(max(weekday, 1), 7)
        days_ahead = (weekday - now.isoweekday()) % 7
        candidate = combine(now.date() + timedelta(days=days_ahead))
        if candidate > now:
            return candidate
        return combine(now.date() + timedelta(days=days_ahead + 7))

    # monthly
    day = int(schedule.day_of_month or 1)
    day = min(max(day, 1), 28)
    year, month = now.year, now.month
    candidate = combine(datetime(year, month, day).date())
    if candidate > now:
        return candidate
    if month == 12:
        year, month = year + 1, 1
    else:
        month += 1
    return combine(datetime(year, month, day).date())


def start_backup_job(
    *,
    tenant,
    user=None,
    trigger: str = 'manual',
    include_media: bool | None = None,
) -> 'TenantBackupLog':
    from .activity_log import CAT_BACKUP, log_activity
    from .models import TenantBackupLog, TenantBackupSchedule

    if include_media is None:
        schedule = TenantBackupSchedule.objects.filter(tenant=tenant).first()
        include_media = True if schedule is None else bool(schedule.include_media)

    username = ''
    if user is not None and getattr(user, 'is_authenticated', False):
        username = (getattr(user, 'username', '') or '')[:150]

    log = TenantBackupLog.objects.create(
        tenant=tenant,
        trigger=trigger,
        status=TenantBackupLog.Status.QUEUED,
        requested_by=user if getattr(user, 'pk', None) else None,
        requested_by_username=username,
        include_media=include_media,
        scope_summary=(
            'Export ชุดสำรอง Tenant: SQL + ไฟล์แนบ + activity log + tax audit trail'
            if include_media else
            'Export ชุดสำรอง Tenant: SQL + activity log + tax audit trail (ไม่รวม media)'
        ),
    )
    log_activity(
        tenant=tenant,
        user=user,
        category=CAT_BACKUP,
        action='backup.export_start',
        summary=f'เริ่มสำรองข้อมูล Tenant ({trigger})',
        object_type='TenantBackupLog',
        object_id=log.pk,
        object_label=tenant.slug,
        detail=f'include_media={include_media}',
        write_tax_audit=False,
    )

    thread = threading.Thread(
        target=_run_backup_job,
        args=(log.pk,),
        daemon=True,
        name=f'tenant-backup-{log.pk}',
    )
    thread.start()
    return log


def _run_backup_job(log_id: int) -> None:
    close_old_connections()
    from .activity_log import CAT_BACKUP, log_activity
    from .models import TenantBackupLog, TenantBackupSchedule

    try:
        log = TenantBackupLog.objects.select_related('tenant').get(pk=log_id)
    except TenantBackupLog.DoesNotExist:
        return

    tenant = log.tenant
    user = log.requested_by
    log.status = TenantBackupLog.Status.RUNNING
    log.started_at = timezone.now()
    log.save(update_fields=['status', 'started_at'])

    try:
        path, manifest = build_tenant_backup_pack(tenant, include_media=log.include_media)
        rel = str(path.relative_to(Path(settings.MEDIA_ROOT))).replace('\\', '/')
        log.status = TenantBackupLog.Status.SUCCESS
        log.finished_at = timezone.now()
        log.filename = path.name
        log.relative_path = rel
        log.size_bytes = int(manifest.get('size_bytes') or path.stat().st_size)
        log.sha256 = manifest.get('sha256') or ''
        log.manifest = manifest
        log.error_message = ''
        log.save()

        schedule = TenantBackupSchedule.objects.filter(tenant=tenant).first()
        keep = schedule.keep_copies if schedule else 7
        prune_old_backups(tenant, keep)
        if schedule:
            schedule.last_run_at = timezone.now()
            schedule.next_run_at = compute_next_run(schedule)
            schedule.save(update_fields=['last_run_at', 'next_run_at', 'updated_at'])

        log_activity(
            tenant=tenant,
            user=user,
            category=CAT_BACKUP,
            action='backup.export_done',
            summary=f'สำรองข้อมูลสำเร็จ: {path.name}',
            object_type='TenantBackupLog',
            object_id=log.pk,
            object_label=path.name,
            detail=f'sha256={log.sha256} size={log.size_bytes}',
            write_tax_audit=False,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception('tenant backup failed log_id=%s', log_id)
        log.status = TenantBackupLog.Status.FAILED
        log.finished_at = timezone.now()
        log.error_message = str(exc)[:2000]
        log.save(update_fields=['status', 'finished_at', 'error_message'])
        log_activity(
            tenant=tenant,
            user=user,
            category=CAT_BACKUP,
            action='backup.export_fail',
            summary='สำรองข้อมูลไม่สำเร็จ',
            object_type='TenantBackupLog',
            object_id=log.pk,
            object_label=tenant.slug,
            detail=str(exc)[:2000],
            write_tax_audit=False,
        )
    finally:
        close_old_connections()


def resolve_backup_file(log) -> Path | None:
    if not log.relative_path:
        return None
    path = Path(settings.MEDIA_ROOT) / log.relative_path
    try:
        path.resolve().relative_to(Path(settings.MEDIA_ROOT).resolve())
    except ValueError:
        return None
    return path if path.is_file() else None
