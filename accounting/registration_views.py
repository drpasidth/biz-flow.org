"""Public trial signup for Starter package (email + Google)."""

import json
import re
import urllib.error
import urllib.request
from datetime import date

from django.conf import settings
from django.contrib.auth import authenticate, login as auth_login, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.utils.text import slugify
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import CompanySetting, FiscalYear, Package, Tenant, UserProfile
from .mail_notify import (
    notify_applicant_signup_received,
    notify_superusers_package_signup,
)
from .views import seed_default_accounts

User = get_user_model()


def _unique_tenant_slug(email, company_name=''):
    local = (email or '').split('@')[0]
    company_base = slugify(company_name or '')[:24].replace('-', '')
    base = company_base or slugify(local)[:24].replace('-', '') or 'trial'
    base = re.sub(r'[^a-z0-9]', '', base.lower()) or 'trial'
    slug = base
    n = 1
    while Tenant.objects.filter(slug=slug).exists():
        slug = f'{base}{n}'
        n += 1
    return slug


def _unique_username(email):
    base = (email or '').strip().lower()
    if not base:
        base = 'user'
    username = base[:140]
    n = 1
    while User.objects.filter(username=username).exists():
        suffix = f'_{n}'
        username = f'{base[:140 - len(suffix)]}{suffix}'
        n += 1
    return username


_USERNAME_RE = re.compile(r'^[A-Za-z0-9.@+_-]+$')


def _normalize_login_username(raw):
    return (raw or '').strip()


def _validate_login_username(username):
    """Return error message or empty string if ok."""
    if not username:
        return 'กรุณากรอกชื่อผู้ใช้สำหรับล็อกอิน'
    if len(username) < 3:
        return 'ชื่อผู้ใช้ต้องมีอย่างน้อย 3 ตัวอักษร'
    if len(username) > 150:
        return 'ชื่อผู้ใช้ยาวเกินไป'
    if not _USERNAME_RE.match(username):
        return 'ใช้ได้เฉพาะตัวอักษร ตัวเลข และ . @ + _ -'
    if User.objects.filter(username__iexact=username).exists():
        return 'ชื่อผู้ใช้นี้ถูกใช้งานแล้ว'
    return ''


def _starter_package():
    starter = Package.objects.filter(code=Package.CODE_STARTER, is_active=True).first()
    if starter is None:
        starter = Package.objects.filter(code=Package.CODE_STARTER).first()
    return starter


def _resolve_signup_package(package_id=None):
    """Pick the package for a free trial signup.

    If package_id is provided, resolve that package (or None if missing).
    Otherwise fall back to Starter.
    """
    raw = str(package_id or '').strip()
    if raw.isdigit():
        package = Package.objects.filter(pk=int(raw), is_active=True).first()
        if package is None:
            package = Package.objects.filter(pk=int(raw)).first()
        return package
    return _starter_package()

def _create_trial_account(
    *,
    email,
    phone='',
    password=None,
    first_name='',
    last_name='',
    google_sub='',
    company_name='',
    address='',
    tax_id='',
    signup_note='',
    username='',
    package=None,
    package_id=None,
    activate=False,
    trial_days_override=None,
):
    """Create user + trial tenant. Returns (user, tenant, package).

    By default tenant starts inactive (awaiting superuser approval).
    """
    starter = package if package is not None else _resolve_signup_package(package_id)
    if starter is None:
        raise RuntimeError('ยังไม่มีแพ็กเกจสำหรับสมัครทดลองใช้ในระบบ')

    login_username = _normalize_login_username(username) or _unique_username(email)
    user = User(
        username=login_username,
        email=email,
        first_name=(first_name or '')[:150],
        last_name=(last_name or '')[:150],
    )
    if password:
        user.set_password(password)
    else:
        user.set_unusable_password()
    user.save()

    display_company = (company_name or '').strip()
    if not display_company:
        display = (first_name or '').strip() or email.split('@')[0]
        display_company = f'บริษัทของ {display}'

    slug = _unique_tenant_slug(email, display_company)
    tenant = Tenant(
        slug=slug,
        name=display_company,
        is_active=bool(activate),
        signup_note=(signup_note or '').strip(),
    )
    tenant.apply_package(starter, start_trial=True, trial_days=trial_days_override)
    tenant.save()
    seed_default_accounts(tenant)

    today = date.today()
    FiscalYear.objects.create(
        tenant=tenant,
        year_label=str(today.year + 543),
        start_date=date(today.year, 1, 1),
        end_date=date(today.year, 12, 31),
        is_active=True,
    )
    company, _ = CompanySetting.objects.get_or_create(
        tenant=tenant,
        defaults={
            'company_name': display_company,
            'address': (address or '').strip(),
            'tax_id': (tax_id or '').strip(),
            'email': email,
            'phone': phone,
            'business_type': '',
            'payment_voucher_color': '#0d6efd',
            'receipt_voucher_color': '#059669',
            'vendor_deposit_color': '#6366F1',
        },
    )
    # If get_or_create found existing, still sync key fields
    changed = []
    for field, value in (
        ('company_name', display_company),
        ('address', (address or '').strip()),
        ('tax_id', (tax_id or '').strip()),
        ('email', email),
        ('phone', phone),
    ):
        if value and getattr(company, field, '') != value:
            setattr(company, field, value)
            changed.append(field)
    if changed:
        company.save(update_fields=changed)

    UserProfile.objects.create(
        user=user,
        tenant=tenant,
        role='tenant_admin',
        phone=phone or '',
        google_sub=google_sub or '',
        onboarding_completed=True,
        login_password=(password or '')[:128],
    )
    return user, tenant, starter


def _login_trial_user(request, user, tenant):
    # Required when user has no backend attribute (Google / unusable password)
    auth_login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    fy_id = FiscalYear.objects.filter(tenant=tenant, is_active=True).values_list('pk', flat=True).first()
    if fy_id:
        request.session['fiscal_year_id'] = fy_id


def _fetch_google_userinfo(access_token):
    req = urllib.request.Request(
        'https://www.googleapis.com/oauth2/v3/userinfo',
        headers={'Authorization': f'Bearer {access_token}'},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        raise ValueError(f'Google userinfo failed ({exc.code}): {body[:200]}') from exc


def _verify_google_id_token(credential):
    """Verify Google ID token. Prefers google-auth; falls back to tokeninfo API."""
    client_id = getattr(settings, 'GOOGLE_CLIENT_ID', '') or ''
    if not client_id:
        raise ValueError('ยังไม่ได้ตั้งค่า GOOGLE_CLIENT_ID')

    # 1) google-auth (if installed in this venv)
    try:
        from google.oauth2 import id_token
        from google.auth.transport import requests as google_requests
        return id_token.verify_oauth2_token(
            credential,
            google_requests.Request(),
            client_id,
        )
    except ImportError:
        pass
    except Exception:
        # fall through to tokeninfo
        pass

    # 2) Google tokeninfo endpoint (no extra packages required)
    url = 'https://oauth2.googleapis.com/tokeninfo?id_token=' + urllib.request.quote(credential)
    try:
        with urllib.request.urlopen(url, timeout=12) as resp:
            payload = json.loads(resp.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode('utf-8', errors='ignore')
        raise ValueError(f'ยืนยัน id_token ไม่สำเร็จ ({exc.code}): {body[:200]}') from exc

    audience = payload.get('aud') or payload.get('azp')
    if audience != client_id:
        raise ValueError('Google Client ID ไม่ตรงกับโทเค็น')
    return payload


def _wants_json(request):
    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return True
    accept = (request.headers.get('Accept') or '').lower()
    return 'application/json' in accept and 'text/html' not in accept


def _google_response(request, *, ok, redirect_url='', error='', message='', extra=None, status=200):
    payload = {'ok': ok, 'redirect': redirect_url, 'message': message, 'error': error}
    if extra:
        payload.update(extra)
    if _wants_json(request):
        return JsonResponse(payload, status=status if not ok else 200)
    if ok and redirect_url:
        return HttpResponseRedirect(redirect_url)
    # Browser redirect flow failure — show simple HTML error page
    return render(request, 'accounting/google_auth_result.html', {
        'ok': False,
        'error': error or 'สมัครด้วย Google ไม่สำเร็จ',
        'home_url': '/',
        'login_url': '/login/',
    }, status=status)


@require_POST
def register_trial_view(request):
    """Create pending trial signup (inactive until superuser approves)."""
    from .security_utils import action_is_rate_limited, record_action

    if action_is_rate_limited(request, 'register'):
        return JsonResponse(
            {'ok': False, 'error': 'ส่งคำขอมากเกินไป กรุณารอสักครู่แล้วลองใหม่'},
            status=429,
        )
    record_action(request, 'register')
    if request.user.is_authenticated:
        return JsonResponse({'ok': False, 'error': 'คุณเข้าสู่ระบบอยู่แล้ว'}, status=400)

    email = (request.POST.get('email') or '').strip().lower()
    phone = (request.POST.get('phone') or '').strip()
    password = request.POST.get('password') or ''
    company_name = (request.POST.get('company_name') or '').strip()
    address = (request.POST.get('address') or '').strip()
    tax_id = (request.POST.get('tax_id') or '').strip()
    first_name = (request.POST.get('first_name') or '').strip()
    last_name = (request.POST.get('last_name') or '').strip()
    signup_note = (request.POST.get('signup_note') or request.POST.get('note') or '').strip()
    username = _normalize_login_username(request.POST.get('username'))
    package_id = (request.POST.get('package_id') or '').strip()
    promo_code = (request.POST.get('promo_code') or '').strip()
    selected_package = _resolve_signup_package(package_id) if package_id else None

    from .trial_promo import resolve_trial_promo
    promo_result = resolve_trial_promo(promo_code)

    errors = {}
    if promo_result.get('error'):
        errors['promo_code'] = promo_result['error']
    if not package_id:
        errors['package_id'] = 'กรุณาเลือกแพ็กเกจก่อนสมัครใช้งาน'
    elif selected_package is None:
        errors['package_id'] = 'ไม่พบแพ็กเกจที่เลือก'
    elif not selected_package.trial_days:
        errors['package_id'] = 'แพ็กเกจนี้ยังไม่เปิดให้ทดลองใช้ฟรี'
    if not company_name:
        errors['company_name'] = 'กรุณากรอกชื่อบริษัท'
    if not address:
        errors['address'] = 'กรุณากรอกที่อยู่สำหรับออกใบกำกับภาษี'
    if not tax_id or len(re.sub(r'\D', '', tax_id)) < 10:
        errors['tax_id'] = 'กรุณากรอกเลขประจำตัวผู้เสียภาษีให้ถูกต้อง'
    if not first_name:
        errors['first_name'] = 'กรุณากรอกชื่อผู้สมัคร'
    if not last_name:
        errors['last_name'] = 'กรุณากรอกนามสกุลผู้สมัคร'
    username_err = _validate_login_username(username)
    if username_err:
        errors['username'] = username_err
    if not email or '@' not in email:
        errors['email'] = 'กรุณากรอกอีเมลให้ถูกต้อง'
    elif User.objects.filter(email__iexact=email).exists():
        errors['email'] = 'อีเมลนี้ถูกใช้งานแล้ว'
    if not phone or len(re.sub(r'\D', '', phone)) < 9:
        errors['phone'] = 'กรุณากรอกเบอร์โทรอย่างน้อย 9 หลัก'
    if len(password) < 8:
        errors['password'] = 'รหัสผ่านต้องมีอย่างน้อย 8 ตัวอักษร'
    else:
        try:
            validate_password(password)
        except ValidationError as exc:
            errors['password'] = ' '.join(exc.messages)

    accepted_privacy = (request.POST.get('accepted_privacy') or '').strip() in ('1', 'true', 'on', 'yes')
    accepted_terms = (request.POST.get('accepted_terms') or '').strip() in ('1', 'true', 'on', 'yes')
    if not accepted_privacy or not accepted_terms:
        return JsonResponse(
            {
                'ok': False,
                'error': 'กรุณายอมรับประกาศความเป็นส่วนตัวและเงื่อนไขการใช้บริการก่อนสมัครใช้งาน',
            },
            status=400,
        )

    if errors:
        return JsonResponse({'ok': False, 'errors': errors}, status=400)

    trial_days_override = promo_result.get('trial_days')
    if trial_days_override is None and selected_package:
        trial_days_override = selected_package.trial_days

    promo_note = ''
    if promo_result.get('code'):
        promo_note = f'[Promo {promo_result["code"]}: {promo_result["months"]} เดือน]'
    combined_note = ' '.join(p for p in [signup_note, promo_note] if p).strip()

    try:
        with transaction.atomic():
            user, tenant, starter = _create_trial_account(
                email=email,
                phone=phone,
                password=password,
                first_name=first_name,
                last_name=last_name,
                company_name=company_name,
                address=address,
                tax_id=tax_id,
                signup_note=combined_note,
                username=username,
                package=selected_package,
                activate=False,
                trial_days_override=trial_days_override,
            )
    except Exception as exc:
        return JsonResponse({'ok': False, 'error': f'สมัครไม่สำเร็จ: {exc}'}, status=500)

    company = CompanySetting.objects.filter(tenant=tenant).first()
    notify_applicant_signup_received(user=user, tenant=tenant, package=starter)
    notify_superusers_package_signup(
        user=user,
        tenant=tenant,
        package=starter,
        request=request,
        company_setting=company,
    )
    from .applicant_tracker import record_signup_application
    record_signup_application(user=user, tenant=tenant, package=starter, password=password)

    from .consent import (
        PURPOSE_SIGNUP,
        TERMS_VERSION,
        PRIVACY_VERSION,
        record_consent,
    )
    record_consent(
        request,
        purpose=PURPOSE_SIGNUP,
        granted=True,
        user=user,
        tenant=tenant,
        subject_name=' '.join(p for p in [first_name, last_name] if p).strip() or company_name,
        subject_email=email,
        subject_phone=phone,
        privacy_version=PRIVACY_VERSION,
        terms_version=TERMS_VERSION,
        evidence='accepted_privacy+accepted_terms',
        related_object_type='tenant',
        related_object_id=str(tenant.pk),
        extra={'package_id': package_id, 'company_name': company_name, 'promo_code': promo_result.get('code') or ''},
    )

    trial_msg = ''
    if promo_result.get('months'):
        trial_msg = f' ทดลองใช้ {promo_result["months"]} เดือน (รหัสโปรโมชัน)'
    elif selected_package and selected_package.trial_days:
        trial_msg = f' ทดลองใช้ {selected_package.trial_days} วัน'

    return JsonResponse({
        'ok': True,
        'pending_approval': True,
        'redirect': '',
        'message': (
            'ขอบคุณที่สนใจในโปรแกรม คำขอของคุณได้ถูกส่งให้แอดมินแล้ว '
            f'ชื่อผู้ใช้สำหรับล็อกอินคือ “{user.username}”'
            f'{trial_msg} '
            'กรุณารออนุมัติ เมื่ออนุมัติแล้วจะมีอีเมลแจ้งกลับ'
        ),
    })


@require_GET
def google_oauth_callback_view(request):
    """Landing page after Google OAuth redirect — reads token from URL hash and POSTs to register_google."""
    from .google_oauth import google_console_checklist
    from .models import AppSetting

    ctx = google_console_checklist(request)
    app = AppSetting.get_singleton()
    ctx['app_title'] = getattr(app, 'app_title', None) or 'Biz-Flow'
    return render(request, 'accounting/google_oauth_callback.html', ctx)


@require_GET
def google_oauth_setup_view(request):
    """Public checklist for Google Cloud Console redirect_uri setup."""
    from .google_oauth import google_console_checklist
    from .models import AppSetting

    ctx = google_console_checklist(request)
    app = AppSetting.get_singleton()
    ctx['app_title'] = getattr(app, 'app_title', None) or 'Biz-Flow'
    ctx['force_setup'] = True
    return render(request, 'accounting/google_oauth_callback.html', ctx)


@csrf_exempt
@require_http_methods(['POST'])
def register_google_view(request):
    """Sign up / log in with Google.

    Supports:
    - GIS redirect mode: Google POSTs `credential` (ID token) to this URL (no CSRF)
    - AJAX popup/token mode: `credential` or `access_token` + X-Requested-With
    """
    from .security_utils import action_is_rate_limited, record_action

    if action_is_rate_limited(request, 'register_google'):
        return _google_response(
            request, ok=False, error='ลองหลายครั้งเกินไป กรุณารอสักครู่', status=429,
        )
    record_action(request, 'register_google')

    if request.user.is_authenticated:
        profile = getattr(request.user, 'profile', None)
        tenant = getattr(profile, 'tenant', None) if profile else None
        if tenant and tenant.is_active:
            return _google_response(request, ok=True, redirect_url=f'/{tenant.slug}/', message='เข้าสู่ระบบอยู่แล้ว')
        return _google_response(request, ok=False, error='คุณเข้าสู่ระบบอยู่แล้ว', status=400)

    client_id = getattr(settings, 'GOOGLE_CLIENT_ID', '') or ''
    if not client_id:
        return _google_response(
            request, ok=False, error='ยังไม่ได้ตั้งค่า Google Sign-In (GOOGLE_CLIENT_ID)', status=503,
        )

    credential = (request.POST.get('credential') or '').strip()
    access_token = (request.POST.get('access_token') or '').strip()
    phone = (request.POST.get('phone') or '').strip()
    # GIS redirect may also send g_csrf_token — ignore; we verify ID token instead

    try:
        payload = None
        if credential:
            try:
                payload = _verify_google_id_token(credential)
            except Exception as cred_exc:
                # Fall back to access_token if ID token verify fails
                if not access_token:
                    raise cred_exc
        if payload is None and access_token:
            payload = _fetch_google_userinfo(access_token)
        if payload is None:
            return _google_response(request, ok=False, error='ไม่พบข้อมูลจาก Google', status=400)

        email = (payload.get('email') or '').strip().lower()
        email_verified = payload.get('email_verified', True) in (True, 'true', 'True', 1, '1')
        first_name = (payload.get('name') or payload.get('given_name') or '').strip()
        google_sub = (payload.get('sub') or '').strip()
        picture = payload.get('picture') or ''
    except Exception as exc:
        return _google_response(request, ok=False, error=f'ยืนยัน Google ไม่สำเร็จ: {exc}', status=400)

    if not email or not email_verified:
        return _google_response(request, ok=False, error='ต้องใช้อีเมล Google ที่ยืนยันแล้ว', status=400)

    # Existing user: link + login
    user = None
    if google_sub:
        profile = UserProfile.objects.select_related('user', 'tenant').filter(google_sub=google_sub).first()
        if profile:
            user = profile.user
    if user is None:
        user = User.objects.filter(email__iexact=email).first()

    google_extra = {'google': {'email': email, 'name': first_name, 'picture': picture, 'sub': google_sub}}

    if user is not None:
        try:
            from .services import get_user_profile
            profile = get_user_profile(user)
            if profile is None:
                profile = UserProfile.objects.create(
                    user=user,
                    role='user',
                    onboarding_completed=False,
                    google_sub=google_sub or '',
                    phone=phone or '',
                )
            else:
                if google_sub and not profile.google_sub:
                    profile.google_sub = google_sub
                    profile.save(update_fields=['google_sub'])
                if phone and not profile.phone:
                    profile.phone = phone
                    profile.save(update_fields=['phone'])
            tenant = profile.tenant
            if not tenant or not tenant.is_active:
                return _google_response(
                    request,
                    ok=False,
                    error='บัญชีนี้รอแอดมินอนุมัติอยู่ กรุณารออีเมลแจ้งเมื่อเปิดใช้งานแล้ว',
                    status=400,
                )
            _login_trial_user(request, user, tenant)
        except Exception as exc:
            return _google_response(
                request, ok=False, error=f'เข้าสู่ระบบด้วย Google ไม่สำเร็จ: {exc}', status=500,
            )
        return _google_response(
            request,
            ok=True,
            redirect_url=(f'/{tenant.slug}/' if profile.onboarding_completed else '/register/complete/'),
            message='เข้าสู่ระบบด้วย Google สำเร็จ',
            extra=google_extra,
        )

    try:
        with transaction.atomic():
            user, tenant, starter = _create_trial_account(
                email=email,
                phone=phone,
                password=None,
                first_name=first_name,
                google_sub=google_sub,
                activate=False,
            )
        company = CompanySetting.objects.filter(tenant=tenant).first()
        notify_applicant_signup_received(user=user, tenant=tenant, package=starter)
        notify_superusers_package_signup(
            user=user,
            tenant=tenant,
            package=starter,
            request=request,
            company_setting=company,
        )
        from .applicant_tracker import record_signup_application
        record_signup_application(user=user, tenant=tenant, package=starter)
    except Exception as exc:
        return _google_response(
            request, ok=False, error=f'สมัครด้วย Google ไม่สำเร็จ: {exc}', status=500,
        )

    return _google_response(
        request,
        ok=True,
        redirect_url='/login/',
        message=(
            'ขอบคุณที่สนใจในโปรแกรม คำขอของคุณได้ถูกส่งให้แอดมินแล้ว '
            'กรุณารออนุมัติ เมื่ออนุมัติแล้วจะมีอีเมลแจ้งกลับ'
        ),
        extra=google_extra,
    )


@require_http_methods(['GET', 'POST'])
def complete_registration_view(request):
    """Post-signup onboarding: applicant + business info (FlowAccount-style)."""
    if not request.user.is_authenticated:
        return HttpResponseRedirect('/login/')

    from .services import get_user_profile
    profile = get_user_profile(request.user)
    if profile is None:
        return HttpResponseRedirect('/')

    tenant = profile.tenant
    if not tenant or not tenant.is_active:
        return HttpResponseRedirect('/')

    if profile.onboarding_completed and request.method == 'GET':
        return HttpResponseRedirect(f'/{tenant.slug}/')

    company, _ = CompanySetting.objects.get_or_create(
        tenant=tenant,
        defaults={
            'company_name': tenant.name,
            'email': request.user.email or '',
            'business_type': '',
            'payment_voucher_color': '#0d6efd',
            'receipt_voucher_color': '#059669',
            'vendor_deposit_color': '#6366F1',
        },
    )

    # Prefill: split Google display name into first / last when last_name empty
    first_name = (request.user.first_name or '').strip()
    last_name = (request.user.last_name or '').strip()
    if first_name and not last_name and ' ' in first_name:
        parts = first_name.split(None, 1)
        first_name, last_name = parts[0], parts[1]

    errors = {}
    if request.method == 'POST':
        first_name = (request.POST.get('first_name') or '').strip()
        last_name = (request.POST.get('last_name') or '').strip()
        phone = (request.POST.get('phone') or '').strip()
        applicant_role = (request.POST.get('applicant_role') or '').strip()
        business_name = (request.POST.get('business_name') or '').strip()
        business_phone = (request.POST.get('business_phone') or '').strip()
        business_type = (request.POST.get('business_type') or '').strip()

        valid_roles = {c[0] for c in UserProfile.APPLICANT_ROLE_CHOICES}
        valid_types = {c[0] for c in CompanySetting.BUSINESS_TYPE_CHOICES}

        if not first_name:
            errors['first_name'] = 'กรุณากรอกชื่อ'
        if not last_name:
            errors['last_name'] = 'กรุณากรอกนามสกุล'
        if not phone or len(re.sub(r'\D', '', phone)) < 9:
            errors['phone'] = 'กรุณากรอกเบอร์โทรอย่างน้อย 9 หลัก'
        if applicant_role not in valid_roles:
            errors['applicant_role'] = 'กรุณาเลือกบทบาทในบริษัท'
        if not business_name:
            errors['business_name'] = 'กรุณากรอกชื่อธุรกิจ'
        if business_type not in valid_types:
            errors['business_type'] = 'กรุณาระบุประเภทธุรกิจ'

        if not errors:
            user = request.user
            user.first_name = first_name[:150]
            user.last_name = last_name[:150]
            user.save(update_fields=['first_name', 'last_name'])

            profile.phone = phone
            profile.applicant_role = applicant_role
            profile.onboarding_completed = True
            profile.save(update_fields=['phone', 'applicant_role', 'onboarding_completed'])

            tenant.name = business_name[:200]
            tenant.save(update_fields=['name'])

            company.company_name = business_name
            company.phone = business_phone or phone
            company.business_type = business_type
            if not company.email and user.email:
                company.email = user.email
            company.save()

            _login_trial_user(request, user, tenant)
            return HttpResponseRedirect(f'/{tenant.slug}/')

    return render(request, 'accounting/complete_profile.html', {
        'tenant': tenant,
        'errors': errors,
        'first_name': first_name if request.method == 'POST' else (first_name or request.user.first_name or ''),
        'last_name': last_name if request.method == 'POST' else (last_name or request.user.last_name or ''),
        'phone': request.POST.get('phone', profile.phone or '') if request.method == 'POST' else (profile.phone or ''),
        'applicant_role': request.POST.get('applicant_role', profile.applicant_role or '') if request.method == 'POST' else (profile.applicant_role or ''),
        'business_name': request.POST.get('business_name', company.company_name or tenant.name or '') if request.method == 'POST' else (company.company_name or tenant.name or ''),
        'business_phone': request.POST.get('business_phone', company.phone or '') if request.method == 'POST' else (company.phone or ''),
        'business_type': request.POST.get('business_type', company.business_type or '') if request.method == 'POST' else (company.business_type or ''),
        'applicant_roles': UserProfile.APPLICANT_ROLE_CHOICES,
        'business_types': CompanySetting.BUSINESS_TYPE_CHOICES,
    })
