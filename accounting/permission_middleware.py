from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse

from .permissions import resolve_request_action, resolve_url_feature, user_has_feature_permission
from .services import is_tenant_admin_user


class FeaturePermissionMiddleware:
    """Enforce per-feature CRUD permissions for tenant users."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tenant = getattr(request, 'tenant', None)
        user = getattr(request, 'user', None)

        if tenant and user and user.is_authenticated and not user.is_superuser:
            feature_key = resolve_url_feature(request)
            if feature_key:
                action = resolve_request_action(request, getattr(request.resolver_match, 'url_name', ''))
                feature_keys = feature_key if isinstance(feature_key, (list, tuple)) else (feature_key,)
                allowed = any(
                    user_has_feature_permission(user, tenant, key, action)
                    for key in feature_keys
                )
                if not allowed:
                    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                        return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึงฟีเจอร์นี้')
                    return HttpResponseForbidden(
                        '<h1>403 Forbidden</h1>'
                        '<p>คุณไม่มีสิทธิ์ในการดำเนินการนี้</p>'
                        '<p><a href="javascript:history.back()">ย้อนกลับ</a></p>'
                    )

        return self.get_response(request)


def tenant_admin_required(view_func):
    """Decorator: only tenant admin (or superuser) may access."""

    def wrapper(request, *args, **kwargs):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            return HttpResponseForbidden('Tenant not found')
        if not is_tenant_admin_user(request.user, tenant):
            return HttpResponseForbidden('เฉพาะ Tenant Admin เท่านั้น')
        return view_func(request, *args, **kwargs)

    return wrapper
