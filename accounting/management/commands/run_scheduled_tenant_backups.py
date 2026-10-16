"""
Run due TenantBackupSchedule jobs (call from cron every 5–15 minutes).

Example cron:
  */10 * * * * cd /var/www/accounting_ecommerce && ./venv/bin/python manage.py run_scheduled_tenant_backups
"""
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Start tenant backup pack jobs that are due according to TenantBackupSchedule'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='List due schedules without starting jobs',
        )
        parser.add_argument(
            '--force-tenant',
            type=str,
            default='',
            help='Force-run for one tenant slug (ignores next_run_at)',
        )

    def handle(self, *args, **options):
        from accounting.models import Tenant, TenantBackupLog, TenantBackupSchedule
        from accounting.tenant_backup_pack import compute_next_run, start_backup_job

        now = timezone.now()
        dry = options['dry_run']
        force_slug = (options['force_tenant'] or '').strip()

        if force_slug:
            tenant = Tenant.objects.filter(slug=force_slug).first()
            if not tenant:
                self.stderr.write(f'Tenant not found: {force_slug}')
                return
            schedule = TenantBackupSchedule.objects.filter(tenant=tenant).first()
            include_media = True if schedule is None else schedule.include_media
            if dry:
                self.stdout.write(f'[dry-run] would force backup {force_slug}')
                return
            log = start_backup_job(
                tenant=tenant,
                user=None,
                trigger=TenantBackupLog.Trigger.SCHEDULED,
                include_media=include_media,
            )
            self.stdout.write(self.style.SUCCESS(f'Started force backup #{log.pk} for {force_slug}'))
            return

        qs = TenantBackupSchedule.objects.filter(enabled=True).select_related('tenant')
        started = 0
        for schedule in qs:
            if not schedule.tenant_id or not schedule.tenant.is_active:
                continue
            next_at = schedule.next_run_at or compute_next_run(schedule, now=now)
            if schedule.next_run_at is None:
                schedule.next_run_at = next_at
                schedule.save(update_fields=['next_run_at', 'updated_at'])
            if next_at > now:
                continue
            # Skip if a job is already running/queued
            busy = TenantBackupLog.objects.filter(
                tenant=schedule.tenant,
                status__in=[TenantBackupLog.Status.QUEUED, TenantBackupLog.Status.RUNNING],
            ).exists()
            if busy:
                self.stdout.write(f'skip {schedule.tenant.slug}: job in progress')
                continue
            if dry:
                self.stdout.write(f'[dry-run] due {schedule.tenant.slug} next={next_at}')
                continue
            log = start_backup_job(
                tenant=schedule.tenant,
                user=schedule.updated_by,
                trigger=TenantBackupLog.Trigger.SCHEDULED,
                include_media=schedule.include_media,
            )
            # Advance next_run immediately so cron does not double-fire while job runs
            schedule.next_run_at = compute_next_run(schedule, now=now + timedelta(minutes=1))
            schedule.save(update_fields=['next_run_at', 'updated_at'])
            started += 1
            self.stdout.write(f'started #{log.pk} {schedule.tenant.slug}')

        self.stdout.write(self.style.SUCCESS(f'Done — started {started} job(s)'))
