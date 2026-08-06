"""Thai Revenue Department (กรมสรรพากร) helpers for tax ID / branch codes."""

from __future__ import annotations

import re

from django.core.exceptions import ValidationError


def digits_only(value: str) -> str:
    return re.sub(r'\D', '', value or '')


def normalize_branch_code(value: str, *, length: int = 5, default: str = '00000') -> str:
    digits = digits_only(value)
    if not digits:
        return default
    if len(digits) > length:
        digits = digits[-length:]
    return digits.zfill(length)


def resolve_contact_branch_code(branch_kind: str = '', branch_code: str = '', *, length: int = 5) -> str:
    """
    Map UI branch kind to stored branch_code:
    - head_office -> 00000
    - branch -> normalized code (empty if not provided)
    - none / blank -> ''
    """
    kind = (branch_kind or '').strip().lower()
    if kind in ('none', ''):
        # Fallback: if only branch_code posted (legacy), keep normalizing it.
        if not kind and (branch_code or '').strip():
            return normalize_branch_code(branch_code, length=length, default='')
        return ''
    if kind in ('head_office', 'hq', 'headoffice'):
        return '0' * length
    digits = digits_only(branch_code)
    if not digits:
        return ''
    if len(digits) > length:
        digits = digits[-length:]
    return digits.zfill(length)


def branch_display_label(branch_code: str, *, length: int = 5) -> str:
    code = normalize_branch_code(branch_code, length=length, default='0' * length)
    if code == '0' * length:
        return f'สำนักงานใหญ่ ({code})'
    return f'สาขา {code}'


def validate_thai_tax_id(value: str, *, required: bool = False, field_label: str = 'เลขประจำตัวผู้เสียภาษี') -> str:
    """
    Soft RD rule: tax ID must be 13 digits when provided.
    Optional MOD-11 checksum warning is enforced as error for completeness.
    Returns digits-only string (or empty).
    """
    digits = digits_only(value)
    if not digits:
        if required:
            raise ValidationError(f'กรุณากรอก{field_label}')
        return ''
    if len(digits) != 13:
        raise ValidationError(f'{field_label}ต้องเป็น 13 หลัก ตามกรมสรรพากร (กรอกมา {len(digits)} หลัก)')
    if not _thai_tax_id_checksum_ok(digits):
        raise ValidationError(f'{field_label}ไม่ผ่านการตรวจสอบเลขตรวจสอบ (checksum) ของกรมสรรพากร')
    return digits


def soft_validate_thai_tax_id(value: str) -> tuple[str, str]:
    """
    Soft validation for UI: returns (digits, error_message).
    Empty is allowed; invalid length/checksum returns error string.
    """
    digits = digits_only(value)
    if not digits:
        return '', ''
    try:
        return validate_thai_tax_id(digits), ''
    except ValidationError as exc:
        return digits, '; '.join(exc.messages)


def _thai_tax_id_checksum_ok(digits: str) -> bool:
    if len(digits) != 13 or not digits.isdigit():
        return False
    total = 0
    for i in range(12):
        total += int(digits[i]) * (13 - i)
    check = (11 - (total % 11)) % 10
    return check == int(digits[12])
