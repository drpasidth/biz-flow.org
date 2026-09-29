"""
e-Tax Invoice / e-Receipt foundation (offline stub).

Builds a structured payload + XML from Invoice / Receipt for review and
download. This is NOT a live Revenue Department / ETDA submission client —
no API credentials, no digital signature, no PDF/A-3 embedding yet.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from xml.etree.ElementTree import Element, SubElement, tostring

from django.db import transaction
from django.utils import timezone

from .tax_compliance import digits_only, normalize_branch_code, party_branch_code


# Stub namespace — not the production RD/ETDA schema.
ETAX_NS = 'urn:biz-flow:etax-stub:v1'

DOC_TYPE_INVOICE = 'T01'
DOC_TYPE_RECEIPT = 'T03'


def _money(value) -> str:
    return f'{Decimal(str(value or 0)).quantize(Decimal("0.01"))}'


def _company_payload(company) -> dict:
    return {
        'name': (getattr(company, 'company_name', None) or '').strip(),
        'tax_id': digits_only(getattr(company, 'tax_id', '') or ''),
        'branch_code': normalize_branch_code(
            getattr(company, 'branch_code', '') or '', default='00000',
        ),
        'address': (getattr(company, 'address', None) or '').strip(),
        'phone': (getattr(company, 'phone', None) or '').strip(),
        'email': (getattr(company, 'email', None) or '').strip(),
        'is_vat_registered': bool(getattr(company, 'is_vat_registered', False)),
    }


def _buyer_payload(customer) -> dict:
    if not customer:
        return {
            'name': '', 'tax_id': '', 'branch_code': '00000', 'address': '',
        }
    return {
        'name': (customer.name or '').strip(),
        'tax_id': digits_only(customer.tax_id or ''),
        'branch_code': party_branch_code(customer),
        'address': (getattr(customer, 'address', None) or '').strip(),
    }


def build_invoice_payload(invoice, company) -> dict:
    taxable = (
        Decimal(str(invoice.subtotal or 0)) - Decimal(str(invoice.discount or 0))
    ).quantize(Decimal('0.01'))
    lines = []
    for idx, item in enumerate(invoice.items.all(), start=1):
        lines.append({
            'line_no': idx,
            'description': (item.description or '').strip(),
            'unit': (item.unit or '').strip(),
            'qty': _money(item.qty),
            'unit_price': _money(item.price),
            'amount': _money(item.amount),
        })
    return {
        'schema': 'biz-flow-etax-stub-v1',
        'doc_type_code': DOC_TYPE_INVOICE,
        'doc_type_name': 'Tax Invoice / ใบกำกับภาษี',
        'document_no': invoice.inv_no,
        'issue_date': invoice.idate.isoformat() if invoice.idate else '',
        'seller': _company_payload(company),
        'buyer': _buyer_payload(invoice.customer),
        'currency': 'THB',
        'amounts': {
            'subtotal': _money(invoice.subtotal),
            'discount': _money(invoice.discount),
            'taxable': _money(taxable),
            'vat': _money(invoice.vat),
            'total': _money(invoice.total),
            'withholding_tax': _money(invoice.withholding_tax),
        },
        'lines': lines,
        'note': (invoice.note or '')[:500],
        'warnings': _validate_payload_parties(_company_payload(company), _buyer_payload(invoice.customer)),
    }


def build_receipt_payload(receipt, company) -> dict:
    customer = receipt.customer
    if not customer and receipt.invoice_id:
        customer = receipt.invoice.customer
    lines = []
    allocations = list(receipt.allocations.select_related('invoice').all())
    if allocations:
        for idx, row in enumerate(allocations, start=1):
            lines.append({
                'line_no': idx,
                'description': f'ชำระตามใบกำกับ {row.invoice.inv_no}',
                'unit': '',
                'qty': '1.00',
                'unit_price': _money(row.amount),
                'amount': _money(row.amount),
            })
    else:
        lines.append({
            'line_no': 1,
            'description': (receipt.note or 'รับชำระเงิน').strip() or 'รับชำระเงิน',
            'unit': '',
            'qty': '1.00',
            'unit_price': _money(receipt.amount),
            'amount': _money(receipt.amount),
        })
    seller = _company_payload(company)
    buyer = _buyer_payload(customer)
    return {
        'schema': 'biz-flow-etax-stub-v1',
        'doc_type_code': DOC_TYPE_RECEIPT,
        'doc_type_name': 'Receipt / ใบเสร็จรับเงิน',
        'document_no': receipt.rec_no,
        'issue_date': receipt.rdate.isoformat() if receipt.rdate else '',
        'seller': seller,
        'buyer': buyer,
        'currency': 'THB',
        'amounts': {
            'subtotal': _money(receipt.amount),
            'discount': '0.00',
            'taxable': _money(receipt.amount),
            'vat': '0.00',
            'total': _money(receipt.amount),
            'withholding_tax': _money(receipt.withholding_tax),
        },
        'lines': lines,
        'related_invoice': receipt.invoice.inv_no if receipt.invoice_id else '',
        'payment_method': receipt.method or '',
        'note': (receipt.note or '')[:500],
        'warnings': _validate_payload_parties(seller, buyer),
    }


def _validate_payload_parties(seller: dict, buyer: dict) -> list:
    warnings = []
    if len(seller.get('tax_id') or '') != 13:
        warnings.append('เลขผู้เสียภาษีผู้ขายควรเป็น 13 หลัก')
    if not seller.get('name'):
        warnings.append('ยังไม่ได้ตั้งชื่อบริษัทผู้ขาย')
    if len(buyer.get('tax_id') or '') not in (0, 13):
        warnings.append('เลขผู้เสียภาษีผู้ซื้อควรเป็น 13 หลัก (หรือว่าง)')
    return warnings


def render_etax_xml_stub(payload: dict) -> str:
    """Render offline stub XML (not production RD schema)."""
    root = Element('ETaxDocument')
    root.set('xmlns', ETAX_NS)
    root.set('schema', payload.get('schema') or 'biz-flow-etax-stub-v1')
    root.set('stub', 'true')
    comment = SubElement(root, 'GenerationNote')
    comment.text = (
        'Offline stub for Biz-Flow e-Tax Invoice / e-Receipt foundation. '
        'Not a Revenue Department / ETDA production submission file.'
    )

    header = SubElement(root, 'Header')
    SubElement(header, 'DocTypeCode').text = payload.get('doc_type_code') or ''
    SubElement(header, 'DocTypeName').text = payload.get('doc_type_name') or ''
    SubElement(header, 'DocumentNo').text = payload.get('document_no') or ''
    SubElement(header, 'IssueDate').text = payload.get('issue_date') or ''
    SubElement(header, 'Currency').text = payload.get('currency') or 'THB'

    for role, key in (('Seller', 'seller'), ('Buyer', 'buyer')):
        party = payload.get(key) or {}
        node = SubElement(root, role)
        SubElement(node, 'Name').text = party.get('name') or ''
        SubElement(node, 'TaxId').text = party.get('tax_id') or ''
        SubElement(node, 'BranchCode').text = party.get('branch_code') or '00000'
        SubElement(node, 'Address').text = party.get('address') or ''

    amounts = payload.get('amounts') or {}
    amt = SubElement(root, 'Amounts')
    SubElement(amt, 'Subtotal').text = str(amounts.get('subtotal') or '0.00')
    SubElement(amt, 'Discount').text = str(amounts.get('discount') or '0.00')
    SubElement(amt, 'Taxable').text = str(amounts.get('taxable') or '0.00')
    SubElement(amt, 'VAT').text = str(amounts.get('vat') or '0.00')
    SubElement(amt, 'Total').text = str(amounts.get('total') or '0.00')
    SubElement(amt, 'WithholdingTax').text = str(amounts.get('withholding_tax') or '0.00')

    lines_el = SubElement(root, 'Lines')
    for line in payload.get('lines') or []:
        line_el = SubElement(lines_el, 'Line')
        SubElement(line_el, 'LineNo').text = str(line.get('line_no') or '')
        SubElement(line_el, 'Description').text = line.get('description') or ''
        SubElement(line_el, 'Unit').text = line.get('unit') or ''
        SubElement(line_el, 'Qty').text = str(line.get('qty') or '0')
        SubElement(line_el, 'UnitPrice').text = str(line.get('unit_price') or '0')
        SubElement(line_el, 'Amount').text = str(line.get('amount') or '0')

    if payload.get('warnings'):
        warn = SubElement(root, 'Warnings')
        for w in payload['warnings']:
            SubElement(warn, 'Warning').text = w

    xml_bytes = tostring(root, encoding='utf-8', xml_declaration=True)
    return xml_bytes.decode('utf-8')


def xml_sha256(xml_text: str) -> str:
    return hashlib.sha256((xml_text or '').encode('utf-8')).hexdigest()


def get_company_for_tenant(tenant):
    from .models import CompanySetting
    return (
        CompanySetting.objects.filter(tenant=tenant).first()
        or CompanySetting.objects.filter(tenant__isnull=True).first()
    )


@transaction.atomic
def generate_etax_from_invoice(tenant, invoice, *, user=None):
    from .models import ETaxDocument
    if invoice.status == 'voided':
        raise ValueError('ไม่สามารถสร้าง e-Tax จากใบกำกับที่ถูกยกเลิก')
    company = get_company_for_tenant(tenant)
    if not company:
        raise ValueError('ยังไม่ได้ตั้งค่าบริษัท')
    payload = build_invoice_payload(invoice, company)
    xml_text = render_etax_xml_stub(payload)
    digest = xml_sha256(xml_text)
    doc, _created = ETaxDocument.objects.update_or_create(
        tenant=tenant,
        invoice=invoice,
        defaults={
            'source_type': 'invoice',
            'receipt': None,
            'doc_type_code': DOC_TYPE_INVOICE,
            'document_no': invoice.inv_no,
            'issue_date': invoice.idate or date.today(),
            'status': 'generated',
            'payload_json': payload,
            'xml_content': xml_text,
            'xml_sha256': digest,
            'error_message': '',
            'generated_at': timezone.now(),
            'generated_by': user if getattr(user, 'is_authenticated', False) else None,
            'pdf_content': None,
            'pdf_sha256': '',
            'pdf_signed': False,
            'signed_at': None,
            'signature_subject': '',
        },
    )
    from .etax_pdf import attach_pdf_to_etax_document
    doc, _pdf = attach_pdf_to_etax_document(doc, company, sign=True)
    return doc


@transaction.atomic
def generate_etax_from_receipt(tenant, receipt, *, user=None):
    from .models import ETaxDocument
    company = get_company_for_tenant(tenant)
    if not company:
        raise ValueError('ยังไม่ได้ตั้งค่าบริษัท')
    payload = build_receipt_payload(receipt, company)
    xml_text = render_etax_xml_stub(payload)
    digest = xml_sha256(xml_text)
    doc, _created = ETaxDocument.objects.update_or_create(
        tenant=tenant,
        receipt=receipt,
        defaults={
            'source_type': 'receipt',
            'invoice': None,
            'doc_type_code': DOC_TYPE_RECEIPT,
            'document_no': receipt.rec_no,
            'issue_date': receipt.rdate or date.today(),
            'status': 'generated',
            'payload_json': payload,
            'xml_content': xml_text,
            'xml_sha256': digest,
            'error_message': '',
            'generated_at': timezone.now(),
            'generated_by': user if getattr(user, 'is_authenticated', False) else None,
            'pdf_content': None,
            'pdf_sha256': '',
            'pdf_signed': False,
            'signed_at': None,
            'signature_subject': '',
        },
    )
    from .etax_pdf import attach_pdf_to_etax_document
    doc, _pdf = attach_pdf_to_etax_document(doc, company, sign=True)
    return doc


def mark_etax_ready(doc):
    if doc.status not in ('generated', 'signed', 'ready', 'submitted_stub'):
        raise ValueError('ต้องสร้าง XML ก่อน')
    if not doc.pdf_content:
        from .etax_pdf import attach_pdf_to_etax_document
        company = get_company_for_tenant(doc.tenant)
        attach_pdf_to_etax_document(doc, company, sign=True)
        doc.refresh_from_db()
    doc.status = 'ready'
    doc.save(update_fields=['status', 'updated_at'])
    return doc


def mark_etax_submitted_stub(doc):
    """Offline mark only — does not call RD/ETDA."""
    if not doc.xml_content:
        raise ValueError('ยังไม่มี XML')
    doc.status = 'submitted_stub'
    doc.note = ((doc.note or '') + '\n[stub] marked submitted offline').strip()
    doc.save(update_fields=['status', 'note', 'updated_at'])
    return doc


def payload_pretty(doc) -> str:
    return json.dumps(doc.payload_json or {}, ensure_ascii=False, indent=2)
