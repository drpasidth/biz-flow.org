"""e-Tax PKCS#12 certificate helpers (load / store / validate)."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone as dt_timezone

from cryptography.hazmat.primitives.serialization import Encoding, pkcs12

from .secret_crypto import decrypt_bytes, encrypt_bytes


class ETaxCertError(ValueError):
    pass


def load_pkcs12(p12_bytes: bytes, password: str):
    """Return (private_key, certificate, additional_certs)."""
    if not p12_bytes:
        raise ETaxCertError('ไม่มีไฟล์ใบรับรอง')
    pwd = (password or '').encode('utf-8') if password is not None else None
    try:
        key, cert, extra = pkcs12.load_key_and_certificates(p12_bytes, pwd)
    except Exception as exc:
        raise ETaxCertError(f'อ่าน PKCS#12 ไม่ได้: {exc}') from exc
    if key is None or cert is None:
        raise ETaxCertError('ใบรับรองต้องมีทั้ง private key และ certificate')
    return key, cert, list(extra or [])


def cert_metadata(cert) -> dict:
    subject = cert.subject.rfc4514_string()
    not_after = cert.not_valid_after_utc if hasattr(cert, 'not_valid_after_utc') else cert.not_valid_after
    if not_after.tzinfo is None:
        not_after = not_after.replace(tzinfo=dt_timezone.utc)
    der = cert.public_bytes(Encoding.DER)
    fingerprint = hashlib.sha256(der).hexdigest()
    return {
        'subject': subject[:255],
        'not_after': not_after,
        'fingerprint': fingerprint,
        'expired': not_after < datetime.now(dt_timezone.utc),
    }


def store_company_etax_cert(company, p12_bytes: bytes, password: str):
    key, cert, _extra = load_pkcs12(p12_bytes, password)
    meta = cert_metadata(cert)
    if meta['expired']:
        raise ETaxCertError('ใบรับรองหมดอายุแล้ว')
    company.etax_pkcs12_blob = encrypt_bytes(p12_bytes)
    company.etax_pkcs12_password = password or ''
    company.etax_cert_subject = meta['subject']
    company.etax_cert_not_after = meta['not_after']
    company.etax_cert_fingerprint = meta['fingerprint']
    company.save(update_fields=[
        'etax_pkcs12_blob', 'etax_pkcs12_password',
        'etax_cert_subject', 'etax_cert_not_after', 'etax_cert_fingerprint',
    ])
    return meta


def clear_company_etax_cert(company):
    company.etax_pkcs12_blob = ''
    company.etax_pkcs12_password = ''
    company.etax_cert_subject = ''
    company.etax_cert_not_after = None
    company.etax_cert_fingerprint = ''
    company.save(update_fields=[
        'etax_pkcs12_blob', 'etax_pkcs12_password',
        'etax_cert_subject', 'etax_cert_not_after', 'etax_cert_fingerprint',
    ])


def company_has_etax_cert(company) -> bool:
    return bool(company and (company.etax_pkcs12_blob or '').strip())


def load_company_etax_cert(company):
    if not company_has_etax_cert(company):
        raise ETaxCertError('ยังไม่ได้ติดตั้งใบรับรอง PKCS#12')
    blob = decrypt_bytes(company.etax_pkcs12_blob)
    if not blob:
        raise ETaxCertError('ถอดรหัสใบรับรองไม่สำเร็จ — ตรวจ SECRETS_FERNET_KEY')
    password = company.etax_pkcs12_password or ''
    return load_pkcs12(blob, password)
