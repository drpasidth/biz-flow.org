"""Encrypt secrets at rest (SMTP passwords, TOTP secrets, etc.)."""

from __future__ import annotations

import base64
import hashlib
import logging

from django.conf import settings
from django.db import models

logger = logging.getLogger(__name__)

PREFIX = 'enc:v1:'


def _fernet():
    from cryptography.fernet import Fernet, InvalidToken  # noqa: F401

    raw = (getattr(settings, 'SECRETS_FERNET_KEY', '') or '').strip()
    if raw:
        try:
            key = raw.encode('ascii') if isinstance(raw, str) else raw
            return Fernet(key)
        except Exception:
            logger.exception(
                'Invalid SECRETS_FERNET_KEY; falling back to SECRET_KEY-derived Fernet key'
            )
    secret = (getattr(settings, 'SECRET_KEY', '') or 'dev-insecure').encode('utf-8')
    digest = hashlib.sha256(b'bizflow-secrets-v1:' + secret).digest()
    key = base64.urlsafe_b64encode(digest)
    return Fernet(key)


def encrypt_secret(value: str) -> str:
    text = (value or '').strip()
    if not text:
        return ''
    if text.startswith(PREFIX):
        return text
    try:
        token = _fernet().encrypt(text.encode('utf-8')).decode('ascii')
        return PREFIX + token
    except Exception:
        logger.exception('encrypt_secret failed')
        return text


def decrypt_secret(value: str) -> str:
    text = value or ''
    if not text:
        return ''
    if not text.startswith(PREFIX):
        return text  # legacy plaintext
    token = text[len(PREFIX):]
    try:
        return _fernet().decrypt(token.encode('ascii')).decode('utf-8')
    except Exception:
        logger.exception(
            'decrypt_secret failed (wrong SECRETS_FERNET_KEY/SECRET_KEY?). '
            'Leaving value unusable rather than wiping ciphertext.'
        )
        # Signal failure without returning ciphertext as a fake password
        return ''


def try_decrypt_secret(value: str) -> tuple[str, str]:
    """Return (plaintext_or_empty, status) where status is ok|plain|empty|bad_key."""
    text = value or ''
    if not text:
        return '', 'empty'
    if not text.startswith(PREFIX):
        return text, 'plain'
    try:
        return _fernet().decrypt(text[len(PREFIX):].encode('ascii')).decode('utf-8'), 'ok'
    except Exception:
        return '', 'bad_key'


def looks_encrypted(value: str) -> bool:
    return (value or '').startswith(PREFIX)


def encrypt_bytes(data: bytes) -> str:
    """Encrypt binary blob; stored as Fernet string (base64 payload)."""
    if not data:
        return ''
    b64 = base64.b64encode(data).decode('ascii')
    return encrypt_secret(b64)


def decrypt_bytes(value: str) -> bytes:
    plain = decrypt_secret(value or '')
    if not plain:
        return b''
    try:
        return base64.b64decode(plain.encode('ascii'))
    except Exception:
        logger.exception('decrypt_bytes base64 decode failed')
        return b''


class EncryptedCharField(models.CharField):
    """CharField that stores Fernet ciphertext; transparent decrypt on read."""

    def from_db_value(self, value, expression, connection):
        if value is None:
            return value
        return decrypt_secret(value)

    def to_python(self, value):
        if value is None:
            return value
        value = super().to_python(value)
        return decrypt_secret(value) if isinstance(value, str) else value

    def get_prep_value(self, value):
        value = super().get_prep_value(value)
        if value in (None, ''):
            return ''
        return encrypt_secret(str(value))
