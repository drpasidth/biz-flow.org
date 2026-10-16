"""PDPA consent capture helpers — single source for document versions + audit rows."""

from __future__ import annotations

# Bump together with legal_privacy.html / legal_terms.html when text changes.
PRIVACY_VERSION = '1.1'
PRIVACY_EFFECTIVE_DATE = '22 สิงหาคม 2569'
TERMS_VERSION = '1.2'
TERMS_EFFECTIVE_DATE = '15 ตุลาคม 2569'
DPA_VERSION = '1.1'
DPA_EFFECTIVE_DATE = '15 ตุลาคม 2569'
SLA_VERSION = '1.0'
SLA_EFFECTIVE_DATE = '15 ตุลาคม 2569'

PURPOSE_SIGNUP = 'signup'
PURPOSE_CHECKOUT = 'checkout'
PURPOSE_OCR = 'ocr'
PURPOSE_PACKAGE_PAYMENT = 'package_payment'
PURPOSE_DSAR_EXPORT = 'dsar_export'
PURPOSE_DSAR_ERASE = 'dsar_erase'


def legal_versions():
    """Document versions for consent audit + legal page headers."""
    privacy_version = PRIVACY_VERSION
    privacy_effective_date = PRIVACY_EFFECTIVE_DATE
    terms_version = TERMS_VERSION
    terms_effective_date = TERMS_EFFECTIVE_DATE
    try:
        from .models import AppSetting
        app = AppSetting.get_singleton()
        if (getattr(app, 'privacy_document_version', '') or '').strip():
            privacy_version = app.privacy_document_version.strip()
        if (getattr(app, 'terms_document_version', '') or '').strip():
            terms_version = app.terms_document_version.strip()
    except Exception:
        pass
    return {
        'privacy_version': privacy_version,
        'privacy_effective_date': privacy_effective_date,
        'terms_version': terms_version,
        'terms_effective_date': terms_effective_date,
        'dpa_version': DPA_VERSION,
        'dpa_effective_date': DPA_EFFECTIVE_DATE,
        'sla_version': SLA_VERSION,
        'sla_effective_date': SLA_EFFECTIVE_DATE,
    }


def _truthy(value) -> bool:
    return (str(value or '').strip().lower()) in ('1', 'true', 'on', 'yes', 'y')


def request_accepted(request, *field_names) -> bool:
    """True if any named POST field is a truthy consent flag."""
    for name in field_names:
        if _truthy(request.POST.get(name)):
            return True
    return False


def record_consent(
    request,
    *,
    purpose: str,
    granted: bool = True,
    user=None,
    tenant=None,
    subject_name: str = '',
    subject_email: str = '',
    subject_phone: str = '',
    privacy_version: str = '',
    terms_version: str = '',
    evidence: str = '',
    related_object_type: str = '',
    related_object_id: str = '',
    extra: dict | None = None,
):
    """Persist an immutable consent audit row. Never raises to the caller."""
    from .models import ConsentRecord
    from .security_utils import client_ip

    try:
        ua = (request.META.get('HTTP_USER_AGENT') or '')[:500]
        path = (getattr(request, 'path', '') or '')[:255]
        payload = dict(extra or {})
        if not user and getattr(request, 'user', None) is not None and request.user.is_authenticated:
            user = request.user
        if not tenant:
            tenant = getattr(request, 'tenant', None)

        return ConsentRecord.objects.create(
            purpose=purpose,
            granted=bool(granted),
            privacy_version=(privacy_version or PRIVACY_VERSION)[:20],
            terms_version=(terms_version or '')[:20],
            subject_name=(subject_name or '')[:255],
            subject_email=(subject_email or '')[:254],
            subject_phone=(subject_phone or '')[:40],
            user=user if getattr(user, 'pk', None) else None,
            tenant=tenant if getattr(tenant, 'pk', None) else None,
            ip_address=(client_ip(request) or '')[:64],
            user_agent=ua,
            evidence=(evidence or '')[:255],
            source_path=path,
            related_object_type=(related_object_type or '')[:60],
            related_object_id=str(related_object_id or '')[:60],
            meta=payload,
        )
    except Exception:
        # Consent logging must not break the primary business action.
        return None
