"""Revenue Department (ประกาศ 89 / คำสั่ง ท.378/2543) document locks and print control.

Virtual journals stay optional (CompanySetting.virtual_journal_enabled).
A document is locked only after its journal is posted to the real general ledger.
"""

from __future__ import annotations

from decimal import Decimal

from django.contrib.auth.hashers import check_password, make_password
from django.utils import timezone

GL_LOCK_MESSAGE = (
    'รายการนี้โอนเข้าบัญชีแยกประเภทแล้ว ตามประกาศกรมสรรพากรฉบับที่ 89 '
    'ห้ามแก้ไขหรือลบโดยตรง ถ้าจะแก้ให้บันทึกรายการปรับปรุง '
    'หรือออกใบลดหนี้/ใบเพิ่มหนี้'
)

EDITOR_SESSION_KEY = 'rd_editor_unlocked_uid'


def document_gl_locked(obj) -> bool:
    """True when the source document already sits on the real GL."""
    journal = getattr(obj, 'journal', None)
    if journal is None:
        return False
    return bool(getattr(journal, 'is_posted', False))


def _tenant_editor_password_hash(tenant) -> str:
    if tenant is None:
        return ''
    from .models import UserProfile
    profile = (
        UserProfile.objects
        .filter(tenant=tenant, role='tenant_admin')
        .exclude(editor_password='')
        .order_by('id')
        .first()
    )
    if profile is None:
        profile = (
            UserProfile.objects
            .filter(tenant=tenant)
            .exclude(editor_password='')
            .order_by('id')
            .first()
        )
    return (profile.editor_password or '') if profile else ''


def editor_password_is_set(user, tenant) -> bool:
    if user is None or not getattr(user, 'is_authenticated', False) or tenant is None:
        return False
    return bool(_tenant_editor_password_hash(tenant).strip())


def editor_session_ok(request) -> bool:
    user = getattr(request, 'user', None)
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    if not editor_password_is_set(user, getattr(request, 'tenant', None)):
        return False
    return request.session.get(EDITOR_SESSION_KEY) == user.pk


def set_editor_password(user, tenant, raw_password: str) -> None:
    from .models import UserProfile
    profile = UserProfile.objects.filter(user=user, tenant=tenant).first()
    if profile is None:
        raise ValueError('ไม่พบโปรไฟล์ผู้ใช้ในกิจการนี้')
    hashed = make_password(raw_password)
    UserProfile.objects.filter(tenant=tenant).update(editor_password=hashed)


def unlock_editor_session(request, raw_password: str) -> bool:
    user = request.user
    tenant = getattr(request, 'tenant', None)
    stored = _tenant_editor_password_hash(tenant)
    if not stored or not check_password(raw_password or '', stored):
        return False
    request.session[EDITOR_SESSION_KEY] = user.pk
    return True


def editor_gate_message(request) -> str:
    if not editor_password_is_set(request.user, getattr(request, 'tenant', None)):
        return (
            'ต้องตั้งรหัสผ่านผู้แก้ไขแยกจากรหัสเข้าสู่ระบบก่อนบันทึกรายการภาษีหรือบัญชี '
            '(เมนูรหัสผ่านผู้แก้ไข)'
        )
    return 'กรุณายืนยันรหัสผ่านผู้แก้ไขก่อนบันทึกหรือแก้ไขรายการภาษีและบัญชี'


def require_editor_for_post(request):
    """Return an error message when a tax/GL POST is not unlocked. None if allowed."""
    if request.method != 'POST':
        return None
    if getattr(request.user, 'is_superuser', False) and not editor_password_is_set(
        request.user, getattr(request, 'tenant', None)
    ):
        # Superuser still needs a separate editor password on this tenant.
        return editor_gate_message(request)
    if editor_session_ok(request):
        return None
    return editor_gate_message(request)


def mark_tax_original_print(obj, *, count_field: str, at_field: str) -> str:
    """First successful open of the print page is ต้นฉบับ. Later opens are สำเนา."""
    count = int(getattr(obj, count_field) or 0)
    if count <= 0:
        setattr(obj, count_field, 1)
        setattr(obj, at_field, timezone.now())
        obj.save(update_fields=[count_field, at_field])
        return 'ต้นฉบับ'
    setattr(obj, count_field, count + 1)
    obj.save(update_fields=[count_field])
    return 'สำเนา'


def _amount_from_snapshot(data) -> Decimal | None:
    if not isinstance(data, dict):
        return None
    for key in ('total', 'amount', 'withheld_amount'):
        if data.get(key) not in (None, ''):
            try:
                return Decimal(str(data[key]))
            except Exception:
                return None
    return None


def _item_count(data) -> int | None:
    if not isinstance(data, dict):
        return None
    items = data.get('items')
    if isinstance(items, list):
        return len(items)
    lines = data.get('lines')
    if isinstance(lines, list):
        return len(lines)
    return None


def audit_change_facts(entry) -> dict:
    before = entry.before_data if isinstance(entry.before_data, dict) else None
    after = entry.after_data if isinstance(entry.after_data, dict) else None
    src = after or before or {}
    doc_no = ''
    for key in ('inv_no', 'pur_no', 'rec_no', 'note_no', 'entry_no', 'certificate_no', 'bill_no'):
        if src.get(key):
            doc_no = str(src[key])
            break
    if not doc_no:
        doc_no = entry.object_label or ''
    before_amt = _amount_from_snapshot(before)
    after_amt = _amount_from_snapshot(after)
    delta = None
    if before_amt is not None and after_amt is not None:
        delta = (after_amt - before_amt).quantize(Decimal('0.01'))
    elif after_amt is not None:
        delta = after_amt
    count = _item_count(after)
    if count is None:
        count = _item_count(before)
    return {
        'doc_no': doc_no,
        'item_count': count,
        'before_amount': before_amt,
        'after_amount': after_amt,
        'amount_changed': delta,
    }


def staff_access_summary(tenant, user) -> dict:
    """Counts of staff who can read, record, or edit — shown on every working screen."""
    from .models import UserFeaturePermission, UserProfile

    empty = {
        'read_count': 0,
        'record_count': 0,
        'edit_count': 0,
        'current_level': '',
    }
    if tenant is None:
        return empty
    admin_ids = set(
        UserProfile.objects.filter(tenant=tenant, role='tenant_admin').values_list('user_id', flat=True)
    )
    rows = UserFeaturePermission.objects.filter(tenant=tenant).values(
        'user_id', 'can_view', 'can_create', 'can_update',
    )
    read_ids, record_ids, edit_ids = set(admin_ids), set(admin_ids), set(admin_ids)
    for row in rows:
        uid = row['user_id']
        if row['can_view']:
            read_ids.add(uid)
        if row['can_create']:
            record_ids.add(uid)
        if row['can_update']:
            edit_ids.add(uid)
    level = ''
    if user is not None and getattr(user, 'is_authenticated', False):
        if getattr(user, 'is_superuser', False) or user.pk in admin_ids:
            level = 'ผู้ดูแล — บันทึก อ่าน และแก้ไข'
        elif user.pk in edit_ids:
            level = 'แก้ไขข้อมูล'
        elif user.pk in record_ids:
            level = 'บันทึกข้อมูล'
        elif user.pk in read_ids:
            level = 'อ่านข้อมูล'
        else:
            level = 'ไม่มีสิทธิ์รายการ'
    return {
        'read_count': len(read_ids),
        'record_count': len(record_ids),
        'edit_count': len(edit_ids),
        'current_level': level,
    }
