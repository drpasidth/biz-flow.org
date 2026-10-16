"""Screens required on the working app: software notice helpers live in the base layout.

System flowchart and the separate editor password.
"""

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse

from .rd_compliance import set_editor_password, unlock_editor_session
from .services import is_tenant_admin_user


def _tenant_redirect(request, url_name):
    url = reverse(url_name)
    tenant = getattr(request, 'tenant', None)
    if tenant:
        return redirect(f'/{tenant.slug}{url}')
    return redirect(url)


def system_flowchart_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    from .services import is_virtual_journal_enabled
    return render(request, 'accounting/system_flowchart.html', {
        'section': 'system_flowchart',
        'virtual_on': is_virtual_journal_enabled(request.tenant),
    })


def editor_password_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not request.user.is_authenticated:
        return redirect('login')
    can_set_editor_password = is_tenant_admin_user(request.user, request.tenant)
    if request.method == 'POST':
        action = request.POST.get('action') or 'set'
        if action == 'unlock':
            if unlock_editor_session(request, request.POST.get('editor_password') or ''):
                messages.success(request, 'ยืนยันรหัสผ่านผู้แก้ไขแล้ว สามารถบันทึกรายการภาษีและบัญชีได้ในเซสชันนี้')
                return _tenant_redirect(request, 'accounting:dashboard')
            messages.error(request, 'รหัสผ่านผู้แก้ไขไม่ถูกต้อง')
        else:
            if not can_set_editor_password:
                return HttpResponse('เฉพาะ Tenant Admin เท่านั้นที่ตั้งหรือเปลี่ยนรหัสผ่านผู้แก้ไขได้', status=403)
            new_pw = (request.POST.get('new_password') or '').strip()
            confirm = (request.POST.get('confirm_password') or '').strip()
            login_copy = ''
            from .models import UserProfile
            profile = UserProfile.objects.filter(user=request.user, tenant=request.tenant).first()
            if profile:
                login_copy = (profile.login_password or '').strip()
            if len(new_pw) < 4:
                messages.error(request, 'รหัสผ่านผู้แก้ไขต้องมีอย่างน้อย 4 ตัวอักษร')
            elif new_pw != confirm:
                messages.error(request, 'รหัสผ่านผู้แก้ไขทั้งสองช่องไม่ตรงกัน')
            elif login_copy and new_pw == login_copy:
                messages.error(request, 'รหัสผ่านผู้แก้ไขต้องคนละชุดกับรหัสเข้าสู่ระบบ')
            else:
                set_editor_password(request.user, request.tenant, new_pw)
                unlock_editor_session(request, new_pw)
                messages.success(request, 'ตั้งรหัสผ่านผู้แก้ไขระดับ Tenant แล้ว ผู้ใช้ใน Tenant นี้ต้องยืนยันก่อนบันทึกรายการบัญชี/ภาษี')
                return _tenant_redirect(request, 'accounting:dashboard')
    return render(request, 'accounting/editor_password.html', {
        'section': 'editor_password',
        'can_set_editor_password': can_set_editor_password,
    })
