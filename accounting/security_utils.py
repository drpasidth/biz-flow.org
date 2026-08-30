"""Shared security helpers: membership, signed tokens, rate limits, TOTP."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import re
import struct
import time

from django.core.cache import cache
from django.core.signing import BadSignature, SignatureExpired, TimestampSigner

LOGIN_RATE_LIMIT = 8
LOGIN_RATE_WINDOW = 15 * 60  # seconds
MOBILE_ATTACH_MAX_AGE = 24 * 60 * 60  # 24 hours
ACCEPT_LOGIN_IP_MAX_AGE = 7 * 24 * 60 * 60  # 7 days

# Generic action rate limits (IP-based)
ACTION_RATE_LIMITS = {
    'register': (5, 15 * 60),
    'register_google': (10, 15 * 60),
    'contact': (5, 15 * 60),
    'login_2fa': (8, 15 * 60),
}


def client_ip(request) -> str:
    forwarded = (request.META.get('HTTP_X_FORWARDED_FOR') or '').split(',')[0].strip()
    return forwarded or request.META.get('REMOTE_ADDR') or ''


def login_ip_fingerprint(ip: str) -> str:
    """Stable login IP key: IPv6 compared by /64 prefix; IPv4 by full address."""
    import ipaddress

    text = (ip or '').strip()
    if not text:
        return ''
    try:
        addr = ipaddress.ip_address(text)
    except ValueError:
        return text[:64]
    if isinstance(addr, ipaddress.IPv6Address):
        net = ipaddress.IPv6Network((addr, 64), strict=False)
        return f'{net.network_address}/64'
    return str(addr)


def user_belongs_to_tenant(user, tenant) -> bool:
    if not user or not getattr(user, 'is_authenticated', False) or not tenant:
        return False
    if user.is_superuser:
        return True
    from .models import UserProfile
    return UserProfile.objects.filter(user=user, tenant=tenant).exists()


def _login_fail_key(request, username: str) -> str:
    return f'login_fail:{client_ip(request)}:{(username or "").strip().lower()}'


def login_is_rate_limited(request, username: str) -> bool:
    return int(cache.get(_login_fail_key(request, username), 0) or 0) >= LOGIN_RATE_LIMIT


def record_login_failure(request, username: str) -> None:
    key = _login_fail_key(request, username)
    fails = int(cache.get(key, 0) or 0) + 1
    cache.set(key, fails, timeout=LOGIN_RATE_WINDOW)


def clear_login_failures(request, username: str) -> None:
    cache.delete(_login_fail_key(request, username))


def action_is_rate_limited(request, action: str) -> bool:
    limit, window = ACTION_RATE_LIMITS.get(action, (10, 15 * 60))
    key = f'rate:{action}:{client_ip(request)}'
    return int(cache.get(key, 0) or 0) >= limit


def record_action(request, action: str) -> None:
    limit, window = ACTION_RATE_LIMITS.get(action, (10, 15 * 60))
    key = f'rate:{action}:{client_ip(request)}'
    count = int(cache.get(key, 0) or 0) + 1
    cache.set(key, count, timeout=window)


def make_journal_mobile_attach_token(*, tenant_id: int, journal_id: int) -> str:
    signer = TimestampSigner(salt='journal-mobile-attach')
    return signer.sign(f'{tenant_id}:{journal_id}')


def verify_journal_mobile_attach_token(
    token: str,
    *,
    tenant_id: int,
    journal_id: int,
    max_age: int = MOBILE_ATTACH_MAX_AGE,
) -> bool:
    if not token:
        return False
    signer = TimestampSigner(salt='journal-mobile-attach')
    try:
        value = signer.unsign(token, max_age=max_age)
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return False
    return value == f'{tenant_id}:{journal_id}'


def make_accept_login_ip_token(*, incident_id: int) -> str:
    signer = TimestampSigner(salt='security-accept-login-ip')
    return signer.sign(str(int(incident_id)))


def verify_accept_login_ip_token(token: str, *, max_age: int = ACCEPT_LOGIN_IP_MAX_AGE) -> int | None:
    if not token:
        return None
    signer = TimestampSigner(salt='security-accept-login-ip')
    try:
        value = signer.unsign(token, max_age=max_age)
        return int(value)
    except (BadSignature, SignatureExpired, ValueError, TypeError):
        return None


# --- TOTP (RFC 6238) without extra dependency ---

def generate_totp_secret(num_bytes: int = 20) -> str:
    raw = os.urandom(num_bytes)
    return base64.b32encode(raw).decode('ascii').rstrip('=')


def _b32_decode(secret: str) -> bytes:
    padded = (secret or '').strip().upper()
    pad = '=' * ((8 - len(padded) % 8) % 8)
    return base64.b32decode(padded + pad, casefold=True)


def totp_code(secret: str, for_time: float | None = None, *, step: int = 30, digits: int = 6) -> str:
    key = _b32_decode(secret)
    counter = int((time.time() if for_time is None else for_time) // step)
    digest = hmac.new(key, struct.pack('>Q', counter), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return f'{number % (10 ** digits):0{digits}d}'


def verify_totp(secret: str, token: str, *, window: int = 1, step: int = 30) -> bool:
    cleaned = re.sub(r'\D', '', token or '')
    if len(cleaned) < 6:
        return False
    cleaned = cleaned[-6:]
    now = time.time()
    for drift in range(-window, window + 1):
        expected = totp_code(secret, now + drift * step, step=step)
        if hmac.compare_digest(expected, cleaned):
            return True
    return False


def totp_provisioning_uri(*, secret: str, account_name: str, issuer: str = 'Biz-Flow') -> str:
    from urllib.parse import quote

    label = quote(f'{issuer}:{account_name}')
    return (
        f'otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}'
        f'&algorithm=SHA1&digits=6&period=30'
    )


def user_has_2fa_enabled(user) -> bool:
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    try:
        row = user.two_factor
    except Exception:
        return False
    return bool(row and row.is_enabled and row.secret)


def user_requires_2fa(user) -> bool:
    """High-privilege accounts that must use TOTP when policy is on."""
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    from django.conf import settings as dj_settings
    if not getattr(dj_settings, 'REQUIRE_SUPERUSER_2FA', False):
        return False
    if user.is_superuser:
        return True
    if getattr(dj_settings, 'TWO_FACTOR_ALLOW_STAFF', False) and user.is_staff:
        return True
    return False
