"""Package upgrade payment (PromptPay QR + slip) and superuser approval."""

from datetime import timedelta
from pathlib import Path
import mimetypes
import uuid

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.http import FileResponse, Http404, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import get_valid_filename
from django.views.decorators.http import require_GET, require_http_methods

from .mail_notify import (
    notify_applicant_package_payment_result,
    notify_superusers_package_payment,
)
from .models import AppSetting, Package, PackagePayment
from .package_billing import (
    apply_payer_to_payment,
    build_package_quotation_preview,
    create_package_quotation,
    create_package_tax_invoice,
    get_billing_tenant,
    get_quotation_tenant,
    load_payer_defaults,
    sync_payer_to_tenant_company,
    upsert_platform_customer,
)
from .permissions import invalidate_tenant_permissions, sync_tenant_package_permissions
from .package_payment_qr import package_payment_billing_context
from .promptpay import promptpay_qr_data_uri
from .views import tenant_redirect
from .activity_log import CAT_PACKAGE, log_activity
from .package_rules import (
    BILLING_UPGRADE_DIFF,
    can_select_package,
    resolve_billing,
)

ALLOWED_SLIP_EXT = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.pdf'}
MAX_SLIP_BYTES = 15 * 1024 * 1024


def _tenant_access_ok(request, tenant):
    if not tenant:
        return False
    if request.user.is_superuser:
        return True
    from .services import get_user_profile
    return bool(get_user_profile(request.user, tenant))


def _ensure_slip_storage_dir():
    path = Path(settings.MEDIA_ROOT) / 'package_slips'
    path.mkdir(parents=True, exist_ok=True)
    return path


def _store_payment_slip(payment, uploaded_file):
    """Persist slip bytes to MEDIA_ROOT with a unique name; verify file exists."""
    _ensure_slip_storage_dir()
    data = b''.join(chunk for chunk in uploaded_file.chunks())
    if not data:
        raise ValueError('ไฟล์สลิปว่างเปล่า')
    if len(data) > MAX_SLIP_BYTES:
        raise ValueError('ไฟล์สลิปใหญ่เกิน 15MB')

    original = get_valid_filename(Path(getattr(uploaded_file, 'name', '') or 'slip.png').name)
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED_SLIP_EXT:
        raise ValueError('รองรับเฉพาะไฟล์รูปภาพหรือ PDF (png, jpg, gif, webp, bmp, pdf)')

    tenant_id = payment.tenant_id or 'x'
    basename = f't{tenant_id}_{uuid.uuid4().hex}{ext}'

    if payment.slip:
        try:
            payment.slip.delete(save=False)
        except Exception:
            pass

    payment.slip.save(basename, ContentFile(data), save=False)
    if not payment.slip or not payment.slip.storage.exists(payment.slip.name):
        raise ValueError('บันทึกไฟล์สลิปไม่สำเร็จ กรุณาลองใหม่')
    return payment.slip.name


def _can_view_payment_slip(request, payment):
    if request.user.is_superuser:
        return True
    return _tenant_access_ok(request, payment.tenant)


def _apply_paid_package(tenant, package, *, extend_period=True):
    from datetime import datetime, time

    now = timezone.now()
    local_today = timezone.localdate()

    if extend_period:
        days = package.billing_period_days() or 365
        existing = tenant.package_expiry_local_date()
        if existing and existing >= local_today:
            base_date = existing
        else:
            base_date = local_today
        last_valid_day = base_date + timedelta(days=days)
        expire_at = timezone.make_aware(
            datetime.combine(last_valid_day + timedelta(days=1), time.min)
        )
        tenant.trial_ends_at = expire_at
        tenant.package_started_at = now
        tenant.expiry_warn_14d_sent_for = None
        tenant.expiry_warn_60d_sent_for = None
        tenant.lock_warn_sent_for = None

    tenant.package = package
    if package and getattr(package, 'is_free_tier', False):
        tenant.has_used_starter = True
    if not tenant.is_active:
        tenant.is_active = True
    tenant.save()
    sync_tenant_package_permissions(tenant)
    invalidate_tenant_permissions(tenant)


def _billing_context():
    app = AppSetting.get_singleton()
    return package_payment_billing_context(app)


def _payer_from_request(request):
    return {
        'payer_company_name': (request.POST.get('payer_company_name') or '').strip(),
        'payer_address': (request.POST.get('payer_address') or '').strip(),
        'payer_tax_id': (request.POST.get('payer_tax_id') or '').strip(),
        'payer_contact_name': (request.POST.get('payer_contact_name') or '').strip(),
        'payer_phone': (request.POST.get('payer_phone') or '').strip(),
        'payer_email': (request.POST.get('payer_email') or '').strip(),
    }


def _validate_payer(data):
    errors = {}
    if not data.get('payer_company_name'):
        errors['payer_company_name'] = 'กรุณากรอกชื่อบริษัท'
    if not data.get('payer_address'):
        errors['payer_address'] = 'กรุณากรอกที่อยู่'
    tax_digits = ''.join(ch for ch in (data.get('payer_tax_id') or '') if ch.isdigit())
    if len(tax_digits) < 10:
        errors['payer_tax_id'] = 'กรุณากรอกเลขนิติบุคคล / เลขผู้เสียภาษีให้ถูกต้อง'
    if not data.get('payer_contact_name'):
        errors['payer_contact_name'] = 'กรุณากรอกชื่อผู้ติดต่อ'
    phone_digits = ''.join(ch for ch in (data.get('payer_phone') or '') if ch.isdigit())
    if len(phone_digits) < 9:
        errors['payer_phone'] = 'กรุณากรอกเบอร์โทรอย่างน้อย 9 หลัก'
    return errors


def _ensure_payment_payer_defaults(payment, tenant, user):
    if payment.payer_company_name and payment.payer_tax_id and payment.payer_contact_name:
        return
    defaults = load_payer_defaults(tenant, user)
    changed = False
    for key, value in defaults.items():
        if value and not getattr(payment, key):
            setattr(payment, key, value)
            changed = True
    if changed:
        payment.save(update_fields=list(defaults.keys()))


def get_or_create_pending_payment(tenant, package, user, billing_info):
    """Return pending PackagePayment for tenant+package, creating or refreshing amounts."""
    payment = (
        PackagePayment.objects.filter(
            tenant=tenant,
            package=package,
            status__in=[
                PackagePayment.STATUS_PENDING_PAYMENT,
                PackagePayment.STATUS_PENDING_APPROVAL,
            ],
        )
        .select_related('quotation', 'customer')
        .order_by('-id')
        .first()
    )
    amount = billing_info['amount']
    if payment is None:
        defaults = load_payer_defaults(tenant, user)
        payment = PackagePayment.objects.create(
            tenant=tenant,
            user=user,
            package=package,
            amount=amount,
            list_price=billing_info['list_price'],
            credit_amount=billing_info['credit'],
            billing_kind=billing_info['billing_kind'],
            status=PackagePayment.STATUS_PENDING_PAYMENT,
            **defaults,
        )
        return payment

    changed_fields = []
    for field, value in (
        ('amount', amount),
        ('list_price', billing_info['list_price']),
        ('credit_amount', billing_info['credit']),
        ('billing_kind', billing_info['billing_kind']),
    ):
        if getattr(payment, field) != value:
            setattr(payment, field, value)
            changed_fields.append(field)
    if changed_fields:
        payment.save(update_fields=changed_fields)
    _ensure_payment_payer_defaults(payment, tenant, user)
    return payment


def request_package_quotation_for(tenant, package, user, billing_info):
    """Prepare payment for quotation preview. Returns (payment, error)."""
    payment = get_or_create_pending_payment(tenant, package, user, billing_info)
    _ensure_payment_payer_defaults(payment, tenant, user)
    billing_tenant = get_billing_tenant()
    if billing_tenant is None:
        return payment, 'ยังไม่ได้ตั้ง Tenant ออกใบกำกับ (Super Admin → ตั้งค่าบริษัท)'
    quotation_tenant = get_quotation_tenant()
    if quotation_tenant is None:
        return payment, 'ยังไม่ได้ตั้ง Tenant รับใบเสนอราคา (Super Admin → ตั้งค่าบริษัท)'
    return payment, None


def _quotation_display_context(quot, items):
    from decimal import Decimal

    show_amounts = any((item.unit_price or Decimal('0')) > 0 for item in items) or (quot.total or Decimal('0')) > 0
    show_qty_col = any((item.qty or Decimal('0')) > 0 for item in items)
    show_unit_col = any(
        bool((item.unit or '').strip())
        or (show_amounts and getattr(item, 'product_id', None) and getattr(item.product, 'unit', ''))
        for item in items
    )
    return {
        'show_amounts': show_amounts,
        'show_qty_col': show_qty_col,
        'show_unit_col': show_unit_col,
    }


@login_required
@require_GET
def package_payment_slip_view(request, payment_id):
    payment = get_object_or_404(PackagePayment.objects.select_related('tenant'), pk=payment_id)
    if not _can_view_payment_slip(request, payment):
        return HttpResponseForbidden('ไม่มีสิทธิ์ดูสลิป')
    if not payment.slip:
        raise Http404('ไม่มีไฟล์สลิป')
    if not payment.slip_file_exists():
        raise Http404('ไม่พบไฟล์สลิปบนเซิร์ฟเวอร์ — กรุณาอัปโหลดใหม่')

    content_type, _ = mimetypes.guess_type(payment.slip.name)
    response = FileResponse(
        payment.slip.open('rb'),
        content_type=content_type or 'application/octet-stream',
    )
    filename = Path(payment.slip.name).name
    response['Content-Disposition'] = f'inline; filename="{filename}"'
    return response


@login_required
@require_http_methods(['GET', 'POST'])
def package_payment_view(request, package_id):
    """PromptPay QR payment page + slip upload for package upgrade/renew."""
    tenant = getattr(request, 'tenant', None)
    if not _tenant_access_ok(request, tenant):
        return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึง')

    package = get_object_or_404(Package, pk=package_id, is_active=True)
    allowed, reason = can_select_package(tenant, package)
    if not allowed:
        messages.error(request, reason)
        return tenant_redirect(request, 'accounting:package_renew')

    billing_info = resolve_billing(tenant, package)
    amount = billing_info['amount']
    billing = _billing_context()

    payment = get_or_create_pending_payment(tenant, package, request.user, billing_info)

    payer_errors = {}
    if request.method == 'POST':
        action = request.POST.get('action')
        payer_data = _payer_from_request(request)
        apply_payer_to_payment(payment, payer_data)

        if action == 'save_payer':
            payer_errors = _validate_payer(payer_data)
            if not payer_errors:
                payment.save()
                sync_payer_to_tenant_company(tenant, payment)
                customer = upsert_platform_customer(payment)
                messages.success(
                    request,
                    'บันทึกข้อมูลผู้ชำระแล้ว'
                    + (f' และบันทึกเป็นลูกค้า {customer.code}' if customer else ' (ยังไม่ได้ตั้ง Tenant ออกใบกำกับ)'),
                )
                return tenant_redirect(request, 'accounting:package_payment', package.id)
            messages.error(request, 'กรุณากรอกข้อมูลผู้ชำระให้ครบ')

        elif action == 'request_quotation':
            payer_errors = _validate_payer(payer_data)
            if payer_errors:
                payment.save()
                messages.error(request, 'กรุณากรอกข้อมูลผู้ชำระให้ครบก่อนขอใบเสนอราคา')
            else:
                payment.save()
                sync_payer_to_tenant_company(tenant, payment)
                if payment.quotation_id:
                    return tenant_redirect(request, 'accounting:package_quotation_print', payment.id)
                return tenant_redirect(request, 'accounting:package_quotation_preview', package.id)

        elif action == 'upload_slip':
            from .consent import (
                PURPOSE_PACKAGE_PAYMENT,
                PRIVACY_VERSION,
                record_consent,
                request_accepted,
            )
            payer_errors = _validate_payer(payer_data)
            slip = request.FILES.get('slip')
            note = (request.POST.get('note') or '').strip()[:500]
            if payer_errors:
                messages.error(request, 'กรุณากรอกข้อมูลผู้ชำระให้ครบก่อนอัปโหลดสลิป')
            elif not request_accepted(request, 'accepted_privacy', 'consent_privacy'):
                messages.error(request, 'กรุณายอมรับประกาศความเป็นส่วนตัวก่อนส่งสลิป')
                payment.save()
            elif not slip:
                messages.error(request, 'กรุณาอัปโหลดสลิปโอนเงิน')
                payment.save()
            else:
                try:
                    stored = _store_payment_slip(payment, slip)
                except ValueError as exc:
                    messages.error(request, str(exc))
                    payment.save()
                except Exception as exc:
                    messages.error(request, f'อัปโหลดสลิปไม่สำเร็จ: {exc}')
                    payment.save()
                else:
                    payment.note = note
                    payment.status = PackagePayment.STATUS_PENDING_APPROVAL
                    payment.submitted_at = timezone.now()
                    payment.user = request.user
                    payment.amount = amount
                    payment.list_price = billing_info['list_price']
                    payment.credit_amount = billing_info['credit']
                    payment.billing_kind = billing_info['billing_kind']
                    payment.save()
                    sync_payer_to_tenant_company(tenant, payment)
                    customer = upsert_platform_customer(payment)
                    record_consent(
                        request,
                        purpose=PURPOSE_PACKAGE_PAYMENT,
                        granted=True,
                        user=request.user,
                        tenant=tenant,
                        subject_name=(payer_data.get('payer_contact_name') or payer_data.get('payer_company_name') or '')[:255],
                        subject_email=(payer_data.get('payer_email') or '')[:254],
                        subject_phone=(payer_data.get('payer_phone') or '')[:40],
                        privacy_version=PRIVACY_VERSION,
                        evidence='checkbox_package_payment',
                        related_object_type='package_payment',
                        related_object_id=str(payment.pk),
                    )
                    if not payment.slip_file_exists():
                        messages.error(request, 'บันทึกสลิปไม่สำเร็จ (ไฟล์ไม่พบบนเซิร์ฟเวอร์) กรุณาลองใหม่')
                        return tenant_redirect(request, 'accounting:package_payment', package.id)
                    mailed = notify_superusers_package_payment(payment=payment, request=request)
                    from .applicant_tracker import record_payment_submitted
                    record_payment_submitted(payment=payment)
                    log_activity(
                        tenant=tenant,
                        user=request.user,
                        category=CAT_PACKAGE,
                        action='package.slip_upload',
                        object_type='PackagePayment',
                        object_id=payment.pk,
                        object_label=package.name,
                        detail=f'amount={payment.amount} kind={payment.billing_kind} file={stored}',
                        request=request,
                    )
                    messages.success(
                        request,
                        'อัปโหลดสลิปแล้ว — รอผู้ดูแลอนุมัติ'
                        + (f' · บันทึกเป็นลูกค้า {customer.code}' if customer else '')
                        + ('' if mailed else ' (แจ้งผู้ดูแลอาจส่งอีเมลไม่สำเร็จ)'),
                    )
                    return tenant_redirect(request, 'accounting:package_renew')

    qr_data_uri = ''
    qr_error = ''
    qr_target = billing.get('qr_promptpay_target')
    if qr_target and amount > 0:
        try:
            qr_data_uri = promptpay_qr_data_uri(qr_target, amount)
        except Exception as exc:
            qr_error = str(exc)
    elif amount <= 0:
        qr_error = 'ยอดชำระเป็นศูนย์ — ติดต่อผู้ดูแลระบบ'
    else:
        qr_error = 'ยังไม่ได้ตั้งค่า PromptPay / เบอร์รับชำระ (Super Admin → ตั้งค่าบริษัท)'

    slip_ok = payment.slip_file_exists() if payment.slip else False
    billing_tenant = get_billing_tenant()
    return render(request, 'accounting/package_payment.html', {
        'section': 'renew',
        'package': package,
        'payment': payment,
        'amount': amount,
        'billing_info': billing_info,
        'current_package': tenant.package,
        'expiry_date': tenant.package_expiry_local_date(),
        'period_days': package.billing_period_days(),
        'qr_data_uri': qr_data_uri,
        'qr_error': qr_error,
        'slip_ok': slip_ok,
        'payer_errors': payer_errors,
        'billing_tenant': billing_tenant,
        **billing,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def package_payments_admin_view(request):
    """Superuser: approve/reject package payment slips."""
    if not request.user.is_superuser:
        return HttpResponseForbidden('เฉพาะ Superuser')

    if request.method == 'POST':
        payment = get_object_or_404(
            PackagePayment.objects.select_related('tenant', 'package', 'customer', 'invoice'),
            pk=request.POST.get('payment_id'),
        )
        action = request.POST.get('action')
        admin_note = (request.POST.get('admin_note') or '').strip()[:500]
        if action == 'approve' and payment.status == PackagePayment.STATUS_PENDING_APPROVAL:
            payment.status = PackagePayment.STATUS_APPROVED
            payment.admin_note = admin_note
            payment.reviewed_at = timezone.now()
            payment.reviewed_by = request.user
            payment.save()
            extend = payment.billing_kind != BILLING_UPGRADE_DIFF
            _apply_paid_package(payment.tenant, payment.package, extend_period=extend)
            customer = upsert_platform_customer(payment)
            invoice = None
            invoice_error = ''
            try:
                invoice = create_package_tax_invoice(payment)
            except Exception as exc:
                invoice_error = str(exc)
            notify_applicant_package_payment_result(payment=payment, approved=True)
            from .applicant_tracker import record_payment_reviewed
            record_payment_reviewed(payment=payment, approved=True, reviewed_by=request.user)
            log_activity(
                tenant=payment.tenant,
                user=request.user,
                category=CAT_PACKAGE,
                action='package.payment_approve',
                object_type='PackagePayment',
                object_id=payment.pk,
                object_label=payment.package.name,
                detail=(
                    f'expiry={payment.tenant.package_expiry_local_date()} kind={payment.billing_kind}'
                    + (f' inv={invoice.inv_no}' if invoice else '')
                ),
                request=request,
            )
            msg = f'อนุมัติแล้ว — {payment.tenant.name} ได้แพ็กเกจ {payment.package.name}'
            if not extend:
                msg += ' (อัปเกรดส่วนต่าง — คงวันหมดอายุเดิม)'
            if customer:
                msg += f' · ลูกค้า {customer.code}'
            if invoice:
                msg += f' · ใบกำกับ {invoice.inv_no}'
            elif invoice_error:
                msg += f' · ออกใบกำกับไม่สำเร็จ: {invoice_error}'
            elif get_billing_tenant() is None:
                msg += ' · ยังไม่ได้ตั้ง Tenant ออกใบกำกับ (Super Admin)'
            messages.success(request, msg)
        elif action == 'reject' and payment.status == PackagePayment.STATUS_PENDING_APPROVAL:
            payment.status = PackagePayment.STATUS_REJECTED
            payment.admin_note = admin_note
            payment.reviewed_at = timezone.now()
            payment.reviewed_by = request.user
            payment.save(update_fields=['status', 'admin_note', 'reviewed_at', 'reviewed_by'])
            notify_applicant_package_payment_result(payment=payment, approved=False)
            from .applicant_tracker import record_payment_reviewed
            record_payment_reviewed(payment=payment, approved=False, reviewed_by=request.user)
            log_activity(
                tenant=payment.tenant,
                user=request.user,
                category=CAT_PACKAGE,
                action='package.payment_reject',
                object_type='PackagePayment',
                object_id=payment.pk,
                object_label=payment.package.name,
                detail=admin_note,
                request=request,
            )
            messages.success(request, f'ปฏิเสธการชำระของ {payment.tenant.name} แล้ว')
        return redirect('package_payments_admin')

    pending = (
        PackagePayment.objects.filter(status=PackagePayment.STATUS_PENDING_APPROVAL)
        .select_related('tenant', 'package', 'user', 'customer', 'invoice')
        .order_by('submitted_at', 'id')
    )
    recent = (
        PackagePayment.objects.exclude(status=PackagePayment.STATUS_PENDING_APPROVAL)
        .select_related('tenant', 'package', 'user', 'reviewed_by', 'customer', 'invoice')
        .order_by('-reviewed_at', '-id')[:30]
    )
    return render(request, 'accounting/package_payments_admin.html', {
        'pending': pending,
        'recent': recent,
        'billing_tenant': get_billing_tenant(),
    })


@login_required
@require_http_methods(['GET', 'POST'])
def request_package_quotation_view(request, package_id):
    """Redirect to quotation preview (legacy GET link)."""
    return tenant_redirect(request, 'accounting:package_quotation_preview', package_id)


@login_required
@require_GET
def package_quotation_preview_view(request, package_id):
    """Show quotation preview before saving to PS Evolution."""
    from .views import get_company_setting_safe, thb

    tenant = getattr(request, 'tenant', None)
    if not _tenant_access_ok(request, tenant):
        return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึง')

    package = get_object_or_404(Package, pk=package_id, is_active=True)
    allowed, reason = can_select_package(tenant, package)
    if not allowed:
        messages.error(request, reason)
        return tenant_redirect(request, 'accounting:package_renew')

    billing_info = resolve_billing(tenant, package)
    payment, error = request_package_quotation_for(
        tenant, package, request.user, billing_info,
    )
    if error:
        messages.error(request, error)
        return tenant_redirect(request, 'accounting:package_payment', package.id)

    if payment.quotation_id:
        messages.info(request, f'มีใบเสนอราคา {payment.quotation.quot_no} บันทึกแล้ว')
        return tenant_redirect(request, 'accounting:package_quotation_print', payment.id)

    quot, items, quotation_tenant, preview_error = build_package_quotation_preview(payment)
    if preview_error:
        messages.error(request, preview_error)
        return tenant_redirect(request, 'accounting:package_payment', package.id)

    company_settings = get_company_setting_safe(quotation_tenant)
    billing_company = (
        company_settings.company_name if company_settings and company_settings.company_name
        else (quotation_tenant.name if quotation_tenant else 'ห้างพีเอสอีโวลูชั่น')
    )
    ctx = _quotation_display_context(quot, items)
    return render(request, 'accounting/package_quotation_preview.html', {
        'section': 'renew',
        'payment': payment,
        'package': package,
        'billing_info': billing_info,
        'billing_tenant': get_billing_tenant(),
        'quotation_tenant': quotation_tenant,
        'billing_company_name': billing_company,
        'quot': quot,
        'items': items,
        'thb': thb,
        'company_settings': company_settings,
        **ctx,
    })


@login_required
@require_http_methods(['POST'])
def package_quotation_confirm_view(request, payment_id):
    """Confirm preview and save quotation in PS Evolution tenant."""
    tenant = getattr(request, 'tenant', None)
    payment = get_object_or_404(
        PackagePayment.objects.select_related('tenant', 'package', 'quotation'),
        pk=payment_id,
    )
    if not _can_view_payment_slip(request, payment):
        return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึง')
    if tenant and payment.tenant_id != tenant.id and not request.user.is_superuser:
        return HttpResponseForbidden('ไม่มีสิทธิ์เข้าถึง')

    if payment.quotation_id:
        return tenant_redirect(request, 'accounting:package_quotation_print', payment.id)

    sync_payer_to_tenant_company(payment.tenant, payment)
    upsert_platform_customer(payment)
    quotation, error = create_package_quotation(payment)
    if error:
        messages.error(request, error)
        return tenant_redirect(request, 'accounting:package_quotation_preview', payment.package_id)

    log_activity(
        tenant=payment.tenant,
        user=request.user,
        category=CAT_PACKAGE,
        action='package.quotation',
        object_type='Quotation',
        object_id=quotation.pk,
        object_label=quotation.quot_no,
        detail=f'payment={payment.pk} amount={payment.amount} quotation_tenant={get_quotation_tenant().slug if get_quotation_tenant() else "-"}',
        request=request,
    )
    messages.success(
        request,
        f'บันทึกใบเสนอราคา {quotation.quot_no} ในระบบ{quotation_tenant_label()} แล้ว',
    )
    return tenant_redirect(request, 'accounting:package_quotation_print', payment.id)


def quotation_tenant_label():
    qt = get_quotation_tenant()
    if qt is None:
        return 'Tenant ใบเสนอราคา'
    cs = None
    try:
        from .models import CompanySetting
        cs = CompanySetting.objects.filter(tenant=qt).first()
    except Exception:
        pass
    name = cs.company_name if cs and cs.company_name else qt.name
    return f'{name} ({qt.slug})'


def billing_tenant_label():
    bt = get_billing_tenant()
    if bt is None:
        return 'ห้างพีเอสอีโวลูชั่น'
    cs = None
    try:
        from .models import CompanySetting
        cs = CompanySetting.objects.filter(tenant=bt).first()
    except Exception:
        pass
    return cs.company_name if cs and cs.company_name else bt.name


@login_required
@require_GET
def package_quotation_print_view(request, payment_id):
    """Print package quotation issued by billing tenant (PS Evolution signature)."""
    from decimal import Decimal

    from .models import Quotation
    from .views import get_company_setting_safe, thb

    payment = get_object_or_404(
        PackagePayment.objects.select_related('tenant', 'package', 'quotation', 'customer'),
        pk=payment_id,
    )
    if not _can_view_payment_slip(request, payment):
        return HttpResponseForbidden('ไม่มีสิทธิ์ดูใบเสนอราคา')
    if not payment.quotation_id:
        messages.error(request, 'ยังไม่มีใบเสนอราคา — กดปุ่มขอใบเสนอราคาก่อน')
        return tenant_redirect(request, 'accounting:package_payment', payment.package_id)

    billing_tenant = get_quotation_tenant()
    quot = get_object_or_404(
        Quotation.objects.select_related('customer', 'salesperson').prefetch_related('items__product'),
        pk=payment.quotation_id,
    )
    if billing_tenant and quot.tenant_id != billing_tenant.id:
        return HttpResponseForbidden('ใบเสนอราคาไม่ตรงกับ Tenant ที่ตั้งไว้')

    items = list(quot.items.select_related('product').order_by('id'))
    company_settings = get_company_setting_safe(billing_tenant or quot.tenant)
    ctx = _quotation_display_context(quot, items)
    return render(request, 'accounting/quotation_print.html', {
        'quot': quot,
        'items': items,
        'thb': thb,
        'company_settings': company_settings,
        **ctx,
    })
