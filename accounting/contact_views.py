"""Public Contact Us page + superuser inbox."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from django.conf import settings

from .mail_notify import notify_admin_contact_message
from .models import AppSetting, ContactMessage


def _line_contact_url(line_id):
    line_id = (line_id or '').strip()
    if not line_id:
        return ''
    if line_id.startswith('http://') or line_id.startswith('https://'):
        return line_id
    if line_id.startswith('@'):
        return f'https://line.me/ti/p/{line_id[1:]}'
    if line_id.startswith('~'):
        return f'https://line.me/ti/p/{line_id}'
    return f'https://line.me/ti/p/~{line_id.lstrip("~")}'


def _phone_tel_href(phone):
    digits = ''.join(ch for ch in (phone or '') if ch.isdigit())
    if not digits:
        return ''
    if digits.startswith('0'):
        digits = '66' + digits[1:]
    return f'tel:+{digits}'


def _contact_context(app=None):
    app = app or AppSetting.get_singleton()
    company = (app.billing_company_name or app.app_title or '').strip()
    public_email = (app.contact_email or app.notify_email or '').strip()
    contact_phone = (app.contact_phone or '').strip()
    contact_line = (app.contact_line or '').strip()
    contact_facebook = (app.contact_facebook or getattr(settings, 'SITE_CONTACT_FACEBOOK', '') or '').strip()
    return {
        'app': app,
        'company_name': company,
        'company_address': (app.billing_address or '').strip(),
        'company_tax_id': (app.billing_tax_id or '').strip(),
        'contact_phone': contact_phone,
        'contact_phone_href': _phone_tel_href(contact_phone),
        'contact_email': public_email,
        'contact_email_href': f'mailto:{public_email}' if public_email else '',
        'contact_website': (app.contact_website or '').strip(),
        'contact_line': contact_line,
        'contact_line_url': _line_contact_url(contact_line),
        'contact_facebook': contact_facebook,
        'contact_hours': (app.contact_hours or '').strip(),
    }


@require_http_methods(['GET', 'POST'])
def contact_view(request):
    from .security_utils import action_is_rate_limited, record_action

    app = AppSetting.get_singleton()
    ctx = _contact_context(app)
    form_data = {
        'name': '',
        'email': '',
        'phone': '',
        'subject': '',
        'message': '',
    }

    if request.method == 'POST':
        if action_is_rate_limited(request, 'contact'):
            messages.error(request, 'ส่งข้อความบ่อยเกินไป กรุณารอสักครู่แล้วลองใหม่')
            return redirect('contact')
        if (request.POST.get('company_website') or '').strip():
            messages.success(request, 'ส่งข้อความเรียบร้อยแล้ว ขอบคุณที่ติดต่อเรา')
            return redirect('contact')

        form_data = {
            'name': (request.POST.get('name') or '').strip()[:120],
            'email': (request.POST.get('email') or '').strip()[:254],
            'phone': (request.POST.get('phone') or '').strip()[:40],
            'subject': (request.POST.get('subject') or '').strip()[:200],
            'message': (request.POST.get('message') or '').strip()[:4000],
        }
        errors = []
        if not form_data['name']:
            errors.append('กรุณาระบุชื่อ')
        if not form_data['email'] or '@' not in form_data['email']:
            errors.append('กรุณาระบุอีเมลที่ถูกต้อง')
        if not form_data['message'] or len(form_data['message']) < 5:
            errors.append('กรุณาระบุข้อความอย่างน้อย 5 ตัวอักษร')

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            record_action(request, 'contact')
            notify_admin_contact_message(
                name=form_data['name'],
                email=form_data['email'],
                phone=form_data['phone'],
                subject=form_data['subject'] or 'ข้อความจากหน้าติดต่อเรา',
                message=form_data['message'],
                request=request,
            )
            messages.success(
                request,
                'ส่งข้อความเรียบร้อยแล้ว — ทีมงานได้รับข้อความแล้วและจะติดต่อกลับทางอีเมล',
            )
            return redirect('contact')

    ctx.update({
        'form': form_data,
        'section': 'contact',
    })
    return render(request, 'accounting/contact.html', ctx)


def _support_reply_email(user, company, tenant):
    user_email = (getattr(user, 'email', '') or '').strip()
    if '@' in user_email:
        return user_email
    company_email = (getattr(company, 'email', '') or '').strip() if company else ''
    if '@' in company_email:
        return company_email
    return f'noreply@{tenant.slug}.invalid'


@require_http_methods(['GET', 'POST'])
def tenant_support_view(request):
    """In-app inquiry / issue report → superuser ContactMessage inbox."""
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return redirect('home')
    if not getattr(request.user, 'is_authenticated', False):
        return redirect(f'/login/?next=/{tenant.slug}/support/')

    user = request.user
    company = getattr(tenant, 'company_setting', None)
    default_name = (user.get_full_name() or '').strip() or user.username
    default_phone = (getattr(company, 'phone', '') or '').strip() if company else ''
    form_data = {
        'name': default_name,
        'phone': default_phone,
        'message': '',
    }

    if request.method == 'POST':
        form_data = {
            'name': (request.POST.get('name') or '').strip()[:120],
            'phone': (request.POST.get('phone') or '').strip()[:40],
            'message': (request.POST.get('message') or '').strip()[:4000],
        }
        errors = []
        if not form_data['name']:
            errors.append('กรุณาระบุชื่อ')
        if not form_data['phone']:
            errors.append('กรุณาระบุเบอร์โทร')
        if not form_data['message'] or len(form_data['message']) < 5:
            errors.append('กรุณาระบุปัญหาหรือข้อเสนอแนะอย่างน้อย 5 ตัวอักษร')

        if errors:
            for err in errors:
                messages.error(request, err)
        else:
            company_name = ((getattr(company, 'company_name', '') or '').strip() if company else '') or tenant.name
            extra = (
                f'บริษัท: {company_name}\n'
                f'Tenant: {tenant.slug}\n'
                f'ผู้ใช้ระบบ: {user.username}\n'
                f'ชื่อ: {form_data["name"]}\n'
                f'โทร: {form_data["phone"]}\n\n'
                f'{form_data["message"]}'
            )
            notify_admin_contact_message(
                name=form_data['name'],
                email=_support_reply_email(user, company, tenant),
                phone=form_data['phone'],
                subject=f'แจ้งปัญหาการใช้งาน — {company_name}',
                message=extra,
                request=request,
            )
            messages.success(
                request,
                'ส่งข้อความถึงผู้พัฒนาเรียบร้อยแล้ว — ทีมงานจะติดต่อกลับทางเบอร์โทรที่ระบุ',
            )
            return redirect(f'/{tenant.slug}{reverse("accounting:support_feedback")}')

    return render(request, 'accounting/support_feedback.html', {
        'section': 'support',
        'form': form_data,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def contact_messages_admin_view(request):
    """Superuser inbox for Contact Us form submissions."""
    if not request.user.is_superuser:
        return HttpResponseForbidden('เฉพาะ Superuser')

    if request.method == 'POST':
        msg = get_object_or_404(ContactMessage, pk=request.POST.get('message_id'))
        action = request.POST.get('action')
        if action == 'mark_read':
            msg.is_read = True
            msg.save(update_fields=['is_read'])
            messages.success(request, 'ทำเครื่องหมายว่าอ่านแล้ว')
        elif action == 'mark_unread':
            msg.is_read = False
            msg.save(update_fields=['is_read'])
        elif action == 'delete':
            msg.delete()
            messages.success(request, 'ลบข้อความแล้ว')
        return redirect('contact_messages_admin')

    unread = ContactMessage.objects.filter(is_read=False).count()
    rows = list(ContactMessage.objects.all()[:100])
    return render(request, 'accounting/contact_messages_admin.html', {
        'rows': rows,
        'unread': unread,
    })
