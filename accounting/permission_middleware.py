from django.http import HttpResponseForbidden
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.deprecation import MiddlewareMixin
from urllib.parse import quote

from .permissions import resolve_request_action, resolve_url_feature, user_has_feature_permission
from .security_utils import user_belongs_to_tenant
from .services import is_tenant_admin_user

# Tenant routes that stay reachable without login (public storefront / language / signed mobile attach).
PUBLIC_TENANT_URL_NAMES = frozenset({
    'accounting:online_products',
    'accounting:online_about',
    'accounting:online_contact_page',
    'accounting:online_contact_submit',
    'accounting:online_category',
    'accounting:online_product_detail',
    'accounting:online_add_to_cart',
    'accounting:online_cart',
    'accounting:online_checkout',
    'accounting:online_payment',
    'accounting:set_language',
    'accounting:journal_mobile_attach',  # requires signed ?t= token in the view
    'accounting:manual_accounting',
    'accounting:manual_accounting_docx',
})

# Legacy storefront aliases without url names still need to stay public.
PUBLIC_TENANT_PATH_PREFIXES = (
    '/online/',
    '/sales/online/',
)


def _wants_json(request):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return True
    accept = request.headers.get('Accept', '')
    return 'application/json' in accept and 'text/html' not in accept


def _login_redirect(request):
    from django.http import JsonResponse

    login_url = reverse('login')
    tenant = getattr(request, 'tenant', None)
    full = request.get_full_path() or '/'
    if tenant:
        prefix = f'/{tenant.slug}'
        if not full.startswith(prefix + '/') and full != prefix:
            full = prefix + (full if full.startswith('/') else f'/{full}')
    next_q = quote(full, safe='/')
    if _wants_json(request):
        return JsonResponse(
            {'ok': False, 'login_required': True, 'login_url': f'{login_url}?next={next_q}'},
            status=401,
        )
    return redirect(f'{login_url}?next={next_q}')


class FeaturePermissionMiddleware(MiddlewareMixin):
    """Enforce login, tenant membership, and per-feature CRUD for tenant routes.

    Uses process_view so request.resolver_match is available (not set yet in __call__).
    """

    def process_view(self, request, view_func, view_args, view_kwargs):
        tenant = getattr(request, 'tenant', None)
        if not tenant:
            return None

        user = getattr(request, 'user', None)
        match = getattr(request, 'resolver_match', None)
        url_name = getattr(match, 'view_name', '') or ''
        path = request.path or ''
        if url_name in PUBLIC_TENANT_URL_NAMES or any(
            path == prefix.rstrip('/') or path.startswith(prefix) for prefix in PUBLIC_TENANT_PATH_PREFIXES
        ):
            return None

        if not user or not user.is_authenticated:
            return _login_redirect(request)

        if not user.is_superuser and not user_belongs_to_tenant(user, tenant):
            if _wants_json(request):
                return HttpResponseForbidden('คุณไม่มีสิทธิ์เข้าถึงบริษัทนี้')
            return HttpResponseForbidden(
                '<h1>403 Forbidden</h1>'
                '<p>คุณไม่มีสิทธิ์เข้าถึงบริษัทนี้</p>'
                '<p><a href="/login/">เข้าสู่ระบบด้วยบัญชีอื่น</a></p>'
            )

        if user.is_superuser:
            return None

        feature_key = resolve_url_feature(request)
        if not feature_key:
            return None

        action = resolve_request_action(request, getattr(match, 'url_name', '') or '')
        feature_keys = feature_key if isinstance(feature_key, (list, tuple)) else (feature_key,)
        allowed = any(
            user_has_feature_permission(user, tenant, key, action)
            for key in feature_keys
        )
        if allowed:
            return None

        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึงฟีเจอร์นี้')
        return HttpResponseForbidden(
            '<h1>403 Forbidden</h1>'
            '<p>คุณไม่มีสิทธิ์ในการดำเนินการนี้</p>'
            '<p><a href="javascript:history.back()">ย้อนกลับ</a></p>'
        )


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
