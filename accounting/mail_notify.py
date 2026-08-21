"""Email helpers for package signup approval notifications."""

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import EmailMultiAlternatives, get_connection, send_mail

logger = logging.getLogger(__name__)
User = get_user_model()


def get_package_signup_notify_emails():
    """Notify recipients: AppSetting.notify_email + active superusers with email only."""
    recipients = []
    env_email = getattr(settings, 'PACKAGE_SIGNUP_NOTIFY_EMAIL', '') or ''
    if env_email.strip():
        recipients.append(env_email.strip())
    try:
        from .models import AppSetting
        app = AppSetting.get_singleton()
        if getattr(app, 'notify_email', None):
            recipients.append(app.notify_email.strip())
    except Exception:
        pass
    recipients.extend(
        User.objects.filter(is_superuser=True, is_active=True)
        .exclude(email='')
        .values_list('email', flat=True)
    )
    seen = set()
    unique = []
    for email in recipients:
        key = (email or '').strip().lower()
        if email and key and key not in seen:
            seen.add(key)
            unique.append(email.strip())
    return unique


def platform_smtp_configured(app=None):
    if app is None:
        try:
            from .models import AppSetting
            app = AppSetting.get_singleton()
        except Exception:
            return False
    username = (getattr(app, 'smtp_username', '') or '').strip()
    password = ''.join((getattr(app, 'smtp_password', '') or '').split())
    return bool(username and password)


def _smtp_transport_flags(use_tls, use_ssl):
    """Prefer TLS; never leave both TLS and SSL off (DPA / transport security)."""
    use_ssl = bool(use_ssl)
    use_tls = bool(use_tls) and not use_ssl
    if not use_tls and not use_ssl:
        use_tls = True
    return use_tls, use_ssl


def get_platform_mail_connection(app=None):
    """SMTP for platform/admin emails (signup, contact, expiry digest)."""
    if app is None:
        try:
            from .models import AppSetting
            app = AppSetting.get_singleton()
        except Exception:
            app = None
    if not platform_smtp_configured(app):
        return None
    use_ssl = bool(getattr(app, 'smtp_use_ssl', False))
    use_tls = bool(getattr(app, 'smtp_use_tls', True)) and not use_ssl
    use_tls, use_ssl = _smtp_transport_flags(use_tls, use_ssl)
    password = ''.join((app.smtp_password or '').split())
    return get_connection(
        backend='django.core.mail.backends.smtp.EmailBackend',
        host=(app.smtp_host or 'smtp.gmail.com').strip(),
        port=int(app.smtp_port or (465 if use_ssl else 587)),
        username=(app.smtp_username or '').strip(),
        password=password,
        use_tls=use_tls,
        use_ssl=use_ssl,
        fail_silently=False,
        timeout=30,
    )


def get_platform_from_email(app=None):
    if app is None:
        try:
            from .models import AppSetting
            app = AppSetting.get_singleton()
        except Exception:
            app = None
    if app is None:
        return getattr(settings, 'DEFAULT_FROM_EMAIL', None) or 'noreply@biz-flow.org'
    return (
        (app.smtp_from_email or '').strip()
        or (app.smtp_username or '').strip()
        or (app.notify_email or '').strip()
        or getattr(settings, 'DEFAULT_FROM_EMAIL', None)
        or 'noreply@biz-flow.org'
    )


def send_platform_mail(*, subject, message, recipient_list, html_message=None, reply_to=None, fail_silently=False):
    """Send via AppSetting SMTP when configured; else Django default EMAIL_*."""
    recipients = [e for e in (recipient_list or []) if e]
    if not recipients:
        logger.warning('Platform mail skipped: empty recipient_list subject=%s', subject)
        return False
    connection = get_platform_mail_connection()
    if connection is None:
        fallback_host = (getattr(settings, 'EMAIL_HOST', '') or '').strip().lower()
        if fallback_host in ('', 'localhost', '127.0.0.1'):
            logger.error(
                'Platform SMTP not configured (AppSetting.smtp_username / smtp_password empty). '
                'Refusing silent fallback to EMAIL_HOST=%r. '
                'Superuser must save platform SMTP App Password in Company Settings, then Test SMTP.',
                fallback_host or '(empty)',
            )
            if fail_silently:
                return False
            raise RuntimeError(
                'ยังไม่ได้ตั้งค่า SMTP ระบบ (Username / App Password) '
                'ในตั้งค่าบริษัท (เฉพาะ Superuser) — ไม่สามารถส่งอีเมลแจ้งเตือนได้'
            )
    from_email = get_platform_from_email()
    try:
        if html_message or reply_to:
            msg = EmailMultiAlternatives(
                subject=subject,
                body=message,
                from_email=from_email,
                to=recipients,
                connection=connection,
                reply_to=[reply_to] if reply_to else None,
            )
            if html_message:
                msg.attach_alternative(html_message, 'text/html')
            msg.send(fail_silently=fail_silently)
        else:
            send_mail(
                subject=subject,
                message=message,
                from_email=from_email,
                recipient_list=recipients,
                fail_silently=fail_silently,
                connection=connection,
            )
        return True
    except Exception:
        logger.exception('Platform mail failed subject=%s to=%s', subject, recipients)
        if fail_silently:
            return False
        raise


def send_platform_smtp_test(*, to_email):
    """Returns (ok, detail)."""
    to_email = (to_email or '').strip()
    if not to_email:
        return False, 'กรุณาระบุอีเมลปลายทางสำหรับทดสอบ'
    if not platform_smtp_configured():
        return False, 'ยังไม่ได้ตั้งค่า SMTP Username / App Password ของระบบ (เฉพาะ Superuser)'
    from .models import AppSetting
    app = AppSetting.get_singleton()
    subject = '[Biz-Flow] ทดสอบ SMTP ระบบ (Super Admin)'
    body = (
        f'ทดสอบส่งอีเมลจากตั้งค่าระบบสำเร็จ\n\n'
        f'Host: {app.smtp_host}\n'
        f'Port: {app.smtp_port}\n'
        f'Username: {app.smtp_username}\n'
        f'From: {get_platform_from_email(app)}\n'
        f'Notify: {app.notify_email or "-"}\n'
    )
    try:
        send_platform_mail(subject=subject, message=body, recipient_list=[to_email])
        return True, f'ส่งอีเมลทดสอบไปที่ {to_email} สำเร็จ'
    except Exception as exc:
        return False, f'ส่งไม่สำเร็จ: {exc}'


def notify_superusers_package_signup(*, user, tenant, package, request=None, company_setting=None):
    """Email superusers that a new package signup needs approval."""
    recipients = get_package_signup_notify_emails()
    if not recipients:
        logger.warning(
            'Package signup notify skipped: no recipient email configured '
            '(set AppSetting.notify_email or superuser.email)'
        )
        return False

    site_url = getattr(settings, 'SITE_URL', '') or ''
    if request is not None and not site_url:
        site_url = request.build_absolute_uri('/').rstrip('/')
    if not site_url:
        site_url = 'https://biz-flow.org'
    tenants_url = f'{site_url}/tenants/'
    applicants_url = f'{site_url}/applicants/'
    package_name = package.name if package else '-'
    trial_days = getattr(package, 'trial_days', None) or 0
    profile = getattr(user, 'profile', None)
    phone = getattr(profile, 'phone', '') or '-'
    company_name = tenant.name
    address = ''
    tax_id = ''
    if company_setting is None:
        try:
            company_setting = getattr(tenant, 'company_setting', None)
        except Exception:
            company_setting = None
    if company_setting:
        company_name = company_setting.company_name or company_name
        address = company_setting.address or ''
        tax_id = company_setting.tax_id or ''
    applicant = ' '.join(
        part for part in [(user.first_name or '').strip(), (user.last_name or '').strip()] if part
    ) or (user.email or user.username)
    note = (getattr(tenant, 'signup_note', None) or '').strip() or '-'

    subject = f'[Biz-Flow] บริษัท {company_name} สมัครแพ็กเกจ {package_name}'
    body = (
        f'มีบริษัทสมัครแพ็กเกจมาแล้ว รอการอนุมัติ\n\n'
        f'บริษัท: {company_name}\n'
        f'แพ็กเกจ: {package_name}'
        + (f' (ทดลองใช้ {trial_days} วัน)' if trial_days else '')
        + f'\n'
        f'Tenant slug: {tenant.slug}\n'
        f'ที่อยู่ (ใบกำกับภาษี):\n{address or "-"}\n'
        f'เลขประจำตัวผู้เสียภาษี: {tax_id or "-"}\n'
        f'ชื่อ-นามสกุลผู้สมัคร: {applicant}\n'
        f'ชื่อผู้ใช้ (ล็อกอิน): {user.username}\n'
        f'อีเมลผู้สมัคร: {user.email or user.username}\n'
        f'เบอร์โทร: {phone}\n'
        f'หมายเหตุ: {note}\n'
        f'สถานะ: รออนุมัติ (Tenant ยังปิดใช้งาน)\n\n'
        f'ดูรายการผู้สมัคร: {applicants_url}\n'
        f'อนุมัติที่: {tenants_url}\n'
        f'กดปุ่ม "อนุมัติ" เพื่อเปิดใช้งาน Tenant\n\n'
        f'หมายเหตุ: อีเมลนี้เป็นอีเมลอัตโนมัติ ไม่ต้องตอบกลับ\n'
    )
    try:
        send_platform_mail(subject=subject, message=body, recipient_list=recipients)
        logger.info('Package signup notify sent to %s for tenant %s', recipients, tenant.slug)
        return True
    except Exception:
        logger.exception('Failed to send package signup notify for tenant %s', tenant.slug)
        return False


def notify_applicant_signup_received(*, user, tenant, package=None):
    """Thank applicant and tell them to wait for admin approval."""
    to_email = (user.email or '').strip()
    if not to_email:
        return False
    company_name = tenant.name
    try:
        cs = getattr(tenant, 'company_setting', None)
        if cs and cs.company_name:
            company_name = cs.company_name
    except Exception:
        pass
    package_name = package.name if package else (tenant.package.name if tenant.package_id else 'Starter')
    subject = f'[Biz-Flow] ได้รับคำขอสมัครใช้งานแล้ว — {company_name}'
    body = (
        f'เรียน คุณ{" ".join(p for p in [user.first_name, user.last_name] if p).strip() or to_email}\n\n'
        f'ขอบคุณที่สนใจในโปรแกรม Biz-Flow\n\n'
        f'คำขอของคุณได้ถูกส่งให้แอดมินแล้ว กรุณารออนุมัติ\n'
        f'เมื่ออนุมัติแล้วจะมีอีเมลแจ้งกลับ\n\n'
        f'รายละเอียดคำขอ\n'
        f'- บริษัท: {company_name}\n'
        f'- แพ็กเกจ: {package_name}\n'
        f'- ชื่อผู้ใช้ (ล็อกอิน): {user.username}\n'
        f'- อีเมล: {to_email}\n\n'
        f'หมายเหตุ: อีเมลนี้เป็นอีเมลอัตโนมัติ ไม่ต้องตอบกลับ\n'
    )
    try:
        send_platform_mail(subject=subject, message=body, recipient_list=[to_email])
        logger.info('Signup received email sent to %s for tenant %s', to_email, tenant.slug)
        return True
    except Exception:
        logger.exception('Failed to send signup-received email to %s', to_email)
        return False


def notify_applicant_tenant_approved(*, user, tenant):
    """Email applicant when tenant is approved."""
    to_email = (user.email or '').strip()
    if not to_email:
        return False
    site_url = (getattr(settings, 'SITE_URL', '') or 'https://biz-flow.org').rstrip('/') or 'https://biz-flow.org'
    login_url = f'{site_url}/login/'
    company_name = tenant.name
    try:
        cs = getattr(tenant, 'company_setting', None)
        if cs and cs.company_name:
            company_name = cs.company_name
    except Exception:
        pass
    subject = f'[Biz-Flow] อนุมัติบัญชีแล้ว — {company_name}'
    body = (
        f'เรียน คุณ{" ".join(p for p in [user.first_name, user.last_name] if p).strip() or to_email}\n\n'
        f'บัญชีของคุณได้รับการอนุมัติแล้ว สามารถเข้าใช้งานได้ทันที\n\n'
        f'บริษัท: {company_name}\n'
        f'ชื่อผู้ใช้ (ล็อกอิน): {user.username}\n'
        f'URL: {site_url}/{tenant.slug}/\n'
        f'เข้าสู่ระบบได้ที่: {login_url}\n\n'
        f'หมายเหตุ: อีเมลนี้เป็นอีเมลอัตโนมัติ ไม่ต้องตอบกลับ\n'
    )
    try:
        send_platform_mail(subject=subject, message=body, recipient_list=[to_email])
        return True
    except Exception:
        logger.exception('Failed to send approval email to %s', to_email)
        return False


def _site_url(request=None):
    site_url = (getattr(settings, 'SITE_URL', '') or '').rstrip('/')
    if not site_url and request is not None:
        site_url = request.build_absolute_uri('/').rstrip('/')
    return site_url or 'https://biz-flow.org'


def get_tenant_user_emails(tenant):
    """Active tenant users with email addresses."""
    emails = []
    seen = set()
    for profile in tenant.user_profiles.select_related('user').all():
        user = profile.user
        if not user or not user.is_active:
            continue
        email = (user.email or '').strip()
        key = email.lower()
        if email and key not in seen:
            seen.add(key)
            emails.append(email)
    return emails


def _send_html_mail(*, subject, text_body, html_body, recipient_list, reply_to=None, connection=None, from_email=None):
    if not recipient_list:
        return False
    reply_list = None
    if reply_to:
        reply_list = [reply_to] if isinstance(reply_to, str) else list(reply_to)
    if connection is None:
        connection = get_platform_mail_connection()
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=from_email or get_platform_from_email(),
        to=recipient_list,
        reply_to=reply_list,
        connection=connection,
    )
    msg.attach_alternative(html_body, 'text/html')
    msg.send(fail_silently=False)
    return True


def get_company_setting_for_mail(tenant):
    try:
        from .models import CompanySetting
        return CompanySetting.objects.filter(tenant=tenant).first()
    except Exception:
        return None


def company_smtp_configured(company):
    if not company:
        return False
    username = (company.smtp_username or '').strip()
    password = ''.join((company.smtp_password or '').split())
    return bool(username and password)


def get_company_mail_connection(company):
    """Build SMTP connection from CompanySetting (Gmail App Password etc.)."""
    from django.core.mail import get_connection
    if not company_smtp_configured(company):
        return None
    use_ssl = bool(getattr(company, 'smtp_use_ssl', False))
    use_tls = bool(getattr(company, 'smtp_use_tls', True)) and not use_ssl
    use_tls, use_ssl = _smtp_transport_flags(use_tls, use_ssl)
    # Gmail App Passwords are often shown with spaces — strip them.
    password = ''.join((company.smtp_password or '').split())
    return get_connection(
        backend='django.core.mail.backends.smtp.EmailBackend',
        host=(company.smtp_host or 'smtp.gmail.com').strip(),
        port=int(company.smtp_port or (465 if use_ssl else 587)),
        username=(company.smtp_username or '').strip(),
        password=password,
        use_tls=use_tls,
        use_ssl=use_ssl,
        fail_silently=False,
        timeout=30,
    )


def get_company_from_email(company):
    if not company:
        return getattr(settings, 'DEFAULT_FROM_EMAIL', None)
    return (
        (company.smtp_from_email or '').strip()
        or (company.smtp_username or '').strip()
        or (company.email or '').strip()
        or getattr(settings, 'DEFAULT_FROM_EMAIL', None)
    )


def expand_self_notify_recipients(recipients, from_email):
    """
    Gmail often skips Inbox when SMTP From == To on the same mailbox
    (message may appear only under Sent). Rewrite same-mailbox recipients
    to a plus-alias so To differs from From and Inbox usually shows it.
    """
    from_key = (from_email or '').strip().lower()
    out = []
    seen = set()
    for raw in recipients or []:
        email = (raw or '').strip()
        if not email:
            continue
        key = email.lower()
        if from_key and key == from_key and key.endswith('@gmail.com'):
            local, _, domain = email.partition('@')
            base = local.split('+', 1)[0]
            email = f'{base}+bizflow@{domain}'
            key = email.lower()
        if key not in seen:
            seen.add(key)
            out.append(email)
    return out


def send_company_smtp_test(*, company, to_email, request=None):
    """
    Send a short test message via company SMTP.
    Returns (ok: bool, detail: str).
    """
    to_email = (to_email or '').strip()
    if not to_email:
        return False, 'กรุณาระบุอีเมลปลายทางสำหรับทดสอบ'
    if not company_smtp_configured(company):
        return False, 'ยังไม่ได้ตั้งค่า SMTP Username / App Password — กรอกแล้วกดบันทึก หรือใส่ในฟอร์มก่อนกดทดสอบ'

    host = (company.smtp_host or 'smtp.gmail.com').strip()
    port = int(company.smtp_port or 587)
    from_email = get_company_from_email(company)
    store = (getattr(company, 'company_name', None) or '').strip() or 'Company'
    subject = f'[{store}] SMTP test OK'
    text_body = (
        f'This is a test email from Biz-Flow company SMTP settings.\n\n'
        f'Host: {host}\n'
        f'Port: {port}\n'
        f'Username: {(company.smtp_username or "").strip()}\n'
        f'From: {from_email}\n'
        f'TLS: {bool(getattr(company, "smtp_use_tls", True))}  SSL: {bool(getattr(company, "smtp_use_ssl", False))}\n'
    )
    html_body = (
        f'<div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">'
        f'<h2 style="color:#0f766e;">SMTP test OK</h2>'
        f'<p>ส่งทดสอบจากตั้งค่าบริษัท <strong>{store}</strong> สำเร็จ</p>'
        f'<ul>'
        f'<li>Host: {host}</li>'
        f'<li>Port: {port}</li>'
        f'<li>Username: {(company.smtp_username or "").strip()}</li>'
        f'<li>From: {from_email}</li>'
        f'</ul></div>'
    )
    try:
        send_company_html_mail(
            company=company,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
            recipient_list=[to_email],
            force_gmail_inbox=True,
        )
        return True, f'ส่งอีเมลทดสอบไปที่ {to_email} สำเร็จ — ตรวจ Inbox (ระบบบังคับใส่ Inbox สำหรับ Gmail)'
    except Exception as exc:
        logger.exception('Company SMTP test failed for %s', to_email)
        detail = str(exc).strip() or exc.__class__.__name__
        return False, f'ส่งไม่สำเร็จ: {detail}'


def is_gmail_company_smtp(company):
    if not company:
        return False
    host = (company.smtp_host or '').strip().lower()
    user = (company.smtp_username or '').strip().lower()
    return ('gmail' in host) or user.endswith('@gmail.com') or user.endswith('@googlemail.com')


def append_company_mail_to_gmail_inbox(*, company, mime_bytes):
    """
    Copy a message into Gmail INBOX via IMAP using the same App Password.
    Needed because Gmail SMTP From==To often lands only in Sent, not Inbox.
    """
    import imaplib
    import time

    if not company_smtp_configured(company) or not is_gmail_company_smtp(company):
        return False
    username = (company.smtp_username or '').strip()
    password = ''.join((company.smtp_password or '').split())
    if not mime_bytes:
        return False
    if isinstance(mime_bytes, str):
        mime_bytes = mime_bytes.encode('utf-8')
    imap = imaplib.IMAP4_SSL('imap.gmail.com', 993)
    try:
        imap.login(username, password)
        # Empty flags => unread in Inbox
        typ, _ = imap.append('INBOX', '', imaplib.Time2Internaldate(time.time()), mime_bytes)
        ok = typ == 'OK'
        if ok:
            logger.info('Appended notify mail to Gmail INBOX for %s', username)
        else:
            logger.warning('Gmail IMAP APPEND returned %s for %s', typ, username)
        return ok
    except Exception:
        logger.exception('Gmail IMAP APPEND failed for %s', username)
        return False
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def send_company_html_mail(*, company, subject, text_body, html_body, recipient_list, reply_to=None, attachments=None, require_company_smtp=False, force_gmail_inbox=False):
    """
    Send via company SMTP when configured; otherwise fall back to Django default backend.
    attachments: optional list of (filename, content, mimetype)
    require_company_smtp: if True, do not fall back — raise when SMTP username/password missing.
    force_gmail_inbox: also IMAP-append into Gmail INBOX (fixes From==To not appearing in Inbox).
    """
    from django.core.mail import EmailMultiAlternatives
    if not recipient_list:
        return False
    if require_company_smtp and not company_smtp_configured(company):
        raise RuntimeError(
            'Company SMTP not configured (smtp_username / smtp_password missing in Company Setting)'
        )
    connection = get_company_mail_connection(company) if company else None
    from_email = get_company_from_email(company) if company else getattr(settings, 'DEFAULT_FROM_EMAIL', None)
    reply_list = None
    if reply_to:
        reply_list = [reply_to] if isinstance(reply_to, str) else list(reply_to)
    msg = EmailMultiAlternatives(
        subject=subject,
        body=text_body,
        from_email=from_email,
        to=recipient_list,
        reply_to=reply_list,
        connection=connection,
    )
    msg.attach_alternative(html_body, 'text/html')
    for item in attachments or []:
        if not item:
            continue
        if len(item) == 3:
            msg.attach(item[0], item[1], item[2])
        elif len(item) == 2:
            msg.attach(item[0], item[1])
    mime_bytes = None
    if force_gmail_inbox and company and is_gmail_company_smtp(company):
        try:
            mime_bytes = msg.message().as_bytes()
        except Exception:
            logger.exception('Failed building MIME bytes for Gmail IMAP append')
            mime_bytes = None
    msg.send(fail_silently=False)
    if mime_bytes:
        append_company_mail_to_gmail_inbox(company=company, mime_bytes=mime_bytes)
    return True


def notify_admin_contact_message(*, name, email, phone, subject, message, request=None):
    """Save contact message and email admin notify recipients (with Reply-To visitor)."""
    from django.utils.html import escape
    from .models import ContactMessage

    row = ContactMessage.objects.create(
        name=name,
        email=email,
        phone=phone or '',
        subject=(subject or '')[:200],
        message=message,
    )

    recipients = get_package_signup_notify_emails()
    if not recipients:
        logger.warning('Contact form notify skipped: no admin email configured (message id=%s saved)', row.pk)
        return True  # saved in inbox even if email cannot send

    site = _site_url(request)
    inbox_url = f'{site}/contact-messages/'
    safe_subject = (subject or 'ข้อความจากหน้าติดต่อเรา').strip()[:200]
    text_body = (
        f'มีข้อความจากหน้าติดต่อเรา\n\n'
        f'ชื่อ: {name}\n'
        f'อีเมล: {email}\n'
        f'โทร: {phone or "-"}\n'
        f'หัวข้อ: {safe_subject}\n\n'
        f'{message}\n\n'
        f'ดูในระบบ: {inbox_url}\n'
        f'(กด Reply เพื่อตอบกลับไปที่ {email})\n'
    )
    html_body = f'''
    <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
      <h2 style="color:#0f766e;">ข้อความจากหน้าติดต่อเรา</h2>
      <table style="border-collapse:collapse;margin:16px 0;">
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">ชื่อ</td><td><strong>{escape(name)}</strong></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">อีเมล</td>
            <td><a href="mailto:{escape(email)}">{escape(email)}</a></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">โทร</td><td>{escape(phone or "-")}</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">หัวข้อ</td><td>{escape(safe_subject)}</td></tr>
      </table>
      <div style="background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:16px;white-space:pre-wrap;">{escape(message)}</div>
      <p style="margin-top:20px;">
        <a href="{escape(inbox_url)}" style="display:inline-block;background:#0d9488;color:#fff;padding:10px 16px;
           border-radius:8px;text-decoration:none;font-weight:600;">เปิดกล่องข้อความในระบบ</a>
      </p>
      <p style="color:#64748b;font-size:13px;">กด Reply ในอีเมลนี้เพื่อตอบกลับไปที่ผู้ส่งโดยตรง</p>
    </div>
    '''
    try:
        _send_html_mail(
            subject=f'[Biz-Flow] ติดต่อเรา: {safe_subject}',
            text_body=text_body,
            html_body=html_body,
            recipient_list=recipients,
            reply_to=email,
        )
        row.email_sent = True
        row.save(update_fields=['email_sent'])
        logger.info('Contact message #%s emailed to %s (reply-to %s)', row.pk, recipients, email)
        return True
    except Exception:
        logger.exception('Failed contact form email for message #%s from %s', row.pk, email)
        # Still success for the user — message is stored in admin inbox
        return True


def _package_detail_lines(tenant):
    package = tenant.package
    exp_date = tenant.package_expiry_local_date()
    lock_at = tenant.package_lock_at()
    days = tenant.days_until_package_expiry()
    lines = {
        'tenant_name': tenant.name,
        'slug': tenant.slug,
        'package_name': package.name if package else '-',
        'package_code': package.code if package else '-',
        'price_label': (package.price_label if package else '') or '-',
        'price_note': (package.price_note if package else '') or '-',
        'tagline': (package.tagline if package else '') or '-',
        'trial_days': getattr(package, 'trial_days', 0) or 0,
        'expiry_date': exp_date.strftime('%d/%m/%Y') if exp_date else '-',
        'lock_date': lock_at.strftime('%d/%m/%Y %H:%M') if lock_at else '-',
        'days_left': days if days is not None else '-',
    }
    return lines


def notify_tenant_package_expiry_warning(*, tenant, request=None):
    """Warning when package expires in 60 days or less."""
    recipients = get_tenant_user_emails(tenant)
    if not recipients:
        logger.warning('Expiry warning skipped: no user emails for tenant %s', tenant.slug)
        return False

    info = _package_detail_lines(tenant)
    site = _site_url(request)
    renew_url = f'{site}/{tenant.slug}/renew/'
    subject = f'[Biz-Flow] แพ็กเกจใกล้หมดอายุ — เหลือ {info["days_left"]} วัน ({tenant.name})'
    text_body = (
        f'เรียน ผู้ใช้งาน {info["tenant_name"]}\n\n'
        f'แพ็กเกจของคุณใกล้หมดอายุแล้ว (เหลือน้อยกว่า 60 วัน)\n\n'
        f'แพ็กเกจปัจจุบัน: {info["package_name"]} ({info["package_code"]})\n'
        f'ราคา: {info["price_label"]} {info["price_note"]}\n'
        f'วันหมดอายุ: {info["expiry_date"]}\n'
        f'จำนวนวันที่เหลือ: {info["days_left"]} วัน\n'
        f'ระบบจะล็อกการใช้งานในวันที่: {info["lock_date"]} (นับจากวันหมดอายุ + 2 วัน เวลา 00:00 น.)\n\n'
        f'ต่ออายุหรือเปลี่ยนแพ็กเกจได้ที่:\n{renew_url}\n\n'
        f'หมายเหตุ: อีเมลนี้เป็นอีเมลอัตโนมัติ ไม่ต้องตอบกลับ\n'
    )
    html_body = f'''
    <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
      <h2 style="color:#17385d;">แพ็กเกจใกล้หมดอายุ (&lt; 60 วัน)</h2>
      <p>เรียน ผู้ใช้งาน <strong>{info["tenant_name"]}</strong></p>
      <table style="border-collapse:collapse;margin:16px 0;">
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">แพ็กเกจปัจจุบัน</td>
            <td><strong>{info["package_name"]}</strong> ({info["package_code"]})</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">รายละเอียด</td>
            <td>{info["tagline"]}</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">ราคา</td>
            <td>{info["price_label"]} {info["price_note"]}</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">วันหมดอายุ</td>
            <td><strong>{info["expiry_date"]}</strong></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">วันที่เหลือ</td>
            <td><strong style="color:#b45309;">{info["days_left"]} วัน</strong></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">ล็อกระบบวันที่</td>
            <td>{info["lock_date"]} (หมดอายุ + 2 วัน เวลา 00:00 น.)</td></tr>
      </table>
      <p style="margin:24px 0;">
        <a href="{renew_url}" style="display:inline-block;background:#0d9488;color:#fff;padding:12px 20px;
           border-radius:8px;text-decoration:none;font-weight:600;margin-right:8px;">ต่ออายุแพ็กเกจ</a>
        <a href="{renew_url}" style="display:inline-block;background:#17385d;color:#fff;padding:12px 20px;
           border-radius:8px;text-decoration:none;font-weight:600;">เปลี่ยนแพ็กเกจ</a>
      </p>
      <p style="color:#64748b;font-size:13px;">หรือเปิดลิงก์: {renew_url}</p>
      <p style="color:#94a3b8;font-size:12px;">หมายเหตุ: อีเมลนี้เป็นอีเมลอัตโนมัติ ไม่ต้องตอบกลับ</p>
    </div>
    '''
    try:
        _send_html_mail(
            subject=subject, text_body=text_body, html_body=html_body, recipient_list=recipients,
        )
        logger.info('Expiry warning sent to %s for tenant %s', recipients, tenant.slug)
        return True
    except Exception:
        logger.exception('Failed expiry warning for tenant %s', tenant.slug)
        return False


def notify_admin_expiring_applicants(*, items, request=None):
    """Digest email to admins about tenants expiring within 60 days."""
    recipients = get_package_signup_notify_emails()
    if not recipients or not items:
        return False
    site = _site_url(request)
    lines = []
    for tenant, days, exp in items:
        pkg = tenant.package.name if tenant.package_id else '-'
        lines.append(
            f'- {tenant.name} ({tenant.slug}) · {pkg} · หมดอายุ {exp.strftime("%d/%m/%Y") if exp else "-"} · เหลือ {days} วัน'
        )
    subject = f'[Biz-Flow] สรุปผู้สมัครใกล้หมดอายุ (<60 วัน) — {len(items)} ราย'
    body = (
        f'รายการ Tenant ที่แพ็กเกจเหลืออายุน้อยกว่า 60 วัน\n\n'
        + '\n'.join(lines)
        + f'\n\nดูรายการผู้สมัคร: {site}/applicants/\n'
        f'จัดการ Tenants: {site}/tenants/\n\n'
        f'หมายเหตุ: อีเมลนี้เป็นอีเมลอัตโนมัติ ไม่ต้องตอบกลับ\n'
    )
    try:
        send_platform_mail(subject=subject, message=body, recipient_list=recipients)
        return True
    except Exception:
        logger.exception('Failed admin expiring applicants digest')
        return False


def notify_tenant_package_lock_warning(*, tenant, request=None):
    """Warn that access will be locked at expiry+2 days 00:00."""
    recipients = get_tenant_user_emails(tenant)
    if not recipients:
        logger.warning('Lock warning skipped: no user emails for tenant %s', tenant.slug)
        return False

    info = _package_detail_lines(tenant)
    site = _site_url(request)
    renew_url = f'{site}/{tenant.slug}/renew/'
    subject = f'[Biz-Flow] แจ้งล็อกระบบหลังหมดอายุ — {tenant.name}'
    text_body = (
        f'เรียน ผู้ใช้งาน {info["tenant_name"]}\n\n'
        f'แพ็กเกจ {info["package_name"]} หมดอายุแล้ว หรืออยู่ในช่วงผ่อนผัน\n\n'
        f'วันหมดอายุ: {info["expiry_date"]}\n'
        f'จะไม่สามารถใช้โปรแกรมได้หลังจากวันที่: {info["lock_date"]}\n'
        f'(นับจากวันหมดอายุไปอีก 2 วัน เวลา 00:00 น.)\n\n'
        f'กรุณาต่ออายุหรือเปลี่ยนแพ็กเกจก่อนระบบล็อก:\n{renew_url}\n'
    )
    html_body = f'''
    <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
      <h2 style="color:#b91c1c;">แจ้งเตือน: ระบบจะล็อกการใช้งาน</h2>
      <p>เรียน ผู้ใช้งาน <strong>{info["tenant_name"]}</strong></p>
      <p>แพ็กเกจ <strong>{info["package_name"]}</strong> ({info["package_code"]}) หมดอายุแล้ว
         หรือใกล้ครบช่วงผ่อนผัน</p>
      <table style="border-collapse:collapse;margin:16px 0;">
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">วันหมดอายุ</td>
            <td><strong>{info["expiry_date"]}</strong></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">จะใช้โปรแกรมไม่ได้หลัง</td>
            <td><strong style="color:#b91c1c;">{info["lock_date"]}</strong></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">หมายเหตุ</td>
            <td>นับจากวันหมดอายุ + 2 วัน เวลา 00:00 น.</td></tr>
      </table>
      <p style="margin:24px 0;">
        <a href="{renew_url}" style="display:inline-block;background:#0d9488;color:#fff;padding:12px 20px;
           border-radius:8px;text-decoration:none;font-weight:600;margin-right:8px;">ต่ออายุแพ็กเกจ</a>
        <a href="{renew_url}" style="display:inline-block;background:#17385d;color:#fff;padding:12px 20px;
           border-radius:8px;text-decoration:none;font-weight:600;">เปลี่ยนแพ็กเกจ</a>
      </p>
    </div>
    '''
    try:
        _send_html_mail(
            subject=subject, text_body=text_body, html_body=html_body, recipient_list=recipients,
        )
        logger.info('Lock warning sent to %s for tenant %s', recipients, tenant.slug)
        return True
    except Exception:
        logger.exception('Failed lock warning for tenant %s', tenant.slug)
        return False


def notify_superusers_renewal_request(*, user, tenant, package, request=None):
    """Notify admins that a tenant requested package renewal/change."""
    recipients = get_package_signup_notify_emails()
    if not recipients:
        return False
    site = _site_url(request)
    tenants_url = f'{site}/tenants/'
    current = tenant.package.name if tenant.package_id else '-'
    subject = f'[Biz-Flow] คำขอต่ออายุ/เปลี่ยนแพ็กเกจ — {tenant.name}'
    body = (
        f'มีคำขอต่ออายุหรือเปลี่ยนแพ็กเกจ\n\n'
        f'Tenant: {tenant.name} ({tenant.slug})\n'
        f'แพ็กเกจปัจจุบัน: {current}\n'
        f'แพ็กเกจที่ขอ: {package.name} ({package.code})\n'
        f'วันหมดอายุปัจจุบัน: '
        f'{tenant.package_expiry_local_date().strftime("%d/%m/%Y") if tenant.package_expiry_local_date() else "-"}\n'
        f'ผู้ขอ: {user.email or user.username}\n\n'
        f'อนุมัติโดยตั้งแพ็กเกจและรีเซ็ตช่วงทดลองใช้ที่:\n{tenants_url}\n'
    )
    try:
        send_platform_mail(subject=subject, message=body, recipient_list=recipients)
        return True
    except Exception:
        logger.exception('Failed renewal request notify for tenant %s', tenant.slug)
        return False


def notify_superusers_package_payment(*, payment, request=None):
    """Email superusers when a payment slip is uploaded."""
    recipients = get_package_signup_notify_emails()
    if not recipients:
        logger.warning('Package payment notify skipped: no recipient email')
        return False
    site = _site_url(request)
    admin_url = f'{site}/package-payments/'
    tenant = payment.tenant
    package = payment.package
    user = payment.user
    subject = f'[Biz-Flow] สลิปชำระแพ็กเกจรออนุมัติ — {tenant.name}'
    text_body = (
        f'มีสลิปโอนเงินรออนุมัติ\n\n'
        f'Tenant: {tenant.name} ({tenant.slug})\n'
        f'แพ็กเกจ: {package.name} ({package.code})\n'
        f'ยอด: {payment.amount:,.2f} บาท\n'
        f'ผู้ชำระ: {(user.email or user.username) if user else "-"}\n'
        f'หมายเหตุ: {payment.note or "-"}\n\n'
        f'อนุมัติที่: {admin_url}\n'
    )
    slip_note = ''
    if payment.slip:
        slip_path = f'/package-payments/{payment.pk}/slip/'
        slip_note = f'<p>สลิป: <a href="{site}{slip_path}">{site}{slip_path}</a></p>'
    html_body = f'''
    <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
      <h2 style="color:#17385d;">สลิปชำระแพ็กเกจรออนุมัติ</h2>
      <table style="border-collapse:collapse;margin:16px 0;">
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">Tenant</td>
            <td><strong>{tenant.name}</strong> ({tenant.slug})</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">แพ็กเกจ</td>
            <td>{package.name} ({package.code})</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">ยอดชำระ</td>
            <td><strong>{payment.amount:,.2f} บาท</strong></td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">ผู้ชำระ</td>
            <td>{(user.email or user.username) if user else "-"}</td></tr>
        <tr><td style="padding:4px 12px 4px 0;color:#64748b;">หมายเหตุ</td>
            <td>{payment.note or "-"}</td></tr>
      </table>
      {slip_note}
      <p style="margin:24px 0;">
        <a href="{admin_url}" style="display:inline-block;background:#0d9488;color:#fff;padding:12px 20px;
           border-radius:8px;text-decoration:none;font-weight:600;">ไปหน้าอนุมัติ</a>
      </p>
    </div>
    '''
    try:
        _send_html_mail(
            subject=subject, text_body=text_body, html_body=html_body, recipient_list=recipients,
        )
        return True
    except Exception:
        logger.exception('Failed package payment notify for payment %s', payment.pk)
        return False


def notify_applicant_package_payment_result(*, payment, approved):
    """Email tenant user when payment is approved or rejected."""
    user = payment.user
    to_email = ((user.email if user else '') or '').strip()
    if not to_email:
        # fallback first tenant user email
        emails = get_tenant_user_emails(payment.tenant)
        to_email = emails[0] if emails else ''
    if not to_email:
        return False

    site = _site_url()
    login_url = f'{site}/login/'
    tenant = payment.tenant
    package = payment.package
    if approved:
        exp = tenant.package_expiry_local_date()
        exp_txt = exp.strftime('%d/%m/%Y') if exp else '-'
        subject = f'[Biz-Flow] อนุมัติการชำระแพ็กเกจแล้ว — {package.name}'
        text_body = (
            f'การชำระเงินของคุณได้รับการอนุมัติแล้ว\n\n'
            f'Tenant: {tenant.name}\n'
            f'แพ็กเกจ: {package.name}\n'
            f'ยอด: {payment.amount:,.2f} บาท\n'
            f'ใช้ได้ถึง: {exp_txt}\n\n'
            f'เข้าสู่ระบบ: {login_url}\n'
            f'ใช้งาน: {site}/{tenant.slug}/\n'
        )
        html_body = f'''
        <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
          <h2 style="color:#0d9488;">อนุมัติการชำระแพ็กเกจแล้ว</h2>
          <p>แพ็กเกจ <strong>{package.name}</strong> ของ <strong>{tenant.name}</strong> พร้อมใช้งานแล้ว</p>
          <p>ยอดชำระ: <strong>{payment.amount:,.2f} บาท</strong><br>
             ใช้ได้ถึง: <strong>{exp_txt}</strong></p>
          <p><a href="{site}/{tenant.slug}/" style="display:inline-block;background:#0d9488;color:#fff;
             padding:12px 20px;border-radius:8px;text-decoration:none;font-weight:600;">เข้าใช้งาน</a></p>
        </div>
        '''
    else:
        subject = f'[Biz-Flow] การชำระแพ็กเกจไม่ผ่านการอนุมัติ — {package.name}'
        text_body = (
            f'การชำระเงินของคุณไม่ผ่านการอนุมัติ\n\n'
            f'Tenant: {tenant.name}\n'
            f'แพ็กเกจ: {package.name}\n'
            f'ยอด: {payment.amount:,.2f} บาท\n'
            f'หมายเหตุจากผู้ดูแล: {payment.admin_note or "-"}\n\n'
            f'กรุณาตรวจสอบสลิปแล้วอัปโหลดใหม่ที่หน้าต่ออายุ\n'
            f'{site}/{tenant.slug}/renew/\n'
        )
        html_body = f'''
        <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
          <h2 style="color:#b91c1c;">การชำระไม่ผ่านการอนุมัติ</h2>
          <p>แพ็กเกจ <strong>{package.name}</strong> — ยอด {payment.amount:,.2f} บาท</p>
          <p>หมายเหตุ: {payment.admin_note or "-"}</p>
          <p><a href="{site}/{tenant.slug}/renew/pay/{package.id}/">อัปโหลดสลิปใหม่</a></p>
        </div>
        '''
    try:
        _send_html_mail(
            subject=subject, text_body=text_body, html_body=html_body, recipient_list=[to_email],
        )
        return True
    except Exception:
        logger.exception('Failed payment result email to %s', to_email)
        return False


def get_online_order_admin_emails(tenant):
    """Notify recipients for ecommerce orders: company email + SMTP account + active tenant users."""
    recipients = []
    seen = set()

    def _add(email):
        email = (email or '').strip()
        key = email.lower()
        if email and key not in seen:
            seen.add(key)
            recipients.append(email)

    try:
        from .models import CompanySetting
        company = CompanySetting.objects.filter(tenant=tenant).first()
        if company:
            _add(getattr(company, 'email', '') or '')
            # When SMTP login differs from company.email, also notify the SMTP mailbox
            # (Gmail App Password account is often the inbox admins actually watch).
            _add(getattr(company, 'smtp_from_email', '') or '')
            _add(getattr(company, 'smtp_username', '') or '')
    except Exception:
        pass

    for email in get_tenant_user_emails(tenant):
        _add(email)

    return recipients


def _format_order_items_text(order):
    lines = []
    for item in order.items.all():
        lines.append(
            f'- {item.product_code} {item.product_name} × {item.qty} = {item.amount:,.2f}'
        )
    return '\n'.join(lines) if lines else '-'


def _format_order_items_html(order):
    from django.utils.html import escape
    rows = []
    for item in order.items.all():
        rows.append(
            '<tr>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #e2e8f0;">{escape(item.product_code)} '
            f'{escape(item.product_name)}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #e2e8f0;text-align:right;">{item.qty}</td>'
            f'<td style="padding:6px 8px;border-bottom:1px solid #e2e8f0;text-align:right;">{item.amount:,.2f}</td>'
            '</tr>'
        )
    if not rows:
        return '<p>-</p>'
    return (
        '<table style="width:100%;border-collapse:collapse;margin:12px 0;">'
        '<thead><tr>'
        '<th style="text-align:left;padding:6px 8px;border-bottom:2px solid #cbd5e1;">สินค้า</th>'
        '<th style="text-align:right;padding:6px 8px;border-bottom:2px solid #cbd5e1;">จำนวน</th>'
        '<th style="text-align:right;padding:6px 8px;border-bottom:2px solid #cbd5e1;">ยอด</th>'
        '</tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table>'
    )


def notify_online_order_slip_uploaded(*, order, tenant, request=None):
    """
    After customer uploads payment slip:
    - confirmation email to customer
    - alert email to store admin / tenant users
    """
    from pathlib import Path

    from django.utils.html import escape

    store_name = tenant.name
    try:
        from .models import EcommerceSetting, CompanySetting
        ecom = EcommerceSetting.objects.filter(tenant=tenant).first()
        if ecom and (ecom.store_name or '').strip():
            store_name = ecom.store_name.strip()
        else:
            company = CompanySetting.objects.filter(tenant=tenant).first()
            if company and (company.company_name or '').strip():
                store_name = company.company_name.strip()
    except Exception:
        pass

    site = _site_url(request)
    order_no = order.order_no
    try:
        total_txt = f'{order.total:,.2f}'
    except Exception:
        total_txt = str(order.total)

    customer_email = (order.customer_email or '').strip()
    items_text = _format_order_items_text(order)
    items_html = _format_order_items_html(order)
    tax_id = (order.customer_tax_id or '').strip() or '-'
    phone = (order.customer_phone or '').strip() or '-'
    address = (order.customer_address or '').strip() or '-'
    note = (order.note or '').strip() or '-'
    payment_note = (order.payment_note or '').strip() or '-'

    customer_ok = False
    admin_ok = False
    company = get_company_setting_for_mail(tenant)

    if customer_email:
        subject = f'[{store_name}] ยืนยันคำสั่งซื้อ {order_no}'
        text_body = (
            f'ขอบคุณสำหรับคำสั่งซื้อ\n\n'
            f'ร้าน: {store_name}\n'
            f'เลขที่ออเดอร์: {order_no}\n'
            f'ชื่อลูกค้า: {order.customer_name}\n'
            f'อีเมล: {customer_email}\n'
            f'โทร: {phone}\n'
            f'เลขประจำตัวนิติบุคคล: {tax_id}\n'
            f'ที่อยู่จัดส่ง: {address}\n'
            f'หมายเหตุ: {note}\n\n'
            f'รายการสินค้า:\n{items_text}\n\n'
            f'ยอดชำระ: {total_txt} บาท\n'
            f'สถานะ: ได้รับสลิปโอนเงินแล้ว รอตรวจสอบ/อนุมัติ\n'
            f'หมายเหตุการโอน: {payment_note}\n\n'
            f'เราจะแจ้งผลเมื่อตรวจสอบการชำระเงินเรียบร้อย\n'
        )
        html_body = f'''
        <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
          <h2 style="color:#0f766e;">ยืนยันคำสั่งซื้อ</h2>
          <p>ขอบคุณที่สั่งซื้อจาก <strong>{escape(store_name)}</strong></p>
          <p>เลขที่ออเดอร์: <strong>{escape(order_no)}</strong><br>
             ยอดชำระ: <strong>{escape(total_txt)} บาท</strong></p>
          <p>สถานะ: ได้รับสลิปโอนเงินแล้ว — รอตรวจสอบ/อนุมัติ</p>
          {items_html}
          <table style="border-collapse:collapse;margin-top:12px;">
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">ลูกค้า</td><td>{escape(order.customer_name)}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">อีเมล</td><td>{escape(customer_email)}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">โทร</td><td>{escape(phone)}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">เลขประจำตัวนิติบุคคล</td><td>{escape(tax_id)}</td></tr>
          </table>
          <p style="color:#64748b;font-size:13px;margin-top:20px;">อีเมลนี้ส่งอัตโนมัติจากระบบ E-Shop</p>
        </div>
        '''
        try:
            send_company_html_mail(
                company=company,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                recipient_list=[customer_email],
            )
            customer_ok = True
            logger.info('Online order %s confirmation emailed to %s', order_no, customer_email)
        except Exception:
            logger.exception('Failed customer confirmation email for order %s', order_no)
    else:
        logger.warning('Online order %s: no customer email, skip confirmation', order_no)

    admin_recipients = get_online_order_admin_emails(tenant)
    if admin_recipients:
        payment_url = f'{site}/{tenant.slug}/online/payment/{order.id}/'
        subject = f'[{store_name}] ออเดอร์ใหม่รออนุมัติ {order_no}'
        text_body = (
            f'มีออเดอร์ออนไลน์อัปโหลดสลิปแล้ว รออนุมัติ\n\n'
            f'เลขที่: {order_no}\n'
            f'ลูกค้า: {order.customer_name}\n'
            f'อีเมล: {customer_email or "-"}\n'
            f'โทร: {phone}\n'
            f'เลขประจำตัวนิติบุคคล: {tax_id}\n'
            f'ที่อยู่: {address}\n'
            f'หมายเหตุ: {note}\n'
            f'หมายเหตุโอน: {payment_note}\n'
            f'ยอด: {total_txt} บาท\n\n'
            f'รายการ:\n{items_text}\n\n'
            f'เปิดออเดอร์: {payment_url}\n'
        )
        html_body = f'''
        <div style="font-family:Segoe UI,Tahoma,sans-serif;line-height:1.6;color:#1f2937;">
          <h2 style="color:#b45309;">ออเดอร์ใหม่รออนุมัติ</h2>
          <p>ออเดอร์ <strong>{escape(order_no)}</strong> — ยอด <strong>{escape(total_txt)} บาท</strong></p>
          <table style="border-collapse:collapse;margin:12px 0;">
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">ลูกค้า</td><td>{escape(order.customer_name)}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">อีเมล</td>
                <td>{escape(customer_email or "-")}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">โทร</td><td>{escape(phone)}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">เลขประจำตัวนิติบุคคล</td><td>{escape(tax_id)}</td></tr>
            <tr><td style="padding:2px 12px 2px 0;color:#64748b;">หมายเหตุโอน</td><td>{escape(payment_note)}</td></tr>
          </table>
          {items_html}
          <p style="margin-top:20px;">
            <a href="{escape(payment_url)}" style="display:inline-block;background:#0d9488;color:#fff;
               padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:600;">เปิดออเดอร์ในระบบ</a>
          </p>
        </div>
        '''
        attachments = []
        if order.payment_slip:
            try:
                slip = order.payment_slip
                slip.open('rb')
                content = slip.read()
                slip_name = Path(slip.name).name
                content_type = getattr(getattr(slip, 'file', None), 'content_type', None) or 'image/jpeg'
                attachments.append((slip_name, content, content_type))
                try:
                    slip.close()
                except Exception:
                    pass
            except Exception:
                logger.exception('Could not attach payment slip for order %s', order_no)
        try:
            send_company_html_mail(
                company=company,
                subject=subject,
                text_body=text_body,
                html_body=html_body,
                recipient_list=admin_recipients,
                reply_to=customer_email or None,
                attachments=attachments,
            )
            admin_ok = True
            logger.info('Online order %s admin alert sent to %s', order_no, admin_recipients)
        except Exception:
            logger.exception('Failed admin alert email for order %s', order_no)
    else:
        logger.warning(
            'Online order %s admin alert skipped: no recipient '
            '(set CompanySetting.email or tenant user email)',
            order_no,
        )

    return customer_ok or admin_ok


def save_ecommerce_contact_message(*, tenant, name, email, phone='', subject='', message=''):
    """Persist E-Shop contact form submission for the tenant inbox (no email)."""
    from .models import EcommerceContactMessage

    return EcommerceContactMessage.objects.create(
        tenant=tenant,
        name=(name or '')[:120],
        email=(email or '')[:254],
        phone=(phone or '')[:40],
        subject=(subject or '')[:200],
        message=message or '',
        email_sent=False,
    )


def notify_ecommerce_contact_message(*, tenant, name, email, phone, subject, message, request=None):
    """
    Backward-compatible wrapper: save to tenant inbox only (email disabled by product decision).

    Returns (ok: bool, detail: str).
    """
    row = save_ecommerce_contact_message(
        tenant=tenant,
        name=name,
        email=email,
        phone=phone,
        subject=subject,
        message=message,
    )
    logger.info('E-Shop contact #%s saved to tenant inbox (%s) — email skipped', row.pk, getattr(tenant, 'slug', ''))
    return True, 'ส่งข้อความเรียบร้อยแล้ว — ทีมงานได้รับข้อความในระบบแล้วและจะติดต่อกลับ'
