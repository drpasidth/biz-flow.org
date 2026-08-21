"""Google OAuth URL helpers — keep redirect_uri aligned with the live host."""

from __future__ import annotations

from urllib.parse import urlparse

from django.conf import settings


CALLBACK_PATH = '/register/google/callback/'


def _site_hosts():
    hosts = set()
    for raw in (
        getattr(settings, 'SITE_URL', '') or '',
        getattr(settings, 'GOOGLE_REDIRECT_URI', '') or '',
    ):
        raw = (raw or '').strip()
        if not raw:
            continue
        if '://' not in raw:
            raw = 'https://' + raw
        host = (urlparse(raw).hostname or '').lower()
        if host:
            hosts.add(host)
            if host.startswith('www.'):
                hosts.add(host[4:])
            else:
                hosts.add('www.' + host)
    hosts.update({'biz-flow.org', 'www.biz-flow.org'})
    return hosts


def google_client_id() -> str:
    return (getattr(settings, 'GOOGLE_CLIENT_ID', '') or '').strip()


def _with_trailing_slash(uri: str) -> str:
    uri = (uri or '').strip()
    if not uri:
        return ''
    return uri if uri.endswith('/') else uri + '/'


def resolve_google_redirect_uri(request) -> str:
    """Return the redirect_uri that the browser OAuth request must use.

    If the visitor is on a known public host (apex/www), align the host so
    Google receives the same host the user is browsing.
    """
    configured = _with_trailing_slash(getattr(settings, 'GOOGLE_REDIRECT_URI', '') or '')
    host = (request.get_host() or '').split(':')[0].lower()
    allowed = _site_hosts()

    if host in allowed:
        return f'https://{host}{CALLBACK_PATH}'

    if configured:
        return configured

    uri = request.build_absolute_uri(CALLBACK_PATH)
    site = (getattr(settings, 'SITE_URL', '') or '').strip()
    if site.startswith('https://') and uri.startswith('http://'):
        uri = 'https://' + uri[len('http://'):]
    return _with_trailing_slash(uri)


def google_console_checklist(request) -> dict:
    """Values to display when diagnosing redirect_uri_mismatch."""
    redirect_uri = resolve_google_redirect_uri(request)
    host = (urlparse(redirect_uri).hostname or '').lower()
    twin = ''
    if host.startswith('www.'):
        twin = host[4:]
    elif host:
        twin = 'www.' + host

    origins = []
    redirects = []
    for h in (host, twin, 'biz-flow.org', 'www.biz-flow.org'):
        if not h:
            continue
        origins.append(f'https://{h}')
        redirects.append(f'https://{h}{CALLBACK_PATH}')

    return {
        'google_client_id': google_client_id(),
        'google_redirect_uri': redirect_uri,
        'javascript_origins': list(dict.fromkeys(origins)),
        'authorized_redirect_uris': list(dict.fromkeys(redirects)),
        'console_credentials_url': 'https://console.cloud.google.com/apis/credentials',
    }
