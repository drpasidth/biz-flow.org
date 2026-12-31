"""Security response headers including Content-Security-Policy."""

from django.conf import settings


class SecurityHeadersMiddleware:
    """
    Adds CSP + baseline headers.

    DEBUG → Content-Security-Policy-Report-Only (won't break local pages).
    Production → enforce CSP (allows Bootstrap CDN + Google Sign-In + inline app JS).
    """

    def __init__(self, get_response):
        self.get_response = get_response
        # Pragmatic policy for current templates (many inline scripts/styles).
        self.csp = (
            "default-src 'self'; "
            "base-uri 'self'; "
            "frame-ancestors 'none'; "
            "form-action 'self'; "
            "object-src 'none'; "
            "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://accounts.google.com https://apis.google.com https://static.cloudflareinsights.com; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
            "font-src 'self' data: https://cdn.jsdelivr.net https://fonts.gstatic.com; "
            "img-src 'self' data: blob: https:; "
            "connect-src 'self' https://cdn.jsdelivr.net https://accounts.google.com https://www.googleapis.com https://www.google.com https://speech.googleapis.com https://static.cloudflareinsights.com https://cloudflareinsights.com; "
            "frame-src https://accounts.google.com; "
        )

    def __call__(self, request):
        response = self.get_response(request)
        if getattr(settings, 'DEBUG', False):
            response.setdefault('Content-Security-Policy-Report-Only', self.csp)
        else:
            response.setdefault('Content-Security-Policy', self.csp)
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('Referrer-Policy', 'same-origin')
        path = request.path or ''
        camera = 'camera=(self)' if ('mobile-attach' in path or 'ai-ocr' in path) else 'camera=()'
        # microphone=(self) for AI Accounting Advisor voice input on app pages
        response['Permissions-Policy'] = f'{camera}, microphone=(self), geolocation=()'
        return response
