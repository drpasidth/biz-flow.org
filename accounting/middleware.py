from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from .models import Tenant


class TenantMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        # Skip tenant extraction for admin, login, logout, and tenant management URLs
        if (
            request.path == '/'
            or request.path.startswith('/admin/')
            or request.path.startswith('/tenants/')
            or request.path.startswith('/packages/')
            or request.path.startswith('/package-payments/')
            or request.path.startswith('/applicants/')
            or request.path.startswith('/login/')
            or request.path.startswith('/logout/')
            or request.path.startswith('/register/')
            or request.path.startswith('/contact/')
            or request.path.startswith('/contact-messages/')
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
