"""Track package applicants / subscribers lifecycle for superuser follow-up."""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone

from .models import CompanySetting, PackageApplicant, PackageApplicantEvent


def _company_snapshot(tenant):
    company_name = tenant.name if tenant else ''
    address = ''
    tax_id = ''
    email = ''
    phone = ''
    if not tenant:
        return company_name, address, tax_id, email, phone
    try:
        cs = getattr(tenant, 'company_setting', None)
        if cs is None:
            cs = CompanySetting.objects.filter(tenant=tenant).first()
        if cs:
            company_name = cs.company_name or company_name
            address = cs.address or ''
            tax_id = cs.tax_id or ''
            email = cs.email or ''
            phone = cs.phone or ''
    except Exception:
        pass
    return company_name, address, tax_id, email, phone


def compute_applicant_status(tenant) -> str:
    if tenant is None:
        return PackageApplicant.STATUS_INACTIVE
    if not tenant.is_active:
        return PackageApplicant.STATUS_PENDING
    if tenant.is_package_locked():
        return PackageApplicant.STATUS_LOCKED
    days = tenant.days_until_package_expiry()
    if days is not None and days < 0:
        if tenant.is_in_package_grace_period():
            return PackageApplicant.STATUS_EXPIRED
        return PackageApplicant.STATUS_EXPIRED
    if days is not None and 0 <= days <= 60:
        return PackageApplicant.STATUS_EXPIRING
    from .package_rules import is_unpaid_trial, tenant_has_paid_subscription
    package = tenant.package
    if is_unpaid_trial(tenant) or (package and getattr(package, 'is_free_tier', False)):
        return PackageApplicant.STATUS_ACTIVE_TRIAL
    if package and tenant_has_paid_subscription(tenant):
        return PackageApplicant.STATUS_ACTIVE_PAID
    if package:
        return PackageApplicant.STATUS_ACTIVE_PAID
    return PackageApplicant.STATUS_ACTIVE_TRIAL


def sync_applicant_from_tenant(applicant: PackageApplicant, tenant=None, *, save=True):
    tenant = tenant or applicant.tenant
    if not tenant:
        return applicant
    company_name, address, tax_id, email, phone = _company_snapshot(tenant)
    package = tenant.package
    applicant.tenant = tenant
    applicant.package = package
    applicant.company_name = company_name or applicant.company_name
    if address:
        applicant.address = address
    if tax_id:
        applicant.tax_id = tax_id
    if email:
        applicant.email = email
    if phone:
        applicant.phone = phone
    if package:
        applicant.package_name = package.name
        applicant.package_code = package.code
    applicant.trial_ends_at = tenant.trial_ends_at
    applicant.expiry_date = tenant.package_expiry_local_date()
    applicant.status = compute_applicant_status(tenant)
    if save:
        applicant.save()
    return applicant


def add_applicant_event(
    applicant,
    event_type,
    *,
    title='',
    detail='',
    package_name='',
    amount=None,
    created_by=None,
):
    if not title:
        title = dict(PackageApplicantEvent.EVENT_CHOICES).get(event_type, event_type)
    return PackageApplicantEvent.objects.create(
        applicant=applicant,
        event_type=event_type,
        title=title,
        detail=detail or '',
        package_name=package_name or applicant.package_name or '',
        amount=amount,
        created_by=created_by,
    )


@transaction.atomic
def record_signup_application(*, user, tenant, package=None, created_by=None, password=''):
    """Create/update applicant row when a trial signup is submitted."""
    company_name, address, tax_id, email, phone = _company_snapshot(tenant)
    package = package or tenant.package
    profile = getattr(user, 'profile', None)
    login_username = (user.username or '').strip()
    applicant, created = PackageApplicant.objects.get_or_create(
        tenant=tenant,
        defaults={
            'user': user,
            'package': package,
            'status': PackageApplicant.STATUS_PENDING,
            'company_name': company_name,
            'address': address,
            'tax_id': tax_id,
            'first_name': (user.first_name or '').strip(),
            'last_name': (user.last_name or '').strip(),
            'email': (user.email or email or '').strip(),
            'phone': (getattr(profile, 'phone', '') or phone or '').strip(),
            'login_username': login_username,
            'login_password': (password or '')[:128],
            'note': getattr(tenant, 'signup_note', '') or '',
            'package_name': package.name if package else '',
            'package_code': package.code if package else '',
            'trial_ends_at': tenant.trial_ends_at,
            'expiry_date': tenant.package_expiry_local_date(),
        },
    )
    if not created:
        applicant.user = user
        applicant.note = getattr(tenant, 'signup_note', '') or applicant.note
        applicant.first_name = (user.first_name or applicant.first_name or '').strip()
        applicant.last_name = (user.last_name or applicant.last_name or '').strip()
        applicant.login_username = login_username or applicant.login_username
        if password:
            applicant.login_password = password[:128]
        sync_applicant_from_tenant(applicant, tenant, save=True)
        update_fields = ['status', 'login_username', 'updated_at']
        if password:
            update_fields.append('login_password')
        applicant.status = PackageApplicant.STATUS_PENDING
        applicant.save(update_fields=update_fields)

    add_applicant_event(
        applicant,
        PackageApplicantEvent.EVENT_SUBMITTED,
        title='ส่งคำขอสมัครใช้งาน',
        detail=(
            f'บริษัท: {applicant.company_name}\n'
            f'แพ็กเกจ: {applicant.package_name or "-"}\n'
            f'ชื่อผู้ใช้: {applicant.login_username or login_username or "-"}\n'
            f'อีเมล: {applicant.email}\n'
            f'เบอร์: {applicant.phone}\n'
            f'หมายเหตุ: {applicant.note or "-"}'
        ),
        package_name=applicant.package_name,
        created_by=created_by,
    )
    return applicant


@transaction.atomic
def record_applicant_approved(*, tenant, approved_by=None):
    applicant = PackageApplicant.objects.filter(tenant=tenant).select_related('package').first()
    if applicant is None:
        profile = tenant.user_profiles.select_related('user').filter(role='tenant_admin').first()
        user = profile.user if profile else None
        if user is None:
            return None
        applicant = record_signup_application(user=user, tenant=tenant, package=tenant.package)
    sync_applicant_from_tenant(applicant, tenant, save=False)
    applicant.status = compute_applicant_status(tenant)
    applicant.approved_at = timezone.now()
    applicant.save()
    add_applicant_event(
        applicant,
        PackageApplicantEvent.EVENT_APPROVED,
        title='อนุมัติเปิดใช้งาน',
        detail=f'สถานะ: {applicant.get_status_display()} · หมดอายุ: {applicant.expiry_date or "-"}',
        package_name=applicant.package_name,
        created_by=approved_by,
    )
    from .package_rules import is_unpaid_trial
    if applicant.package_id and (
        is_unpaid_trial(tenant) or getattr(applicant.package, 'is_free_tier', False)
    ):
        add_applicant_event(
            applicant,
            PackageApplicantEvent.EVENT_TRIAL_STARTED,
            title='เริ่มทดลองใช้',
            detail=f'ทดลองใช้ถึง {applicant.expiry_date or "-"}',
            package_name=applicant.package_name,
            created_by=approved_by,
        )
    return applicant


@transaction.atomic
def record_renew_requested(*, tenant, package, user=None, billing_info=None):
    applicant = PackageApplicant.objects.filter(tenant=tenant).first()
    if applicant is None and user is not None:
        applicant = record_signup_application(user=user, tenant=tenant, package=package)
    if applicant is None:
        return None
    sync_applicant_from_tenant(applicant, tenant)
    amount = None
    detail = f'เลือกแพ็กเกจ {package.name}'
    if billing_info:
        amount = billing_info.get('amount')
        detail = billing_info.get('label') or detail
    add_applicant_event(
        applicant,
        PackageApplicantEvent.EVENT_RENEW_REQUESTED,
        title='ขอต่ออายุ / อัปเกรด',
        detail=detail,
        package_name=package.name,
        amount=amount,
        created_by=user,
    )
    return applicant


@transaction.atomic
def record_payment_submitted(*, payment):
    applicant = PackageApplicant.objects.filter(tenant=payment.tenant).first()
    if applicant is None and payment.user_id:
        applicant = record_signup_application(
            user=payment.user, tenant=payment.tenant, package=payment.package,
        )
    if applicant is None:
        return None
    sync_applicant_from_tenant(applicant, payment.tenant)
    add_applicant_event(
        applicant,
        PackageApplicantEvent.EVENT_PAYMENT_SUBMITTED,
        title='ส่งสลิปชำระเงิน',
        detail=f'สถานะสลิป: {payment.get_status_display()} · ยอด {payment.amount}',
        package_name=payment.package.name,
        amount=payment.amount,
        created_by=payment.user,
    )
    return applicant


@transaction.atomic
def record_payment_reviewed(*, payment, approved: bool, reviewed_by=None):
    applicant = PackageApplicant.objects.filter(tenant=payment.tenant).first()
    if applicant is None:
        return None
    sync_applicant_from_tenant(applicant, payment.tenant, save=False)
    if approved:
        applicant.last_renewed_at = timezone.now()
        applicant.expiry_warn_60d_sent_for = None
        applicant.status = compute_applicant_status(payment.tenant)
        applicant.save()
        event_type = PackageApplicantEvent.EVENT_PAYMENT_APPROVED
        title = 'อนุมัติการชำระเงิน / ต่ออายุ'
    else:
        applicant.save()
        event_type = PackageApplicantEvent.EVENT_PAYMENT_REJECTED
        title = 'ปฏิเสธการชำระเงิน'
    add_applicant_event(
        applicant,
        event_type,
        title=title,
        detail=f'แพ็กเกจ {payment.package.name} · ยอด {payment.amount} · หมดอายุ {applicant.expiry_date or "-"}',
        package_name=payment.package.name,
        amount=payment.amount,
        created_by=reviewed_by,
    )
    return applicant


def backfill_applicants_from_tenants():
    """Create PackageApplicant rows for tenants that do not have one yet."""
    from .models import Tenant, UserProfile

    created = 0
    # Fill login_username for older rows that only have user FK.
    for applicant in PackageApplicant.objects.filter(login_username='', user__isnull=False).select_related('user'):
        if applicant.user_id and applicant.user.username:
            applicant.login_username = applicant.user.username
            applicant.save(update_fields=['login_username', 'updated_at'])

    existing_ids = set(
        PackageApplicant.objects.filter(tenant_id__isnull=False).values_list('tenant_id', flat=True)
    )
    for tenant in Tenant.objects.select_related('package').all():
        if tenant.id in existing_ids:
            continue
        profile = (
            UserProfile.objects.filter(tenant=tenant, role='tenant_admin')
            .select_related('user')
            .first()
            or UserProfile.objects.filter(tenant=tenant).select_related('user').first()
        )
        user = profile.user if profile else None
        package = tenant.package
        company_name, address, tax_id, cs_email, cs_phone = _company_snapshot(tenant)
        applicant = PackageApplicant.objects.create(
            tenant=tenant,
            user=user,
            package=package,
            status=compute_applicant_status(tenant),
            company_name=company_name or tenant.name or '',
            address=address,
            tax_id=tax_id,
            first_name=((user.first_name if user else '') or '').strip(),
            last_name=((user.last_name if user else '') or '').strip(),
            email=((user.email if user else '') or cs_email or '').strip(),
            phone=((getattr(profile, 'phone', None) if profile else None) or cs_phone or ''),
            login_username=((user.username if user else '') or '').strip(),
            note=getattr(tenant, 'signup_note', '') or '',
            package_name=package.name if package else '',
            package_code=package.code if package else '',
            trial_ends_at=tenant.trial_ends_at,
            expiry_date=tenant.package_expiry_local_date(),
            approved_at=timezone.now() if tenant.is_active else None,
        )
        add_applicant_event(
            applicant,
            PackageApplicantEvent.EVENT_NOTE,
            title='นำเข้าจาก Tenant ที่มีอยู่',
            detail='สร้างประวัติย้อนหลังจากข้อมูล Tenant ในระบบ',
        )
        created += 1
    return created


def refresh_all_applicant_statuses():
    """Recompute status for active applicants (expiry / lock)."""
    backfill_applicants_from_tenants()
    updated = 0
    qs = PackageApplicant.objects.select_related('tenant', 'package').filter(tenant__isnull=False)
    for applicant in qs:
        old = applicant.status
        sync_applicant_from_tenant(applicant, applicant.tenant, save=False)
        new = applicant.status
        if old != new:
            applicant.save()
            if new == PackageApplicant.STATUS_EXPIRED and old != PackageApplicant.STATUS_EXPIRED:
                add_applicant_event(
                    applicant,
                    PackageApplicantEvent.EVENT_EXPIRED,
                    title='แพ็กเกจหมดอายุ',
                    detail=f'วันหมดอายุ {applicant.expiry_date or "-"}',
                    package_name=applicant.package_name,
                )
            elif new == PackageApplicant.STATUS_LOCKED and old != PackageApplicant.STATUS_LOCKED:
                add_applicant_event(
                    applicant,
                    PackageApplicantEvent.EVENT_LOCKED,
                    title='บัญชีถูกล็อก',
                    detail='เกินกำหนดผ่อนผันหลังหมดอายุ',
                    package_name=applicant.package_name,
                )
            elif new == PackageApplicant.STATUS_EXPIRING and old not in (
                PackageApplicant.STATUS_EXPIRING, PackageApplicant.STATUS_EXPIRED, PackageApplicant.STATUS_LOCKED,
            ):
                add_applicant_event(
                    applicant,
                    PackageApplicantEvent.EVENT_EXPIRY_WARN_60D,
                    title='เข้าสู่ช่วงใกล้หมดอายุ (<60 วัน)',
                    detail=f'เหลือ {applicant.days_until_expiry()} วัน',
                    package_name=applicant.package_name,
                )
            updated += 1
        else:
            applicant.save(update_fields=['updated_at', 'expiry_date', 'trial_ends_at', 'package_name', 'package_code'])
    return updated
