"""
e-Tax PDF/A-3 style package: visual PDF + embedded XML (+ optional CMS signature).

Not a full ISO PDF/A-3 validator — packages XML as Associated File / embedded
attachment and signs with tenant PKCS#12 when configured.
"""
from __future__ import annotations

import hashlib
import io
from datetime import datetime

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .etax_cert import ETaxCertError, company_has_etax_cert, load_company_etax_cert
from .exports import _thai_font


def _pdf_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _build_visual_pdf(payload: dict) -> bytes:
    font, font_bold = _thai_font()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=16 * mm, rightMargin=16 * mm,
        topMargin=14 * mm, bottomMargin=14 * mm,
        title=f"{payload.get('doc_type_code')} {payload.get('document_no')}",
        author=(payload.get('seller') or {}).get('name') or 'Biz-Flow',
        subject='e-Tax Invoice / e-Receipt PDF/A-3 package (stub XML embedded)',
    )
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name='ETaxTitle', fontName=font_bold, fontSize=14, alignment=TA_CENTER, spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name='ETaxBody', fontName=font, fontSize=9, leading=12, alignment=TA_LEFT,
    ))
    styles.add(ParagraphStyle(
        name='ETaxSmall', fontName=font, fontSize=8, leading=10, textColor=colors.grey,
    ))
    styles.add(ParagraphStyle(
        name='ETaxRight', fontName=font, fontSize=9, alignment=TA_RIGHT,
    ))

    seller = payload.get('seller') or {}
    buyer = payload.get('buyer') or {}
    amounts = payload.get('amounts') or {}
    story = []
    story.append(Paragraph(
        f"{payload.get('doc_type_name') or 'e-Tax Document'} ({payload.get('doc_type_code')})",
        styles['ETaxTitle'],
    ))
    story.append(Paragraph(
        f"เลขที่ {payload.get('document_no') or '-'} · วันที่ {payload.get('issue_date') or '-'}",
        styles['ETaxBody'],
    ))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"<b>ผู้ขาย</b> {seller.get('name') or '-'} · เลขผู้เสียภาษี {seller.get('tax_id') or '-'} "
        f"สาขา {seller.get('branch_code') or '00000'}<br/>{seller.get('address') or ''}",
        styles['ETaxBody'],
    ))
    story.append(Spacer(1, 4))
    story.append(Paragraph(
        f"<b>ผู้ซื้อ</b> {buyer.get('name') or '-'} · เลขผู้เสียภาษี {buyer.get('tax_id') or '-'} "
        f"สาขา {buyer.get('branch_code') or '00000'}<br/>{buyer.get('address') or ''}",
        styles['ETaxBody'],
    ))
    story.append(Spacer(1, 8))

    header = [
        Paragraph('<b>#</b>', styles['ETaxBody']),
        Paragraph('<b>รายการ</b>', styles['ETaxBody']),
        Paragraph('<b>จำนวน</b>', styles['ETaxRight']),
        Paragraph('<b>ราคา</b>', styles['ETaxRight']),
        Paragraph('<b>รวม</b>', styles['ETaxRight']),
    ]
    rows = [header]
    for line in payload.get('lines') or []:
        rows.append([
            Paragraph(str(line.get('line_no') or ''), styles['ETaxBody']),
            Paragraph(line.get('description') or '', styles['ETaxBody']),
            Paragraph(str(line.get('qty') or ''), styles['ETaxRight']),
            Paragraph(str(line.get('unit_price') or ''), styles['ETaxRight']),
            Paragraph(str(line.get('amount') or ''), styles['ETaxRight']),
        ])
    table = Table(rows, colWidths=[12 * mm, 90 * mm, 25 * mm, 28 * mm, 28 * mm])
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.grey),
        ('BACKGROUND', (0, 0), (-1, 0), colors.Color(0.92, 0.94, 0.97)),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(table)
    story.append(Spacer(1, 8))
    story.append(Paragraph(
        f"มูลค่าก่อนภาษี {amounts.get('taxable') or '0.00'} · "
        f"VAT {amounts.get('vat') or '0.00'} · "
        f"<b>รวม {amounts.get('total') or '0.00'} {payload.get('currency') or 'THB'}</b>",
        styles['ETaxBody'],
    ))
    story.append(Spacer(1, 10))
    story.append(Paragraph(
        'เอกสารนี้เป็นแพ็กเกจ PDF แบบ PDF/A-3 (ฝังไฟล์ XML e-Tax stub) สำหรับตรวจสอบภายใน '
        '— ยังไม่ใช่ไฟล์ส่งกรมสรรพากร/ETDA ฉบับโปรดักชัน',
        styles['ETaxSmall'],
    ))
    if payload.get('warnings'):
        story.append(Paragraph('คำเตือน: ' + ' · '.join(payload['warnings']), styles['ETaxSmall']))

    doc.build(story)
    return buf.getvalue()


def _embed_xml_pdfa3(pdf_bytes: bytes, xml_text: str, filename: str) -> bytes:
    """Embed XML as associated/embedded file (PDF/A-3 style packaging)."""
    xml_bytes = (xml_text or '').encode('utf-8')
    try:
        import fitz  # PyMuPDF
        src = fitz.open(stream=pdf_bytes, filetype='pdf')
        # UF = unicode filename; desc for AF
        src.embfile_add(
            filename,
            xml_bytes,
            desc='e-Tax Invoice/e-Receipt XML (Biz-Flow stub)',
            uf=filename,
        )
        # Metadata hint
        meta = src.metadata or {}
        meta['subject'] = (meta.get('subject') or '') + ' | PDF/A-3 embedded XML'
        src.set_metadata(meta)
        out = src.tobytes(deflate=True, garbage=3)
        src.close()
        return out
    except Exception:
        # Fallback: pypdf attachment (no full AFRelationship)
        from pypdf import PdfReader, PdfWriter
        reader = PdfReader(io.BytesIO(pdf_bytes))
        writer = PdfWriter()
        writer.append(reader)
        writer.add_attachment(filename, xml_bytes)
        out_buf = io.BytesIO()
        writer.write(out_buf)
        return out_buf.getvalue()


def _sign_pdf_cms(pdf_bytes: bytes, company) -> tuple[bytes, str]:
    """CMS signature via endesive when PKCS#12 configured.

    endesive returns only the incremental-update trailer; concatenate onto the
    original PDF bytes (see endesive.pdf.cms.sign docstring).
    """
    key, cert, extra = load_company_etax_cert(company)
    try:
        from endesive.pdf import cms
    except ImportError as exc:
        raise ETaxCertError(
            'ยังไม่ได้ติดตั้งไลบรารี endesive สำหรับลงนาม PDF — ติดต่อผู้ดูแลระบบ'
        ) from exc

    now = datetime.utcnow()
    dct = {
        'aligned': 0,
        'sigflags': 3,
        'sigpage': 0,
        'sigbutton': True,
        'signature': 'Digitally signed (e-Tax)',
        'contact': (getattr(company, 'email', None) or '')[:80],
        'location': (getattr(company, 'company_name', None) or '')[:80],
        'signingdate': now.strftime("D:%Y%m%d%H%M%S+00'00'"),
        'reason': 'e-Tax Invoice / e-Receipt integrity',
    }
    # Recent endesive expects cryptography key/cert objects (not PEM bytes)
    delta = cms.sign(pdf_bytes, dct, key, cert, list(extra or []), 'sha256')
    if not delta:
        raise ETaxCertError('ลงนาม PDF ไม่สำเร็จ (ไม่มีข้อมูลลายเซ็น)')
    signed = pdf_bytes + delta
    if not signed.startswith(b'%PDF'):
        raise ETaxCertError('ผลลัพธ์หลังลงนามไม่ใช่ไฟล์ PDF ที่ถูกต้อง')
    subject = cert.subject.rfc4514_string()[:255]
    return signed, subject


def build_etax_pdf_package(payload: dict, xml_text: str, company=None, *, sign: bool = True) -> dict:
    """
    Returns dict: pdf_bytes, pdf_sha256, signed, signature_subject, warning
    """
    visual = _build_visual_pdf(payload)
    filename = f"etax_{(payload.get('doc_type_code') or 'DOC')}_{(payload.get('document_no') or 'doc')}.xml"
    filename = filename.replace('/', '-').replace('\\', '-')
    packed = _embed_xml_pdfa3(visual, xml_text, filename)

    signed = False
    subject = ''
    warning = ''
    if sign and company_has_etax_cert(company):
        try:
            packed, subject = _sign_pdf_cms(packed, company)
            signed = True
        except ETaxCertError as exc:
            warning = str(exc)
        except Exception as exc:
            warning = f'ลงนามไม่สำเร็จ: {exc}'
    elif sign:
        warning = 'ยังไม่มีใบรับรอง PKCS#12 — สร้าง PDF ฝัง XML แบบยังไม่ลงนาม'

    return {
        'pdf_bytes': packed,
        'pdf_sha256': _pdf_sha256(packed),
        'signed': signed,
        'signature_subject': subject,
        'warning': warning,
    }


def attach_pdf_to_etax_document(doc, company=None, *, sign: bool = True):
    """Generate/update PDF package on an existing ETaxDocument."""
    if not doc.xml_content:
        raise ValueError('ต้องมี XML ก่อนสร้าง PDF')
    payload = doc.payload_json or {}
    result = build_etax_pdf_package(payload, doc.xml_content, company, sign=sign)
    doc.pdf_content = result['pdf_bytes']
    doc.pdf_sha256 = result['pdf_sha256']
    doc.pdf_signed = bool(result['signed'])
    doc.signature_subject = result['signature_subject'] or ''
    doc.signed_at = timezone.now() if result['signed'] else None
    if result['signed']:
        doc.status = 'signed'
    update_fields = [
        'pdf_content', 'pdf_sha256', 'pdf_signed', 'signature_subject',
        'signed_at', 'status', 'updated_at',
    ]
    if result['warning']:
        doc.error_message = result['warning']
        update_fields.append('error_message')
    elif doc.error_message and 'PKCS#12' in (doc.error_message or ''):
        doc.error_message = ''
        update_fields.append('error_message')
    doc.save(update_fields=update_fields)
    return doc, result
