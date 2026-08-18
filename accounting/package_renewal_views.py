"""Tenant package renewal / change package page."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import Package, PackagePayment
from .views import tenant_redirect
from .activity_log import CAT_PACKAGE, log_activity
from .package_rules import (
    can_select_package,
    is_in_choice_window,
    package_card_state,
    resolve_billing,
)


def _pending_payment_for_tenant(tenant):
    return (
        PackagePayment.objects.filter(
            tenant=tenant,
            status=PackagePayment.STATUS_PENDING_APPROVAL,
        )
        .select_related('package')
        .order_by('-submitted_at', '-id')
        .first()
    )


@login_required
@require_http_methods(['GET', 'POST'])
def package_renew_view(request):
    """Show packages; paid upgrades go to PromptPay payment page."""
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return HttpResponseForbidden('Tenant not found')
    if not request.user.is_superuser:
        from .services import get_user_profile
        profile = get_user_profile(request.user, tenant)
        if not profile:
            return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึง Tenant นี้')

    packages = list(Package.objects.filter(is_active=True).order_by('sort_order', 'id'))
    current_package = tenant.package
    current_is_free = bool(current_package and current_package.is_free_tier)
    package_cards = [package_card_state(tenant, pkg) for pkg in packages]

    if request.method == 'POST':
        action = request.POST.get('action')
        package = get_object_or_404(Package, pk=request.POST.get('package_id'), is_active=True)
        if action == 'quotation':
            allowed, reason = can_select_package(tenant, package)
            if not allowed:
                messages.error(request, reason)
                return redirect(request.path)
            return tenant_redirect(request, 'accounting:package_quotation_preview', package.id)
        if action in ('renew', 'change'):
            allowed, reason = can_select_package(tenant, package)
            if not allowed:
                messages.error(request, reason)
                return redirect(request.path)

            # Superuser can apply immediately without payment
            if request.user.is_superuser and request.POST.get('apply_now') == '1':
                from .package_payment_views import _apply_paid_package
                from .applicant_tracker import (
                    add_applicant_event,
                    record_renew_requested,
                    sync_applicant_from_tenant,
                )
                from .models import PackageApplicant, PackageApplicantEvent
                billing_info = resolve_billing(tenant, package)
                record_renew_requested(
                    tenant=tenant, package=package, user=request.user, billing_info=billing_info,
                )
                _apply_paid_package(
                    tenant,
                    package,
                    extend_period=billing_info['extend_period'],
                )
                applicant = PackageApplicant.objects.filter(tenant=tenant).first()
                if applicant:
                    sync_applicant_from_tenant(applicant, tenant, save=False)
                    applicant.last_renewed_at = timezone.now()
                    applicant.expiry_warn_60d_sent_for = None
                    applicant.save()
                    add_applicant_event(
                        applicant,
                        PackageApplicantEvent.EVENT_PACKAGE_CHANGED,
                        title=f'Admin เปลี่ยน/ต่ออายุเป็น {package.name}',
                        detail=billing_info.get('label') or '',
                        package_name=package.name,
                        amount=billing_info.get('amount'),
                        created_by=request.user,
                    )
                log_activity(
                    tenant=tenant,
                    user=request.user,
                    category=CAT_PACKAGE,
                    action='package.apply',
                    object_type='Package',
                    object_id=package.pk,
                    object_label=package.name,
                    detail=f'expiry={tenant.package_expiry_local_date()} kind={billing_info["billing_kind"]}',
                    request=request,
                )
                messages.success(
                    request,
                    f'ต่ออายุ/เปลี่ยนเป็นแพ็กเกจ {package.name} แล้ว'
                    + (f' · ใช้ได้ถึง {tenant.package_expiry_local_date():%d/%m/%Y}'
                       if tenant.package_expiry_local_date() else ''),
                )
                return tenant_redirect(request, 'accounting:dashboard')

            from .applicant_tracker import record_renew_requested
            record_renew_requested(
                tenant=tenant,
                package=package,
                user=request.user,
                billing_info=resolve_billing(tenant, package),
            )
            return tenant_redirect(request, 'accounting:package_payment', package.id)

    days_left = tenant.days_until_package_expiry()
    pending_payment = _pending_payment_for_tenant(tenant)
    in_choice = is_in_choice_window(tenant)
    from .permissions import attach_public_feature_lines, build_package_compare_matrix
    attach_public_feature_lines(packages)
    compare = build_package_compare_matrix(packages, current_package=current_package)
    return render(request, 'accounting/package_renew.html', {
        'section': 'renew',
        'packages': packages,
        'package_cards': package_cards,
        'current_package': current_package,
        'current_is_free_tier': current_is_free,
        'trial_ends_at': tenant.trial_ends_at,
        'expiry_date': tenant.package_expiry_local_date(),
        'lock_at': tenant.package_lock_at(),
        'days_left': days_left,
        'in_grace': tenant.is_in_package_grace_period(),
        'in_choice_window': in_choice,
        'is_locked': tenant.is_package_locked(),
        'needs_warning': tenant.needs_expiry_warning(),
        'pending_payment': pending_payment,
        'has_used_starter': tenant.has_used_starter,
        'compare_heading': 'เปรียบเทียบแพ็กเกจทั้งหมด',
        'compare_subheading': 'ติ๊กถูก = มีในแพ็กเกจ · คอลัมน์แพ็กเกจปัจจุบันถูกไฮไลต์',
        **compare,
    })
