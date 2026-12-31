from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from .models import Tenant


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings as dj_settings

        admin_prefix = '/' + getattr(dj_settings, 'ADMIN_URL', 'admin/').lstrip('/')
        # Skip tenant extraction for admin, login, logout, and tenant management URLs
        if (
            request.path == '/'
            or request.path.startswith(admin_prefix)
            or request.path.startswith('/tenants/')
            or request.path.startswith('/packages/')
            or request.path.startswith('/package-payments/')
            or request.path.startswith('/applicants/')
            or request.path.startswith('/login/')
            or request.path.startswith('/logout/')
            or request.path.startswith('/session/')
            or request.path.startswith('/register/')
            or request.path.startswith('/contact/')
            or request.path.startswith('/contact-messages/')
            or request.path.startswith('/privacy/')
            or request.path.startswith('/terms/')
            or request.path.startswith('/dpa/')
            or request.path.startswith('/sla/')
            or request.path.startswith('/manual-pdpa')
            or request.path.startswith('/security/')
            or request.path.startswith('/platform/')
            or request.path.startswith('/media/')
            or request.path == '/manual-accounting.html'
            or request.path == '/manual-accounting.docx'
        ):
            request.tenant = None
        else:
            tenant_slug = self.get_tenant_slug(request)
            if tenant_slug:
                request.tenant = get_object_or_404(Tenant, slug=tenant_slug, is_active=True)
                # Strip tenant slug from path for URL resolution, preserve leading slash
                stripped = request.path[len(f'/{tenant_slug}'):]
                request.path = stripped if stripped.startswith('/') else f'/{stripped}'
                request.path_info = request.path
            else:
                request.tenant = None
        response = self.get_response(request)
        return response

    def get_tenant_slug(self, request):
        path_parts = request.path.strip('/').split('/')
        if path_parts and path_parts[0]:
            return path_parts[0]
        return None


class PackageLockMiddleware:
    """
    After package lock (expiry date + 2 days at 00:00), force tenants
    to the renewal page except for renew / logout / static paths.
    """

    ALLOWED_SUFFIXES = (
        '/renew/',
        '/logout/',
        '/login/',
        '/set-language/',
        '/support/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tenant = getattr(request, 'tenant', None)
        user = getattr(request, 'user', None)
        if (
            tenant
            and user
            and getattr(user, 'is_authenticated', False)
            and not user.is_superuser
            and tenant.is_package_locked()
        ):
            path = request.path or ''
            allowed = (
                '/renew/' in path
                or path.startswith('/media/')
                or path.startswith('/static/')
                or any(path == s or path.endswith(s) for s in self.ALLOWED_SUFFIXES)
            )
            if not allowed:
                renew_url = f'/{tenant.slug}/renew/'
                return redirect(renew_url)
        return self.get_response(request)


class UILanguageMiddleware:
    """Activate UI language from session for the current request."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from .ui_i18n import get_request_language, set_current_language
        lang = get_request_language(request)
        request.ui_language = lang
        set_current_language(lang)
        return self.get_response(request)


SESSION_LAST_ACTIVITY_KEY = 'last_activity_ts'

_IDLE_MESSAGE = 'เซสชันหมดอายุเนื่องจากไม่มีการใช้งาน 15 นาที กรุณาเข้าสู่ระบบอีกครั้ง'


def _wants_json(request):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return True
    accept = request.headers.get('Accept', '')
    return 'application/json' in accept and 'text/html' not in accept


def _idle_next_path(request):
    """Rebuild the original URL after TenantMiddleware stripped the slug."""
    tenant = getattr(request, 'tenant', None)
    full = request.get_full_path() or '/'
    if tenant:
        prefix = f'/{tenant.slug}'
        if not full.startswith(prefix + '/') and full != prefix:
            full = prefix + (full if full.startswith('/') else f'/{full}')
    return full


class IdleSessionMiddleware:
    """Log out authenticated users after SESSION_IDLE_SECONDS with no activity."""

    SKIP_PREFIXES = (
        '/logout/',
        '/static/',
        '/media/',
        '/manual-accounting.html',
        '/manual-accounting.docx',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings as dj_settings
        from django.contrib import messages
        from django.contrib.auth import logout
        from django.http import JsonResponse
        from urllib.parse import quote
        import time

        path = request.path or ''
        if any(path.startswith(p) for p in self.SKIP_PREFIXES):
            return self.get_response(request)

        user = getattr(request, 'user', None)
        if not (user and getattr(user, 'is_authenticated', False)):
            return self.get_response(request)

        idle_seconds = int(getattr(dj_settings, 'SESSION_IDLE_SECONDS', 15 * 60))
        now = int(time.time())
        last = request.session.get(SESSION_LAST_ACTIVITY_KEY)
        try:
            last = int(last) if last is not None else None
        except (TypeError, ValueError):
            last = None

        if last is not None and (now - last) > idle_seconds:
            logout(request)
            messages.warning(request, _IDLE_MESSAGE)
            if _wants_json(request):
                return JsonResponse(
                    {'ok': False, 'expired': True, 'error': _IDLE_MESSAGE, 'login_url': '/login/'},
                    status=401,
                )
            if path.startswith('/login/'):
                return self.get_response(request)
            next_url = _idle_next_path(request)
            return redirect(f'/login/?next={quote(next_url, safe="/")}')

        request.session[SESSION_LAST_ACTIVITY_KEY] = now
        request.session.set_expiry(idle_seconds)
        return self.get_response(request)


class RequireElevated2FAMiddleware:
    """Force superuser (and optional staff) to enable 2FA before using the app."""

    ALLOW_PREFIXES = (
        '/login/',
        '/logout/',
        '/security/2fa/',
        '/session/',
        '/static/',
        '/media/',
        '/privacy/',
        '/terms/',
        '/dpa/',
        '/contact/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from django.conf import settings as dj_settings

        user = getattr(request, 'user', None)
        path = request.path or ''
        if user and getattr(user, 'is_authenticated', False):
            from .security_utils import user_has_2fa_enabled, user_requires_2fa

            if user_requires_2fa(user) and not user_has_2fa_enabled(user):
                if not any(path.startswith(p) for p in self.ALLOW_PREFIXES):
                    from django.contrib import messages
                    from django.shortcuts import redirect

                    admin_prefix = '/' + getattr(dj_settings, 'ADMIN_URL', 'admin/').lstrip('/')
                    if path.startswith(admin_prefix):
                        messages.warning(request, 'บัญชีสิทธิสูงต้องเปิด 2FA ก่อนใช้งาน Admin')
                        return redirect('two_factor_setup')
                    messages.warning(request, 'บัญชีสิทธิสูงต้องเปิดใช้งาน 2FA ก่อนใช้งานระบบ')
                    return redirect('two_factor_setup')
        return self.get_response(request)


class TenantDateFormatMiddleware:
    """Activate per-tenant date display format for templates and helpers."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        from accounting.date_display import activate_tenant_date_format, deactivate_tenant_date_format

        activate_tenant_date_format(getattr(request, 'tenant', None))
        try:
            return self.get_response(request)
        finally:
            deactivate_tenant_date_format()

