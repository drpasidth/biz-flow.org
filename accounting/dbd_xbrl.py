"""
DBD-oriented XBRL package builder (TFRS for NPAEs FSLI structure).

Produces an XBRL 2.1 instance + mapping workbook for financial-statement
preparation aligned with Department of Business Development (DBD) e-Filing
line-item groups.

Note: Official DBD e-Filing upload still validates packages produced by
"DBD XBRL in Excel". This export provides a standards-structured XBRL instance
and a FSLI workbook that accountants can verify / copy into the official tool.
"""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from xml.etree.ElementTree import Element, SubElement, tostring

from django.utils import timezone


# Namespace for DBD NPAEs-style taxonomy concepts used in this instance.
DBD_NS = 'http://www.dbd.go.th/xbrl/taxonomy/tfrs-npaes/2020'
XBRLI_NS = 'http://www.xbrl.org/2003/instance'
LINK_NS = 'http://www.xbrl.org/2003/linkbase'
XLINK_NS = 'http://www.w3.org/1999/xlink'
ISO4217_NS = 'http://www.xbrl.org/2003/iso4217'


@dataclass(frozen=True)
class FsliConcept:
    element: str
    label_th: str
    label_en: str
    statement: str  # 'bs' | 'pl' | 'cf' | 'entity'
    period_type: str  # 'instant' | 'duration'
    balance: str  # 'debit' | 'credit' | ''
    # Heuristic matchers against account type / code prefix / name keywords
    account_types: tuple[str, ...] = ()
    code_prefixes: tuple[str, ...] = ()
    name_keywords: tuple[str, ...] = ()
    is_total: bool = False
    report_key: str = ''  # optional key from build_report_context totals


# Core FSLI set used by DBD TFRS for NPAEs style filings (simplified).
FSLI_CONCEPTS = [
    FsliConcept('CashAndCashEquivalents', 'เงินสดและรายการเทียบเท่าเงินสด', 'Cash and cash equivalents',
                'bs', 'instant', 'debit', ('asset',), ('11',), ('เงินสด', 'ธนาคาร', 'cash', 'bank')),
    FsliConcept('TradeAndOtherCurrentReceivables', 'ลูกหนี้การค้าและลูกหนี้อื่น', 'Trade and other current receivables',
                'bs', 'instant', 'debit', ('asset',), ('12',), ('ลูกหนี้', 'receivable')),
    FsliConcept('Inventories', 'สินค้าคงเหลือ', 'Inventories',
                'bs', 'instant', 'debit', ('asset',), ('13',), ('สินค้า', 'inventory', 'stock')),
    FsliConcept('OtherCurrentAssets', 'สินทรัพย์หมุนเวียนอื่น', 'Other current assets',
                'bs', 'instant', 'debit', ('asset',), ('14', '15', '16'), ('ภาษีซื้อ', 'มัดจำ', 'prepaid')),
    FsliConcept('PropertyPlantAndEquipment', 'ที่ดิน อาคารและอุปกรณ์', 'Property, plant and equipment',
                'bs', 'instant', 'debit', ('asset',), ('15', '16', '17'), ('อาคาร', 'อุปกรณ์', 'equipment', 'ที่ดิน')),
    FsliConcept('OtherNonCurrentAssets', 'สินทรัพย์ไม่หมุนเวียนอื่น', 'Other non-current assets',
                'bs', 'instant', 'debit', ('asset',), ('18', '19'), ()),
    FsliConcept('TotalAssets', 'รวมสินทรัพย์', 'Total assets',
                'bs', 'instant', 'debit', is_total=True, report_key='total_assets'),

    FsliConcept('TradeAndOtherCurrentPayables', 'เจ้าหนี้การค้าและเจ้าหนี้อื่น', 'Trade and other current payables',
                'bs', 'instant', 'credit', ('liability',), ('21',), ('เจ้าหนี้', 'payable')),
    FsliConcept('ShortTermBorrowings', 'เงินกู้ยืมระยะสั้น', 'Short-term borrowings',
                'bs', 'instant', 'credit', ('liability',), ('22',), ('กู้ยืมระยะสั้น', 'short-term')),
    FsliConcept('OtherCurrentLiabilities', 'หนี้สินหมุนเวียนอื่น', 'Other current liabilities',
                'bs', 'instant', 'credit', ('liability',), ('22', '23'), ('ภาษีขาย', 'vat', 'ค้างจ่าย')),
    FsliConcept('LongTermBorrowings', 'เงินกู้ยืมระยะยาว', 'Long-term borrowings',
                'bs', 'instant', 'credit', ('liability',), ('24', '25'), ('กู้ยืมระยะยาว', 'long-term')),
    FsliConcept('OtherNonCurrentLiabilities', 'หนี้สินไม่หมุนเวียนอื่น', 'Other non-current liabilities',
                'bs', 'instant', 'credit', ('liability',), ('26', '27', '28', '29'), ()),
    FsliConcept('TotalLiabilities', 'รวมหนี้สิน', 'Total liabilities',
                'bs', 'instant', 'credit', is_total=True, report_key='total_liabilities'),

    FsliConcept('IssuedCapital', 'ทุนจดทะเบียนที่ชำระแล้ว', 'Issued and paid-up share capital',
                'bs', 'instant', 'credit', ('equity',), ('30', '31'), ('ทุน', 'capital')),
    FsliConcept('RetainedEarnings', 'กำไรสะสม', 'Retained earnings',
                'bs', 'instant', 'credit', ('equity',), ('32', '33', '34'), ('กำไรสะสม', 'retained')),
    FsliConcept('OtherEquity', 'ส่วนของเจ้าของอื่น', 'Other equity',
                'bs', 'instant', 'credit', ('equity',), ('35', '36', '37', '38', '39'), ()),
    FsliConcept('ProfitLossForPeriodInEquity', 'กำไรสุทธิงวดปัจจุบัน', 'Profit (loss) for the period',
                'bs', 'instant', 'credit', is_total=True, report_key='net_profit'),
    FsliConcept('TotalEquity', 'รวมส่วนของเจ้าของ', 'Total equity',
                'bs', 'instant', 'credit', is_total=True, report_key='total_equity'),

    FsliConcept('Revenue', 'รายได้', 'Revenue',
                'pl', 'duration', 'credit', ('revenue',), ('4',), (), report_key='revenue'),
    FsliConcept('CostOfSales', 'ต้นทุนขาย', 'Cost of sales',
                'pl', 'duration', 'debit', ('cogs',), ('5',), (), report_key='cogs'),
    FsliConcept('GrossProfit', 'กำไรขั้นต้น', 'Gross profit',
                'pl', 'duration', 'credit', is_total=True, report_key='gross_profit'),
    FsliConcept('AdministrativeExpenses', 'ค่าใช้จ่ายในการบริหาร', 'Administrative expenses',
                'pl', 'duration', 'debit', ('expense',), ('6', '7'), ('บริหาร', 'admin'), report_key='expenses'),
    FsliConcept('ProfitLoss', 'กำไร (ขาดทุน) สุทธิ', 'Profit (loss)',
                'pl', 'duration', 'credit', is_total=True, report_key='net_profit'),

    FsliConcept('CashFlowsFromOperatingActivities', 'กระแสเงินสดจากกิจกรรมดำเนินงาน', 'Cash flows from operating activities',
                'cf', 'duration', '', is_total=True, report_key='operating_cash_flow'),
    FsliConcept('CashFlowsFromInvestingActivities', 'กระแสเงินสดจากกิจกรรมลงทุน', 'Cash flows from investing activities',
                'cf', 'duration', '', is_total=True, report_key='investing_cash_flow'),
    FsliConcept('CashFlowsFromFinancingActivities', 'กระแสเงินสดจากกิจกรรมจัดหาเงิน', 'Cash flows from financing activities',
                'cf', 'duration', '', is_total=True, report_key='financing_cash_flow'),
    FsliConcept('NetIncreaseDecreaseInCashAndCashEquivalents', 'กระแสเงินสดสุทธิ', 'Net increase (decrease) in cash',
                'cf', 'duration', '', is_total=True, report_key='net_cash_flow'),
]


def _dec(value) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal('0.01'))


def _qname(element: str) -> str:
    return f'{{{DBD_NS}}}{element}'


def classify_account_to_fsli(account_code: str, account_name: str, account_type: str) -> FsliConcept | None:
    """Pick the best non-total FSLI concept for a GL account."""
    code = (account_code or '').strip()
    name = (account_name or '').lower()
    atype = (account_type or '').strip().lower()
    candidates = [c for c in FSLI_CONCEPTS if not c.is_total and atype in c.account_types]
    if not candidates:
        candidates = [c for c in FSLI_CONCEPTS if not c.is_total and c.account_types and atype in c.account_types]

    # Prefer keyword + prefix matches
    scored = []
    for concept in candidates:
        score = 0
        if any(code.startswith(p) for p in concept.code_prefixes):
            score += 3
        if any(kw.lower() in name for kw in concept.name_keywords):
            score += 2
        if score:
            scored.append((score, concept))
    if scored:
        scored.sort(key=lambda x: (-x[0], x[1].element))
        return scored[0][1]

    # Fallback by type + first matching prefix family
    for concept in candidates:
        if any(code.startswith(p) for p in concept.code_prefixes):
            return concept
    return candidates[0] if candidates else None


def build_fsli_amounts(report: dict) -> dict[str, dict]:
    """
    Aggregate report line items into FSLI amounts for current and prior periods.
    Returns {element: {label_th, current, prior, accounts: [...]}}
    """
    buckets: dict[str, dict] = {
        c.element: {
            'concept': c,
            'label_th': c.label_th,
            'label_en': c.label_en,
            'statement': c.statement,
            'current': Decimal('0.00'),
            'prior': Decimal('0.00'),
            'accounts': [],
        }
        for c in FSLI_CONCEPTS
    }

    line_groups = [
        ('assets', 'asset'),
        ('liabilities', 'liability'),
        ('equity', 'equity'),
        ('revenue_items', 'revenue'),
        ('cogs_items', 'cogs'),
        ('expense_items', 'expense'),
        ('cash_accounts', 'asset'),
    ]
    assigned_codes = set()
    for list_key, fallback_type in line_groups:
        for item in report.get(list_key) or []:
            code = item.get('code') or ''
            if code in assigned_codes:
                continue
            concept = classify_account_to_fsli(code, item.get('name') or '', item.get('type') or fallback_type)
            if list_key == 'cash_accounts':
                concept = next(c for c in FSLI_CONCEPTS if c.element == 'CashAndCashEquivalents')
            if not concept:
                continue
            bal = _dec(item.get('balance'))
            prior = _dec(item.get('prior_balance'))
            buckets[concept.element]['current'] += bal
            buckets[concept.element]['prior'] += prior
            buckets[concept.element]['accounts'].append({
                'code': code,
                'name': item.get('name') or '',
                'balance': bal,
                'prior_balance': prior,
            })
            assigned_codes.add(code)

    # Totals / known report keys override aggregates where appropriate
    for concept in FSLI_CONCEPTS:
        if concept.report_key and concept.report_key in report:
            buckets[concept.element]['current'] = _dec(report.get(concept.report_key))
            prior_key = f'prior_{concept.report_key}'
            if prior_key in report:
                buckets[concept.element]['prior'] = _dec(report.get(prior_key))
            elif isinstance(report.get(f'yoy_{concept.report_key}'), dict):
                buckets[concept.element]['prior'] = _dec(report[f'yoy_{concept.report_key}'].get('prior'))
            # special yoy keys for cash flow
            yoy_map = {
                'operating_cash_flow': 'yoy_operating_cf',
                'investing_cash_flow': 'yoy_investing_cf',
                'financing_cash_flow': 'yoy_financing_cf',
                'net_cash_flow': 'yoy_net_cf',
                'total_assets': 'yoy_total_assets',
                'total_liabilities': 'yoy_total_liabilities',
                'total_equity': 'yoy_total_equity',
                'net_profit': 'yoy_net_profit',
                'revenue': 'yoy_revenue',
                'cogs': 'yoy_cogs',
                'expenses': 'yoy_expenses',
                'gross_profit': 'yoy_gross_profit',
            }
            yoy_key = yoy_map.get(concept.report_key)
            if yoy_key and isinstance(report.get(yoy_key), dict):
                buckets[concept.element]['prior'] = _dec(report[yoy_key].get('prior'))

    return buckets


def build_xbrl_instance_xml(
    *,
    company_name: str,
    tax_id: str,
    fiscal_start: date,
    fiscal_end: date,
    compare_start: date | None,
    compare_end: date | None,
    buckets: dict[str, dict],
    taxonomy_variant: str = 'tfrs-npaes',
) -> bytes:
    """Build XBRL 2.1 instance document bytes (UTF-8)."""
    root = Element('xbrl', {
        'xmlns': XBRLI_NS,
        'xmlns:xbrli': XBRLI_NS,
        'xmlns:link': LINK_NS,
        'xmlns:xlink': XLINK_NS,
        'xmlns:iso4217': ISO4217_NS,
        'xmlns:dbd': DBD_NS,
    })

    # Schema reference (logical; filers still use official DBD taxonomy for e-Filing)
    SubElement(root, f'{{{LINK_NS}}}schemaRef', {
        f'{{{XLINK_NS}}}type': 'simple',
        f'{{{XLINK_NS}}}href': f'dbd-{taxonomy_variant}-entry.xsd',
    })

    entity_id = (tax_id or '0000000000000').replace('-', '').strip() or '0000000000000'
    unit_id = 'THB'
    ctx_instant = 'ctx_instant_current'
    ctx_duration = 'ctx_duration_current'
    ctx_instant_prior = 'ctx_instant_prior'
    ctx_duration_prior = 'ctx_duration_prior'

    def add_context(ctx_id: str, start: date | None, end: date, instant: bool):
        ctx = SubElement(root, f'{{{XBRLI_NS}}}context', {'id': ctx_id})
        entity = SubElement(ctx, f'{{{XBRLI_NS}}}entity')
        SubElement(entity, f'{{{XBRLI_NS}}}identifier', {
            'scheme': 'http://www.dbd.go.th/taxid',
        }).text = entity_id
        period = SubElement(ctx, f'{{{XBRLI_NS}}}period')
        if instant:
            SubElement(period, f'{{{XBRLI_NS}}}instant').text = end.isoformat()
        else:
            SubElement(period, f'{{{XBRLI_NS}}}startDate').text = (start or end).isoformat()
            SubElement(period, f'{{{XBRLI_NS}}}endDate').text = end.isoformat()

    add_context(ctx_instant, None, fiscal_end, True)
    add_context(ctx_duration, fiscal_start, fiscal_end, False)
    if compare_end:
        add_context(ctx_instant_prior, None, compare_end, True)
        add_context(ctx_duration_prior, compare_start or compare_end, compare_end, False)

    unit = SubElement(root, f'{{{XBRLI_NS}}}unit', {'id': unit_id})
    SubElement(unit, f'{{{XBRLI_NS}}}measure').text = 'iso4217:THB'

    # Entity textual facts
    SubElement(root, _qname('EntityLegalName'), {
        'contextRef': ctx_duration,
    }).text = company_name or ''
    SubElement(root, _qname('EntityTaxIdentificationNumber'), {
        'contextRef': ctx_duration,
    }).text = entity_id
    SubElement(root, _qname('TaxonomyVariant'), {
        'contextRef': ctx_duration,
    }).text = taxonomy_variant

    for element, data in buckets.items():
        concept: FsliConcept = data['concept']
        current = _dec(data['current'])
        prior = _dec(data['prior'])
        if current == 0 and prior == 0 and not concept.is_total:
            continue
        ctx = ctx_instant if concept.period_type == 'instant' else ctx_duration
        fact = SubElement(root, _qname(element), {
            'contextRef': ctx,
            'unitRef': unit_id,
            'decimals': '2',
        })
        fact.text = f'{current:.2f}'
        if compare_end:
            ctx_p = ctx_instant_prior if concept.period_type == 'instant' else ctx_duration_prior
            fact_p = SubElement(root, _qname(element), {
                'contextRef': ctx_p,
                'unitRef': unit_id,
                'decimals': '2',
            })
            fact_p.text = f'{prior:.2f}'

    xml_bytes = tostring(root, encoding='utf-8', xml_declaration=True)
    return xml_bytes


def build_fsli_workbook_xlsx(buckets: dict[str, dict], company_name: str, year_label: str, compare_label: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'DBD FSLI'
    ws.append(['DBD FSLI Mapping / เตรียมข้อมูลสำหรับ DBD XBRL in Excel'])
    ws.append([f'กิจการ: {company_name}', f'ปีปัจจุบัน: {year_label}', f'ปีเปรียบเทียบ: {compare_label or "-"}'])
    ws.append([])
    ws.append(['กลุ่มงบ', 'รหัส FSLI', 'รายการ (ไทย)', 'รายการ (EN)', 'ปีปัจจุบัน', 'ปีเปรียบเทียบ', 'บัญชีที่รวม'])
    hdr_fill = PatternFill('solid', fgColor='1F3864')
    for cell in ws[4]:
        cell.fill = hdr_fill
        cell.font = Font(bold=True, color='FFFFFF')

    for element, data in buckets.items():
        concept = data['concept']
        accounts = ', '.join(
            f"{a['code']}" for a in data['accounts'][:12]
        )
        ws.append([
            concept.statement.upper(),
            element,
            concept.label_th,
            concept.label_en,
            float(_dec(data['current'])),
            float(_dec(data['prior'])),
            accounts,
        ])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 22
    ws.column_dimensions['C'].width = 36
    ws.column_dimensions['G'].width = 40
    for row in ws.iter_rows(min_row=5, min_col=5, max_col=6):
        for cell in row:
            cell.number_format = '#,##0.00'
            cell.alignment = Alignment(horizontal='right')

    # Detail sheet
    detail = wb.create_sheet('Account Detail')
    detail.append(['รหัสบัญชี', 'ชื่อบัญชี', 'FSLI', 'ปีปัจจุบัน', 'ปีเปรียบเทียบ'])
    for element, data in buckets.items():
        for acc in data['accounts']:
            detail.append([
                acc['code'], acc['name'], element,
                float(acc['balance']), float(acc['prior_balance']),
            ])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_fsli_csv(buckets: dict[str, dict]) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['statement', 'fsli', 'label_th', 'label_en', 'current', 'prior', 'account_codes'])
    for element, data in buckets.items():
        concept = data['concept']
        writer.writerow([
            concept.statement,
            element,
            concept.label_th,
            concept.label_en,
            f'{_dec(data["current"]):.2f}',
            f'{_dec(data["prior"]):.2f}',
            ';'.join(a['code'] for a in data['accounts']),
        ])
    return buf.getvalue().encode('utf-8-sig')


def build_readme(company_name: str, taxonomy_variant: str) -> bytes:
    text = f"""DBD XBRL Package — คำอธิบายไฟล์
================================

กิจการ: {company_name}
รูปแบบ Taxonomy: {taxonomy_variant}
สร้างเมื่อ: {timezone.now().strftime('%Y-%m-%d %H:%M %Z')}

ไฟล์ในแพ็กเกจ
-------------
1) instance.xbrl
   เอกสาร XBRL 2.1 ที่จัดกลุ่มรายการตาม FSLI แนว DBD (TFRS for NPAEs)
   มีตัวเลขปีปัจจุบัน และปีเปรียบเทียบ (ถ้าเลือก)

2) fsli_workbook.xlsx
   สรุปรายการ FSLI + รายละเอียดบัญชีที่ถูกจัดกลุ่ม
   ใช้ตรวจทานและคัดลอกตัวเลขไปกรอกในโปรแกรม DBD XBRL in Excel ได้

3) fsli_mapping.csv
   ตาราง mapping แบบ CSV

หมายเหตุสำคัญเกี่ยวกับ DBD e-Filing
---------------------------------
ระบบ DBD e-Filing รับไฟล์ .zip ที่แปลงจากโปรแกรมทางการ "DBD XBRL in Excel" เป็นหลัก
ไฟล์ instance.xbrl ในแพ็กเกจนี้จัดทำตามโครงสร้าง FSLI/XBRL เพื่อเตรียมและตรวจสอบข้อมูล
ก่อนนำไปกรอก/แปลงผ่านเครื่องมือทางการของกรมพัฒนาธุรกิจการค้า

ขั้นตอนแนะนำ
------------
1. ตรวจตัวเลขใน fsli_workbook.xlsx ให้ตรงกับงบการเงินที่ผ่านการตรวจสอบ
2. เปิด DBD XBRL in Excel (ดาวน์โหลดจาก https://efiling.dbd.go.th)
3. กรอก/คัดลอกรายการ FSLI ตาม workbook แล้วแปลงเป็น XBRL .zip จากโปรแกรมทางการ
4. นำส่งผ่าน DBD e-Filing พร้อมเอกสารแนบตามที่กรมกำหนด
"""
    return text.encode('utf-8')


def build_dbd_xbrl_zip(
    *,
    company_name: str,
    tax_id: str,
    fiscal_year,
    compare_fy=None,
    report: dict,
    taxonomy_variant: str = 'tfrs-npaes',
) -> bytes:
    buckets = build_fsli_amounts(report)
    fiscal_start = getattr(fiscal_year, 'start_date', None) or date.today().replace(month=1, day=1)
    fiscal_end = getattr(fiscal_year, 'end_date', None) or date.today()
    compare_start = getattr(compare_fy, 'start_date', None) if compare_fy else None
    compare_end = getattr(compare_fy, 'end_date', None) if compare_fy else None
    year_label = getattr(fiscal_year, 'year_label', '') or fiscal_end.isoformat()
    compare_label = getattr(compare_fy, 'year_label', '') if compare_fy else ''

    instance = build_xbrl_instance_xml(
        company_name=company_name,
        tax_id=tax_id,
        fiscal_start=fiscal_start,
        fiscal_end=fiscal_end,
        compare_start=compare_start,
        compare_end=compare_end,
        buckets=buckets,
        taxonomy_variant=taxonomy_variant,
    )
    xlsx = build_fsli_workbook_xlsx(buckets, company_name, year_label, compare_label)
    csv_bytes = build_fsli_csv(buckets)
    readme = build_readme(company_name, taxonomy_variant)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('instance.xbrl', instance)
        zf.writestr('fsli_workbook.xlsx', xlsx)
        zf.writestr('fsli_mapping.csv', csv_bytes)
        zf.writestr('README_TH.txt', readme)
    return buf.getvalue()
