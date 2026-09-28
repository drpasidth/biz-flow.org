"""Package selection / upgrade / billing rules for tenants."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from .models import Package

# Billing kinds stored on PackagePayment
BILLING_FULL = 'full'
BILLING_UPGRADE_DIFF = 'upgrade_diff'
TWOPLACES = Decimal('0.01')

PACKAGE_RANK = {
    Package.CODE_STARTER: 0,
    Package.CODE_BUSINESS: 1,
    Package.CODE_ENTERPRISE: 2,
}


def package_rank(package) -> int:
    if package is None:
        return -1
    if package.code in PACKAGE_RANK:
        return PACKAGE_RANK[package.code]
    return int(getattr(package, 'sort_order', 0) or 0)


def package_price(package) -> Decimal:
    if package is None:
        return Decimal('0.00')
    return package.price_amount or Decimal('0.00')


def is_upgrade(current, target) -> bool:
    return package_rank(target) > package_rank(current)


def is_downgrade(current, target) -> bool:
    return package_rank(target) < package_rank(current)


def is_same_package(current, target) -> bool:
    if current is None or target is None:
        return False
    return current.id == target.id


def tenant_has_paid_subscription(tenant) -> bool:
    """True when this tenant has actually paid (or admin applied a paid term)."""
    if tenant is None:
        return False
    cached = getattr(tenant, '_has_paid_subscription', None)
    if cached is not None:
        return cached

    from .models import PackageApplicant, PackagePayment

    paid = PackagePayment.objects.filter(
        tenant=tenant,
        status=PackagePayment.STATUS_APPROVED,
    ).exists()
    if not paid:
        paid = PackageApplicant.objects.filter(
            tenant=tenant,
            last_renewed_at__isnull=False,
        ).exists()
    tenant._has_paid_subscription = paid
    return paid


def is_unpaid_trial(tenant) -> bool:
    """Free-trial tenant: package is in use but nothing has been paid yet."""
    if tenant is None:
        return False
    return not tenant_has_paid_subscription(tenant)


def leftover_paid_credit(tenant) -> Decimal:
    """
    Unused prepaid value of the current paid package.

    Free trial has no leftover (paid amount is 0). Remaining days of a paid
    subscription are credited against a mid-cycle upgrade.
    """
    if tenant is None or is_unpaid_trial(tenant):
        return Decimal('0.00')
    current = getattr(tenant, 'package', None)
    if current is None or getattr(current, 'is_free_tier', False):
        return Decimal('0.00')
    days_left = tenant.days_until_package_expiry()
    if days_left is None or days_left <= 0:
        return Decimal('0.00')
    period = int(current.billing_period_days() or 365)
    if period <= 0:
        return Decimal('0.00')
    price = package_price(current)
    if price <= 0:
        return Decimal('0.00')
    usable_days = min(int(days_left), period)
    credit = (price * Decimal(usable_days) / Decimal(period)).quantize(
        TWOPLACES, rounding=ROUND_HALF_UP,
    )
    if credit > price:
        return price
    return credit


def is_in_choice_window(tenant) -> bool:
    """
    Last day of package, grace (2 days), or already locked —
    tenant may pick any paid package including a lower tier.
    """
    if tenant is None:
        return False
    if tenant.is_in_package_grace_period() or tenant.is_package_locked():
        return True
    days_left = tenant.days_until_package_expiry()
    # Last calendar day of validity
    return days_left is not None and days_left <= 0


def can_select_package(tenant, target) -> tuple[bool, str]:
    """Return (allowed, error_message) for selecting target package."""
    if target is None:
        return False, 'ไม่พบแพ็กเกจ'
    if not target.is_active:
        return False, 'แพ็กเกจนี้ไม่ได้เปิดใช้งาน'

    current = getattr(tenant, 'package', None)

    # Starter once per tenant lifetime
    if target.is_free_tier:
        if current and current.is_free_tier:
            return False, 'แพ็กเกจ Starter / Free ไม่สามารถต่ออายุได้ กรุณาอัปเกรดเป็น Business หรือ Enterprise'
        if getattr(tenant, 'has_used_starter', False):
            return False, 'Tenant นี้ใช้แพ็กเกจ Starter ไปแล้ว — ใช้ได้เพียงครั้งเดียว ไม่สามารถกลับไปใช้ Starter ได้'
        return False, 'ไม่สามารถเลือกแพ็กเกจ Starter จากหน้านี้ได้ — ใช้ได้เฉพาะตอนสมัครครั้งแรก'

    # Downgrade only on last day / grace / lock window
    if current and is_downgrade(current, target) and not is_in_choice_window(tenant):
        exp = tenant.package_expiry_local_date()
        exp_txt = exp.strftime('%d/%m/%Y') if exp else 'วันสุดท้ายของแพ็กเกจ'
        return False, (
            f'ไม่สามารถลดแพ็กเกจได้จนกว่าจะถึงวันสุดท้าย ({exp_txt}) '
            f'จากนั้นมีเวลาอีก 2 วันในการเลือกแพ็กเกจใหม่'
        )

    return True, ''


def resolve_billing(tenant, target) -> dict:
    """
    Decide charge amount and whether approving extends the subscription period.

    - Free trial → paid: charge full list price (no leftover from the trial package)
    - Mid-cycle upgrade from a paid package: deduct leftover unused prepaid value, keep expiry
    - Same package renew, choice window, or no current package: pay full list price, extend
    """
    list_price = package_price(target)
    current = getattr(tenant, 'package', None)
    credit = Decimal('0.00')
    kind = BILLING_FULL
    extend = True
    label = f'ราคาเต็ม {list_price:,.2f} บาท'
    on_trial = is_unpaid_trial(tenant)

    leftover = leftover_paid_credit(tenant)
    if (
        current
        and leftover > 0
        and not on_trial
        and not getattr(current, 'is_free_tier', False)
        and is_upgrade(current, target)
        and not is_in_choice_window(tenant)
    ):
        credit = leftover
        amount = list_price - credit
        if amount < 0:
            amount = Decimal('0.00')
        kind = BILLING_UPGRADE_DIFF
        extend = False
        label = (
            f'อัปเกรดจ่ายส่วนต่าง {amount:,.2f} บาท '
            f'(หักยอดเหลือ {credit:,.2f} จาก {current.name} → {target.name} {list_price:,.2f})'
        )
        return {
            'amount': amount,
            'list_price': list_price,
            'credit': credit,
            'billing_kind': kind,
            'extend_period': extend,
            'label': label,
            'is_upgrade_diff': True,
        }

    if current and is_same_package(current, target):
        label = f'ต่ออายุ {target.name} {list_price:,.2f} บาท'
    elif current and is_upgrade(current, target):
        if on_trial:
            label = (
                f'อัปเกรดจากทดลองใช้เป็น {target.name} {list_price:,.2f} บาท '
                f'(ไม่หักเครดิตช่วงทดลองใช้)'
            )
        else:
            label = f'อัปเกรดเป็น {target.name} {list_price:,.2f} บาท'
    elif current and is_downgrade(current, target):
        label = f'เปลี่ยนเป็น {target.name} {list_price:,.2f} บาท (ช่วงเลือกแพ็กเกจใหม่)'

    return {
        'amount': list_price,
        'list_price': list_price,
        'credit': credit,
        'billing_kind': kind,
        'extend_period': extend,
        'label': label,
        'is_upgrade_diff': False,
    }


def package_card_state(tenant, package) -> dict:
    """UI helpers for renew page cards."""
    allowed, reason = can_select_package(tenant, package)
    billing = resolve_billing(tenant, package) if allowed and not package.is_free_tier else None
    current = getattr(tenant, 'package', None)
    return {
        'package': package,
        'allowed': allowed,
        'block_reason': reason,
        'billing': billing,
        'is_current': bool(current and current.id == package.id),
        'is_upgrade': bool(current and is_upgrade(current, package)),
        'is_downgrade': bool(current and is_downgrade(current, package)),
    }


def mark_starter_used(tenant, save=True):
    if tenant is None:
        return
    if getattr(tenant, 'has_used_starter', False):
        return
    tenant.has_used_starter = True
    if save:
        tenant.save(update_fields=['has_used_starter'])
