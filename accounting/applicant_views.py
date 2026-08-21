"""Superuser CRM: package applicants / subscribers list and detail."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from .applicant_tracker import add_applicant_event, refresh_all_applicant_statuses, sync_applicant_from_tenant
from .models import PackageApplicant, PackageApplicantEvent


def _require_superuser(request):
    if not request.user.is_authenticated or not request.user.is_superuser:
        return False
    return True


def _platform_smtp_status_context():
    from .mail_notify import platform_smtp_configured
    from .models import AppSetting

    try:
        app = AppSetting.get_singleton()
    except Exception:
        app = None
    return {
        'platform_smtp_ok': platform_smtp_configured(app),
        'platform_smtp_username': (getattr(app, 'smtp_username', '') or '').strip() if app else '',
        'platform_notify_email': (getattr(app, 'notify_email', '') or '').strip() if app else '',
    }


def _apply_login_password(applicant, raw_password, *, changed_by=None):
    """Update Django auth password only — never persist plaintext credentials."""
    password = (raw_password or '').strip()
    if not password:
        return False
    if not applicant.login_username and applicant.user_id:
        applicant.login_username = applicant.user.username
    # Clear any previously stored plaintext copy.
    applicant.login_password = ''
    applicant.save(update_fields=['login_password', 'login_username', 'updated_at'])
    if applicant.user_id:
        user = applicant.user
        user.set_password(password)
        user.save(update_fields=['password'])
    add_applicant_event(
        applicant,
        PackageApplicantEvent.EVENT_NOTE,
        title='ตั้ง/อัปเดตรหัสผ่านโดยแอดมิน',
        detail='อัปเดตรหัสผ่านล็อกอินในระบบแล้ว (ไม่เก็บรหัสผ่านแบบ plaintext)',
        created_by=changed_by,
    )
    return True


def _delete_applicant(applicant, *, delete_tenant=False):
    """Delete applicant CRM row; optionally remove inactive pending tenant + its users."""
    tenant = applicant.tenant
    company = applicant.company_name or applicant.login_username or str(applicant.pk)
    with transaction.atomic():
        applicant.delete()
        if delete_tenant and tenant is not None and not tenant.is_active:
            from .models import UserProfile
            profiles = list(UserProfile.objects.filter(tenant=tenant).select_related('user'))
            users = [p.user for p in profiles if p.user_id]
            for profile in profiles:
                profile.delete()
            tenant.delete()
            for user in users:
                if not UserProfile.objects.filter(user=user).exists() and not user.is_superuser:
                    user.delete()
    return company


@login_required
@require_http_methods(['GET', 'POST'])
def package_applicants_view(request):
    if not _require_superuser(request):
        return HttpResponseForbidden('เฉพาะ Superuser')

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'refresh_status':
            updated = refresh_all_applicant_statuses()
            messages.success(request, f'อัปเดตสถานะผู้สมัครแล้ว ({updated} รายการเปลี่ยนสถานะ)')
            return redirect('package_applicants')

        applicant_id = request.POST.get('applicant_id')
        applicant = None
        if applicant_id:
            applicant = PackageApplicant.objects.select_related('tenant', 'user').filter(pk=applicant_id).first()

        if action == 'set_password' and applicant:
            password = request.POST.get('login_password') or ''
            if len(password.strip()) < 4:
                messages.error(request, 'รหัสผ่านต้องมีอย่างน้อย 4 ตัวอักษร')
            else:
                _apply_login_password(applicant, password, changed_by=request.user)
                messages.success(
                    request,
                    f'บันทึกรหัสผ่านของ {applicant.login_username or applicant.company_name} แล้ว',
                )
            return redirect('package_applicants')

        if action == 'delete' and applicant:
            label = _delete_applicant(
                applicant,
                delete_tenant=bool(request.POST.get('delete_tenant')),
            )
            messages.success(request, f'ลบผู้สมัคร “{label}” แล้ว')
            return redirect('package_applicants')

    status = (request.GET.get('status') or '').strip()
    q = (request.GET.get('q') or '').strip()
    applicants = (
        PackageApplicant.objects.select_related('tenant', 'package', 'user')
        .prefetch_related('events')
        .all()
    )
    if status:
        applicants = applicants.filter(status=status)
    if q:
        applicants = applicants.filter(
            Q(company_name__icontains=q)
            | Q(email__icontains=q)
            | Q(tax_id__icontains=q)
            | Q(first_name__icontains=q)
            | Q(last_name__icontains=q)
            | Q(phone__icontains=q)
            | Q(login_username__icontains=q)
            | Q(tenant__slug__icontains=q)
            | Q(user__username__icontains=q)
        )

    counts = {
        'all': PackageApplicant.objects.count(),
        'pending_approval': PackageApplicant.objects.filter(status=PackageApplicant.STATUS_PENDING).count(),
        'active_trial': PackageApplicant.objects.filter(status=PackageApplicant.STATUS_ACTIVE_TRIAL).count(),
        'active_paid': PackageApplicant.objects.filter(status=PackageApplicant.STATUS_ACTIVE_PAID).count(),
        'expiring_soon': PackageApplicant.objects.filter(status=PackageApplicant.STATUS_EXPIRING).count(),
        'expired': PackageApplicant.objects.filter(status=PackageApplicant.STATUS_EXPIRED).count(),
        'locked': PackageApplicant.objects.filter(status=PackageApplicant.STATUS_LOCKED).count(),
    }
    return render(request, 'accounting/package_applicants.html', {
        'applicants': applicants[:500],
        'status_filter': status,
        'q': q,
        'counts': counts,
        'status_choices': PackageApplicant.STATUS_CHOICES,
        **_platform_smtp_status_context(),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def package_applicant_detail_view(request, applicant_id):
    if not _require_superuser(request):
        return HttpResponseForbidden('เฉพาะ Superuser')

    applicant = get_object_or_404(
        PackageApplicant.objects.select_related('tenant', 'package', 'user'),
        pk=applicant_id,
    )
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_note':
            note = (request.POST.get('note') or '').strip()
            if note:
                add_applicant_event(
                    applicant,
                    PackageApplicantEvent.EVENT_NOTE,
                    title='บันทึกภายใน',
                    detail=note,
                    created_by=request.user,
                )
                messages.success(request, 'บันทึกหมายเหตุแล้ว')
            return redirect('package_applicant_detail', applicant_id=applicant.id)
        if action == 'sync' and applicant.tenant_id:
            sync_applicant_from_tenant(applicant, applicant.tenant)
            messages.success(request, 'ซิงก์ข้อมูลจาก Tenant แล้ว')
            return redirect('package_applicant_detail', applicant_id=applicant.id)
        if action == 'set_password':
            password = request.POST.get('login_password') or ''
            if len(password.strip()) < 4:
                messages.error(request, 'รหัสผ่านต้องมีอย่างน้อย 4 ตัวอักษร')
            else:
                _apply_login_password(applicant, password, changed_by=request.user)
                messages.success(request, 'บันทึกรหัสผ่านแล้ว')
            return redirect('package_applicant_detail', applicant_id=applicant.id)
        if action == 'delete':
            label = _delete_applicant(
                applicant,
                delete_tenant=bool(request.POST.get('delete_tenant')),
            )
            messages.success(request, f'ลบผู้สมัคร “{label}” แล้ว')
            return redirect('package_applicants')

    events = applicant.events.select_related('created_by').all()[:200]
    days_left = applicant.days_until_expiry()
    return render(request, 'accounting/package_applicant_detail.html', {
        'applicant': applicant,
        'events': events,
        'days_left': days_left,
    })
