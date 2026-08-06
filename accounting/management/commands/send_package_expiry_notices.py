"""Send package expiry notices (60-day warning + lock warning)."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from accounting.applicant_tracker import (
    add_applicant_event,
    refresh_all_applicant_statuses,
    sync_applicant_from_tenant,
)
from accounting.mail_notify import (
    notify_admin_expiring_applicants,
    notify_tenant_package_expiry_warning,
    notify_tenant_package_lock_warning,
)
from accounting.models import PackageApplicant, PackageApplicantEvent, Tenant


class Command(BaseCommand):
    help = 'Send package expiry emails (<60 days) and lock warnings; refresh applicant statuses'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='Do not send email or save flags')

    def handle(self, *args, **options):
        dry = options['dry_run']
        today = timezone.localdate()
        refreshed = 0 if dry else refresh_all_applicant_statuses()
        self.stdout.write(f'Refreshed applicant statuses: {refreshed}')

        expiry_sent = 0
        lock_sent = 0
        expiring_for_admin = []

        tenants = Tenant.objects.filter(is_active=True, trial_ends_at__isnull=False).select_related('package')
        for tenant in tenants:
            days = tenant.days_until_package_expiry()
            if days is None:
                continue
            exp = tenant.package_expiry_local_date()

            # 60-day (or less) warning to tenant users
            if 0 <= days <= 60 and not tenant.is_package_locked():
                already = tenant.expiry_warn_60d_sent_for == exp
                if not already:
                    if dry:
                        self.stdout.write(f'[dry-run] expiry warn {tenant.slug} days={days}')
                    else:
                        ok = notify_tenant_package_expiry_warning(tenant=tenant)
                        if ok:
                            tenant.expiry_warn_60d_sent_for = exp
                            # keep legacy 14d flag when within 14 days
                            if days <= 14:
                                tenant.expiry_warn_14d_sent_for = exp
                            tenant.save(update_fields=['expiry_warn_60d_sent_for', 'expiry_warn_14d_sent_for'])
                            applicant = PackageApplicant.objects.filter(tenant=tenant).first()
                            if applicant:
                                sync_applicant_from_tenant(applicant, tenant, save=False)
                                applicant.expiry_warn_60d_sent_for = exp
                                applicant.status = PackageApplicant.STATUS_EXPIRING
                                applicant.save()
                                add_applicant_event(
                                    applicant,
                                    PackageApplicantEvent.EVENT_EXPIRY_WARN_60D,
                                    title=f'แจ้งเตือนใกล้หมดอายุ (เหลือ {days} วัน)',
                                    detail=f'ส่งอีเมลแจ้งผู้ใช้งานแล้ว · หมดอายุ {exp}',
                                    package_name=applicant.package_name,
                                )
                            expiry_sent += 1
                expiring_for_admin.append((tenant, days, exp))

            # lock warning during grace
            if tenant.is_in_package_grace_period():
                if tenant.lock_warn_sent_for != exp:
                    if dry:
                        self.stdout.write(f'[dry-run] lock warn {tenant.slug}')
                    else:
                        ok = notify_tenant_package_lock_warning(tenant=tenant)
                        if ok:
                            tenant.lock_warn_sent_for = exp
                            tenant.save(update_fields=['lock_warn_sent_for'])
                            lock_sent += 1

        if expiring_for_admin and not dry:
            notify_admin_expiring_applicants(items=expiring_for_admin)

        self.stdout.write(self.style.SUCCESS(
            f'Done. expiry_warns={expiry_sent} lock_warns={lock_sent} expiring={len(expiring_for_admin)} dry={dry}'
        ))
