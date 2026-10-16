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


# ภ.ง.ด.3 / 2 layout (matches RD Prep attachment sample + header row):
# seq|tax_id|title|first|last|address|||pay_date|income_type|rate|gross|tax|condition
RD_PREP_PND3_HEADERS = [
    'ลำดับที่',
    'เลขประจำตัวผู้เสียภาษี',
    'คำนำหน้าชื่อ',
    'ชื่อ',
    'นามสกุล',
    'จังหวัด',
    '',
    '',
    'วันเดือนปีที่จ่าย',
    'ประเภทเงินได้',
    'อัตราภาษี',
    'จำนวนเงินที่จ่าย',
    'จำนวนเงินที่หัก',
    'เงื่อนไขการหักภาษี',
]

RD_PREP_PND2_HEADERS = list(RD_PREP_PND3_HEADERS)

RD_PREP_PND53_HEADERS = [
    'ลำดับที่',
    'เลขประจำตัวผู้เสียภาษี',
    'สาขาที่',
    'คำนำหน้าชื่อ',
    'ชื่อ',
    'จังหวัด',
    '',
    '',
    'วันเดือนปีที่จ่าย',
    'ประเภทเงินได้',
    'อัตราภาษี',
    'จำนวนเงินที่จ่าย',
    'จำนวนเงินที่หัก',
    'เงื่อนไขการหักภาษี',
]

RD_PREP_PND54_HEADERS = list(RD_PREP_PND53_HEADERS)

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
    'จังหวัด',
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
    'เงื่อนไขการหัก',
    'จังหวัด',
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

รูปแบบ ภ.ง.ด.2 / 3 (มีบรรทัดชื่อคอลัมน์):
  ลำดับที่|เลขประจำตัวผู้เสียภาษี|คำนำหน้าชื่อ|ชื่อ|นามสกุล|จังหวัด|||วันเดือนปีที่จ่าย|ประเภทเงินได้|อัตราภาษี|จำนวนเงินที่จ่าย|จำนวนเงินที่หัก|เงื่อนไขการหักภาษี
  00001|3102…|คุณ|สมชาย|ใจดี|123 ถ.… กรุงเทพฯ|||11/09/2569|ค่าที่ปรึกษา|03.00|48000.00|1440.00|1

การตั้งค่าใน RD Prep:
- ตัวคั่นฟิลด์: |
- เปิดใช้ "บรรทัดแรกเป็นชื่อคอลัมน์"

ก่อนดาวน์โหลด: ตรวจสอบเลขประจำตัวผู้เสียภาษีและที่อยู่ของผู้ถูกหักในเมนูลูกค้า/คู่ค้า และพนักงาน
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


def _format_rd_prep_seq(seq):
    return f'{int(seq):05d}'


def _format_rd_prep_tax_rate(value):
    """Tax rate like 03.00 (matches RD Prep PND3 sample)."""
    amount = Decimal(str(value or 0))
    return f'{amount:05.2f}'


def _full_address_line(address):
    text = _sanitize_field(address)
    text = re.sub(r'[\r\n\t]+', ' ', text)
    return re.sub(r'\s+', ' ', text).strip()


# Labels that end a multi-word address value (soi/street/etc.).
_ADDR_STOP = (
    r'หมู่บ้าน|มบ\.|หมู่ที่|หมู่\s|ม\.|ตรอก|ซอย|ซ\.|แยก|ถนน|ถ\.|'
    r'ห้องเลขที่|ห้อง|ชั้นที่|ชั้น|เลขที่|บ้านเลขที่|'
    r'ตำบล|ต\.|แขวง|อำเภอ|อ\.|เขต|จังหวัด|จ\.'
)
_ADDR_VALUE = rf'(.+?)(?=\s+(?:{_ADDR_STOP})|\s*$)'
_PROVINCE_TRAIL = (
    r'(?:กรุงเทพมหานคร|กรุงเทพฯ|กรุงเทพ|กทม\.?|'
    r'[ก-๙]+(?:บุรี|ธานี|คีรี|พนม|ราช|มหานคร|ลาด|ทอง|คาม|ราย|สิน|โลก|ใหม่|ใหญ่))'
)


def _normalize_thai_address_text(text):
    """Insert spaces after common abbreviations glued to the next token."""
    text = re.sub(r'[\r\n\t]+', ' ', text or '')
    text = re.sub(r'\s+', ' ', text).strip()
    # Bangkok variants often written with a space before ฯ
    text = re.sub(r'กรุงเทพ\s*ฯ', 'กรุงเทพฯ', text)
    text = re.sub(r'กทม\s*\.?', 'กทม.', text)
    # "24แยก 34" / "รามคำแหง24"
    text = re.sub(r'(?<=[0-9๐-๙])(?=แยก)', ' ', text)
    glued = (
        (r'ถนน(?=\S)', 'ถนน '),
        (r'ถ\.(?=\S)', 'ถ. '),
        (r'ซอย(?=\S)', 'ซอย '),
        (r'ซ\.(?=\S)', 'ซ. '),
        (r'จ\.(?=\S)', 'จ. '),
        (r'อ\.(?=\S)', 'อ. '),
        (r'ต\.(?=\S)', 'ต. '),
        (r'ม\.(?=\S)', 'ม. '),
        (r'แขวง(?=\S)', 'แขวง '),
        (r'เขต(?=\S)', 'เขต '),
        (r'ตำบล(?=\S)', 'ตำบล '),
        (r'อำเภอ(?=\S)', 'อำเภอ '),
        (r'จังหวัด(?=\S)', 'จังหวัด '),
        (r'หมู่ที่(?=\S)', 'หมู่ที่ '),
        (r'หมู่(?=\d)', 'หมู่ '),
        (r'แยก(?=\S)', 'แยก '),
    )
    for pattern, repl in glued:
        text = re.sub(pattern, repl, text)
    return re.sub(r'\s+', ' ', text).strip()


def _normalize_province_name(name):
    name = _sanitize_field(name)
    if not name:
        return ''
    if name in ('กรุงเทพฯ', 'กรุงเทพ', 'กทม', 'กทม.'):
        return 'กรุงเทพมหานคร'
    return name


def _parse_thai_address(address):
    """Best-effort parse of free-text Thai address into RD Prep address fields.

    Returns list aligned with RD_PREP_ADDRESS_HEADERS:
    building, room, floor, village, house_no, moo, soi, yaek, street,
    tambon, amphur, province, postal
    """
    original = _sanitize_field(address)
    empty = [''] * len(RD_PREP_ADDRESS_HEADERS)
    if not original:
        return empty

    text = _normalize_thai_address_text(original)
    building = room = floor = village = house_no = moo = ''
    soi = yaek = street = tambon = amphur = province = postal = ''

    def _take(pattern, flags=0):
        nonlocal text
        match = re.search(pattern, text, flags)
        if not match:
            return ''
        value = (match.group(1) or '').strip(' ,/')
        text = (text[:match.start()] + ' ' + text[match.end():]).strip(' ,/')
        text = re.sub(r'\s+', ' ', text).strip()
        return value

    # End-first: postal → province → amphur/เขต → tambon/แขวง
    m = re.search(r'(?<!\d)(\d{5})(?!\d)\s*$', text)
    if m:
        postal = m.group(1)
        text = text[:m.start()].strip(' ,/')

    province = _take(rf'(?:จังหวัด|จ\.)\s*{_ADDR_VALUE}')
    if not province:
        m = re.search(rf'{_PROVINCE_TRAIL}\s*$', text)
        if m:
            province = m.group(0).strip()
            text = text[:m.start()].strip(' ,/')
    province = _normalize_province_name(province)

    amphur = _take(rf'(?:อำเภอ|อ\.|เขต)\s*{_ADDR_VALUE}')
    tambon = _take(rf'(?:ตำบล|ต\.|แขวง)\s*{_ADDR_VALUE}')

    # Street / soi / yaek before village/moo so "หมู่บ้าน" is not eaten as หมู่.
    street = _take(rf'(?:ถนน|ถ\.)\s*{_ADDR_VALUE}')
    yaek = _take(r'แยก\s*(\([^)]+\)|[0-9๐-๙A-Za-z\-_/]+)')

    # Addresses often have two ซ. markers: road-as-soi then sub-soi number.
    soi_parts = []
    while True:
        part = _take(rf'(?:ตรอก/?\s*ซอย|ซอย|ซ\.)\s*{_ADDR_VALUE}')
        if not part:
            break
        soi_parts.append(part)
    if len(soi_parts) == 1:
        soi = soi_parts[0]
    elif len(soi_parts) >= 2:
        if not street:
            street = soi_parts[0]
        else:
            building = ' '.join(filter(None, [building, soi_parts[0]]))
        soi = soi_parts[-1]
        if len(soi_parts) > 2:
            middle = ' '.join(soi_parts[1:-1])
            building = ' '.join(filter(None, [building, middle])).strip()

    village = _take(rf'(?:หมู่บ้าน|มบ\.)\s*{_ADDR_VALUE}')
    moo = _take(r'(?:หมู่ที่|หมู่|ม\.)\s*([0-9๐-๙]+)')
    floor = _take(r'(?:ชั้นที่|ชั้น)\s*([0-9๐-๙A-Za-z\-]+)')
    room = _take(r'(?:ห้องเลขที่|ห้อง)\s*([0-9๐-๙A-Za-z\-_/]+)')
    house_no = _take(r'(?:เลขที่|บ้านเลขที่)\s*([0-9๐-๙A-Za-z\-_/]+)')

    # Leading bare house number (e.g. "123/45 ...") when "เลขที่" label was omitted.
    if not house_no:
        m = re.match(r'^([0-9๐-๙]+(?:[/\-][0-9๐-๙A-Za-z]+)*)\b\s*', text)
        if m:
            house_no = m.group(1)
            text = text[m.end():].strip(' ,/')

    remainder = text.strip(' ,/')
    if remainder:
        building = ' '.join(filter(None, [building, remainder])).strip()

    structured = any([tambon, amphur, province, postal, house_no, soi, street, moo, village, room, floor, yaek])
    if not structured and original:
        building = original

    return [
        _sanitize_field(building)[:100],
        _sanitize_field(room)[:20],
        _sanitize_field(floor)[:20],
        _sanitize_field(village)[:100],
        _sanitize_field(house_no)[:20],
        _sanitize_field(moo)[:20],
        _sanitize_field(soi)[:100],
        _sanitize_field(yaek)[:40],
        _sanitize_field(street)[:100],
        _sanitize_field(tambon)[:50],
        _sanitize_field(amphur)[:50],
        _sanitize_field(province)[:50],
        _sanitize_field(postal)[:5],
    ]


def _resolve_payee_address(cert):
    """Prefer snapshot on certificate; fall back to linked supplier address."""
    address = _sanitize_field(getattr(cert, 'payee_address', None) or '')
    if address:
        return address
    purchase = getattr(cert, 'purchase', None)
    supplier = getattr(purchase, 'supplier', None) if purchase else None
    if supplier and getattr(supplier, 'address', None):
        return _sanitize_field(supplier.address)
    payment_voucher = getattr(cert, 'payment_voucher', None)
    supplier = getattr(payment_voucher, 'supplier', None) if payment_voucher else None
    if supplier and getattr(supplier, 'address', None):
        return _sanitize_field(supplier.address)
    return ''


def _payee_address_fields(cert):
    return _parse_thai_address(_resolve_payee_address(cert))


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


def _build_certificate_row(cert, seq, is_company=False):
    """ภ.ง.ด.2 / ภ.ง.ด.3 row matching RD Prep sample layout."""
    tax_id, _branch_unused = _split_payee_tax_id(cert.payee_tax_id)
    _title, first_name, last_name = _split_party_name(cert.payee_name, is_company=False)
    # Sample uses คำนำหน้าชื่อ = คุณ for individuals.
    title = 'คุณ'
    pay_date = _certificate_payment_date(cert)
    address = _full_address_line(_resolve_payee_address(cert))
    return [
        _format_rd_prep_seq(seq),
        tax_id,
        title,
        first_name,
        last_name,
        address,
        '',
        '',
        _rd_prep_thai_date(pay_date),
        _income_type_label(cert),
        _format_rd_prep_tax_rate(cert.tax_rate),
        _format_rd_prep_money(cert.gross_amount),
        _format_rd_prep_money(cert.withheld_amount),
        PAYER_CONDITION_RD.get(cert.payer_condition, '3'),
    ]


def _build_certificate_row_company(cert, seq):
    """ภ.ง.ด.53 / ภ.ง.ด.54 — same compact layout, company naming + branch."""
    tax_id, branch_from_tax = _split_payee_tax_id(cert.payee_tax_id)
    branch = _format_rd_wht_branch(getattr(cert, 'payee_branch_code', None) or branch_from_tax)
    title, first_name, _last_name = _split_party_name(cert.payee_name, is_company=True)
    company_name = first_name or _sanitize_field(cert.payee_name)
    pay_date = _certificate_payment_date(cert)
    address = _full_address_line(_resolve_payee_address(cert))
    return [
        _format_rd_prep_seq(seq),
        tax_id,
        branch,
        title,
        company_name,
        address,
        '',
        '',
        _rd_prep_thai_date(pay_date),
        _income_type_label(cert),
        _format_rd_prep_tax_rate(cert.tax_rate),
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


def _employee_address_line(payment):
    employee = getattr(payment, 'employee', None)
    return _full_address_line(getattr(employee, 'address', None) or '')


def _build_pnd1_row(payment, seq):
    employee = payment.employee
    tax_id, _branch_unused = _split_payee_tax_id(employee.tax_id)
    title, first_name, last_name = _split_party_name(employee.name, is_company=False)
    return [
        '1',
        _format_rd_prep_seq(seq),
        tax_id,
        title,
        first_name,
        last_name,
        _rd_prep_thai_date(_payroll_payment_date(payment)),
        _format_rd_prep_money(payment.amount),
        _format_rd_prep_money(payment.withholding_tax),
        '1',
        _employee_address_line(payment),
    ]


def _build_pnd1k_row(payment, seq):
    employee = payment.employee
    tax_id, _branch_unused = _split_payee_tax_id(employee.tax_id)
    title, first_name, last_name = _split_party_name(employee.name, is_company=False)
    return [
        _format_rd_prep_seq(seq),
        tax_id,
        title,
        first_name,
        last_name,
        f'{payment.period.month:02d}',
        _rd_prep_thai_date(_payroll_payment_date(payment)),
        _format_rd_prep_money(payment.amount),
        _format_rd_prep_money(payment.withholding_tax),
        '1',
        _employee_address_line(payment),
    ]


def _encode_rd_prep_txt(headers, records):
    lines = []
    if headers:
        lines.append(RD_PREP_DELIMITER.join(headers))
    lines.extend(RD_PREP_DELIMITER.join(record) for record in records)
    return '\r\n'.join(lines).encode('utf-8-sig')


def build_pnd3_records(certificates):
    records = []
    for seq, cert in enumerate(certificates, start=1):
        records.append(_build_certificate_row(cert, seq))
    return records


def build_pnd53_records(certificates):
    records = []
    for seq, cert in enumerate(certificates, start=1):
        records.append(_build_certificate_row_company(cert, seq))
    return records


def build_pnd2_records(certificates):
    return build_pnd3_records(certificates)


def build_pnd54_records(certificates):
    # ภ.ง.ด.54 — ผู้ไม่มีถิ่นที่อยู่; treat payee like company/foreign entity naming
    records = []
    for seq, cert in enumerate(certificates, start=1):
        records.append(_build_certificate_row_company(cert, seq))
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
