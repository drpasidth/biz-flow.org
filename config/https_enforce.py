"""Apply production HTTPS / cookie hardening. Safe to import from cloud settings."""

from __future__ import annotations

import os


def apply_https_settings(namespace: dict) -> None:
    """Mutate a settings module namespace (typically globals()) for production HTTPS."""
    debug = bool(namespace.get('DEBUG'))

    # Elevated 2FA: always apply policy + middleware (even if DEBUG for staging),
    # default ON when not DEBUG.
    req_2fa = os.environ.get(
        'REQUIRE_SUPERUSER_2FA',
        'false' if debug else 'true',
    ).lower() in ('1', 'true', 'yes')
    namespace['REQUIRE_SUPERUSER_2FA'] = req_2fa
    namespace.setdefault(
        'SECRETS_FERNET_KEY',
        (os.environ.get('SECRETS_FERNET_KEY', '') or '').strip(),
    )

    mw = list(namespace.get('MIDDLEWARE') or [])
    target = 'accounting.middleware.RequireElevated2FAMiddleware'
    if target not in mw:
        insert_at = None
        for i, name in enumerate(mw):
            if name.endswith('IdleSessionMiddleware'):
                insert_at = i + 1
                break
            if name.endswith('AuthenticationMiddleware') and insert_at is None:
                insert_at = i + 1
        if insert_at is None:
            mw.append(target)
        else:
            mw.insert(insert_at, target)
        namespace['MIDDLEWARE'] = mw

    if debug:
        return

    namespace['SESSION_COOKIE_SECURE'] = True
    namespace['CSRF_COOKIE_SECURE'] = True
    namespace['SESSION_COOKIE_HTTPONLY'] = True
    namespace.setdefault('SESSION_COOKIE_SAMESITE', 'Lax')
    namespace.setdefault('CSRF_COOKIE_SAMESITE', 'Lax')

    # Trust proxy TLS termination (nginx / Cloudflare)
    namespace.setdefault('SECURE_PROXY_SSL_HEADER', ('HTTP_X_FORWARDED_PROTO', 'https'))
    namespace.setdefault('USE_X_FORWARDED_HOST', True)

    redirect = os.environ.get('SECURE_SSL_REDIRECT', 'true').lower() in ('1', 'true', 'yes')
    namespace['SECURE_SSL_REDIRECT'] = redirect
    namespace['SECURE_HSTS_SECONDS'] = int(os.environ.get('SECURE_HSTS_SECONDS', '31536000') or 31536000)
    namespace['SECURE_HSTS_INCLUDE_SUBDOMAINS'] = True
    namespace['SECURE_HSTS_PRELOAD'] = True
    namespace['SECURE_CONTENT_TYPE_NOSNIFF'] = True
    namespace['SECURE_REFERRER_POLICY'] = 'same-origin'
    namespace['X_FRAME_OPTIONS'] = 'DENY'
