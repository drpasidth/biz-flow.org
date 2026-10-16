"""Custom Menu — show/hide built-in sidebar items per tenant."""
from __future__ import annotations

from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import render

from .models import CompanySetting
from .services import is_tenant_admin_member
from .sidebar_menu import sidebar_groups_for_user


def tenant_redirect(request, url_name, *args, **kwargs):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def _get_company_setting(tenant):
    cs = CompanySetting.objects.filter(tenant=tenant).first()
    if cs:
        return cs
    return CompanySetting.objects.create(tenant=tenant)


def custom_menu_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponseForbidden('Tenant not found')
    tenant = request.tenant
    if not is_tenant_admin_member(request.user, tenant):
        return HttpResponseForbidden('เฉพาะผู้ดูแล Tenant')

    from .permissions import NAV_FEATURE_MAP, user_has_feature_permission
    nav_can = {
        nav_key: user_has_feature_permission(request.user, tenant, feature_key, 'view')
        for nav_key, feature_key in NAV_FEATURE_MAP.items()
    }
    menu_groups = sidebar_groups_for_user(request, tenant, nav_can)
    configurable_keys = {item['key'] for group in menu_groups for item in group['items']}

    settings_obj = _get_company_setting(tenant)
    hidden = set(settings_obj.sidebar_hidden_nav_keys or [])
    customized = bool(settings_obj.sidebar_menu_customized)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()

        if action == 'reset':
            settings_obj.sidebar_menu_customized = False
            settings_obj.sidebar_hidden_nav_keys = []
            settings_obj.save(update_fields=['sidebar_menu_customized', 'sidebar_hidden_nav_keys'])
            messages.success(request, 'รีเซ็ตเมนูเป็นค่าเริ่มต้นแล้ว (แสดงทุกรายการที่มีสิทธิ์)')
            return tenant_redirect(request, 'accounting:custom_menu')

        if action == 'save':
            enabled = request.POST.get('sidebar_menu_customized') in ('on', 'true', '1')
            shown_keys = set()
            for key in configurable_keys:
                if request.POST.get(f'show_{key}') in ('on', 'true', '1'):
                    shown_keys.add(key)
            new_hidden = sorted(configurable_keys - shown_keys)
            settings_obj.sidebar_menu_customized = enabled
            settings_obj.sidebar_hidden_nav_keys = new_hidden if enabled else []
            settings_obj.save(update_fields=['sidebar_menu_customized', 'sidebar_hidden_nav_keys'])
            if enabled:
                shown_count = len(configurable_keys) - len(new_hidden)
                messages.success(
                    request,
                    f'บันทึก Custom Menu แล้ว — แสดง {shown_count} จาก {len(configurable_keys)} รายการ',
                )
            else:
                messages.success(request, 'ปิด Custom Menu — แสดงเมนูครบตามสิทธิ์')
            return tenant_redirect(request, 'accounting:custom_menu')

    # Mark checked state per item for template
    for group in menu_groups:
        for item in group['items']:
            if not customized:
                item['shown'] = True
            else:
                item['shown'] = item['key'] not in hidden

    return render(request, 'accounting/custom_menu.html', {
        'section': 'custom_menu',
        'menu_groups': menu_groups,
        'sidebar_menu_customized': customized,
        'hidden_count': len(hidden & configurable_keys) if customized else 0,
        'total_count': len(configurable_keys),
    })
