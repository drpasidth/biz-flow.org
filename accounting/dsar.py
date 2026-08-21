"""PDPA data-subject rights (DSAR): export personal data + erase/anonymize.

Tax / accounting documents are retained. Where Invoice/Purchase/WHT/Payroll
still print master name/tax_id via FK, those identity fields stay on the master
and only contact / banking / marketing fields are cleared.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import (
    ConsentRecord,
    Customer,
    EcommerceContactMessage,
    Employee,
    Invoice,
    OnlineOrder,
    PayrollRecord,
    Purchase,
    Quotation,
    Receipt,
    Supplier,
)

ANON_PREFIX = '[PDPA-ANON-'


def _digits(value: str) -> str:
    return re.sub(r'\D', '', value or '')


def _model_to_dict(obj, fields: list[str]) -> dict[str, Any]:
    data = {}
    for name in fields:
        val = getattr(obj, name, None)
        if hasattr(val, 'isoformat'):
            val = val.isoformat()
        elif isinstance(val, Decimal):
            val = str(val)
        elif val is None:
            val = ''
        data[name] = val
    return data


def _customer_tax_links(tenant, customer: Customer) -> dict[str, int]:
    return {
        'invoices': Invoice.objects.filter(tenant=tenant, customer=customer).count(),
        'receipts': Receipt.objects.filter(tenant=tenant, customer=customer).count(),
        'quotations': Quotation.objects.filter(tenant=tenant, customer=customer).count(),
    }


def _supplier_tax_links(tenant, supplier: Supplier) -> dict[str, int]:
    return {
        'purchases': Purchase.objects.filter(tenant=tenant, supplier=supplier).count(),
    }


def _employee_tax_links(tenant, employee: Employee) -> dict[str, int]:
    return {
        'payroll_records': PayrollRecord.objects.filter(tenant=tenant, employee=employee).count(),
        'invoices_as_salesperson': Invoice.objects.filter(tenant=tenant, salesperson=employee).count(),
    }


def _has_any_links(counts: dict[str, int]) -> bool:
    return any(int(v or 0) > 0 for v in counts.values())


def search_subjects(tenant, query: str) -> list[dict]:
    """Find customer/supplier/employee/online-order/contact matches for a query."""
    q = (query or '').strip()
    if len(q) < 2:
        return []
    dig = _digits(q)
    results: list[dict] = []

    cust_q = Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q) | Q(code__icontains=q)
    if dig:
        cust_q |= Q(tax_id__icontains=dig) | Q(tax_id__icontains=q)
    for c in Customer.objects.filter(tenant=tenant).filter(cust_q).order_by('name')[:40]:
        links = _customer_tax_links(tenant, c)
        results.append({
            'kind': 'customer',
            'id': c.id,
            'label': f'{c.code} — {c.name}',
            'email': c.email,
            'phone': c.phone,
            'tax_id': c.tax_id,
            'erased': bool(getattr(c, 'pdpa_erased_at', None)),
            'tax_retained': _has_any_links(links),
            'tax_links': links,
        })

    for s in Supplier.objects.filter(tenant=tenant).filter(cust_q).order_by('name')[:40]:
        links = _supplier_tax_links(tenant, s)
        results.append({
            'kind': 'supplier',
            'id': s.id,
            'label': f'{s.code} — {s.name}',
            'email': s.email,
            'phone': s.phone,
            'tax_id': s.tax_id,
            'erased': bool(getattr(s, 'pdpa_erased_at', None)),
            'tax_retained': _has_any_links(links),
            'tax_links': links,
        })

    emp_q = Q(name__icontains=q) | Q(phone__icontains=q) | Q(emp_no__icontains=q)
    if dig:
        emp_q |= Q(tax_id__icontains=dig) | Q(tax_id__icontains=q)
    for e in Employee.objects.filter(tenant=tenant).filter(emp_q).order_by('emp_no')[:40]:
        links = _employee_tax_links(tenant, e)
        results.append({
            'kind': 'employee',
            'id': e.id,
            'label': f'{e.emp_no} — {e.name}',
            'email': '',
            'phone': e.phone,
            'tax_id': e.tax_id,
            'erased': bool(getattr(e, 'pdpa_erased_at', None)),
            'tax_retained': _has_any_links(links),
            'tax_links': links,
        })

    ord_q = (
        Q(customer_name__icontains=q)
        | Q(customer_email__icontains=q)
        | Q(customer_phone__icontains=q)
        | Q(order_no__icontains=q)
    )
    if dig:
        ord_q |= Q(customer_tax_id__icontains=dig)
    for o in OnlineOrder.objects.filter(tenant=tenant).filter(ord_q).order_by('-id')[:40]:
        results.append({
            'kind': 'online_order',
            'id': o.id,
            'label': f'{o.order_no} — {o.customer_name or o.customer_email}',
            'email': o.customer_email,
            'phone': o.customer_phone,
            'tax_id': o.customer_tax_id,
            'erased': (o.customer_name or '').startswith(ANON_PREFIX),
            'tax_retained': bool(o.approved_invoice_id),
            'tax_links': {'approved_invoice': 1 if o.approved_invoice_id else 0},
        })

    msg_q = Q(name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q) | Q(message__icontains=q)
    for m in EcommerceContactMessage.objects.filter(tenant=tenant).filter(msg_q).order_by('-id')[:40]:
        results.append({
            'kind': 'ecommerce_contact',
            'id': m.id,
            'label': f'ข้อความติดต่อ — {m.name or m.email}',
            'email': m.email,
            'phone': m.phone,
            'tax_id': '',
            'erased': False,
            'tax_retained': False,
            'tax_links': {},
        })

    return results


CONTACT_FIELDS_CUSTOMER = [
    'code', 'name', 'tax_id', 'branch_code', 'address', 'contact_name',
    'phone', 'email', 'line_id', 'bank_name', 'bank_account_name',
    'bank_account_number', 'bank_account_type', 'credit_days',
]
CONTACT_FIELDS_SUPPLIER = CONTACT_FIELDS_CUSTOMER
CONTACT_FIELDS_EMPLOYEE = [
    'emp_no', 'name', 'position', 'department', 'employment_type', 'salary',
    'tax_id', 'bank_name', 'bank_account', 'start_date', 'is_active', 'address',
    'phone', 'commute_type', 'vehicle_brand', 'vehicle_age', 'fuel_type',
    'commute_distance_km', 'annual_allowance', 'deduct_social_security',
]


def build_export_package(tenant, kind: str, object_id: int) -> dict:
    """Build a JSON-serializable personal-data package for one subject."""
    now = timezone.now().isoformat()
    base = {
        'exported_at': now,
        'tenant_id': tenant.id,
        'tenant_slug': tenant.slug,
        'kind': kind,
        'object_id': object_id,
        'notice': (
            'แพ็กเกจนี้จัดทำตามสิทธิเข้าถึงข้อมูล (PDPA) — '
            'เอกสารภาษี/บัญชีที่เกี่ยวข้องยังคงเก็บในระบบตามหน้าที่ตามกฎหมาย'
        ),
    }

    if kind == 'customer':
        obj = Customer.objects.get(tenant=tenant, pk=object_id)
        links = _customer_tax_links(tenant, obj)
        inv_nos = list(
            Invoice.objects.filter(tenant=tenant, customer=obj)
            .order_by('-idate')
            .values_list('inv_no', flat=True)[:100]
        )
        base.update({
            'subject': _model_to_dict(obj, CONTACT_FIELDS_CUSTOMER),
            'tax_document_counts': links,
            'invoice_numbers_sample': inv_nos,
            'consent_records': list(
                ConsentRecord.objects.filter(tenant=tenant)
                .filter(Q(subject_email__iexact=obj.email) | Q(subject_phone=obj.phone))
                .exclude(subject_email='', subject_phone='')
                .order_by('-created_at')
                .values(
                    'purpose', 'granted', 'privacy_version', 'terms_version',
                    'evidence', 'created_at', 'ip_address',
                )[:50]
            ),
        })
        return base

    if kind == 'supplier':
        obj = Supplier.objects.get(tenant=tenant, pk=object_id)
        links = _supplier_tax_links(tenant, obj)
        po_nos = list(
            Purchase.objects.filter(tenant=tenant, supplier=obj)
            .order_by('-pdate')
            .values_list('pur_no', flat=True)[:100]
        )
        base.update({
            'subject': _model_to_dict(obj, CONTACT_FIELDS_SUPPLIER),
            'tax_document_counts': links,
            'purchase_numbers_sample': po_nos,
        })
        return base

    if kind == 'employee':
        obj = Employee.objects.get(tenant=tenant, pk=object_id)
        links = _employee_tax_links(tenant, obj)
        base.update({
            'subject': _model_to_dict(obj, CONTACT_FIELDS_EMPLOYEE),
            'tax_document_counts': links,
            'payroll_period_count': links.get('payroll_records', 0),
        })
        return base

    if kind == 'online_order':
        obj = OnlineOrder.objects.get(tenant=tenant, pk=object_id)
        items = list(obj.items.values(
            'product_code', 'product_name', 'qty', 'unit_price', 'amount',
        ))
        base.update({
            'subject': {
                'order_no': obj.order_no,
                'customer_name': obj.customer_name,
                'customer_email': obj.customer_email,
                'customer_tax_id': obj.customer_tax_id,
                'customer_phone': obj.customer_phone,
                'customer_address': obj.customer_address,
                'note': obj.note,
                'status': obj.status,
                'total': str(obj.total),
                'created_at': obj.created_at.isoformat() if obj.created_at else '',
                'approved_invoice_id': obj.approved_invoice_id,
            },
            'items': items,
            'tax_retained': bool(obj.approved_invoice_id),
        })
        return base

    if kind == 'ecommerce_contact':
        obj = EcommerceContactMessage.objects.get(tenant=tenant, pk=object_id)
        base.update({
            'subject': {
                'name': obj.name,
                'email': obj.email,
                'phone': obj.phone,
                'subject': getattr(obj, 'subject', ''),
                'message': obj.message,
                'created_at': obj.created_at.isoformat() if getattr(obj, 'created_at', None) else '',
            },
            'tax_retained': False,
        })
        return base

    raise ValueError('ชนิดข้อมูลไม่รองรับ')


def export_package_json(tenant, kind: str, object_id: int) -> bytes:
    payload = build_export_package(tenant, kind, object_id)
    return json.dumps(payload, ensure_ascii=False, indent=2, default=str).encode('utf-8')


def _clear_contact_channel_fields(obj, *, bank=True):
    obj.phone = ''
    if hasattr(obj, 'email'):
        obj.email = ''
    if hasattr(obj, 'line_id'):
        obj.line_id = ''
    if hasattr(obj, 'contact_name'):
        obj.contact_name = ''
    if hasattr(obj, 'address'):
        # Keep address when tax-retained; caller may clear separately
        pass
    if bank:
        if hasattr(obj, 'bank_name'):
            obj.bank_name = ''
        if hasattr(obj, 'bank_account_name'):
            obj.bank_account_name = ''
        if hasattr(obj, 'bank_account_number'):
            obj.bank_account_number = ''
        if hasattr(obj, 'bank_account_type'):
            obj.bank_account_type = ''
        if hasattr(obj, 'bank_account'):
            obj.bank_account = ''


@transaction.atomic
def erase_subject(tenant, kind: str, object_id: int) -> dict:
    """Erase or anonymize personal data. Returns summary of what was done."""
    now = timezone.now()
    summary = {
        'kind': kind,
        'object_id': object_id,
        'mode': '',
        'kept_for_tax': False,
        'message': '',
    }

    if kind == 'customer':
        obj = Customer.objects.select_for_update().get(tenant=tenant, pk=object_id)
        links = _customer_tax_links(tenant, obj)
        keep_tax = _has_any_links(links)
        _clear_contact_channel_fields(obj, bank=True)
        if keep_tax:
            # Identity retained so tax invoices still reprint correctly.
            obj.pdpa_erased_at = now
            obj.pdpa_retained_for_tax = True
            obj.save()
            summary.update({
                'mode': 'contact_cleared_tax_identity_retained',
                'kept_for_tax': True,
                'message': (
                    'ลบช่องทางติดต่อ/บัญชีธนาคารแล้ว — '
                    'คงชื่อและเลขผู้เสียภาษีไว้เพราะมีเอกสารภาษี/ขายที่ต้องเก็บ'
                ),
                'tax_links': links,
            })
        else:
            obj.name = f'{ANON_PREFIX}{obj.id}]'
            obj.tax_id = ''
            obj.address = ''
            obj.contact_name = ''
            obj.pdpa_erased_at = now
            obj.pdpa_retained_for_tax = False
            obj.save()
            summary.update({
                'mode': 'fully_anonymized',
                'kept_for_tax': False,
                'message': 'ลบ/ปกปิดข้อมูลส่วนบุคคลครบแล้ว (ไม่มีเอกสารภาษีผูกอยู่)',
            })
        return summary

    if kind == 'supplier':
        obj = Supplier.objects.select_for_update().get(tenant=tenant, pk=object_id)
        links = _supplier_tax_links(tenant, obj)
        keep_tax = _has_any_links(links)
        _clear_contact_channel_fields(obj, bank=True)
        if keep_tax:
            obj.pdpa_erased_at = now
            obj.pdpa_retained_for_tax = True
            obj.save()
            summary.update({
                'mode': 'contact_cleared_tax_identity_retained',
                'kept_for_tax': True,
                'message': (
                    'ลบช่องทางติดต่อ/บัญชีธนาคารแล้ว — '
                    'คงชื่อและเลขผู้เสียภาษีไว้เพราะมีเอกสารซื้อ/ภาษีที่ต้องเก็บ'
                ),
                'tax_links': links,
            })
        else:
            obj.name = f'{ANON_PREFIX}{obj.id}]'
            obj.tax_id = ''
            obj.address = ''
            obj.pdpa_erased_at = now
            obj.pdpa_retained_for_tax = False
            obj.save()
            summary.update({
                'mode': 'fully_anonymized',
                'kept_for_tax': False,
                'message': 'ลบ/ปกปิดข้อมูลส่วนบุคคลครบแล้ว (ไม่มีเอกสารภาษีผูกอยู่)',
            })
        return summary

    if kind == 'employee':
        obj = Employee.objects.select_for_update().get(tenant=tenant, pk=object_id)
        links = _employee_tax_links(tenant, obj)
        keep_tax = _has_any_links(links)
        obj.phone = ''
        obj.address = ''
        obj.bank_name = ''
        obj.bank_account = ''
        obj.vehicle_brand = ''
        obj.commute_type = ''
        obj.fuel_type = ''
        obj.vehicle_age = None
        obj.commute_distance_km = None
        if keep_tax:
            obj.is_active = False
            obj.pdpa_erased_at = now
            obj.pdpa_retained_for_tax = True
            obj.save()
            summary.update({
                'mode': 'contact_cleared_tax_identity_retained',
                'kept_for_tax': True,
                'message': (
                    'ลบที่อยู่/โทร/บัญชีธนาคารแล้ว และปิดสถานะใช้งาน — '
                    'คงชื่อและเลขผู้เสียภาษีไว้เพราะมีเงินเดือน/เอกสารภาษีที่ต้องเก็บ'
                ),
                'tax_links': links,
            })
        else:
            obj.name = f'{ANON_PREFIX}{obj.id}]'
            obj.tax_id = ''
            obj.is_active = False
            obj.pdpa_erased_at = now
            obj.pdpa_retained_for_tax = False
            obj.save()
            summary.update({
                'mode': 'fully_anonymized',
                'kept_for_tax': False,
                'message': 'ลบ/ปกปิดข้อมูลพนักงานครบแล้ว (ไม่มีเงินเดือน/เอกสารภาษีผูกอยู่)',
            })
        return summary

    if kind == 'online_order':
        obj = OnlineOrder.objects.select_for_update().get(tenant=tenant, pk=object_id)
        keep_tax = bool(obj.approved_invoice_id)
        if keep_tax:
            # Invoice holds tax identity via Customer FK; scrub order PII channels.
            obj.customer_email = ''
            obj.customer_phone = ''
            obj.note = ''
            if obj.payment_slip:
                try:
                    obj.payment_slip.delete(save=False)
                except Exception:
                    pass
                obj.payment_slip = None
            obj.save()
            summary.update({
                'mode': 'order_contact_cleared_invoice_retained',
                'kept_for_tax': True,
                'message': 'ลบอีเมล/โทร/สลิปในออเดอร์แล้ว — ใบกำกับที่ออกแล้วยังเก็บตามกฎหมาย',
            })
        else:
            obj.customer_name = f'{ANON_PREFIX}{obj.id}]'
            obj.customer_email = ''
            obj.customer_tax_id = ''
            obj.customer_phone = ''
            obj.customer_address = ''
            obj.note = ''
            if obj.payment_slip:
                try:
                    obj.payment_slip.delete(save=False)
                except Exception:
                    pass
                obj.payment_slip = None
            obj.save()
            summary.update({
                'mode': 'fully_anonymized',
                'kept_for_tax': False,
                'message': 'ปกปิดข้อมูลลูกค้าในคำสั่งซื้อออนไลน์แล้ว',
            })
        return summary

    if kind == 'ecommerce_contact':
        obj = EcommerceContactMessage.objects.select_for_update().get(tenant=tenant, pk=object_id)
        obj.delete()
        summary.update({
            'mode': 'deleted',
            'kept_for_tax': False,
            'message': 'ลบข้อความติดต่อจากร้านค้าออนไลน์แล้ว',
        })
        return summary

    raise ValueError('ชนิดข้อมูลไม่รองรับ')
