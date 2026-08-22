"""Trial signup promotional code (configured in AppSetting by superuser)."""

from __future__ import annotations


def resolve_trial_promo(code: str) -> dict:
    """Match signup promo code against platform settings.

    Returns dict with optional keys:
      - trial_days (int): days to grant when code matches
      - months (int): configured promo months
      - code (str): normalized matched code
      - error (str): validation error when code was provided but invalid
    """
    from .models import AppSetting

    raw = (code or '').strip()
    if not raw:
        return {'trial_days': None, 'months': None, 'code': ''}

    app = AppSetting.get_singleton()
    if not app.trial_promo_enabled:
        return {'error': 'ขณะนี้ยังไม่เปิดใช้รหัสโปรโมชัน'}

    expected = (app.trial_promo_code or '').strip()
    if not expected:
        return {'error': 'ยังไม่ได้ตั้งรหัสโปรโมชันในระบบ'}

    if raw.upper() != expected.upper():
        return {'error': 'รหัสโปรโมชันไม่ถูกต้อง'}

    months = max(1, min(int(app.trial_promo_months or 6), 36))
    return {
        'trial_days': months * 30,
        'months': months,
        'code': expected,
    }
