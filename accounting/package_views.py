import re
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import user_passes_test
from django.shortcuts import get_object_or_404, redirect, render

from .models import Package
from .permissions import (
    FEATURES,
    FEATURE_GROUPS,
    FEATURE_KEYS,
    attach_public_feature_lines,
    invalidate_tenant_permissions,
    ordered_feature_labels,
    sync_all_package_public_highlights,
    sync_tenant_package_permissions,
)

_CODE_RE = re.compile(r'^[a-z][a-z0-9_-]{1,29}$')


def _is_superuser(user):
    return bool(user and user.is_authenticated and user.is_superuser)


def _parse_feature_keys(posted):
    selected = []
    for key, _label, _group in FEATURES:
        if posted.get(f'feature_{key}') == 'on':
            selected.append(key)
    if 'dashboard' not in selected:
        selected.insert(0, 'dashboard')
    return [key for key in selected if key in FEATURE_KEYS]


def _parse_highlights(raw_text):
    lines = []
    for line in (raw_text or '').splitlines():
        text = line.strip().lstrip('•-').strip()
        if text:
            lines.append(text)
    return lines[:40]


def _parse_int(raw, default=0, minimum=0):
    try:
        return max(minimum, int(raw))
    except (TypeError, ValueError):
        return default


def _parse_decimal(raw, default='0.00'):
    try:
        return Decimal(str(raw or default).replace(',', '').strip())
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _normalize_package_code(raw):
    code = (raw or '').strip().lower().replace(' ', '_')
    return code


def _after_package_change():
    sync_all_package_public_highlights()


def _apply_package_fields(package, posted):
    package.name = (posted.get('name') or package.name or '').strip()
    package.tagline = (posted.get('tagline') or '').strip()
    package.description = (posted.get('description') or '').strip()
    package.price_label = (posted.get('price_label') or '').strip()
    package.price_note = (posted.get('price_note') or '').strip()
    package.price_amount = _parse_decimal(posted.get('price_amount'), '0.00')
    package.max_users = _parse_int(posted.get('max_users'), default=3, minimum=1)
    package.trial_days = _parse_int(posted.get('trial_days'), default=30, minimum=0)
    package.subscription_days = _parse_int(posted.get('subscription_days'), default=365, minimum=1)
    package.sort_order = _parse_int(posted.get('sort_order'), default=package.sort_order or 0, minimum=0)
    package.is_featured = posted.get('is_featured') == 'on'
    package.is_active = posted.get('is_active') == 'on'
    package.feature_keys = _parse_feature_keys(posted)
    package.overwrite_public_highlights = posted.get('overwrite_public_highlights') == 'on'
    if package.overwrite_public_highlights:
        custom = _parse_highlights(posted.get('highlight_features'))
        if custom:
            package.highlight_features = custom
        else:
            package.overwrite_public_highlights = False


@user_passes_test(_is_superuser, login_url='/login/')
def packages_view(request):
    """Superuser page: create / configure package features and marketing content."""
    packages = list(Package.objects.all().order_by('sort_order', 'id'))

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'create_package':
            code = _normalize_package_code(request.POST.get('code'))
            name = (request.POST.get('name') or '').strip()
            if not _CODE_RE.match(code or ''):
                messages.error(
                    request,
                    'รหัสแพ็กเกจไม่ถูกต้อง — ใช้ a-z ขึ้นต้น ตามด้วย a-z, 0-9, _, - (2–30 ตัว)',
                )
                return redirect('packages')
            if not name:
                messages.error(request, 'กรุณาระบุชื่อแพ็กเกจ')
                return redirect('packages')
            if Package.objects.filter(code=code).exists():
                messages.error(request, f'รหัสแพ็กเกจ “{code}” มีอยู่แล้ว')
                return redirect('packages')

            package = Package(code=code, name=name)
            _apply_package_fields(package, request.POST)
            if not package.name:
                package.name = name
            package.save()
            _after_package_change()
            messages.success(request, f'สร้างแพ็กเกจ {package.name} ({package.code}) แล้ว')
            return redirect('packages')

        package = get_object_or_404(Package, pk=request.POST.get('package_id'))

        if action == 'save_package':
            _apply_package_fields(package, request.POST)
            if not package.name:
                messages.error(request, 'กรุณาระบุชื่อแพ็กเกจ')
                return redirect('packages')
            package.save()

            for tenant in package.tenants.all():
                sync_tenant_package_permissions(tenant)
                invalidate_tenant_permissions(tenant)
            _after_package_change()

            messages.success(request, f'บันทึกแพ็กเกจ {package.name} แล้ว ({len(package.feature_keys)} ฟีเจอร์)')
            return redirect('packages')

        if action == 'reset_features':
            from .permissions import DEFAULT_PACKAGE_FEATURES
            defaults = DEFAULT_PACKAGE_FEATURES.get(package.code)
            if defaults:
                package.feature_keys = list(defaults)
                package.save(update_fields=['feature_keys', 'updated_at'])
                for tenant in package.tenants.all():
                    sync_tenant_package_permissions(tenant)
                    invalidate_tenant_permissions(tenant)
                _after_package_change()
                messages.success(request, f'รีเซ็ตฟีเจอร์ {package.name} เป็นค่าเริ่มต้นแล้ว')
            else:
                messages.warning(request, f'ไม่มีค่าเริ่มต้นสำหรับรหัส “{package.code}”')
            return redirect('packages')

        if action == 'delete_package':
            if package.tenants.exists():
                messages.error(
                    request,
                    f'ลบไม่ได้ — ยังมีผู้เช่าใช้แพ็กเกจ {package.name} อยู่ ({package.tenants.count()} ราย)',
                )
                return redirect('packages')
            if package.payments.exists():
                messages.error(request, f'ลบไม่ได้ — มีประวัติการชำระของแพ็กเกจ {package.name}')
                return redirect('packages')
            label = f'{package.name} ({package.code})'
            package.delete()
            _after_package_change()
            messages.success(request, f'ลบแพ็กเกจ {label} แล้ว')
            return redirect('packages')

    active = [pkg for pkg in packages if pkg.is_active]
    attach_public_feature_lines(active)

    feature_groups = []
    for group_key, group_label in FEATURE_GROUPS:
        items = [
            {'key': key, 'label': label}
            for key, label, group in FEATURES
            if group == group_key
        ]
        if items:
            feature_groups.append({'key': group_key, 'label': group_label, 'features': items})

    package_rows = []
    for pkg in packages:
        enabled = set(pkg.feature_keys or [])
        intro = getattr(pkg, 'public_feature_intro', '') or ''
        items = list(
            getattr(pkg, 'public_feature_items', None) or ordered_feature_labels(enabled)
        )
        auto_lines = ([intro] + items) if intro else list(items)
        overwrite = bool(pkg.overwrite_public_highlights)
        if overwrite and pkg.highlight_features:
            highlight_text = '\n'.join(pkg.highlight_features)
        else:
            highlight_text = '\n'.join(auto_lines)
        package_rows.append({
            'package': pkg,
            'enabled': enabled,
            'public_feature_intro': intro,
            'public_feature_items': items,
            'overwrite': overwrite,
            'highlight_text': highlight_text,
            'tenant_count': pkg.tenants.count(),
        })

    next_sort = (packages[-1].sort_order + 1) if packages else 0

    return render(request, 'accounting/packages.html', {
        'package_rows': package_rows,
        'feature_groups': feature_groups,
        'next_sort': next_sort,
    })
