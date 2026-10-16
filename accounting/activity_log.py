"""Tenant activity log book helpers."""

from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

# Category keys
CAT_USER = 'user'
CAT_ACCOUNT = 'account'
CAT_PACKAGE = 'package'
CAT_DOCUMENT = 'document'
CAT_BACKUP = 'backup'

CATEGORY_LABELS = {
    CAT_USER: 'ผู้ใช้',
    CAT_ACCOUNT: 'ผังบัญชี',
    CAT_PACKAGE: 'แพ็กเกจ',
    CAT_DOCUMENT: 'เอกสาร',
    CAT_BACKUP: 'สำรองข้อมูล',
}

ACTION_LABELS = {
    'user.create': 'เพิ่มผู้ใช้',
    'user.update': 'แก้ไขผู้ใช้',
    'user.delete': 'ลบผู้ใช้',
    'user.assign': 'กำหนดผู้ใช้เข้า Tenant',
    'user.remove': 'ถอดผู้ใช้ออกจาก Tenant',
    'account.create': 'เพิ่มบัญชี',
    'account.edit': 'แก้ไขบัญชี',
    'account.delete': 'ลบบัญชี',
    'account.bulk_delete': 'ลบบัญชีหลายรายการ',
    'account.import': 'นำเข้าผังบัญชี',
    'account.seed': 'โหลดผังบัญชีเริ่มต้น',
    'account.opening_balance': 'ตั้งยอดยกมา',
    'account.adjust_balance': 'ปรับปรุงยอดบัญชี',
    'package.slip_upload': 'อัปโหลดสลิปชำระแพ็กเกจ',
    'package.payment_approve': 'อนุมัติชำระแพ็กเกจ / ต่ออายุ',
    'package.payment_reject': 'ปฏิเสธสลิปชำระแพ็กเกจ',
    'package.apply': 'ตั้ง/ต่ออายุแพ็กเกจ',
    'quotation.create': 'สร้างใบเสนอราคา',
    'quotation.edit': 'แก้ไขใบเสนอราคา',
    'quotation.delete': 'ลบใบเสนอราคา',
    'quotation.status': 'เปลี่ยนสถานะใบเสนอราคา',
    'quotation.convert': 'แปลงใบเสนอราคาเป็นใบกำกับ',
    'invoice.create': 'สร้างใบกำกับภาษี',
    'invoice.edit': 'แก้ไขใบกำกับภาษี',
    'invoice.delete': 'ลบใบกำกับภาษี',
    'invoice.cancel': 'ยกเลิกใบกำกับภาษี',
    'receipt.create': 'สร้างใบเสร็จรับเงิน',
    'receipt.edit': 'แก้ไขใบเสร็จรับเงิน',
    'purchase.create': 'สร้างใบซื้อ',
    'purchase.edit': 'แก้ไขใบซื้อ',
    'purchase.cancel': 'ยกเลิกใบซื้อ',
    'purchase.delete': 'ลบใบซื้อ',
    'journal.create': 'บันทึกรายการบัญชี',
    'journal.reverse': 'กลับรายการบัญชี',
    'journal.adjust': 'รายการปรับปรุงบัญชี',
    'journal.delete': 'ลบรายการบัญชีเสมือน',
    'wht.create': 'สร้างหนังสือรับรองหัก ณ ที่จ่าย',
    'wht.edit': 'แก้ไขหนังสือรับรองหัก ณ ที่จ่าย',
    'credit_debit.create': 'สร้างเครดิต/เดบิตโน้ต',
    'user.login': 'เข้าสู่ระบบ',
    'user.logout': 'ออกจากระบบ',
    'pdpa.dsar_export': 'ส่งออกข้อมูลส่วนบุคคล (DSAR)',
    'pdpa.dsar_erase': 'ลบ/ปกปิดข้อมูลส่วนบุคคล (DSAR)',
    'data.export_contacts': 'ส่งออกรายชื่อติดต่อ',
    'backup.export_start': 'เริ่มสำรองข้อมูล Tenant',
    'backup.export_done': 'สำรองข้อมูล Tenant สำเร็จ',
    'backup.export_fail': 'สำรองข้อมูล Tenant ไม่สำเร็จ',
    'backup.schedule_update': 'อัปเดตกำหนดเวลาสำรองข้อมูล',
}

# Map activity-log actions → tax audit trail (action, object_type default)
TAX_AUDIT_ACTION_MAP = {
    'invoice.create': ('create', 'Invoice'),
    'invoice.edit': ('update', 'Invoice'),
    'invoice.delete': ('delete_blocked', 'Invoice'),
    'invoice.cancel': ('reverse', 'Invoice'),
    'receipt.create': ('create', 'Receipt'),
    'receipt.edit': ('update', 'Receipt'),
    'purchase.create': ('create', 'Purchase'),
    'purchase.edit': ('update', 'Purchase'),
    'purchase.cancel': ('reverse', 'Purchase'),
    'purchase.delete': ('delete_blocked', 'Purchase'),
    'journal.create': ('create', 'Journal'),
    'journal.reverse': ('reverse', 'Journal'),
    'journal.adjust': ('adjust', 'Journal'),
    'account.adjust_balance': ('adjust', 'Account'),
    'wht.create': ('create', 'WithholdingTaxCertificate'),
    'wht.edit': ('update', 'WithholdingTaxCertificate'),
    'quotation.convert': ('create', 'Invoice'),
    'credit_debit.create': ('create', 'CreditDebitNote'),
}


def log_activity(
    *,
    tenant,
    user=None,
    category,
    action,
    summary='',
    object_type='',
    object_id='',
    object_label='',
    detail='',
    request=None,
    reason='',
    before_data=None,
    after_data=None,
    tax_scopes=None,
    write_tax_audit=True,
):
    """Write one tenant activity log row. Never raises to callers."""
    if tenant is None:
        return None
    row = None
    try:
        from .models import TenantActivityLog
        ip = ''
        if request is not None:
            from .security_utils import client_ip
            ip = (client_ip(request) or '')[:64]
        username = ''
        if user is not None and getattr(user, 'is_authenticated', False):
            username = (getattr(user, 'username', '') or '')[:150]
        elif user is not None:
            username = str(user)[:150]

        action_label = ACTION_LABELS.get(action, action)
        if not summary:
            summary = action_label
            if object_label:
                summary = f'{action_label}: {object_label}'

        detail_text = detail or ''
        if reason:
            detail_text = (f'เหตุผล: {reason}\n{detail_text}').strip()

        row = TenantActivityLog.objects.create(
            tenant=tenant,
            user=user if getattr(user, 'pk', None) else None,
            username=username,
            category=category,
            action=action,
            summary=summary[:500],
            object_type=(object_type or '')[:80],
            object_id=str(object_id or '')[:80],
            object_label=(object_label or '')[:255],
            detail=(detail_text or '')[:2000],
            ip_address=ip,
        )
    except Exception:
        logger.exception('Failed to write tenant activity log (%s)', action)

    if write_tax_audit and action in TAX_AUDIT_ACTION_MAP:
        try:
            from .audit_trail import record_tax_audit
            tax_action, default_type = TAX_AUDIT_ACTION_MAP[action]
            record_tax_audit(
                tenant=tenant,
                user=user,
                action=tax_action,
                object_type=object_type or default_type,
                object_id=object_id,
                object_label=object_label,
                summary=summary,
                reason=reason,
                before_data=before_data,
                after_data=after_data,
                scopes=tax_scopes,
                request=request,
            )
        except Exception:
            logger.exception('Failed to mirror tax audit for %s', action)

    return row


def log_document_tax_audit(
    *,
    tenant,
    user=None,
    action: str,
    obj,
    object_type: str,
    object_label: str = '',
    before_data=None,
    after_data=None,
    request=None,
    reason: str = '',
    summary: str = '',
    tax_scopes=None,
):
    """Convenience wrapper: TenantActivityLog + TaxAuditTrail for tax/GL documents."""
    label = object_label or str(
        getattr(obj, 'inv_no', None)
        or getattr(obj, 'pur_no', None)
        or getattr(obj, 'rec_no', None)
        or getattr(obj, 'certificate_no', None)
        or getattr(obj, 'note_no', None)
        or getattr(obj, 'entry_no', None)
        or getattr(obj, 'bill_no', None)
        or getattr(obj, 'pk', '')
        or ''
    )
    return log_activity(
        tenant=tenant,
        user=user,
        category=CAT_DOCUMENT,
        action=action,
        object_type=object_type,
        object_id=str(getattr(obj, 'pk', '') or ''),
        object_label=label,
        summary=summary or '',
        reason=reason,
        before_data=before_data,
        after_data=after_data,
        request=request,
        tax_scopes=tax_scopes,
        write_tax_audit=True,
    )
