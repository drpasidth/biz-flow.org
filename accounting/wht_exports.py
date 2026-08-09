import calendar
import io
import re
import zipfile
from datetime import date
from decimal import Decimal

from .exports import (
    RD_PREP_DELIMITER,
    RD_PREP_README,
    _format_rd_prep_money,
    export_rd_prep_vat_summary_txt,
    export_rd_prep_vat_txt,
)


RD_PREP_PND3_HEADERS = [
    'ลำดับที่',
    'เลขประจำตัวผู้เสียภาษี',
    'สาขาที่',
    'คำนำหน้าชื่อ',
    'ชื่อ',
    'นามสกุล',
    'วันเดือนปีที่จ่าย',
    'ประเภทเงินได้',
    'อัตราภาษี',
    'จำนวนเงินที่จ่าย',
    'จำนวนเงินที่หัก',
    'เงื่อนไขการหักภาษี',
]

RD_PREP_PND53_HEADERS = list(RD_PREP_PND3_HEADERS)
RD_PREP_PND2_HEADERS = list(RD_PREP_PND3_HEADERS)
RD_PREP_PND54_HEADERS = list(RD_PREP_PND3_HEADERS)

RD_PREP_PND1_HEADERS = [
    'เงินได้ตามมาตรา',
    'ลำดับที่',
    'เลขประจำตัวผู้เสียภาษี',
    'คำนำหน้าชื่อ',
    'ชื่อ',
    'นามสกุล',
    'วันเดือนปีที่จ่าย',
    'จำนวนเงินที่จ่าย',
    'จำนวนเงินภาษีที่หัก',
    'เงื่อนไขการหัก',
]

RD_PREP_PND1K_HEADERS = [
    'ลำดับที่',
    'เลขประจำตัวผู้เสียภาษี',
    'คำนำหน้าชื่อ',
    'ชื่อ',
    'นามสกุล',
    'เดือนที่จ่าย',
    'วันเดือนปีที่จ่าย',
    'จำนวนเงินที่จ่าย',
    'จำนวนเงินภาษีที่หัก',
]

RD_PREP_WHT_README = """คำแนะนำการนำเข้า RD Prep สำหรับภาษีหัก ณ ที่จ่าย
====================================================

ไฟล์ในแพ็กเกจ:
- pnd1_rd_prep.txt    — ใบแนบ ภ.ง.ด.1 (เงินเดือนรายเดือน)
- pnd1k_rd_prep.txt   — ใบแนบ ภ.ง.ด.1ก (สรุปเงินเดือนทั้งปี)
- pnd2_rd_prep.txt    — ใบแนบ ภ.ง.ด.2
- pnd3_rd_prep.txt    — ใบแนบ ภ.ง.ด.3 (บุคคลธรรมดา)
- pnd53_rd_prep.txt   — ใบแนบ ภ.ง.ด.53 (นิติบุคคล)
- pnd54_rd_prep.txt   — ใบแนบ ภ.ง.ด.54 (ผู้ไม่มีถิ่นที่อยู่ในราชอาณาจักร)

การตั้งค่าใน RD Prep:
- ตัวคั่นฟิลด์: |
- เปิดใช้ "บรรทัดแรกเป็นชื่อคอลัมน์"
- สาขาสำนักงานใหญ่: 000000 (6 หลัก)

ก่อนดาวน์โหลด: ตรวจสอบเลขประจำตัวผู้เสียภาษีของผู้ถูกหักในเมนูลูกค้า/คู่ค้า และพนักงาน
"""

INCOME_TYPE_RD_LABELS = {
    '1': 'เงินเดือน ค่าจ้าง',
    '2': 'ค่าธรรมเนียม ค่านายหน้า',
    '3': 'ค่าแห่งลิขสิทธิ์',
    '4': '(ก) ดอกเบี้ย (ข) เงินปันผล',
    '5': 'มาตรา 3 เตรส รางวัล แข่งขัน ชิงโชค',
    '6': 'อื่น ๆ',
    '40_1': 'เงินเดือน ค่าจ้าง',
    '40_2': 'ค่าธรรมเนียม ค่านายหน้า',
    '40_3': 'ค่าแห่งลิขสิทธิ์',
    '40_4a': 'ดอกเบี้ย',
    '40_4b': 'เงินปันผล',
    '40_4': '(ก) ดอกเบี้ย (ข) เงินปันผล',
    '40_5': 'ค่าเช่า',
    '40_6': 'วิชาชีพอิสระ',
    '40_7_8': 'ค่ารับเหมา',
    'other': 'อื่น ๆ',
}

PAYER_CONDITION_RD = {
    'withhold': '1',
    'ongoing': '2',
    'once': '3',
}

INDIVIDUAL_TITLES = [
    'นาย', 'นาง', 'นางสาว', 'นส.', 'ด.ช.', 'ด.ญ.',
    'ดร.', 'ศ.', 'รศ.', 'ผศ.',
]
COMPANY_PREFIXES = [
    'บริษัท', 'ห้างหุ้นส่วนจำกัด', 'ห้างหุ้นส่วน', 'บมจ.', 'บจก.',
]


def _format_rd_wht_branch(branch):
    digits = re.sub(r'[^\d]', '', str(branch or ''))
    if not digits or set(digits) == {'0'}:
        return '000000'
    return digits.zfill(6)[-6:]


def _split_payee_tax_id(tax_id_raw):
    if not tax_id_raw:
        return '', '000000'
    cleaned = re.sub(r'[^\d]', '', str(tax_id_raw))
    if len(cleaned) >= 18:
        return cleaned[:13], _format_rd_wht_branch(cleaned[13:18])
    if len(cleaned) >= 13:
        return cleaned[:13], '000000'
    return cleaned, '000000'


def _rd_prep_thai_date(value):
    if not value:
        return ''
    return f'{value.day:02d}/{value.month:02d}/{value.year + 543}'


def _sanitize_field(text):
    return str(text or '').replace('|', ' ').strip()


def _is_company_name(name):
    name = (name or '').strip()
    if not name:
        return False
    company_markers = ('บริษัท', 'จำกัด', 'ห้างหุ้นส่วน', 'บมจ', 'บจก')
    return any(marker in name for marker in company_markers)


def _split_party_name(name, is_company=False):
    name = _sanitize_field(name)
    if not name:
        return '-', '', ''

    if is_company or _is_company_name(name):
        for prefix in COMPANY_PREFIXES:
            if name.startswith(prefix):
                rest = name[len(prefix):].strip()
                return prefix, rest or name, ''
        return 'บริษัท', name, ''

    for title in INDIVIDUAL_TITLES:
        if name.startswith(title):
            rest = name[len(title):].strip()
            parts = rest.split(None, 1)
            first_name = parts[0] if parts else rest
            last_name = parts[1] if len(parts) > 1 else ''
            return title, first_name, last_name

    parts = name.split(None, 1)
    first_name = parts[0] if parts else name
    last_name = parts[1] if len(parts) > 1 else ''
    return '-', first_name, last_name


def _income_type_label(cert):
    from .models import is_wht_income_type_other, normalize_wht_income_type
    if is_wht_income_type_other(cert.income_type) and cert.income_description:
        return _sanitize_field(cert.income_description)
    key = normalize_wht_income_type(cert.income_type)
    return INCOME_TYPE_RD_LABELS.get(key, cert.income_description or 'อื่น ๆ')


def _certificate_payment_date(cert):
    return cert.payment_date or cert.certificate_date


def _build_certificate_row(cert, seq, is_company):
    tax_id, branch_from_tax = _split_payee_tax_id(cert.payee_tax_id)
    branch = _format_rd_wht_branch(getattr(cert, 'payee_branch_code', None) or branch_from_tax)
    title, first_name, last_name = _split_party_name(cert.payee_name, is_company=is_company)
    pay_date = _certificate_payment_date(cert)
    return [
        str(seq),
        tax_id,
        branch,
        title,
        first_name,
        last_name,
        _rd_prep_thai_date(pay_date),
        _income_type_label(cert),
        _format_rd_prep_money(cert.tax_rate),
        _format_rd_prep_money(cert.gross_amount),
        _format_rd_prep_money(cert.withheld_amount),
        PAYER_CONDITION_RD.get(cert.payer_condition, '3'),
    ]


def _payroll_payment_date(payment):
    calc_date = payment.calculation_date
    period = payment.period
    if calc_date and calc_date.year == period.year and calc_date.month == period.month:
        return calc_date
    last_day = calendar.monthrange(period.year, period.month)[1]
    return date(period.year, period.month, last_day)


def _build_pnd1_row(payment, seq):
    employee = payment.employee
    tax_id, _branch_unused = _split_payee_tax_id(employee.tax_id)
    title, first_name, last_name = _split_party_name(employee.name, is_company=False)
    return [
        '1',
        str(seq),
        tax_id,
        title,
        first_name,
        last_name,
        _rd_prep_thai_date(_payroll_payment_date(payment)),
        _format_rd_prep_money(payment.amount),
        _format_rd_prep_money(payment.withholding_tax),
        '1',
    ]


def _build_pnd1k_row(payment, seq):
    employee = payment.employee
    tax_id, _branch_unused = _split_payee_tax_id(employee.tax_id)
    title, first_name, last_name = _split_party_name(employee.name, is_company=False)
    return [
        str(seq),
        tax_id,
        title,
        first_name,
        last_name,
        f'{payment.period.month:02d}',
        _rd_prep_thai_date(_payroll_payment_date(payment)),
        _format_rd_prep_money(payment.amount),
        _format_rd_prep_money(payment.withholding_tax),
    ]


def _encode_rd_prep_txt(headers, records):
    lines = [RD_PREP_DELIMITER.join(headers)]
    lines.extend(RD_PREP_DELIMITER.join(record) for record in records)
    return '\r\n'.join(lines).encode('utf-8-sig')


def build_pnd3_records(certificates):
    records = []
    for seq, cert in enumerate(certificates, start=1):
        records.append(_build_certificate_row(cert, seq, is_company=False))
    return records


def build_pnd53_records(certificates):
    records = []
    for seq, cert in enumerate(certificates, start=1):
        records.append(_build_certificate_row(cert, seq, is_company=True))
    return records


def build_pnd2_records(certificates):
    return build_pnd3_records(certificates)


def build_pnd54_records(certificates):
    # ภ.ง.ด.54 — ผู้ไม่มีถิ่นที่อยู่; treat payee like company/foreign entity naming
    records = []
    for seq, cert in enumerate(certificates, start=1):
        records.append(_build_certificate_row(cert, seq, is_company=True))
    return records


def build_pnd1_records(payments):
    records = []
    for seq, payment in enumerate(payments, start=1):
        records.append(_build_pnd1_row(payment, seq))
    return records


def build_pnd1k_records(payments):
    records = []
    for seq, payment in enumerate(payments, start=1):
        records.append(_build_pnd1k_row(payment, seq))
    return records


def export_rd_prep_pnd3_txt(report):
    records = build_pnd3_records(report.get('pnd3_certificates') or [])
    return _encode_rd_prep_txt(RD_PREP_PND3_HEADERS, records)


def export_rd_prep_pnd53_txt(report):
    records = build_pnd53_records(report.get('pnd53_certificates') or [])
    return _encode_rd_prep_txt(RD_PREP_PND53_HEADERS, records)


def export_rd_prep_pnd2_txt(report):
    records = build_pnd2_records(report.get('pnd2_certificates') or [])
    return _encode_rd_prep_txt(RD_PREP_PND2_HEADERS, records)


def export_rd_prep_pnd54_txt(report):
    records = build_pnd54_records(report.get('pnd54_certificates') or [])
    return _encode_rd_prep_txt(RD_PREP_PND54_HEADERS, records)


def export_rd_prep_pnd1_txt(report):
    records = build_pnd1_records(report.get('pnd1_payments') or [])
    return _encode_rd_prep_txt(RD_PREP_PND1_HEADERS, records)


def export_rd_prep_pnd1k_txt(report):
    records = build_pnd1k_records(report.get('pnd1k_payments') or [])
    return _encode_rd_prep_txt(RD_PREP_PND1K_HEADERS, records)


def export_rd_prep_wht_zip(report):
    month = report['tax_month_value']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('pnd1_rd_prep.txt', export_rd_prep_pnd1_txt(report))
        archive.writestr('pnd1k_rd_prep.txt', export_rd_prep_pnd1k_txt(report))
        archive.writestr('pnd2_rd_prep.txt', export_rd_prep_pnd2_txt(report))
        archive.writestr('pnd3_rd_prep.txt', export_rd_prep_pnd3_txt(report))
        archive.writestr('pnd53_rd_prep.txt', export_rd_prep_pnd53_txt(report))
        archive.writestr('pnd54_rd_prep.txt', export_rd_prep_pnd54_txt(report))
        archive.writestr('README.txt', RD_PREP_WHT_README.encode('utf-8-sig'))
    buf.seek(0)
    return buf.getvalue()


RD_PREP_COMBINED_README = """คำแนะนำการนำเข้า RD Prep (ภาษีมูลค่าเพิ่ม + ภาษีหัก ณ ที่จ่าย)
====================================================================

โฟลเดอร์ vat/ — แบบ ภ.พ.30
  vat_summary_rd_prep.txt     สรุปยอด ภ.พ.30
  rdprep_sales_vat_*.txt      ใบแนบภาษีขาย
  rdprep_purchase_vat_*.txt   ใบแนบภาษีซื้อ
  สาขาสำนักงานใหญ่: 00000 (5 หลัก)

โฟลเดอร์ wht/ — ภาษีหัก ณ ที่จ่าย
  pnd1_rd_prep.txt    ใบแนบ ภ.ง.ด.1 (เงินเดือน)
  pnd1k_rd_prep.txt   ใบแนบ ภ.ง.ด.1ก (สรุปทั้งปี)
  pnd2_rd_prep.txt    ใบแนบ ภ.ง.ด.2
  pnd3_rd_prep.txt    ใบแนบ ภ.ง.ด.3 (บุคคลธรรมดา)
  pnd53_rd_prep.txt   ใบแนบ ภ.ง.ด.53 (นิติบุคคล)
  pnd54_rd_prep.txt   ใบแนบ ภ.ง.ด.54 (ผู้ไม่มีถิ่นที่อยู่)
  สาขาสำนักงานใหญ่: 000000 (6 หลัก)

การตั้งค่าใน RD Prep: ตัวคั่น | , เปิด "บรรทัดแรกเป็นชื่อคอลัมน์"
"""


def export_rd_prep_combined_zip(vat_report, wht_report, company_setting=None):
    month = vat_report['tax_month_value']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            'vat/vat_summary_rd_prep.txt',
            export_rd_prep_vat_summary_txt(vat_report, company_setting),
        )
        archive.writestr(
            f'vat/rdprep_sales_vat_{month}.txt',
            export_rd_prep_vat_txt(vat_report, 'sales'),
        )
        archive.writestr(
            f'vat/rdprep_purchase_vat_{month}.txt',
            export_rd_prep_vat_txt(vat_report, 'purchase'),
        )
        archive.writestr('vat/README.txt', RD_PREP_README.encode('utf-8-sig'))
        archive.writestr('wht/pnd1_rd_prep.txt', export_rd_prep_pnd1_txt(wht_report))
        archive.writestr('wht/pnd1k_rd_prep.txt', export_rd_prep_pnd1k_txt(wht_report))
        archive.writestr('wht/pnd2_rd_prep.txt', export_rd_prep_pnd2_txt(wht_report))
        archive.writestr('wht/pnd3_rd_prep.txt', export_rd_prep_pnd3_txt(wht_report))
        archive.writestr('wht/pnd53_rd_prep.txt', export_rd_prep_pnd53_txt(wht_report))
        archive.writestr('wht/pnd54_rd_prep.txt', export_rd_prep_pnd54_txt(wht_report))
        archive.writestr('wht/README.txt', RD_PREP_WHT_README.encode('utf-8-sig'))
        archive.writestr('README.txt', RD_PREP_COMBINED_README.encode('utf-8-sig'))
    buf.seek(0)
    return buf.getvalue()
