from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render

from .activity_log import ACTION_LABELS, CAT_USER, log_activity
from .models import UserFeaturePermission, UserProfile
from .permission_middleware import tenant_admin_required
from .permissions import (
    FEATURE_KEYS,
    FEATURES,
    features_by_group,
    invalidate_user_permissions,
    load_user_permissions,
    provision_user_package_permissions,
)
from .views import tenant_redirect

User = get_user_model()


def _tenant_users(tenant):
    return (
        UserProfile.objects.filter(tenant=tenant)
        .select_related('user')
        .order_by('user__username')
    )


def _log_user_action(request, tenant, *, action, target_user, detail=''):
    label = ACTION_LABELS.get(action, action)
    log_activity(
        tenant=tenant,
        user=request.user,
        category=CAT_USER,
        action=action,
        summary=f'{label}: {target_user.username}',
        object_type='User',
        object_id=str(target_user.pk),
        object_label=target_user.username,
        detail=detail,
        request=request,
        write_tax_audit=False,
    )


def _save_permissions(tenant, user, posted):
    allowed = tenant.enabled_feature_keys()
    UserFeaturePermission.objects.filter(tenant=tenant, user=user).delete()
    rows = []
    for feature_key, _label, _group in FEATURES:
        if feature_key not in allowed:
            continue
        prefix = f'perm_{feature_key}_'
        rows.append(UserFeaturePermission(
            tenant=tenant,
            user=user,
            feature_key=feature_key,
            can_view=posted.get(f'{prefix}view') == 'on',
            can_create=posted.get(f'{prefix}create') == 'on',
            can_update=posted.get(f'{prefix}update') == 'on',
            can_delete=posted.get(f'{prefix}delete') == 'on',
        ))
    UserFeaturePermission.objects.bulk_create(rows)
    invalidate_user_permissions(user, tenant)


def _full_permission_defaults(tenant=None):
    keys = tenant.enabled_feature_keys() if tenant else FEATURE_KEYS
    return {
        key: {'can_view': True, 'can_create': True, 'can_update': True, 'can_delete': True}
        for key in keys
    }


@tenant_admin_required
def user_management_view(request):
    tenant = request.tenant
    profiles = list(_tenant_users(tenant))

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'create_user':
            username = (request.POST.get('username') or '').strip()
            password = request.POST.get('password') or ''
            first_name = (request.POST.get('first_name') or '').strip()
            email = (request.POST.get('email') or '').strip()
            role = request.POST.get('role') or 'user'

            if not tenant.can_add_user():
                messages.error(
                    request,
                    f'ครบโควต้าผู้ใช้แล้ว ({tenant.user_count()}/{tenant.max_users_allowed()}) — อัปเกรดแพ็กเกจเพื่อเพิ่มผู้ใช้',
                )
                return tenant_redirect(request, 'accounting:user_management')
            if not username:
                messages.error(request, 'กรุณาระบุชื่อผู้ใช้')
                return tenant_redirect(request, 'accounting:user_management')
            if User.objects.filter(username=username).exists():
                messages.error(request, f'ชื่อผู้ใช้ {username} มีอยู่แล้ว')
                return tenant_redirect(request, 'accounting:user_management')
            try:
                validate_password(password)
            except ValidationError as exc:
                messages.error(request, ' '.join(exc.messages))
                return tenant_redirect(request, 'accounting:user_management')

            with transaction.atomic():
                user = User.objects.create_user(
                    username=username,
                    password=password,
                    first_name=first_name,
                    email=email,
                )
                UserProfile.objects.create(
                    user=user,
                    tenant=tenant,
                    role=role,
                    login_password=(password or '')[:128],
                )
                if role != 'tenant_admin':
                    has_perm_input = any(
                        request.POST.get(f'perm_{feature_key}_{action}') == 'on'
                        for feature_key in tenant.enabled_feature_keys()
                        for action in ('view', 'create', 'update', 'delete')
                    )
                    if has_perm_input:
                        _save_permissions(tenant, user, request.POST)
                    else:
                        provision_user_package_permissions(tenant, user, overwrite_empty=True)

            _log_user_action(
                request, tenant,
                action='user.create',
                target_user=user,
                detail=f'role={role}',
            )
            try:
                from .security_monitor import note_privilege_escalation
                note_privilege_escalation(
                    request=request,
                    tenant=tenant,
                    actor=request.user,
                    target_user=user,
                    before_role='',
                    after_role=role,
                    extra={'via': 'user.create'},
                )
            except Exception:
                pass
            messages.success(request, f'สร้างผู้ใช้ {username} เรียบร้อยแล้ว')
            return tenant_redirect(request, 'accounting:user_management')

        if action == 'update_user':
            profile = get_object_or_404(UserProfile, pk=request.POST.get('profile_id'), tenant=tenant)
            user = profile.user
            before_role = profile.role
            role = request.POST.get('role') or profile.role
            is_active = request.POST.get('is_active') == 'on'

            if profile.user_id == request.user.id and role != 'tenant_admin':
                messages.error(request, 'ไม่สามารถถอดสิทธิ์ Tenant Admin ของตัวเองได้')
                return tenant_redirect(request, 'accounting:user_management')

            if profile.role == 'tenant_admin' and role != 'tenant_admin':
                admin_count = UserProfile.objects.filter(tenant=tenant, role='tenant_admin').count()
                if admin_count <= 1:
                    messages.error(request, 'ต้องมี Tenant Admin อย่างน้อย 1 คน')
                    return tenant_redirect(request, 'accounting:user_management')

            user.first_name = (request.POST.get('first_name') or '').strip()
            user.email = (request.POST.get('email') or '').strip()
            user.is_active = is_active
            new_password = request.POST.get('password') or ''
            if new_password:
                try:
                    validate_password(new_password, user=user)
                except ValidationError as exc:
                    messages.error(request, ' '.join(exc.messages))
                    return tenant_redirect(request, 'accounting:user_management')
                user.set_password(new_password)
                profile.login_password = new_password[:128]
                from .models import PackageApplicant
                PackageApplicant.objects.filter(user=user).update(login_password=new_password[:128])
            user.save()

            profile.role = role
            profile.save(update_fields=['role', 'login_password'] if new_password else ['role'])

            UserFeaturePermission.objects.filter(tenant=tenant, user=user).delete()
            if role == 'tenant_admin':
                invalidate_user_permissions(user, tenant)
            else:
                _save_permissions(tenant, user, request.POST)

            _log_user_action(
                request, tenant,
                action='user.update',
                target_user=user,
                detail=f'role={role}; active={is_active}',
            )
            try:
                from .security_monitor import note_privilege_escalation
                note_privilege_escalation(
                    request=request,
                    tenant=tenant,
                    actor=request.user,
                    target_user=user,
                    before_role=before_role,
                    after_role=role,
                    extra={'via': 'user.update', 'active': is_active},
                )
            except Exception:
                pass
            messages.success(request, f'บันทึกผู้ใช้ {user.username} เรียบร้อยแล้ว')
            return tenant_redirect(request, 'accounting:user_management')

        if action == 'delete_user':
            profile = get_object_or_404(UserProfile, pk=request.POST.get('profile_id'), tenant=tenant)
            if profile.user_id == request.user.id:
                messages.error(request, 'ไม่สามารถลบบัญชีของตัวเองได้')
                return tenant_redirect(request, 'accounting:user_management')
            if profile.role == 'tenant_admin':
                admin_count = UserProfile.objects.filter(tenant=tenant, role='tenant_admin').count()
                if admin_count <= 1:
                    messages.error(request, 'ต้องมี Tenant Admin อย่างน้อย 1 คน')
                    return tenant_redirect(request, 'accounting:user_management')
            user = profile.user
            username = user.username
            _log_user_action(
                request, tenant,
                action='user.delete',
                target_user=user,
                detail='removed from tenant',
            )
            with transaction.atomic():
                UserFeaturePermission.objects.filter(tenant=tenant, user=user).delete()
                profile.delete()
                # Keep Django User if still linked to other tenants
                if not UserProfile.objects.filter(user=user).exists():
                    user.delete()
                else:
                    invalidate_user_permissions(user, tenant)
            messages.success(request, f'ลบผู้ใช้ {username} เรียบร้อยแล้ว')
            return tenant_redirect(request, 'accounting:user_management')

    grouped_features, group_labels = features_by_group(
        getattr(request, 'ui_language', None),
        allowed_keys=tenant.enabled_feature_keys(),
    )
    user_rows = []
    for profile in profiles:
        if profile.is_tenant_admin:
            perms = _full_permission_defaults(tenant)
        else:
            perms = load_user_permissions(profile.user, tenant)
        user_rows.append({
            'profile': profile,
            'user': profile.user,
            'permissions': perms,
            'is_admin': profile.is_tenant_admin,
        })

    context = {
        'section': 'user_management',
        'profiles': profiles,
        'user_rows': user_rows,
        'grouped_features': grouped_features,
        'group_labels': group_labels,
        'features': FEATURES,
        'create_permissions': _full_permission_defaults(tenant),
        'package_name': tenant.package.name if tenant.package_id else None,
        'package_entitled': tenant.is_package_entitled,
        'feature_count': len(tenant.enabled_feature_keys()),
        'user_count': tenant.user_count(),
        'max_users': tenant.max_users_allowed(),
        'can_add_user': tenant.can_add_user(),
        'edit_profile_id': request.GET.get('edit'),
    }
    return render(request, 'accounting/user_management.html', context)
