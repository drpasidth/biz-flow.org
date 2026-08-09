"""Revenue Department (กรมสรรพากร) compliant tax / GL audit trail.

Append-only history for documents that affect:
- Sales / purchase VAT reports
- Withholding tax reports
- General ledger
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

SCOPE_SALES_VAT = 'sales_vat'
SCOPE_PURCHASE_VAT = 'purchase_vat'
SCOPE_WHT = 'wht'
SCOPE_GL = 'gl'

SCOPE_LABELS = {
    SCOPE_SALES_VAT: 'ภาษีขาย',
    SCOPE_PURCHASE_VAT: 'ภาษีซื้อ',
    SCOPE_WHT: 'หัก ณ ที่จ่าย',
    SCOPE_GL: 'บัญชีแยกประเภท',
}

ACTION_CREATE = 'create'
ACTION_UPDATE = 'update'
ACTION_ADJUST = 'adjust'
ACTION_REVERSE = 'reverse'
ACTION_DELETE_BLOCKED = 'delete_blocked'

ACTION_LABELS = {
    ACTION_CREATE: 'สร้าง',
    ACTION_UPDATE: 'แก้ไข',
    ACTION_ADJUST: 'รายการปรับปรุง',
    ACTION_REVERSE: 'กลับรายการ',
    ACTION_DELETE_BLOCKED: 'พยายามลบ (ถูกปฏิเสธ)',
}

RD_AUDIT_POLICY_TEXT = (
    'ทุกรายการที่มีผลต่อรายงานภาษีซื้อ-ขาย รายงานหัก ณ ที่จ่าย และบัญชีแยกประเภท '
    'จะถูกบันทึกประวัติการสร้างและแก้ไขไว้ในระบบ Audit Trail โดยไม่สามารถลบข้อมูลออกจากระบบได้ '
    'ผู้ใช้งานสามารถแก้ไขได้เฉพาะการบันทึกรายการปรับปรุง (Adjustment Entry) พร้อมเหตุผลประกอบเท่านั้น '
    'เพื่อรองรับการตรวจสอบของกรมสรรพากร'
)

DELETE_BLOCKED_MESSAGE = (
    'ตามข้อกำหนดกรมสรรพากร ไม่สามารถลบรายการที่มีผลต่อรายงานภาษีหรือบัญชีแยกประเภทได้ '
    'กรุณาใช้รายการปรับปรุง (Adjustment Entry) หรือ Reverse Entry พร้อมระบุเหตุผลประกอบ '
    '(เมนูบันทึกรายการ / Audit Trail)'
)


def _json_safe(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return f'{value:.2f}'
    if hasattr(value, 'isoformat'):
        try:
            return value.isoformat()
        except Exception:
            return str(value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def snapshot_invoice(invoice) -> dict:
    items = []
    for item in invoice.items.all()[:50]:
        items.append({
            'description': item.description,
            'qty': item.qty,
            'price': item.price,
            'amount': item.amount,
        })
    return _json_safe({
        'inv_no': invoice.inv_no,
        'idate': invoice.idate,
        'customer_id': invoice.customer_id,
        'customer': getattr(invoice.customer, 'name', ''),
        'subtotal': invoice.subtotal,
        'discount': invoice.discount,
        'vat': invoice.vat,
        'total': invoice.total,
        'withholding_tax': invoice.withholding_tax,
        'status': invoice.status,
        'journal_id': invoice.journal_id,
        'items': items,
    })


def snapshot_purchase(purchase) -> dict:
    return _json_safe({
        'pur_no': purchase.pur_no,
        'pdate': purchase.pdate,
        'supplier_id': purchase.supplier_id,
        'supplier': getattr(purchase.supplier, 'name', ''),
        'subtotal': purchase.subtotal,
        'vat': purchase.vat,
        'total': purchase.total,
        'supplier_tax_invoice_no': getattr(purchase, 'supplier_tax_invoice_no', ''),
        'supplier_tax_invoice_date': getattr(purchase, 'supplier_tax_invoice_date', None),
        'journal_id': purchase.journal_id,
        'status': purchase.status,
    })


def snapshot_receipt(receipt) -> dict:
    return _json_safe({
        'rec_no': receipt.rec_no,
        'rdate': receipt.rdate,
        'invoice_id': receipt.invoice_id,
        'customer_id': receipt.customer_id,
        'amount': receipt.amount,
        'withholding_tax': receipt.withholding_tax,
        'other_fees': receipt.other_fees,
        'method': receipt.method,
        'journal_id': receipt.journal_id,
    })


def snapshot_journal(journal) -> dict:
    lines = []
    for line in journal.lines.select_related('account').all()[:80]:
        lines.append({
            'account': getattr(line.account, 'code', ''),
            'description': line.description,
            'debit': line.debit,
            'credit': line.credit,
        })
    return _json_safe({
        'entry_no': journal.entry_no,
        'jdate': journal.jdate,
        'description': journal.description,
        'ref_type': journal.ref_type,
        'ref_id': journal.ref_id,
        'lines': lines,
    })


def snapshot_wht(cert) -> dict:
    return _json_safe({
        'certificate_no': cert.certificate_no,
        'certificate_date': cert.certificate_date,
        'form_type': cert.form_type,
        'income_type': cert.income_type,
        'gross_amount': cert.gross_amount,
        'withheld_amount': cert.withheld_amount,
        'tax_rate': cert.tax_rate,
        'payer_name': cert.payer_name,
        'payer_tax_id': cert.payer_tax_id,
        'payee_name': cert.payee_name,
        'payee_tax_id': cert.payee_tax_id,
        'receipt_id': cert.receipt_id,
        'purchase_id': cert.purchase_id,
    })


def snapshot_credit_debit_note(note) -> dict:
    items = []
    for item in note.items.all()[:50]:
        items.append({
            'description': item.description,
            'qty': item.qty,
            'price': item.price,
            'amount': item.amount,
        })
    return _json_safe({
        'note_no': note.note_no,
        'note_type': note.note_type,
        'ndate': note.ndate,
        'customer_id': note.customer_id,
        'customer': getattr(note.customer, 'name', ''),
        'ref_invoice_id': note.ref_invoice_id,
        'reason': note.reason,
        'subtotal': note.subtotal,
        'vat': note.vat,
        'total': note.total,
        'journal_id': note.journal_id,
        'items': items,
    })


def scopes_for_object_type(object_type: str) -> list[str]:
    mapping = {
        'Invoice': [SCOPE_SALES_VAT, SCOPE_GL],
        'Receipt': [SCOPE_SALES_VAT, SCOPE_WHT, SCOPE_GL],
        'Purchase': [SCOPE_PURCHASE_VAT, SCOPE_GL],
        'Journal': [SCOPE_GL],
        'WithholdingTaxCertificate': [SCOPE_WHT],
        'CreditDebitNote': [SCOPE_SALES_VAT, SCOPE_GL],
        'Account': [SCOPE_GL],
        'ElectricityBill': [SCOPE_PURCHASE_VAT, SCOPE_GL],
    }
    return mapping.get(object_type, [SCOPE_GL])


def record_tax_audit(
    *,
    tenant,
    user=None,
    action: str,
    object_type: str,
    object_id='',
    object_label='',
    summary='',
    reason='',
    before_data=None,
    after_data=None,
    scopes=None,
    request=None,
):
    """Append one immutable tax audit row. Never raises to callers."""
    if tenant is None:
        return None
    try:
        from .models import TaxAuditTrail

        ip = ''
        if request is not None:
            ip = (
                request.META.get('HTTP_X_FORWARDED_FOR', '').split(',')[0].strip()
                or request.META.get('REMOTE_ADDR', '')
                or ''
            )[:64]
        username = ''
        if user is not None and getattr(user, 'is_authenticated', False):
            username = (getattr(user, 'username', '') or '')[:150]
        elif user is not None:
            username = str(user)[:150]

        scope_list = scopes or scopes_for_object_type(object_type)
        if isinstance(scope_list, str):
            scope_csv = scope_list
        else:
            scope_csv = ','.join(scope_list)

        action_label = ACTION_LABELS.get(action, action)
        if not summary:
            summary = action_label
            if object_label:
                summary = f'{action_label}: {object_label}'

        return TaxAuditTrail.objects.create(
            tenant=tenant,
            user=user if getattr(user, 'pk', None) else None,
            username=username,
            action=action,
            scopes=scope_csv[:80],
            object_type=(object_type or '')[:80],
            object_id=str(object_id or '')[:80],
            object_label=(object_label or '')[:255],
            summary=summary[:500],
            reason=(reason or '')[:2000],
            before_data=_json_safe(before_data) if before_data is not None else None,
            after_data=_json_safe(after_data) if after_data is not None else None,
            ip_address=ip,
        )
    except Exception:
        logger.exception('Failed to write tax audit trail (%s %s)', action, object_type)
        return None
