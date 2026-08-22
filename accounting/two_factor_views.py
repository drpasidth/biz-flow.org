"""Superuser / staff TOTP two-factor setup and login verification."""

from io import BytesIO

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login as auth_login
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import UserTwoFactor
from .security_utils import (
    action_is_rate_limited,
    generate_totp_secret,
    record_action,
    totp_provisioning_uri,
    user_has_2fa_enabled,
    user_requires_2fa,
    verify_totp,
)
from .services import ensure_superusers_are_tenant_admins

User = get_user_model()

PRE_2FA_USER_KEY = 'pre_2fa_user_id'
PRE_2FA_BACKEND_KEY = 'pre_2fa_backend'
PRE_2FA_NEXT_KEY = 'pre_2fa_next'
PENDING_SECRET_KEY = 'pending_2fa_secret'


def _issuer_name():
    return (getattr(settings, 'TWO_FACTOR_ISSUER', None) or 'Biz-Flow').strip() or 'Biz-Flow'


def _qr_png_response(uri: str):
    try:
        import qrcode
        image = qrcode.make(uri)
        buf = BytesIO()
        image.save(buf, format='PNG')
        response = HttpResponse(buf.getvalue(), content_type='image/png')
        response['Cache-Control'] = 'no-store'
        return response
    except Exception:
        return HttpResponse('QR unavailable', status=503)


def _finish_login(request, user, next_url=''):
    backend = request.session.pop(PRE_2FA_BACKEND_KEY, None) or 'django.contrib.auth.backends.ModelBackend'
    auth_login(request, user, backend=backend)
    request.session.set_expiry(int(getattr(settings, 'SESSION_IDLE_SECONDS', 15 * 60)))
    request.session.pop(PRE_2FA_USER_KEY, None)
    request.session.pop(PRE_2FA_NEXT_KEY, None)
    try:
        from .security_monitor import record_successful_login
        record_successful_login(request=request, user=user)
    except Exception:
        pass
    if user.is_superuser:
        ensure_superusers_are_tenant_admins()
    if next_url:
        return redirect(next_url)
    if user.is_superuser:
        require_setup = getattr(settings, 'REQUIRE_SUPERUSER_2FA', False)
        if require_setup and not user_has_2fa_enabled(user):
            messages.warning(request, 'กรุณาเปิดใช้งาน 2FA สำหรับบัญชี Superuser')
            return redirect('two_factor_setup')
        return redirect('tenants')
    from .services import get_user_profile
    profile = get_user_profile(user)
    if profile and profile.tenant and profile.tenant.is_active:
        return redirect(f'/{profile.tenant.slug}/')
    return redirect('home')


@require_http_methods(['GET', 'POST'])
def login_2fa_view(request):
    """Second step after password when the user has TOTP enabled."""
    user_id = request.session.get(PRE_2FA_USER_KEY)
    if not user_id:
        return redirect('login')
    if request.user.is_authenticated:
        return redirect('home')

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if not user or not user_has_2fa_enabled(user):
        request.session.pop(PRE_2FA_USER_KEY, None)
        return redirect('login')

    error = ''
    if request.method == 'POST':
        if action_is_rate_limited(request, 'login_2fa'):
            error = 'ลองผิดหลายครั้ง กรุณารอสักครู่แล้วลองใหม่'
        else:
            token = (request.POST.get('token') or '').strip()
            if verify_totp(user.two_factor.secret, token):
                next_url = request.session.get(PRE_2FA_NEXT_KEY) or ''
                return _finish_login(request, user, next_url=next_url)
            record_action(request, 'login_2fa')
            error = 'รหัสยืนยันไม่ถูกต้อง'

    return render(request, 'accounting/login_2fa.html', {
        'error': error,
        'username': user.username,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def two_factor_setup_view(request):
    """Enable / disable TOTP for the logged-in superuser (or staff if allowed)."""
    user = request.user
    allow_staff = getattr(settings, 'TWO_FACTOR_ALLOW_STAFF', False)
    if not (user.is_superuser or (allow_staff and user.is_staff)):
        return HttpResponseForbidden('เฉพาะ Superuser เท่านั้น')

    row, _ = UserTwoFactor.objects.get_or_create(user=user)
    pending_secret = request.session.get(PENDING_SECRET_KEY) or ''

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        if action == 'start':
            secret = generate_totp_secret()
            request.session[PENDING_SECRET_KEY] = secret
            messages.info(request, 'สแกน QR ด้วยแอป Authenticator แล้วกรอกรหัส 6 หลักเพื่อยืนยัน')
            return redirect('two_factor_setup')

        if action == 'confirm':
            secret = pending_secret or row.secret
            token = (request.POST.get('token') or '').strip()
            if not secret:
                messages.error(request, 'ยังไม่ได้สร้างรหัสลับ — กดเริ่มตั้งค่าอีกครั้ง')
                return redirect('two_factor_setup')
            if not verify_totp(secret, token):
                messages.error(request, 'รหัสยืนยันไม่ถูกต้อง')
                return redirect('two_factor_setup')
            row.secret = secret
            row.is_enabled = True
            row.confirmed_at = timezone.now()
            row.save()
            request.session.pop(PENDING_SECRET_KEY, None)
            messages.success(request, 'เปิดใช้งาน 2FA เรียบร้อยแล้ว')
            return redirect('two_factor_setup')

        if action == 'disable':
            if user_requires_2fa(user):
                messages.error(
                    request,
                    'บัญชีสิทธิสูงต้องเปิด 2FA ตลอดเวลา — ไม่สามารถปิดได้',
                )
                return redirect('two_factor_setup')
            password = request.POST.get('password') or ''
            token = (request.POST.get('token') or '').strip()
            if not user.check_password(password):
                messages.error(request, 'รหัสผ่านไม่ถูกต้อง')
                return redirect('two_factor_setup')
            if row.is_enabled and row.secret and not verify_totp(row.secret, token):
                messages.error(request, 'รหัส 2FA ไม่ถูกต้อง')
                return redirect('two_factor_setup')
            row.secret = ''
            row.is_enabled = False
            row.confirmed_at = None
            row.save()
            request.session.pop(PENDING_SECRET_KEY, None)
            messages.success(request, 'ปิดใช้งาน 2FA แล้ว')
            return redirect('two_factor_setup')

    show_secret = pending_secret or (row.secret if not row.is_enabled else '')
    uri = ''
    if show_secret:
        uri = totp_provisioning_uri(
            secret=show_secret,
            account_name=user.username,
            issuer=_issuer_name(),
        )

    return render(request, 'accounting/two_factor_setup.html', {
        'row': row,
        'pending_secret': pending_secret,
        'show_secret': show_secret,
        'provisioning_uri': uri,
        'is_enabled': row.is_enabled,
        'require_2fa': user_requires_2fa(user),
    })


@login_required
def two_factor_qr_view(request):
    user = request.user
    allow_staff = getattr(settings, 'TWO_FACTOR_ALLOW_STAFF', False)
    if not (user.is_superuser or (allow_staff and user.is_staff)):
        return HttpResponseForbidden('Forbidden')
    secret = request.session.get(PENDING_SECRET_KEY) or ''
    if not secret:
        try:
            row = user.two_factor
            if row and not row.is_enabled and row.secret:
                secret = row.secret
        except UserTwoFactor.DoesNotExist:
            secret = ''
    if not secret:
        return HttpResponse('No pending secret', status=404)
    uri = totp_provisioning_uri(secret=secret, account_name=user.username, issuer=_issuer_name())
    return _qr_png_response(uri)
