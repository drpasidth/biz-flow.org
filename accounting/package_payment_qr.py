"""Resolve package payment QR / bank transfer display from AppSetting."""

from __future__ import annotations

DEFAULT_PACKAGE_PAYMENT_PROMPTPAY = '0922648640'


def resolve_package_payment_qr_target(app) -> str:
    """
    PromptPay QR target for package payment page.
    Both PromptPay and bank-transfer modes use PromptPay QR (phone or tax ID).
    Defaults to 0922648640 when not configured.
    """
    mode = getattr(app, 'package_payment_qr_mode', None) or 'promptpay'
    if mode in ('promptpay', 'bank_transfer'):
        target = (getattr(app, 'promptpay_id', None) or '').strip()
        return target or DEFAULT_PACKAGE_PAYMENT_PROMPTPAY
    return (getattr(app, 'promptpay_id', None) or '').strip() or DEFAULT_PACKAGE_PAYMENT_PROMPTPAY


def package_payment_billing_context(app) -> dict:
    """Extra billing fields for package payment / superuser settings."""
    qr_mode = getattr(app, 'package_payment_qr_mode', None) or 'promptpay'
    mode_labels = dict(getattr(app, 'PACKAGE_PAYMENT_QR_MODE_CHOICES', ()))
    bank_account_name = (
        (getattr(app, 'billing_bank_account_name', None) or '').strip()
        or (getattr(app, 'promptpay_account_name', None) or '').strip()
        or (getattr(app, 'billing_company_name', None) or '').strip()
    )
    qr_target = resolve_package_payment_qr_target(app)
    display_promptpay = qr_target
    digits = ''.join(ch for ch in qr_target if ch.isdigit())
    if len(digits) == 10 and digits.startswith('0'):
        display_promptpay = f'{digits[:3]}-{digits[3:6]}-{digits[6:]}'
    elif len(digits) == 11 and digits.startswith('66'):
        local = '0' + digits[2:]
        if len(local) == 10:
            display_promptpay = f'{local[:3]}-{local[3:6]}-{local[6:]}'

    has_bank_details = bool(
        (getattr(app, 'billing_bank_account_no', None) or '').strip()
        or (getattr(app, 'billing_bank_name', None) or '').strip()
    )

    return {
        'billing_company_name': app.billing_company_name or app.app_title,
        'billing_address': app.billing_address,
        'billing_tax_id': app.billing_tax_id,
        'promptpay_id': app.promptpay_id,
        'promptpay_account_name': app.promptpay_account_name,
        'package_payment_qr_mode': qr_mode,
        'package_payment_qr_mode_label': mode_labels.get(qr_mode, qr_mode),
        'billing_bank_name': app.billing_bank_name,
        'billing_bank_branch': app.billing_bank_branch,
        'billing_bank_account_no': app.billing_bank_account_no,
        'billing_bank_account_name': bank_account_name,
        'qr_promptpay_target': qr_target,
        'qr_promptpay_display': display_promptpay,
        'show_bank_transfer_details': has_bank_details or qr_mode == 'bank_transfer',
        'has_bank_details': has_bank_details,
    }
