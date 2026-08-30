"""AI-OCR → Journal Entry Draft — upload invoice photo, send to n8n, stage journal draft."""
from __future__ import annotations

import json
import uuid
from datetime import date
from decimal import Decimal, InvalidOperation
from io import BytesIO
from pathlib import Path
from urllib import error as urllib_error
from urllib import request as urllib_request
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.http import FileResponse, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .models import Account, AiOcrSavedDocument, Journal, Supplier
from .services import post_journal

OCR_PENDING_SESSION = 'ai_ocr_pending_action'
OCR_PV_PREFILL_SESSION = 'ai_ocr_pv_prefill'
OCR_PO_PREFILL_SESSION = 'ai_ocr_po_prefill'
OCR_SAVED_DOC_SESSION = 'ai_ocr_saved_doc_id'
OCR_PV_ATTACHMENT_SESSION = 'ai_ocr_pv_attachment_doc_id'


def _require_ocr_consent(request, *, evidence: str):
    """Validate OCR PDPA consent checkbox and write an audit row. Returns error message or ''."""
    from .consent import PURPOSE_OCR, PRIVACY_VERSION, record_consent, request_accepted

    if not request_accepted(request, 'accepted_ocr_privacy', 'accepted_privacy', 'consent_ocr'):
        return 'กรุณายินยอมให้ประมวลผลเอกสารด้วย AI-OCR ตามประกาศความเป็นส่วนตัวก่อนดำเนินการ'
    subject = ''
    email = ''
    if request.user.is_authenticated:
        subject = (request.user.get_full_name() or request.user.username or '').strip()
        email = (request.user.email or '').strip()
    record_consent(
        request,
        purpose=PURPOSE_OCR,
        granted=True,
        tenant=getattr(request, 'tenant', None),
        user=request.user if request.user.is_authenticated else None,
        subject_name=subject,
        subject_email=email,
        privacy_version=PRIVACY_VERSION,
        evidence=evidence,
        related_object_type='ai_ocr',
        related_object_id=evidence,
    )
    return ''


def _ocr_attachment_doc_id(request):
    return request.session.get(OCR_PV_ATTACHMENT_SESSION) or request.session.get(OCR_SAVED_DOC_SESSION)


def peek_ocr_payment_voucher_attachment(request, tenant):
    """Return saved OCR file metadata for payment-voucher prefill UI."""
    doc_id = _ocr_attachment_doc_id(request)
    if not doc_id:
        return None
    doc = AiOcrSavedDocument.objects.filter(pk=doc_id, tenant=tenant).first()
    if not doc or not doc.file:
        return None
    return {
        'id': doc.id,
        'name': doc.original_name or Path(doc.file.name).name,
        'is_image': doc.is_image,
    }


def stash_ocr_attachment_for_payment_voucher(request, tenant, attach=None, saved_doc_id=None):
    """Keep OCR source file until the payment voucher is saved."""
    doc_id = saved_doc_id or request.session.get(OCR_SAVED_DOC_SESSION)
    if not doc_id and attach:
        attach.seek(0)
        doc = _save_document_for_later(request, tenant, attach, note='OCR → ใบสำคัญจ่าย')
        doc_id = doc.id
    if doc_id:
        request.session[OCR_PV_ATTACHMENT_SESSION] = doc_id
        request.session[OCR_SAVED_DOC_SESSION] = doc_id
    return doc_id


def attach_stashed_ocr_to_payment_voucher(request, tenant, voucher):
    """Copy stashed OCR file onto a payment voucher and mark the saved doc processed."""
    if (request.POST.get('from_ocr') or '').strip() != '1':
        return False
    from django.core.files.base import ContentFile

    from .models import PaymentVoucherAttachment

    doc_id = request.session.pop(OCR_PV_ATTACHMENT_SESSION, None)
    if not doc_id:
        doc_id = request.session.pop(OCR_SAVED_DOC_SESSION, None)
    else:
        request.session.pop(OCR_SAVED_DOC_SESSION, None)
    if not doc_id:
        return False
    doc = AiOcrSavedDocument.objects.filter(pk=doc_id, tenant=tenant).first()
    if not doc or not doc.file:
        return False
    original = (doc.original_name or Path(doc.file.name).name)[:255]
    with doc.file.open('rb') as fh:
        PaymentVoucherAttachment.objects.create(
            voucher=voucher,
            file=ContentFile(fh.read(), name=original),
            original_name=original,
        )
    if doc.status != AiOcrSavedDocument.STATUS_PROCESSED:
        doc.status = AiOcrSavedDocument.STATUS_PROCESSED
        doc.processed_at = timezone.now()
        doc.save(update_fields=['status', 'processed_at'])
    return True


def tenant_redirect(request, url_name, *args, **kwargs):
    from django.shortcuts import redirect
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def tenant_path(request, url_name, *args, **kwargs):
    from django.urls import reverse
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return f'/{request.tenant.slug}{url}'
    return url


ALLOWED_CONTENT_TYPES = {
    'image/jpeg', 'image/jpg', 'image/png', 'image/webp', 'image/gif',
    'application/pdf',
}
ALLOWED_SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.pdf'}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _raw_ocr_webhook_url():
    """Configured URL from AppSetting (superuser UI) or env fallback."""
    try:
        from .models import AppSetting
        db_url = (getattr(AppSetting.get_singleton(), 'ai_ocr_webhook_url', '') or '').strip()
        if db_url:
            return db_url
    except Exception:
        pass
    return (getattr(settings, 'N8N_INVOICE_OCR_WEBHOOK_URL', '') or '').strip()


def _ocr_webhook_url():
    """Return OCR webhook URL — HTTPS required unless explicitly allowed for lab."""
    raw = _raw_ocr_webhook_url()
    allow_insecure = getattr(settings, 'ALLOW_INSECURE_OCR_WEBHOOK', False)
    if not raw:
        return ''
    lower = raw.lower()
    if lower.startswith('https://'):
        return raw
    if lower.startswith('http://') and allow_insecure:
        return raw
    return ''


def _ocr_webhook_error():
    raw = _raw_ocr_webhook_url()
    if not raw:
        return (
            'ยังไม่ได้ตั้งค่า AI-OCR webhook — '
            'กรอก URL ใน ตั้งค่าบริษัท (Super Admin) หรือ N8N_INVOICE_OCR_WEBHOOK_URL ใน .env'
        )
    if raw.lower().startswith('http://') and not getattr(settings, 'ALLOW_INSECURE_OCR_WEBHOOK', False):
        return (
            'ปฏิเสธ webhook แบบ http:// — ตามนโยบายบังคับ HTTPS กับผู้ประมวลผลภายนอก '
            'กรุณาใช้ https:// หรือตั้ง ALLOW_INSECURE_OCR_WEBHOOK=true เฉพาะสภาพแวดล้อมทดสอบ'
        )
    if not raw.lower().startswith('https://'):
        return 'URL ของ OCR webhook ไม่ถูกต้อง ต้องขึ้นต้นด้วย https://'
    return ''


def _validate_upload(uploaded):
    if not uploaded:
        return False, 'กรุณาเลือกหรือถ่ายไฟล์เอกสารก่อนส่ง'
    name = Path(getattr(uploaded, 'name', '') or 'upload').name
    suffix = Path(name).suffix.lower()
    content_type = (getattr(uploaded, 'content_type', '') or '').lower()
    size = int(getattr(uploaded, 'size', 0) or 0)
    if size <= 0:
        return False, 'ไฟล์ว่างเปล่า'
    if size > MAX_UPLOAD_BYTES:
        return False, 'ไฟล์ใหญ่เกิน 10 MB'
    if suffix not in ALLOWED_SUFFIXES and content_type not in ALLOWED_CONTENT_TYPES:
        return False, 'รองรับเฉพาะรูปภาพ (JPG/PNG/WEBP) หรือ PDF'
    return True, ''


def _ascii_header_value(value) -> str:
    """HTTP headers must be latin-1 encodable; percent-encode anything else (e.g. Thai filenames)."""
    text = str(value or '')
    try:
        text.encode('latin-1')
        return text
    except UnicodeEncodeError:
        return quote(text, safe='')


def _ascii_filename(filename: str) -> str:
    """ASCII fallback name for the legacy `filename=` parameter."""
    stem = Path(filename).stem
    suffix = Path(filename).suffix.lower() or '.bin'
    safe_stem = ''.join(ch for ch in stem if ch.isascii() and (ch.isalnum() or ch in '-_')).strip('-_')
    return f'{safe_stem or "document"}{suffix if suffix.isascii() else ".bin"}'


def send_file_to_n8n_ocr(uploaded, *, tenant=None, user=None, extra_fields=None):
    """POST uploaded file to n8n invoice-ocr webhook. Returns (parsed_dict_or_None, raw_text, error)."""
    url_error = _ocr_webhook_error()
    if url_error:
        return None, '', url_error
    url = _ocr_webhook_url()
    filename = Path(getattr(uploaded, 'name', '') or 'document.jpg').name
    mime_type = (getattr(uploaded, 'content_type', None) or '').strip() or 'application/octet-stream'
    company_id = (
        (getattr(tenant, 'slug', None) or '').strip()
        or getattr(settings, 'N8N_OCR_COMPANY_ID', '')
        or 'DEFAULT_TENANT'
    )
    request_id = str(uuid.uuid4().int % 10**12)

    fields = {
        # Tenant / request context expected by n8n "Set Tenant Context"
        'source_filename': filename,
        'mime_type': mime_type,
        'company_id': company_id,
        'request_id': request_id,
        # Extra context for debugging / routing
        'source': 'biz-flow-ai-ocr',
        'tenant_slug': getattr(tenant, 'slug', '') or '',
        'tenant_name': getattr(tenant, 'name', '') or '',
        'username': getattr(user, 'username', '') if user else '',
    }
    if extra_fields:
        fields.update({k: v for k, v in extra_fields.items() if v is not None})

    # One binary part only — sending the same image twice makes n8n process two items.
    file_field = (getattr(settings, 'N8N_INVOICE_OCR_FILE_FIELD', '') or 'data').strip() or 'data'
    body, boundary = _multipart_body_with_files(
        fields,
        [(file_field, uploaded, filename, mime_type)],
    )
    req = urllib_request.Request(
        url,
        data=body,
        method='POST',
        headers={
            'Content-Type': f'multipart/form-data; boundary={boundary}',
            'Accept': 'application/json, text/plain, */*',
            'User-Agent': 'Biz-Flow-AI-OCR/1.0',
            'X-Company-Id': _ascii_header_value(company_id),
            'X-Request-Id': _ascii_header_value(request_id),
            'X-Source-Filename': _ascii_header_value(filename),
            'X-Mime-Type': _ascii_header_value(mime_type),
        },
    )
    timeout = int(getattr(settings, 'N8N_INVOICE_OCR_TIMEOUT', 120) or 120)
    try:
        with urllib_request.urlopen(req, timeout=max(30, min(timeout, 300))) as resp:
            raw = resp.read().decode('utf-8', errors='replace')
    except urllib_error.HTTPError as exc:
        err_body = exc.read().decode('utf-8', errors='replace') if exc.fp else str(exc)
        return None, err_body, f'n8n webhook error ({exc.code}): {err_body[:500]}'
    except Exception as exc:
        return None, '', f'เชื่อมต่อ n8n ไม่สำเร็จ: {exc}'

    stripped = (raw or '').lstrip()
    if stripped.lower().startswith('<!') or stripped.lower().startswith('<'):
        return None, raw, 'n8n ตอบกลับเป็น HTML — ตรวจว่า workflow เปิด Active และใช้ Production Webhook'
    try:
        parsed = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {'raw': raw}, raw, None
    if isinstance(parsed, list) and parsed:
        first = parsed[0]
        parsed = first if isinstance(first, dict) else {'data': parsed}
    if not isinstance(parsed, dict):
        parsed = {'data': parsed}
    return parsed, raw, None


def _multipart_body_with_files(fields: dict, files: list) -> tuple[bytes, str]:
    """Build multipart body with text fields + file parts (file bytes are read once and reused)."""
    boundary = f'----BizFlowOcr{uuid.uuid4().hex}'
    chunks = []
    for key, value in fields.items():
        chunks.append(f'--{boundary}\r\n'.encode())
        chunks.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode())
        chunks.append(str(value).encode('utf-8'))
        chunks.append(b'\r\n')

    file_bytes_cache = None
    for field_name, uploaded, filename, content_type in files:
        if file_bytes_cache is None:
            uploaded.seek(0)
            file_bytes_cache = uploaded.read()
        # RFC 5987: keep an ASCII `filename` plus UTF-8 `filename*` for Thai names
        disposition = (
            f'Content-Disposition: form-data; name="{field_name}"; '
            f'filename="{_ascii_filename(filename)}"; '
            f"filename*=UTF-8''{quote(filename, safe='')}\r\n"
        )
        chunks.append(f'--{boundary}\r\n'.encode())
        chunks.append((disposition + f'Content-Type: {content_type}\r\n\r\n').encode('utf-8'))
        chunks.append(file_bytes_cache)
        chunks.append(b'\r\n')
    chunks.append(f'--{boundary}--\r\n'.encode())
    return b''.join(chunks), boundary

def _dec(value, default='0'):
    try:
        return Decimal(str(value if value is not None else default)).quantize(Decimal('0.01'))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default).quantize(Decimal('0.01'))


def _parse_date(raw):
    raw = (raw or '').strip()
    if not raw:
        return date.today()
    for fmt in (None,):
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    return date.today()


def _invoice_draft_action(payload: dict):
    """Convert n8n's invoice `draft`/`mapped_entry` response into balanced lines."""
    draft = payload.get('draft')
    if not isinstance(draft, dict):
        mas_response = payload.get('mas_response')
        if isinstance(mas_response, dict):
            draft = mas_response.get('mapped_entry')
    if not isinstance(draft, dict):
        return None

    subtotal = _dec(draft.get('subtotal'))
    vat_amount = _dec(draft.get('vat_amount'))
    total_amount = _dec(draft.get('total_amount'))
    if total_amount <= 0:
        total_amount = subtotal + vat_amount
    if subtotal <= 0 and total_amount > vat_amount:
        subtotal = total_amount - vat_amount
    if total_amount <= 0 or subtotal < 0 or vat_amount < 0:
        return None

    vendor = str(draft.get('vendor_name') or '').strip()
    invoice_number = str(draft.get('invoice_number') or '').strip()
    description_parts = ['AI-OCR ซื้อสินค้า/บริการ']
    if vendor:
        description_parts.append(vendor)
    if invoice_number:
        description_parts.append(f'ใบกำกับ {invoice_number}')
    description = ' - '.join(description_parts)

    item_descriptions = [
        str(item.get('description') or '').strip()
        for item in (draft.get('line_items') or [])
        if isinstance(item, dict) and item.get('description')
    ]
    purchase_description = ', '.join(item_descriptions) or description
    debit_account = str(draft.get('suggested_debit_account') or 'Purchases').strip()
    credit_account = str(draft.get('suggested_credit_account') or '').strip()
    if not credit_account:
        credit_account = 'Cash' if str(draft.get('payment_terms') or '').lower() == 'cash' else 'Accounts Payable'

    lines = []
    if subtotal:
        lines.append({
            'account': debit_account,
            'account_name': debit_account,
            'description': purchase_description,
            'debit': str(subtotal),
            'credit': '0.00',
        })
    if vat_amount:
        lines.append({
            'account': 'Input VAT',
            'account_name': 'ภาษีมูลค่าเพิ่มซื้อรอเครดิต',
            'description': f'ภาษีซื้อ {invoice_number}'.strip(),
            'debit': str(vat_amount),
            'credit': '0.00',
        })
    lines.append({
        'account': credit_account,
        'account_name': credit_account,
        'description': description,
        'debit': '0.00',
        'credit': str(total_amount),
    })

    return {
        'type': 'journal_draft',
        'date': draft.get('invoice_date'),
        'description': description,
        'request_id': payload.get('request_id') or (
            payload.get('mas_response', {}).get('request_id')
            if isinstance(payload.get('mas_response'), dict) else ''
        ),
        'company_id': payload.get('company_id') or '',
        'vendor_name': vendor,
        'vendor_tax_id': draft.get('vendor_tax_id') or '',
        'invoice_number': invoice_number,
        'subtotal': str(subtotal),
        'vat_amount': str(vat_amount),
        'total_amount': str(total_amount),
        'payment_terms': str(draft.get('payment_terms') or '').strip(),
        'suggested_debit_account': debit_account,
        'suggested_credit_account': credit_account,
        'line_items': draft.get('line_items') if isinstance(draft.get('line_items'), list) else [],
        'lines': lines,
    }


def extract_journal_action(payload: dict):
    """Normalize n8n OCR JSON into journal_draft action when possible."""
    if not isinstance(payload, dict):
        return None

    invoice_action = _invoice_draft_action(payload)
    if invoice_action:
        return invoice_action

    action = payload.get('action')
    if isinstance(action, str):
        try:
            action = json.loads(action)
        except json.JSONDecodeError:
            action = None
    if isinstance(action, dict) and action.get('type') in {'journal_draft', 'create_journal_draft', 'journal'}:
        action = dict(action)
        action['type'] = 'journal_draft'
        return action

    # Direct draft at top level
    if payload.get('type') in {'journal_draft', 'create_journal_draft'} and payload.get('lines'):
        return {
            'type': 'journal_draft',
            'date': payload.get('date') or payload.get('invoice_date'),
            'description': payload.get('description') or payload.get('memo') or '',
            'lines': payload.get('lines') or [],
        }

    lines = payload.get('lines') or payload.get('journal_lines') or payload.get('entries')
    if isinstance(lines, list) and lines:
        return {
            'type': 'journal_draft',
            'date': payload.get('date') or payload.get('invoice_date') or payload.get('doc_date'),
            'description': (
                payload.get('description')
                or payload.get('memo')
                or payload.get('vendor_name')
                or payload.get('supplier')
                or 'AI-OCR draft'
            ),
            'lines': lines,
        }

    # OCR-only fields → descriptive draft without lines (caller decides)
    return None


def _resolve_action_account(tenant, account_code, line_desc):
    """Map an OCR line's account (code / semantic name) to a real tenant Account."""
    from .views import _resolve_ai_journal_account

    semantic = account_code.lower()
    account = None
    if semantic in {'cash', 'เงินสด'}:
        account = Account.objects.filter(
            tenant=tenant, is_active=True, type='asset',
            name__icontains='เงินสด',
        ).order_by('code').first()
    elif semantic in {'accounts payable', 'payable', 'เจ้าหนี้การค้า'}:
        account = Account.objects.filter(
            tenant=tenant, is_active=True, type='liability',
            name__icontains='เจ้าหนี้การค้า',
        ).order_by('code').first()
    elif semantic in {'input vat', 'vat input', 'ภาษีซื้อ'}:
        account = Account.objects.filter(
            tenant=tenant, is_active=True, type='asset',
            name__icontains='ภาษีมูลค่าเพิ่มซื้อ',
        ).order_by('code').first()
    elif semantic in {'purchases', 'purchase', 'ซื้อสินค้า', 'ซื้อสินค้า/บริการ'}:
        # Prefer an operating/administrative purchase expense in MAS-3's chart.
        for preferred_code in ('6006', '6007', '5001'):
            account = Account.objects.filter(
                tenant=tenant, is_active=True, code=preferred_code,
            ).first()
            if account:
                break
    if account is None:
        account, _mapped = _resolve_ai_journal_account(tenant, account_code, line_desc)
    return account


def _normalize_action_line(tenant, line, description):
    """Return (account_or_None, account_code, desc, debit, credit, error) for one OCR line."""
    if not isinstance(line, dict):
        return None, '', '', Decimal('0.00'), Decimal('0.00'), None
    account_code = str(line.get('account_code') or line.get('account') or line.get('code') or '').strip()
    line_desc = str(line.get('description') or description).strip()
    debit = _dec(line.get('debit'))
    credit = _dec(line.get('credit'))
    if not account_code:
        name_hint = str(line.get('account_name') or line.get('name') or '').strip()
        if name_hint:
            acc = Account.objects.filter(
                tenant=tenant, is_active=True, name__icontains=name_hint,
            ).order_by('code').first()
            if acc:
                account_code = acc.code
    if not account_code:
        return None, '(ว่าง)', line_desc, debit, credit, None
    if debit and credit:
        return None, account_code, line_desc, debit, credit, (
            f'บัญชี {account_code} มีทั้งเดบิตและเครดิตในบรรทัดเดียว'
        )
    if not debit and not credit:
        amount = _dec(line.get('amount'))
        side = (line.get('side') or line.get('type') or '').lower()
        if side in ('credit', 'cr', 'เครดิต'):
            credit = amount
        else:
            debit = amount
    account = _resolve_action_account(tenant, account_code, line_desc)
    return account, account_code, line_desc, debit, credit, None


def build_lines_from_action(tenant, action):
    """Return (lines, error_message) for post_journal."""
    lines_data = action.get('lines') or []
    if not lines_data:
        return None, 'ไม่มีบรรทัดบัญชีจาก OCR'

    description = (action.get('description') or 'AI-OCR draft').strip()
    total_dr = Decimal('0.00')
    total_cr = Decimal('0.00')
    lines = []
    missing = []

    for line in lines_data:
        account, account_code, line_desc, debit, credit, err = _normalize_action_line(
            tenant, line, description,
        )
        if err:
            return None, err
        if account_code == '' and account is None and not (debit or credit):
            continue
        if not account:
            missing.append(account_code or '(ว่าง)')
            continue
        total_dr += debit
        total_cr += credit
        lines.append((account.code, line_desc, debit, credit))

    if missing:
        return None, f'ไม่พบบัญชี: {", ".join(sorted(set(missing)))}'
    if not lines:
        return None, 'ไม่มีบรรทัดบัญชีที่ใช้ได้'
    if total_dr != total_cr:
        return None, f'เดบิต ({total_dr:,.2f}) ไม่เท่ากับเครดิต ({total_cr:,.2f})'
    return lines, None


def preview_journal_lines(tenant, action):
    """Build display rows (Debit/Credit) for the confirm page.

    Returns dict with `rows`, `total_debit`, `total_credit`, `balanced`, `error`.
    """
    if not isinstance(action, dict):
        return None
    lines_data = action.get('lines') or []
    if not lines_data:
        return None

    description = (action.get('description') or 'AI-OCR draft').strip()
    rows = []
    total_dr = Decimal('0.00')
    total_cr = Decimal('0.00')
    problems = []

    for line in lines_data:
        account, account_code, line_desc, debit, credit, err = _normalize_action_line(
            tenant, line, description,
        )
        if err:
            problems.append(err)
        if account:
            display_code = account.code
            display_name = account.name
        else:
            display_code = account_code
            display_name = str(
                (line.get('account_name') if isinstance(line, dict) else '')
                or 'ไม่พบบัญชีในผังบัญชี'
            )
            problems.append(f'ไม่พบบัญชี: {account_code or "(ว่าง)"}')
        total_dr += debit
        total_cr += credit
        rows.append({
            'index': len(rows),
            'code': display_code,
            'name': display_name,
            'description': line_desc,
            'debit': debit,
            'credit': credit,
            'matched': account is not None,
        })

    return {
        'rows': rows,
        'total_debit': total_dr,
        'total_credit': total_cr,
        'balanced': total_dr == total_cr and total_dr > 0,
        'error': ' · '.join(dict.fromkeys(problems)) if problems else '',
    }


def apply_journal_line_edits(action, *, accounts=None, descriptions=None, debits=None, credits=None, header_description=None):
    """Apply user edits (account / description / debit / credit) onto OCR action lines."""
    if not isinstance(action, dict):
        return action
    updated = dict(action)
    if header_description is not None:
        text = str(header_description).strip()
        if text:
            updated['description'] = text

    accounts = list(accounts or [])
    descriptions = list(descriptions or [])
    debits = list(debits or [])
    credits = list(credits or [])
    lines = []
    for idx, line in enumerate(action.get('lines') or []):
        if not isinstance(line, dict):
            continue
        new_line = dict(line)
        if idx < len(accounts):
            code = str(accounts[idx] or '').strip()
            if code:
                new_line['account'] = code
                new_line['account_code'] = code
                new_line.pop('account_name', None)
        if idx < len(descriptions):
            desc = str(descriptions[idx] or '').strip()
            if desc:
                new_line['description'] = desc
        if idx < len(debits):
            new_line['debit'] = str(_dec(debits[idx]))
        if idx < len(credits):
            new_line['credit'] = str(_dec(credits[idx]))
        # Prefer explicit debit/credit over side/amount leftovers
        new_line.pop('amount', None)
        new_line.pop('side', None)
        lines.append(new_line)
    updated['lines'] = lines
    return updated


def apply_selected_accounts_to_action(action, selected_codes):
    """Backward-compatible wrapper."""
    return apply_journal_line_edits(action, accounts=selected_codes)

def _journal_account_choices(tenant):
    """Postable accounts for the AI-OCR journal account picker."""
    from .views import _get_postable_accounts
    return list(_get_postable_accounts(tenant, 'asset', 'liability', 'equity', 'revenue', 'cogs', 'expense'))


def create_ocr_journal_draft(request, tenant, action, uploaded):
    """Create virtual journal draft from OCR action and attach source file."""
    from .views import _save_journal_attachments, _current_fiscal_year_for_request

    lines, err = build_lines_from_action(tenant, action)
    if err:
        raise ValueError(err)

    jdate = _parse_date(action.get('date') or action.get('invoice_date'))
    description = (action.get('description') or 'AI-OCR Journal Draft').strip()
    fy = _current_fiscal_year_for_request(request)
    request_id = str(action.get('request_id') or '').strip()

    if request_id:
        existing = Journal.objects.filter(
            tenant=tenant,
            ref_type='ai_ocr',
            ref_id=request_id,
        ).first()
        if existing:
            return existing

    journal = post_journal(
        jdate,
        description,
        lines,
        'ai_ocr',
        request_id,
        fiscal_year=fy,
        tenant=tenant,
        user=request.user if request.user.is_authenticated else None,
        force_virtual=True,
    )
    if uploaded:
        uploaded.seek(0)
        _save_journal_attachments(journal, [uploaded])
    return journal


def _find_or_create_supplier(tenant, *, name='', tax_id=''):
    """Match supplier by tax id / name; create one if needed for PO/PV handoff."""
    from .views import _next_contact_code

    name = (name or '').strip()
    tax_id = (tax_id or '').strip()
    supplier = None
    if tax_id:
        supplier = Supplier.objects.filter(tenant=tenant, tax_id=tax_id).order_by('id').first()
    if supplier is None and name:
        supplier = Supplier.objects.filter(tenant=tenant, name__iexact=name).order_by('id').first()
    if supplier is None and name:
        supplier = Supplier.objects.filter(tenant=tenant, name__icontains=name).order_by('id').first()
    if supplier:
        changed = False
        if tax_id and not (supplier.tax_id or '').strip():
            supplier.tax_id = tax_id
            changed = True
        if changed:
            supplier.save(update_fields=['tax_id'])
        return supplier, False
    if not name:
        return None, False
    code = _next_contact_code(Supplier, tenant, 'S')
    supplier = Supplier.objects.create(
        tenant=tenant,
        code=code,
        name=name,
        tax_id=tax_id,
    )
    return supplier, True


def _expense_account_code_from_action(tenant, action):
    hint = str(
        action.get('suggested_debit_account')
        or ((action.get('lines') or [{}])[0].get('account') if action.get('lines') else '')
        or 'Purchases'
    ).strip()
    account = _resolve_action_account(tenant, hint, action.get('description') or '')
    return account.code if account else ''


def build_pv_prefill_from_action(tenant, action):
    """Map OCR action → payment voucher expense create form values."""
    if not isinstance(action, dict):
        return None
    vendor = str(action.get('vendor_name') or '').strip()
    tax_id = str(action.get('vendor_tax_id') or '').strip()
    supplier, created = _find_or_create_supplier(tenant, name=vendor, tax_id=tax_id)
    subtotal = _dec(action.get('subtotal'))
    vat_amount = _dec(action.get('vat_amount'))
    if subtotal <= 0:
        # Fall back to first debit line excluding VAT
        for line in action.get('lines') or []:
            if not isinstance(line, dict):
                continue
            code = str(line.get('account') or line.get('account_code') or '').lower()
            if 'vat' in code or 'ภาษี' in code:
                continue
            amt = _dec(line.get('debit'))
            if amt > 0:
                subtotal = amt
                break
    payment_terms = str(action.get('payment_terms') or '').strip().lower()
    credit_markers = (
        'credit', 'เครดิต', 'เช็ค', 'cheque', 'check',
        '30 วัน', '60 วัน', '90 วัน', 'net 30', 'net 60', 'net 90',
    )
    cash_markers = ('cash', 'เงินสด', 'cod', 'จ่ายสด')
    method = 'โอนเงิน'
    if any(m in payment_terms for m in cash_markers):
        pay_now = True
        method = 'เงินสด'
    elif payment_terms and any(m in payment_terms for m in credit_markers):
        # Credit / deferred — leave voucher open until payment is recorded.
        pay_now = False
    else:
        # Blank or unclear terms: settle on create so cash-like expenses hit VJ.
        pay_now = True
    line_note = []
    for item in action.get('line_items') or []:
        if isinstance(item, dict) and item.get('description'):
            line_note.append(str(item.get('description')))
    note_parts = []
    if line_note:
        note_parts.append('รายการ: ' + ', '.join(line_note))
    if action.get('request_id'):
        note_parts.append(f'OCR request_id={action.get("request_id")}')
    return {
        'source_label': 'AI-OCR',
        'vdate': action.get('date') or '',
        'description': action.get('description') or vendor or 'ค่าใช้จ่ายจาก OCR',
        'expense_account_code': _expense_account_code_from_action(tenant, action),
        'supplier_id': supplier.id if supplier else '',
        'payee_name': vendor or (supplier.name if supplier else ''),
        'base_amount': str(subtotal),
        'vat_type': 'exclusive' if vat_amount > 0 else 'none',
        'vat_amount': str(vat_amount),
        'tax_invoice_no': action.get('invoice_number') or '',
        'tax_invoice_date': action.get('date') or '',
        'pay_now': pay_now,
        'method': method,
        'has_receipt': True,
        'note': ' · '.join(note_parts),
        'supplier_created': created,
        'supplier_name': supplier.name if supplier else vendor,
    }


def build_po_prefill_from_action(tenant, action):
    """Map OCR action → purchase order create form (po_prefill + items)."""
    if not isinstance(action, dict):
        return None
    vendor = str(action.get('vendor_name') or '').strip()
    tax_id = str(action.get('vendor_tax_id') or '').strip()
    supplier, created = _find_or_create_supplier(tenant, name=vendor, tax_id=tax_id)
    if not supplier:
        raise ValueError('ไม่พบ/สร้างผู้จำหน่ายจาก OCR ไม่ได้ — ต้องมีชื่อผู้ขาย')

    invoice_date = (action.get('date') or '').strip() or date.today().isoformat()
    try:
        pdate = date.fromisoformat(invoice_date[:10])
    except ValueError:
        pdate = date.today()
    due = pdate
    if supplier.credit_days:
        from datetime import timedelta
        due = pdate + timedelta(days=int(supplier.credit_days))

    vat_amount = _dec(action.get('vat_amount'))
    payment_terms = str(action.get('payment_terms') or '').lower()
    if payment_terms in {'cash', 'เงินสด'}:
        payment_type = 'เงินสด'
    else:
        payment_type = 'credit'

    items = []
    for item in action.get('line_items') or []:
        if not isinstance(item, dict):
            continue
        desc = str(item.get('description') or '').strip()
        qty = _dec(item.get('quantity') or item.get('qty') or 1)
        if qty <= 0:
            qty = Decimal('1.00')
        unit_price = _dec(item.get('unit_price') or item.get('cost'))
        amount = _dec(item.get('amount'))
        if unit_price <= 0 and amount > 0:
            unit_price = (amount / qty).quantize(Decimal('0.01'))
        if unit_price <= 0 and amount <= 0:
            continue
        items.append({
            'product_id': '',
            'description': desc or 'รายการจาก OCR',
            'qty': str(qty),
            'unit': str(item.get('unit') or '').strip(),
            'cost': str(unit_price),
        })
    if not items:
        subtotal = _dec(action.get('subtotal'))
        if subtotal <= 0:
            subtotal = _dec(action.get('total_amount')) - vat_amount
        items.append({
            'product_id': '',
            'description': action.get('description') or vendor or 'รายการจาก OCR',
            'qty': '1.00',
            'unit': '',
            'cost': str(subtotal if subtotal > 0 else Decimal('0.00')),
        })

    inv_no = action.get('invoice_number') or ''
    note_parts = ['สร้างจาก AI-OCR']
    if inv_no:
        note_parts.append(f'ใบกำกับ {inv_no}')
    if tax_id:
        note_parts.append(f'เลขผู้เสียภาษี {tax_id}')

    header = {
        'source_no': f'AI-OCR {inv_no}'.strip(),
        'doc_kind': 'purchase',
        'supplier_id': supplier.id,
        'pdate': pdate.isoformat(),
        'due_date': due.isoformat(),
        'use_vat': vat_amount > 0,
        'vat_type': 'exclusive',
        'payment_type': payment_type,
        'job_order_id': '',
        'warehouse_id': '',
        'note': ' · '.join(note_parts),
        'supplier_created': created,
        'supplier_name': supplier.name,
    }
    return {'header': header, 'items': items}

def _file_like_from_saved(doc):
    """Wrap saved FieldFile so webhook/multipart sees the original filename."""
    f = doc.file
    f.open('rb')

    class _NamedUpload:
        def __init__(self, file_obj, name, content_type, size):
            self._file = file_obj
            self.name = name
            self.content_type = content_type
            self.size = size

        def seek(self, *args, **kwargs):
            return self._file.seek(*args, **kwargs)

        def read(self, *args, **kwargs):
            return self._file.read(*args, **kwargs)

    return _NamedUpload(
        f,
        doc.original_name or Path(f.name).name,
        doc.content_type or 'application/octet-stream',
        getattr(f, 'size', 0) or 0,
    )


def _save_document_for_later(request, tenant, uploaded, note=''):
    uploaded.seek(0)
    doc = AiOcrSavedDocument.objects.create(
        tenant=tenant,
        uploaded_by=request.user if request.user.is_authenticated else None,
        file=uploaded,
        original_name=Path(getattr(uploaded, 'name', '') or 'document.jpg').name,
        content_type=(getattr(uploaded, 'content_type', '') or '')[:100],
        note=(note or '').strip()[:255],
        status=AiOcrSavedDocument.STATUS_SAVED,
    )
    return doc


def _mark_saved_doc_processed(request, tenant, doc_id=None):
    doc_id = doc_id or request.session.pop(OCR_SAVED_DOC_SESSION, None)
    if not doc_id:
        return
    doc = AiOcrSavedDocument.objects.filter(
        pk=doc_id, tenant=tenant, status=AiOcrSavedDocument.STATUS_SAVED,
    ).first()
    if not doc:
        return
    doc.status = AiOcrSavedDocument.STATUS_PROCESSED
    doc.processed_at = timezone.now()
    doc.save(update_fields=['status', 'processed_at'])


def _ocr_error_page(request, error, *, raw=''):
    """Render AI-OCR page with a Try-again popup after processing failure."""
    context = _ai_ocr_page_context(request)
    context['ocr_error'] = str(error or 'AI-OCR failed. Try again.')
    context['ocr_raw'] = raw or ''
    messages.error(request, context['ocr_error'])
    return render(request, 'accounting/ai_ocr_journal.html', context)


def _run_ocr_on_upload(request, tenant, uploaded, *, note='', saved_doc_id=None):
    """Send file to n8n and prepare page context / session for destination choice."""
    try:
        parsed, raw, send_error = send_file_to_n8n_ocr(
            uploaded,
            tenant=tenant,
            user=request.user,
            extra_fields={'note': note},
        )
    except Exception as exc:
        return _ocr_error_page(request, f'AI-OCR failed. Try again. ({exc})')
    context = _ai_ocr_page_context(request)
    if send_error:
        return _ocr_error_page(request, send_error, raw=raw or '')

    action = None
    try:
        action = extract_journal_action(parsed or {})
        context['ocr_result'] = json.dumps(parsed, ensure_ascii=False, indent=2) if parsed is not None else ''
        context['ocr_raw'] = raw or ''
        context['ocr_action'] = action
        context['ocr_action_json'] = json.dumps(action, ensure_ascii=False, indent=2) if action else ''
        context['draft_preview'] = preview_journal_lines(tenant, action) if action else None
        context['draft_meta'] = _draft_meta(action) if action else None
        context['journal_accounts'] = _journal_account_choices(tenant)
        context['has_pending_draft'] = bool(action)
    except Exception as exc:
        return _ocr_error_page(request, f'AI-OCR failed. Try again. ({exc})', raw=raw or '')

    if action:
        request.session[OCR_PENDING_SESSION] = action
        if saved_doc_id:
            request.session[OCR_SAVED_DOC_SESSION] = saved_doc_id
        else:
            try:
                uploaded.seek(0)
                handoff_doc = _save_document_for_later(
                    request, tenant, uploaded, note='OCR draft (รอเลือกปลายทาง)',
                )
                request.session[OCR_SAVED_DOC_SESSION] = handoff_doc.id
            except Exception:
                request.session.pop(OCR_SAVED_DOC_SESSION, None)
        messages.success(request, 'OCR สำเร็จ — เลือกปลายทางด้านล่างแล้วกดดำเนินการต่อ')
        return render(request, 'accounting/ai_ocr_journal.html', context)

    request.session.pop(OCR_PENDING_SESSION, None)
    request.session.pop(OCR_SAVED_DOC_SESSION, None)
    context['has_pending_draft'] = False
    return _ocr_error_page(
        request,
        'AI-OCR อ่านเอกสารไม่สำเร็จ — ไม่พบรายการบัญชีในผลลัพธ์  กรุณา Try again',
        raw=raw or '',
    )


def _ai_ocr_page_context(request, **extra):
    mobile_base = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    page_url = f'{mobile_base}{tenant_path(request, "accounting:ai_ocr_journal")}'
    qr_url = tenant_path(request, 'accounting:ai_ocr_journal_qr')
    pending = request.session.get(OCR_PENDING_SESSION)
    tenant = getattr(request, 'tenant', None)
    preview = preview_journal_lines(tenant, pending) if (tenant and pending) else None
    journal_accounts = _journal_account_choices(tenant) if tenant else []
    saved_docs = []
    processed_docs = []
    if tenant:
        qs = (
            AiOcrSavedDocument.objects.filter(tenant=tenant)
            .select_related('uploaded_by')
            .order_by('-created_at', '-id')
        )
        saved_docs = list(qs.filter(status=AiOcrSavedDocument.STATUS_SAVED)[:50])
        processed_docs = list(qs.filter(status=AiOcrSavedDocument.STATUS_PROCESSED)[:20])
    preferred_dest = (request.GET.get('dest') or request.session.get('ai_ocr_preferred_dest') or '').strip()
    if preferred_dest not in ('journal', 'payment_voucher', 'purchase_order'):
        preferred_dest = 'journal'
    if request.GET.get('dest') in ('journal', 'payment_voucher', 'purchase_order'):
        request.session['ai_ocr_preferred_dest'] = preferred_dest
    ctx = {
        'section': 'ai_ocr_journal',
        'webhook_url': _ocr_webhook_url(),
        'mobile_page_url': page_url + '?open=upload',
        'qr_image_url': qr_url,
        'ocr_result': '',
        'ocr_raw': '',
        'ocr_action': pending,
        'ocr_action_json': json.dumps(pending, ensure_ascii=False, indent=2) if pending else '',
        'draft_preview': preview,
        'draft_meta': _draft_meta(pending) if pending else None,
        'has_pending_draft': bool(pending),
        'journal_accounts': journal_accounts,
        'saved_docs': saved_docs,
        'processed_docs': processed_docs,
        'saved_docs_count': len(saved_docs),
        'preferred_destination': preferred_dest,
    }
    ctx.update(extra)
    return ctx


def _draft_meta(action):
    """Header fields (vendor, invoice, date) for the confirm table caption."""
    if not isinstance(action, dict):
        return None
    return {
        'description': action.get('description') or '',
        'date': action.get('date') or action.get('invoice_date') or '',
        'invoice_number': action.get('invoice_number') or '',
        'vendor_name': action.get('vendor_name') or '',
        'vendor_tax_id': action.get('vendor_tax_id') or '',
    }


@require_http_methods(['GET', 'POST'])
def ai_ocr_journal_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    tenant = request.tenant

    if request.method == 'POST':
        if request.POST.get('discard_draft') == '1':
            request.session.pop(OCR_PENDING_SESSION, None)
            request.session.pop(OCR_SAVED_DOC_SESSION, None)
            messages.info(request, 'ล้างผล OCR ชั่วคราวแล้ว')
            return tenant_redirect(request, 'accounting:ai_ocr_journal')

        if request.POST.get('delete_saved') == '1':
            doc = get_object_or_404(
                AiOcrSavedDocument, pk=request.POST.get('saved_id'), tenant=tenant,
            )
            label = doc.original_name
            try:
                if doc.file:
                    doc.file.delete(save=False)
            except Exception:
                pass
            doc.delete()
            messages.success(request, f'ลบเอกสารที่บันทึกค้างแล้ว: {label}')
            return tenant_redirect(request, 'accounting:ai_ocr_journal')

        if request.POST.get('process_saved') == '1':
            consent_err = _require_ocr_consent(request, evidence='checkbox_ocr_process_saved')
            if consent_err:
                messages.error(request, consent_err)
                return tenant_redirect(request, 'accounting:ai_ocr_journal')
            doc = get_object_or_404(
                AiOcrSavedDocument, pk=request.POST.get('saved_id'), tenant=tenant,
            )
            if not doc.file:
                return _ocr_error_page(request, 'ไม่พบไฟล์ในเอกสารที่บันทึกค้าง — Try again')
            try:
                upload = _file_like_from_saved(doc)
            except Exception as exc:
                return _ocr_error_page(request, f'เปิดไฟล์ไม่สำเร็จ — Try again ({exc})')
            return _run_ocr_on_upload(
                request, tenant, upload,
                note=doc.note or '',
                saved_doc_id=doc.id,
            )

        # Confirm pending OCR draft — destination: journal / payment_voucher / purchase_order
        if request.POST.get('confirm_draft') == '1':
            action = request.session.get(OCR_PENDING_SESSION)
            if not action:
                messages.error(request, 'ไม่มี draft จาก OCR ค้างอยู่ — กรุณาส่งเอกสารใหม่')
                return tenant_redirect(request, 'accounting:ai_ocr_journal')

            destination = (request.POST.get('destination') or 'journal').strip()
            attach = request.FILES.get('document') or request.FILES.get('file')
            # If started from a saved doc and no re-upload, attach that file to journal
            saved_doc_id = request.session.get(OCR_SAVED_DOC_SESSION)
            saved_doc = None
            if saved_doc_id and not attach:
                saved_doc = AiOcrSavedDocument.objects.filter(pk=saved_doc_id, tenant=tenant).first()
                if saved_doc and saved_doc.file:
                    try:
                        attach = _file_like_from_saved(saved_doc)
                    except Exception:
                        attach = None

            if destination == 'payment_voucher':
                try:
                    prefill = build_pv_prefill_from_action(tenant, action)
                except Exception as exc:
                    messages.error(request, f'เตรียมใบสำคัญจ่ายไม่สำเร็จ: {exc}')
                    return tenant_redirect(request, 'accounting:ai_ocr_journal')
                request.session.pop(OCR_PENDING_SESSION, None)
                stash_ocr_attachment_for_payment_voucher(
                    request, tenant, attach=attach, saved_doc_id=saved_doc_id,
                )
                request.session[OCR_PV_PREFILL_SESSION] = prefill
                from .views import tenant_redirect_with_query
                msg = 'เปิดฟอร์มใบสำคัญจ่ายพร้อมข้อมูลจาก OCR แล้ว — ตรวจแล้วกดบันทึก'
                if prefill.get('supplier_created'):
                    msg += f' (สร้างผู้จำหน่ายใหม่: {prefill.get("supplier_name")})'
                messages.success(request, msg)
                return tenant_redirect_with_query(
                    request,
                    'accounting:payment_vouchers',
                    {'open': 'create-expense', 'from_ocr': '1'},
                )

            if destination == 'purchase_order':
                try:
                    prefill = build_po_prefill_from_action(tenant, action)
                except Exception as exc:
                    messages.error(request, f'เตรียมใบสั่งซื้อไม่สำเร็จ: {exc}')
                    return tenant_redirect(request, 'accounting:ai_ocr_journal')
                request.session.pop(OCR_PENDING_SESSION, None)
                _mark_saved_doc_processed(request, tenant)
                request.session[OCR_PO_PREFILL_SESSION] = prefill
                from .views import tenant_redirect_with_query
                header = prefill.get('header') or {}
                msg = 'เปิดฟอร์มใบสั่งซื้อ/สั่งจ้างพร้อมข้อมูลจาก OCR แล้ว — ตรวจแล้วกดบันทึก'
                if header.get('supplier_created'):
                    msg += f' (สร้างผู้จำหน่ายใหม่: {header.get("supplier_name")})'
                messages.success(request, msg)
                return tenant_redirect_with_query(
                    request,
                    'accounting:purchase_orders',
                    {'from_ocr': '1'},
                )

            # Default: virtual journal entry — apply user edits first
            action = apply_journal_line_edits(
                action,
                accounts=request.POST.getlist('line_account'),
                descriptions=request.POST.getlist('line_description'),
                debits=request.POST.getlist('line_debit'),
                credits=request.POST.getlist('line_credit'),
                header_description=request.POST.get('header_description'),
            )
            request.session.pop(OCR_PENDING_SESSION, None)
            try:
                journal = create_ocr_journal_draft(request, tenant, action, attach)
            except Exception as exc:
                request.session[OCR_PENDING_SESSION] = action
                if saved_doc_id:
                    request.session[OCR_SAVED_DOC_SESSION] = saved_doc_id
                messages.error(request, str(exc))
                return tenant_redirect(request, 'accounting:ai_ocr_journal')
            _mark_saved_doc_processed(request, tenant, saved_doc_id)
            messages.success(
                request,
                f'สร้าง Journal Draft {journal.entry_no} จาก AI-OCR แล้ว '
                f'{"(สมุดเสมือน — กด Post เมื่อพร้อม)" if not journal.is_posted else ""}',
            )
            if journal.is_posted:
                return tenant_redirect(request, 'accounting:journals')
            return tenant_redirect(request, 'accounting:virtual_journals')

        uploaded = request.FILES.get('document') or request.FILES.get('attachments') or request.FILES.get('file')
        ok, err = _validate_upload(uploaded)
        if not ok:
            return _ocr_error_page(request, err or 'อัปโหลดไฟล์ไม่สำเร็จ — Try again')

        note = (request.POST.get('note') or '').strip()
        is_save_later = request.POST.get('save_for_later') == '1'
        consent_err = _require_ocr_consent(
            request,
            evidence='checkbox_ocr_save_later' if is_save_later else 'checkbox_ocr_process',
        )
        if consent_err:
            messages.error(request, consent_err)
            return render(request, 'accounting/ai_ocr_journal.html', _ai_ocr_page_context(request))

        # Save for later (mobile capture → desktop process)
        if is_save_later:
            try:
                doc = _save_document_for_later(request, tenant, uploaded, note=note)
            except Exception as exc:
                messages.error(request, f'บันทึกรูปไม่สำเร็จ: {exc}')
                return render(request, 'accounting/ai_ocr_journal.html', _ai_ocr_page_context(request))
            messages.success(
                request,
                f'บันทึกเอกสารไว้ทำทีหลังแล้ว: {doc.original_name} — เปิดหน้านี้บนคอมพิวเตอร์แล้วกด «ทำรายการ»',
            )
            return tenant_redirect(request, 'accounting:ai_ocr_journal')

        return _run_ocr_on_upload(request, tenant, uploaded, note=note)

    return render(request, 'accounting/ai_ocr_journal.html', _ai_ocr_page_context(request))


def ai_ocr_saved_file_view(request, doc_id):
    """Serve a saved OCR document for preview/download (tenant-scoped)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not request.user.is_authenticated:
        return HttpResponse('Unauthorized', status=401)
    doc = get_object_or_404(AiOcrSavedDocument, pk=doc_id, tenant=request.tenant)
    if not doc.file:
        return HttpResponse('File not found', status=404)
    try:
        response = FileResponse(doc.file.open('rb'), content_type=doc.content_type or 'application/octet-stream')
    except Exception:
        return HttpResponse('File unavailable', status=404)
    disposition = 'inline' if doc.is_image else 'attachment'
    response['Content-Disposition'] = f'{disposition}; filename="{doc.original_name}"'
    response['Cache-Control'] = 'private, max-age=300'
    return response


def ai_ocr_journal_qr_view(request):
    """PNG QR opening the AI-OCR page on a phone (for camera upload / save-later)."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    mobile_base = getattr(settings, 'MOBILE_BASE_URL', '') or request.build_absolute_uri('/').rstrip('/')
    page_url = (
        f'{mobile_base}{tenant_path(request, "accounting:ai_ocr_journal")}'
        f'?open=upload'
    )
    try:
        import qrcode
        image = qrcode.make(page_url)
        output = BytesIO()
        image.save(output, format='PNG')
        response = HttpResponse(output.getvalue(), content_type='image/png')
        response['Cache-Control'] = 'no-store'
        return response
    except Exception:
        return HttpResponse('QR unavailable', status=503)


@require_http_methods(['POST'])
def ai_ocr_journal_api_view(request):
    """JSON API variant for mobile/AJAX upload."""
    if not hasattr(request, 'tenant') or not request.tenant:
        return JsonResponse({'error': 'Tenant not found'}, status=404)
    if not request.user.is_authenticated:
        return JsonResponse({'error': 'กรุณาเข้าสู่ระบบ'}, status=401)

    consent_err = _require_ocr_consent(request, evidence='checkbox_ocr_api')
    if consent_err:
        return JsonResponse({'error': consent_err}, status=400)

    uploaded = request.FILES.get('document') or request.FILES.get('file') or request.FILES.get('attachments')
    ok, err = _validate_upload(uploaded)
    if not ok:
        return JsonResponse({'error': err}, status=400)

    parsed, raw, send_error = send_file_to_n8n_ocr(
        uploaded, tenant=request.tenant, user=request.user,
    )
    if send_error:
        return JsonResponse({'error': send_error, 'raw': raw}, status=502)

    action = extract_journal_action(parsed or {})
    journal_entry = None
    if action and request.POST.get('auto_create') == '1':
        try:
            uploaded.seek(0)
            journal = create_ocr_journal_draft(request, request.tenant, action, uploaded)
            journal_entry = {
                'entry_no': journal.entry_no,
                'id': journal.id,
                'is_posted': journal.is_posted,
            }
        except Exception as exc:
            return JsonResponse({
                'ok': True,
                'ocr': parsed,
                'action': action,
                'draft_error': str(exc),
            })

    return JsonResponse({
        'ok': True,
        'ocr': parsed,
        'action': action,
        'journal': journal_entry,
    })
