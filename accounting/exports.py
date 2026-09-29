import csv
import io
import re
import zipfile
from copy import deepcopy
from datetime import date
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


_THAI_FONT_NAMES = None


def _project_root():
    try:
        from django.conf import settings
        return Path(settings.BASE_DIR)
    except Exception:
        return Path(__file__).resolve().parent.parent


def _font_has_thai_and_latin(font_name):
    """Noto Sans Thai has Thai glyphs but no Latin digits — PDF amounts render blank."""
    try:
        from reportlab.pdfbase import pdfmetrics
        widths = pdfmetrics.getFont(font_name).face.charWidths
        return bool(widths.get(0x0E01)) and bool(widths.get(ord('0'))) and bool(widths.get(ord('A')))
    except Exception:
        return False


def _thai_font():
    """Register a Thai+Latin TTF for ReportLab (Windows, Linux, or bundled).

    Prefer fonts that include both Thai and Latin digits. NotoSansThai alone
    drops numbers/dates in PDF tables on Linux.
    """
    global _THAI_FONT_NAMES
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    regular_name = 'AcctThai'
    bold_name = 'AcctThaiBd'

    if _THAI_FONT_NAMES:
        return _THAI_FONT_NAMES

    if regular_name in pdfmetrics._fonts and _font_has_thai_and_latin(regular_name):
        _THAI_FONT_NAMES = (regular_name, bold_name)
        return _THAI_FONT_NAMES

    base = _project_root()
    # Dual-script fonts first (Thai + Latin digits). NotoSansThai is Thai-only.
    regular_candidates = [
        base / 'assets' / 'fonts' / 'tahoma.ttf',
        Path('C:/Windows/Fonts/tahoma.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Garuda.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Laksaman.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Waree.ttf'),
        base / 'assets' / 'fonts' / 'NotoSansThai-Regular.ttf',
        Path('/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf'),
    ]
    bold_candidates = [
        base / 'assets' / 'fonts' / 'tahomabd.ttf',
        Path('C:/Windows/Fonts/tahomabd.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Garuda-Bold.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Laksaman-Bold.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Waree-Bold.ttf'),
        base / 'assets' / 'fonts' / 'NotoSansThai-Bold.ttf',
        Path('/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf'),
    ]

    for regular_path in regular_candidates:
        if not regular_path.is_file():
            continue
        bold_path = next((p for p in bold_candidates if p.is_file()), None)
        try:
            pdfmetrics.registerFont(TTFont(regular_name, str(regular_path)))
            pdfmetrics.registerFont(TTFont(bold_name, str(bold_path or regular_path)))
            if _font_has_thai_and_latin(regular_name):
                _THAI_FONT_NAMES = (regular_name, bold_name)
                return _THAI_FONT_NAMES
        except Exception:
            continue

    _THAI_FONT_NAMES = ('Helvetica', 'Helvetica-Bold')
    return _THAI_FONT_NAMES


THAI_MONTH_NAMES = [
    '',
    'มกราคม',
    'กุมภาพันธ์',
    'มีนาคม',
    'เมษายน',
    'พฤษภาคม',
    'มิถุนายน',
    'กรกฎาคม',
    'สิงหาคม',
    'กันยายน',
    'ตุลาคม',
    'พฤศจิกายน',
    'ธันวาคม',
]


def _clip_text(text, max_chars):
    text = str(text or '').strip()
    max_chars = int(max_chars)
    return text if len(text) <= max_chars else text[:max_chars - 1] + '.'


def _fmt_decimal(value):
    return f"{Decimal(value or '0.00'):,.2f}"


def _digits_only(text):
    return ''.join(char for char in str(text or '') if char.isdigit())


def _draw_boxed_digits(canvas_obj, x, y, text, font_name, font_size=8, spacing=13.25):
    canvas_obj.setFont(font_name, font_size)
    for index, digit in enumerate(_digits_only(text)[:13]):
        canvas_obj.drawCentredString(x + (index * spacing), y, digit)


def _draw_right(canvas_obj, x, y, text, font_name, font_size=8):
    canvas_obj.setFont(font_name, font_size)
    canvas_obj.drawRightString(x, y, str(text or ''))


def _ensure_hashlib_md5_compat():
    """Make openssl_md5 / bound md5 copies accept (and ignore) usedforsecurity=.

    reportlab does `from hashlib import md5` at import time, so we must rebind
    those module-level names too — not only hashlib.md5.
    """
    import hashlib
    import sys

    if getattr(hashlib, '_accounting_openssl_md5_patched', False):
        # Still refresh reportlab bindings in case they loaded after first patch.
        pass

    try:
        import _hashlib
    except Exception:
        hashlib._accounting_openssl_md5_patched = True
        return

    _orig_openssl = getattr(_hashlib, 'openssl_md5', None)
    _orig_hashlib_md5 = getattr(hashlib, '_accounting_orig_md5', None) or hashlib.md5

    if not getattr(hashlib, '_accounting_orig_md5', None):
        hashlib._accounting_orig_md5 = hashlib.md5
        _orig_hashlib_md5 = hashlib.md5

    if _orig_openssl is None:
        hashlib._accounting_openssl_md5_patched = True
        return

    # Keep the real C constructor once (even after we replace the attribute).
    if not getattr(hashlib, '_accounting_real_openssl_md5', None):
        # If already replaced with our compat wrapper, don't nest forever.
        real = _orig_openssl
        if getattr(real, '_accounting_is_compat', False):
            real = getattr(hashlib, '_accounting_real_openssl_md5', real)
        hashlib._accounting_real_openssl_md5 = real
    real_openssl = hashlib._accounting_real_openssl_md5

    def _openssl_md5_compat(data=b'', *args, **kwargs):
        kwargs.pop('usedforsecurity', None)
        string = kwargs.pop('string', None)
        if string is not None:
            data = string.encode('utf-8') if isinstance(string, str) else string
        if data is None:
            data = b''
        if not isinstance(data, (bytes, bytearray, memoryview)):
            data = bytes(data)
        try:
            return real_openssl(data)
        except TypeError:
            hasher = real_openssl()
            if data:
                hasher.update(data)
            return hasher

    _openssl_md5_compat._accounting_is_compat = True

    def _md5(data=b'', *args, **kwargs):
        kwargs.pop('usedforsecurity', None)
        string = kwargs.pop('string', None)
        if string is not None:
            data = string.encode('utf-8') if isinstance(string, str) else string
        if data is None:
            data = b''
        if args and data == b'':
            # md5(data) positional already in data; ignore extras
            pass
        return _openssl_md5_compat(data)

    try:
        _hashlib.openssl_md5 = _openssl_md5_compat
    except Exception:
        pass
    try:
        hashlib.md5 = _md5
    except Exception:
        pass

    # Rebind `from hashlib import md5` copies (reportlab, pypdf, ...).
    targets = {_orig_hashlib_md5, real_openssl}
    for mod_name, module in list(sys.modules.items()):
        if module is None:
            continue
        try:
            current = getattr(module, 'md5', None)
        except Exception:
            continue
        if current is None:
            continue
        if current is _md5 or getattr(current, '_accounting_is_compat', False):
            continue
        # Replace hashlib.md5-like callables that still hit broken openssl.
        if current in targets or getattr(current, '__name__', '') == 'openssl_md5':
            try:
                setattr(module, 'md5', _md5)
            except Exception:
                pass

    hashlib._accounting_openssl_md5_patched = True


# Apply as early as possible when this module is imported.
_ensure_hashlib_md5_compat()

WHT_EXPORT_REV = 'wht-pillow-20260727d'


def _merge_overlay_pdf_with_fitz(template_path, overlay_bytes):
    import fitz  # PyMuPDF

    base = fitz.open(str(template_path))
    try:
        overlay = fitz.open(stream=overlay_bytes, filetype='pdf')
        try:
            for index in range(base.page_count):
                page = base[index]
                if index < overlay.page_count:
                    page.show_pdf_page(page.rect, overlay, index)
            return base.tobytes(deflate=True)
        finally:
            overlay.close()
    finally:
        base.close()


def _merge_overlay_pdf(template_path, overlay_bytes):
    _ensure_hashlib_md5_compat()

    # 1) PyMuPDF — no hashlib.md5 involvement
    try:
        return _merge_overlay_pdf_with_fitz(template_path, overlay_bytes)
    except Exception:
        pass

    # 2) pypdf after openssl_md5 patch
    from pypdf import PdfReader, PdfWriter

    template_reader = PdfReader(str(template_path))
    overlay_reader = PdfReader(io.BytesIO(overlay_bytes))
    writer = PdfWriter()

    first_page = template_reader.pages[0]
    first_page.merge_page(overlay_reader.pages[0])
    writer.add_page(first_page)
    for page in template_reader.pages[1:]:
        writer.add_page(page)

    output = io.BytesIO()
    writer.write(output)
    output.seek(0)
    return output.getvalue()


def _draw_vat_form_header(c, layout, company_name, tax_id, month_name, buddhist_year, fn):
    header = layout['header']
    c.setFont(fn, 10)
    c.drawString(*header['month'], month_name)
    c.drawString(*header['year'], str(buddhist_year))
    c.drawString(*header['company'], _clip_text(company_name, 45))
    tax_box = header['tax_id_boxes']
    _draw_boxed_digits(c, tax_box[0], tax_box[1], tax_id, fn, 8, spacing=tax_box[2])
    c.drawString(*header['establishment'], _clip_text(company_name, 45))
    c.drawString(*header['hq_mark'], 'X')


def _merge_layout(base_layout, overrides=None):
    layout = deepcopy(base_layout)
    if not overrides:
        return layout
    for section_name, values in overrides.items():
        if section_name not in layout or not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key in layout[section_name]:
                layout[section_name][key] = value
    return layout


def _draw_vat_sales_row(c, row, y, fn, layout):
    table = layout['table']
    c.setFont(fn, 7)
    c.drawString(table['date_x'], y, row['date'].strftime('%d/%m/%Y'))
    c.drawString(table['doc_no_x'], y, _clip_text(row['doc_no'], 14))
    gl_no = (row.get('gl_entry_no') or '').strip()
    if gl_no and gl_no != (row.get('doc_no') or ''):
        c.setFont(fn, 6)
        c.drawString(table['doc_no_x'], y - 8, _clip_text(gl_no, 16))
    c.drawString(table['party_x'], y, _clip_text(row['party_name'], table['party_max']))
    if row['tax_id']:
        _draw_boxed_digits(
            c, table['tax_id_boxes_x'], y, row['tax_id'], fn, 7,
            spacing=table['tax_id_spacing'],
        )
    c.drawCentredString(table['branch_x'], y, _format_rd_prep_branch(row.get('branch_code') or '00000'))
    _draw_right(c, table['taxable_x'], y, _fmt_decimal(row['taxable_amount']), fn, 7)
    _draw_right(c, table['vat_x'], y, _fmt_decimal(row['vat']), fn, 7)


def _draw_vat_purchase_row(c, row, y, index, fn, layout):
    table = layout['table']
    c.setFont(fn, 7)
    c.drawCentredString(table['seq_x'], y, str(index))
    c.drawCentredString(table['day_x'], y, row['date'].strftime('%d'))
    c.drawCentredString(table['month_x'], y, row['date'].strftime('%m'))
    c.drawCentredString(table['year_x'], y, row['date'].strftime('%Y'))
    c.drawString(table['doc_no_x'], y, _clip_text(row['doc_no'], 10))
    gl_no = (row.get('gl_entry_no') or '').strip()
    if gl_no and gl_no != (row.get('doc_no') or ''):
        c.setFont(fn, 6)
        c.drawString(table['doc_no_x'], y - 8, _clip_text(gl_no, 14))
    c.drawString(table['party_x'], y, _clip_text(row['party_name'], table['party_max']))
    if row['tax_id']:
        _draw_boxed_digits(
            c, table['tax_id_boxes_x'], y, row['tax_id'], fn, 7,
            spacing=table['tax_id_spacing'],
        )
    c.drawCentredString(table['branch_x'], y, _format_rd_prep_branch(row.get('branch_code') or '00000'))
    _draw_right(c, table['taxable_x'], y, _fmt_decimal(row['taxable_amount']), fn, 7)
    _draw_right(c, table['vat_x'], y, _fmt_decimal(row['vat']), fn, 7)


VAT_FORM_LAYOUTS = {
    'sales': {
        'header': {
            'month': (130, 737),
            'year': (320, 737),
            'company': (145, 700),
            'tax_id_boxes': (363, 674, 13.9),
            'establishment': (150, 621),
            'hq_mark': (369, 624),
        },
        'table': {
            'start_y': 522,
            'row_height': 21,
            'totals_y': 184,
            'taxable_x': 486,
            'vat_x': 565,
            'date_x': 36,
            'doc_no_x': 86,
            'party_x': 150,
            'party_max': 25,
            'tax_id_boxes_x': 272,
            'tax_id_spacing': 11.8,
            'branch_x': 368,
        },
    },
    'purchase': {
        'header': {
            'month': (130, 731),
            'year': (320, 731),
            'company': (145, 693),
            'tax_id_boxes': (363, 678, 13.9),
            'establishment': (150, 614),
            'hq_mark': (371, 617),
        },
        'table': {
            'start_y': 527,
            'row_height': 20.5,
            'totals_y': 184,
            'taxable_x': 500,
            'vat_x': 578,
            'seq_x': 23,
            'day_x': 52,
            'month_x': 68,
            'year_x': 88,
            'doc_no_x': 118,
            'party_x': 176,
            'party_max': 20,
            'tax_id_boxes_x': 292,
            'tax_id_spacing': 11.5,
            'branch_x': 402,
        },
    },
}


def export_vat_form_pdf(report, company_setting, template_path, report_type, layout_overrides=None):
    from reportlab.pdfgen import canvas

    template_path = Path(template_path) if template_path else None
    if not template_path or not template_path.exists():
        return export_vat_report_pdf(report, company_setting, report_type)

    fn, fnb = _thai_font()
    layout = _merge_layout(VAT_FORM_LAYOUTS[report_type], layout_overrides)
    overlay = io.BytesIO()
    c = canvas.Canvas(overlay, pagesize=A4)
    c.setFillColor(colors.black)

    company_name = getattr(company_setting, 'company_name', '') or ''
    tax_id = getattr(company_setting, 'tax_id', '') or ''
    month_name = THAI_MONTH_NAMES[report['tax_period_start'].month]
    buddhist_year = report['tax_period_start'].year + 543

    _draw_vat_form_header(c, layout, company_name, tax_id, month_name, buddhist_year, fn)

    rows = report['sales_vat_rows'] if report_type == 'sales' else report['purchase_vat_rows']
    total_taxable = report['sales_taxable_total'] if report_type == 'sales' else report['purchase_taxable_total']
    total_vat = report['sales_vat_total'] if report_type == 'sales' else report['purchase_vat_total']

    table = layout['table']
    y = table['start_y']
    max_rows = 15
    for index, row in enumerate(rows[:max_rows], start=1):
        if report_type == 'purchase':
            _draw_vat_purchase_row(c, row, y, index, fn, layout)
        else:
            _draw_vat_sales_row(c, row, y, fn, layout)
        y -= table['row_height']

    c.setFont(fnb, 8)
    _draw_right(c, table['taxable_x'], table['totals_y'], _fmt_decimal(total_taxable), fnb, 8)
    _draw_right(c, table['vat_x'], table['totals_y'], _fmt_decimal(total_vat), fnb, 8)
    if len(rows) > max_rows:
        c.setFont(fn, 7)
        c.drawString(36, 160, f'หมายเหตุ: มีรายการทั้งหมด {len(rows)} รายการ แสดงในแบบฟอร์มหน้าแรก {max_rows} รายการ')

    c.save()
    overlay.seek(0)
    return _merge_overlay_pdf(template_path, overlay.getvalue())


def export_vat_report_pdf(report, company_setting, report_type):
    fn, fnb = _thai_font()
    title = 'รายงานภาษีขาย' if report_type == 'sales' else 'รายงานภาษีซื้อ'
    rows = report['sales_vat_rows'] if report_type == 'sales' else report['purchase_vat_rows']
    total_taxable = report['sales_taxable_total'] if report_type == 'sales' else report['purchase_taxable_total']
    total_vat = report['sales_vat_total'] if report_type == 'sales' else report['purchase_vat_total']
    company_name = getattr(company_setting, 'company_name', '') or ''
    tax_id = getattr(company_setting, 'tax_id', '') or ''
    month_name = THAI_MONTH_NAMES[report['tax_period_start'].month]
    buddhist_year = report['tax_period_start'].year + 543

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm)
    styles = [
        ParagraphStyle('Title', fontName=fnb, fontSize=14, leading=18),
        ParagraphStyle('Meta', fontName=fn, fontSize=10, leading=14),
        ParagraphStyle('Cell', fontName=fn, fontSize=8, leading=10),
        ParagraphStyle('CellRight', fontName=fn, fontSize=8, leading=10, alignment=2),
    ]

    elements = [
        Paragraph(title, styles[0]),
        Paragraph(f"งวด {report['tax_month_label']} ({report['tax_period_start'].strftime('%d/%m/%Y')} - {report['tax_period_end'].strftime('%d/%m/%Y')})", styles[1]),
        Paragraph(f"ผู้ประกอบการ: {company_name} | เลขประจำตัวผู้เสียภาษี: {tax_id}", styles[1]),
        Paragraph(f"เดือนภาษี {month_name} ปี {buddhist_year}", styles[1]),
        Spacer(1, 8),
    ]

    table_data = [[
        Paragraph('วันที่', styles[0]),
        Paragraph('เลขที่เอกสาร', styles[0]),
        Paragraph('เลขที่บันทึกบัญชี', styles[0]),
        Paragraph('ชื่อคู่ค้า', styles[0]),
        Paragraph('เลขผู้เสียภาษี', styles[0]),
        Paragraph('ยอดก่อนภาษี', styles[0]),
        Paragraph('VAT', styles[0]),
    ]]
    for row in rows:
        table_data.append([
            Paragraph(row['date'].strftime('%d/%m/%Y'), styles[2]),
            Paragraph(_clip_text(row['doc_no'], 18), styles[2]),
            Paragraph(_clip_text(row.get('gl_entry_no') or '—', 16), styles[2]),
            Paragraph(_clip_text(row['party_name'], 24), styles[2]),
            Paragraph(_clip_text(row['tax_id'], 13), styles[2]),
            Paragraph(_fmt_decimal(row['taxable_amount']), styles[3]),
            Paragraph(_fmt_decimal(row['vat']), styles[3]),
        ])
    table_data.append([
        '', '', '', '', Paragraph('รวม', styles[0]),
        Paragraph(_fmt_decimal(total_taxable), styles[3]),
        Paragraph(_fmt_decimal(total_vat), styles[3]),
    ])

    table = Table(table_data, colWidths=[48, 62, 58, 120, 72, 62, 48], repeatRows=1)
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#f3f4f6')),
    ]))
    elements.append(table)
    doc.build(elements)
    buf.seek(0)
    return buf.getvalue()


def export_trial_balance_excel(rows, total_dr, total_cr, total_opening=None, total_ending=None):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Trial Balance'
    headers = ['รหัส', 'ชื่อบัญชี', 'ประเภท', 'ยอดยกมาต้นงวด', 'เดบิต', 'เครดิต', 'ยอดยกมางวดนี้']
    ws.append(headers)
    if total_opening is None:
        total_opening = sum(Decimal(str(row.get('opening_balance') or 0)) for row in rows)
    if total_ending is None:
        total_ending = sum(
            Decimal(str(row.get('ending_balance', row.get('balance') or 0))) for row in rows
        )
    for row in rows:
        opening = Decimal(str(row.get('opening_balance') or 0))
        ending = Decimal(str(row.get('ending_balance', row.get('balance') or 0)))
        ws.append([
            row['code'], row['name'], row['type'],
            float(opening), float(row['debit']), float(row['credit']), float(ending),
        ])
    ws.append([
        '', 'รวมทั้งสิ้น', '',
        float(total_opening), float(total_dr), float(total_cr), float(total_ending),
    ])
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill('solid', fgColor='E7F1FF')
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 40)
    for row in ws.iter_rows(min_row=2, min_col=4, max_col=7):
        for cell in row:
            cell.number_format = '#,##0.00'
            cell.alignment = Alignment(horizontal='right')
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_income_statement_excel(report):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter

    revenue        = report['revenue']
    cogs           = report['cogs']
    gross_profit   = report['gross_profit']
    expenses       = report['expenses']
    net_profit     = report['net_profit']
    compare_enabled = bool(report.get('compare_enabled'))
    compare_fy = report.get('compare_fy')
    budget_revenue      = report.get('budget_revenue', 0)
    budget_cogs         = report.get('budget_cogs', 0)
    budget_gross_profit = report.get('budget_gross_profit', 0)
    budget_expenses     = report.get('budget_expenses', 0)
    budget_net_profit   = report.get('budget_net_profit', 0)
    var_revenue      = report.get('var_revenue', 0)
    var_cogs         = report.get('var_cogs', 0)
    var_gross_profit = report.get('var_gross_profit', 0)
    var_expenses     = report.get('var_expenses', 0)
    var_net_profit   = report.get('var_net_profit', 0)
    revenue_items  = report.get('revenue_items', [])
    cogs_items     = report.get('cogs_items', [])
    expense_items  = report.get('expense_items', [])

    def pct(amount):
        try:
            return round(float(amount) / float(revenue) * 100, 2) if revenue else 0.0
        except Exception:
            return 0.0

    def fmt_yoy_pct(val):
        if val is None:
            return 'N.M.'
        return float(val)

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Income Statement'

    hdr_fill   = PatternFill('solid', fgColor='1F3864')
    grn_fill   = PatternFill('solid', fgColor='E2EFDA')
    ylw_fill   = PatternFill('solid', fgColor='FFF2CC')
    sub_fill   = PatternFill('solid', fgColor='F2F2F2')
    tot_fill   = PatternFill('solid', fgColor='1F3864')
    bold_white = Font(bold=True, color='FFFFFF')
    bold       = Font(bold=True)
    num_fmt    = '#,##0.00'
    col_count = 6 if compare_enabled else 6
    col_letters = [get_column_letter(i + 1) for i in range(col_count)]
    col_widths = [8, 32, 16, 16, 16, 14]
    for i, w in enumerate(col_widths):
        ws.column_dimensions[col_letters[i]].width = w

    title = 'งบกำไร-ขาดทุน'
    if compare_enabled and compare_fy:
        title += f' (เปรียบเทียบ {compare_fy.year_label})'
    ws.merge_cells('A1:F1')
    ws['A1'] = title
    ws['A1'].font = Font(bold=True, size=14)
    ws['A1'].alignment = Alignment(horizontal='center')
    ws.merge_cells('A2:F2')
    ws['A2'] = f'ณ วันที่ {date.today().strftime("%d/%m/%Y")} — %เปลี่ยนแปลงตามหลัก DBD: (ปีนี้-ปีก่อน)/ปีก่อน×100'
    ws['A2'].alignment = Alignment(horizontal='center')
    ws.append([])

    if compare_enabled:
        cur_label = report.get('current_fy_label') or 'ปีปัจจุบัน'
        prior_label = compare_fy.year_label if compare_fy else 'ปีเปรียบเทียบ'
        headers = ['รหัส', 'รายการ', cur_label, prior_label, 'เพิ่มขึ้น(ลดลง)', '%เปลี่ยนแปลง']
    else:
        headers = ['รหัส', 'รายการ', 'จริง (บาท)', 'งบประมาณ', 'ผลต่าง', '% รายได้']
    ws.append(headers)
    for c, h in zip(col_letters, headers):
        cell = ws[f'{c}4']
        cell.fill = hdr_fill
        cell.font = bold_white
        cell.alignment = Alignment(horizontal='center')

    def append_section_header(label, fill):
        ws.append([None, label, None, None, None, None])
        r = ws.max_row
        for c in col_letters:
            ws[f'{c}{r}'].fill = fill
            ws[f'{c}{r}'].font = bold

    def style_num_row(r, fill=None, use_bold=False):
        for ci, col in enumerate(col_letters):
            cell = ws[f'{col}{r}']
            if fill:
                cell.fill = fill
            if use_bold:
                cell.font = bold
            if ci >= 2:
                if isinstance(cell.value, (int, float)):
                    cell.number_format = num_fmt
                cell.alignment = Alignment(horizontal='right')

    def append_item(item, sign=1):
        if compare_enabled:
            ws.append([
                item['code'], item['name'],
                float(item.get('balance') or 0) * sign,
                float(item.get('prior_balance') or 0) * sign,
                float(item.get('yoy_change') or 0) * sign,
                fmt_yoy_pct(item.get('yoy_pct')),
            ])
        else:
            bal = float(item.get('balance') or 0) * sign
            bud = float(item.get('budget') or 0) if item.get('budget') else None
            var = float(item.get('variance') or 0) * sign if item.get('budget') else None
            ws.append([item['code'], item['name'], bal, bud, var, pct(item.get('balance') or 0)])
        style_num_row(ws.max_row, sub_fill)

    def append_total_compare(label, actual, yoy, fill):
        ws.append([
            None, label, float(actual), float(yoy.get('prior') or 0),
            float(yoy.get('change') or 0), fmt_yoy_pct(yoy.get('pct')),
        ])
        style_num_row(ws.max_row, fill, use_bold=True)

    def append_total(label, actual, budget_val, var_val, pct_val, fill):
        ws.append([None, label, float(actual), float(budget_val), float(var_val), float(pct_val)])
        style_num_row(ws.max_row, fill, use_bold=True)

    append_section_header('รายได้', grn_fill)
    for item in revenue_items:
        append_item(item)
    if compare_enabled:
        append_total_compare('รวมรายได้', revenue, report.get('yoy_revenue') or {}, grn_fill)
    else:
        append_total('รวมรายได้', revenue, budget_revenue, var_revenue, 100.00, grn_fill)
    ws.append([])

    append_section_header('ต้นทุนขาย (COGS)', ylw_fill)
    for item in cogs_items:
        append_item(item)
    if compare_enabled:
        append_total_compare('รวมต้นทุนขาย', cogs, report.get('yoy_cogs') or {}, ylw_fill)
    else:
        append_total('รวมต้นทุนขาย', cogs, budget_cogs, var_cogs, pct(cogs), ylw_fill)
    ws.append([])

    if compare_enabled:
        append_total_compare('กำไรขั้นต้น', gross_profit, report.get('yoy_gross_profit') or {}, sub_fill)
    else:
        append_total('กำไรขั้นต้น', gross_profit, budget_gross_profit, var_gross_profit, pct(gross_profit), sub_fill)
    ws.append([])

    append_section_header('ค่าใช้จ่าย', ylw_fill)
    for item in expense_items:
        append_item(item)
    if compare_enabled:
        append_total_compare('รวมค่าใช้จ่าย', expenses, report.get('yoy_expenses') or {}, ylw_fill)
    else:
        append_total('รวมค่าใช้จ่าย', expenses, budget_expenses, var_expenses, pct(expenses), ylw_fill)
    ws.append([])

    if compare_enabled:
        append_total_compare('กำไรสุทธิ', net_profit, report.get('yoy_net_profit') or {}, tot_fill)
    else:
        append_total('กำไรสุทธิ', net_profit, budget_net_profit, var_net_profit, pct(net_profit), tot_fill)
    r = ws.max_row
    for col in col_letters:
        ws[f'{col}{r}'].font = bold_white

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_balance_sheet_excel(assets, liabilities, equity, net_profit, total_assets, total_liabilities, total_equity, report=None):
    import openpyxl
    report = report or {}
    compare_enabled = bool(report.get('compare_enabled'))
    compare_fy = report.get('compare_fy')
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Balance Sheet'
    title = report.get('statement_title') or 'งบดุล'
    hide_current_earnings = bool(report.get('proforma_closed'))
    if compare_enabled and compare_fy and not hide_current_earnings:
        title += f' (เปรียบเทียบ {compare_fy.year_label})'
    if compare_enabled:
        ws.append([title, '', '', '', ''])
        ws.append([f'ณ วันที่ {date.today().strftime("%d/%m/%Y")}', '', '', '', ''])
        ws.append([])
        prior_label = compare_fy.year_label if compare_fy else 'ปีก่อน'
        ws.append(['รายการ', 'ปีปัจจุบัน', prior_label, 'เพิ่มขึ้น(ลดลง)', '%เปลี่ยนแปลง'])

        def fmt_pct(val):
            return 'N.M.' if val is None else float(val)

        def append_line(label, current, prior, change, pct):
            ws.append([label, float(current or 0), float(prior or 0), float(change or 0), fmt_pct(pct)])

        ws.append(['สินทรัพย์', '', '', '', ''])
        for item in assets:
            if item.get('balance') or item.get('prior_balance'):
                append_line(
                    f"{item['code']} — {item['name']}",
                    item.get('balance'), item.get('prior_balance'),
                    item.get('yoy_change'), item.get('yoy_pct'),
                )
        yoy_a = report.get('yoy_total_assets') or {}
        append_line('รวมสินทรัพย์', total_assets, yoy_a.get('prior'), yoy_a.get('change'), yoy_a.get('pct'))
        ws.append(['หนี้สิน', '', '', '', ''])
        for item in liabilities:
            if item.get('balance') or item.get('prior_balance'):
                append_line(
                    f"{item['code']} — {item['name']}",
                    item.get('balance'), item.get('prior_balance'),
                    item.get('yoy_change'), item.get('yoy_pct'),
                )
        yoy_l = report.get('yoy_total_liabilities') or {}
        append_line('รวมหนี้สิน', total_liabilities, yoy_l.get('prior'), yoy_l.get('change'), yoy_l.get('pct'))
        ws.append(['ส่วนของผู้ถือหุ้น', '', '', '', ''])
        for item in equity:
            if item.get('balance') or item.get('prior_balance'):
                append_line(
                    f"{item['code']} — {item['name']}",
                    item.get('balance'), item.get('prior_balance'),
                    item.get('yoy_change'), item.get('yoy_pct'),
                )
        if not hide_current_earnings:
            yoy_np = report.get('yoy_net_profit') or {}
            append_line('กำไรสุทธิ', net_profit, yoy_np.get('prior'), yoy_np.get('change'), yoy_np.get('pct'))
        yoy_e = report.get('yoy_total_equity') or {}
        append_line('รวมส่วนของผู้ถือหุ้น', total_equity, yoy_e.get('prior'), yoy_e.get('change'), yoy_e.get('pct'))
        financing_total = (total_liabilities or 0) + (total_equity or 0)
        prior_financing = report.get('prior_bs_financing_total') or 0
        append_line(
            'รวมหนี้สินและส่วนของผู้ถือหุ้น',
            financing_total,
            prior_financing,
            financing_total - prior_financing,
            None,
        )
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 28
        for row in ws.iter_rows(min_row=4, max_col=5):
            for cell in row[1:]:
                if isinstance(cell.value, (int, float)):
                    cell.number_format = '#,##0.00'
    else:
        ws.append([title, ''])
        ws.append([f'ณ วันที่ {date.today().strftime("%d/%m/%Y")}', ''])
        ws.append([])
        ws.append(['สินทรัพย์', ''])
        for item in assets:
            if item['balance']:
                ws.append([f"{item['code']} — {item['name']}", float(item['balance'])])
        ws.append(['รวมสินทรัพย์', float(total_assets)])
        ws.append(['หนี้สิน', ''])
        for item in liabilities:
            if item['balance']:
                ws.append([f"{item['code']} — {item['name']}", float(item['balance'])])
        ws.append(['รวมหนี้สิน', float(total_liabilities)])
        ws.append(['ส่วนของผู้ถือหุ้น', ''])
        for item in equity:
            if item['balance']:
                ws.append([f"{item['code']} — {item['name']}", float(item['balance'])])
        if not hide_current_earnings:
            ws.append(['กำไรสุทธิ', float(net_profit)])
        ws.append(['รวมส่วนของผู้ถือหุ้น', float(total_equity)])
        ws.append(['รวมหนี้สินและส่วนของผู้ถือหุ้น', float((total_liabilities or 0) + (total_equity or 0))])
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 36
        for row in ws.iter_rows(min_row=1, max_col=2):
            for cell in row:
                if isinstance(cell.value, (int, float)):
                    cell.number_format = '#,##0.00'
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_proforma_balance_sheet_excel(report):
    import openpyxl
    report = report or {}
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'งบดุลประมาณการ'
    title = report.get('statement_title') or 'งบดุลประมาณการ (เสมือนปิดงบ — ไม่บันทึกรายการบัญชี)'
    ws.append([title, '', '', '', ''])
    ws.append([f'ณ วันที่ {date.today().strftime("%d/%m/%Y")}', '', '', '', ''])
    ws.append(['จำนวนเงินคงเหลือ = ยอดยกมา + ยอดงวดนี้ · กำไรสุทธิโอนเข้ากำไรสะสมในคอลัมน์ยอดงวดนี้แล้ว', '', '', '', ''])
    ws.append([])
    ws.append(['รหัส', 'รายการ', 'ยอดยกมา', 'ยอดงวดนี้', 'จำนวนเงินคงเหลือ'])

    def append_item(item):
        ws.append([
            item.get('code') or '',
            item.get('name') or '',
            float(item.get('opening_balance') or 0),
            float(item.get('period_movement') or 0),
            float(item.get('remaining') or item.get('balance') or 0),
        ])

    def append_total(label, opening, period, remaining):
        ws.append([
            '',
            label,
            float(opening or 0),
            float(period or 0),
            float(remaining or 0),
        ])

    ws.append(['', 'สินทรัพย์', '', '', ''])
    for item in report.get('proforma_assets') or []:
        append_item(item)
    append_total(
        'รวมสินทรัพย์',
        report.get('proforma_total_assets_opening'),
        report.get('proforma_total_assets_period'),
        report.get('proforma_total_assets'),
    )
    ws.append(['', 'หนี้สิน', '', '', ''])
    for item in report.get('proforma_liabilities') or []:
        append_item(item)
    append_total(
        'รวมหนี้สิน',
        report.get('proforma_total_liabilities_opening'),
        report.get('proforma_total_liabilities_period'),
        report.get('proforma_total_liabilities'),
    )
    ws.append(['', 'ส่วนของผู้ถือหุ้น (เสมือนปิดงบ)', '', '', ''])
    for item in report.get('proforma_equity') or []:
        append_item(item)
    append_total(
        'รวมส่วนของผู้ถือหุ้น',
        report.get('proforma_total_equity_opening'),
        report.get('proforma_total_equity_period'),
        report.get('proforma_total_equity'),
    )
    append_total(
        'รวมหนี้สินและส่วนของผู้ถือหุ้น',
        report.get('proforma_financing_opening'),
        report.get('proforma_financing_period'),
        report.get('proforma_financing_total'),
    )
    append_total(
        'ผลต่าง (สินทรัพย์ − หนี้สินและทุน)',
        report.get('proforma_difference_opening'),
        report.get('proforma_difference_period'),
        report.get('proforma_difference'),
    )
    widths = {'A': 14, 'B': 48, 'C': 18, 'D': 18, 'E': 22}
    for col, width in widths.items():
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=5, max_col=5):
        for cell in row[2:]:
            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0.00'
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_cash_flow_excel(cash_accounts, operating_cash_flow, investing_cash_flow, financing_cash_flow, net_cash_flow, total_cash):
    import openpyxl
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Cash Flow'
    ws.append(['งบกระแสเงินสด', ''])
    ws.append([f'ณ วันที่ {date.today().strftime("%d/%m/%Y")}', ''])
    ws.append([])
    ws.append(['รายการ', 'จำนวน'])
    ws.append(['กระแสเงินสดจากกิจกรรมดำเนินงาน', float(operating_cash_flow)])
    ws.append(['กระแสเงินสดจากกิจกรรมลงทุน', float(investing_cash_flow)])
    ws.append(['กระแสเงินสดจากกิจกรรมจัดหาเงิน', float(financing_cash_flow)])
    ws.append(['กระแสเงินสดสุทธิ', float(net_cash_flow)])
    ws.append([])
    ws.append(['เงินสดและรายการเทียบเท่าเงินสด', ''])
    for item in cash_accounts:
        if item['balance']:
            ws.append([f"{item['code']} — {item['name']}", float(item['balance'])])
    ws.append(['รวมเงินสดและรายการเทียบเท่าเงินสด', float(total_cash)])
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 40
    for row in ws.iter_rows(min_row=1, max_col=2):
        for cell in row:
            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0.00'
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _fmt_ratio_export(value, unit='pct'):
    if value is None:
        return 'N/A'
    try:
        amount = Decimal(str(value))
    except Exception:
        return 'N/A'
    if unit == 'x':
        return f'{amount:,.3f}x'
    if unit == 'days':
        return f'{amount:,.1f}'
    return f'{amount:,.2f}%'


def export_financial_ratios_excel(report, *, fy_label='', compare_label=''):
    """Export financial ratio analysis workbook."""
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill, Border, Side

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Financial Ratios'

    header_fill = PatternFill('solid', fgColor='17385D')
    header_font = Font(color='FFFFFF', bold=True)
    thin = Border(
        left=Side(style='thin', color='B0BEC5'),
        right=Side(style='thin', color='B0BEC5'),
        top=Side(style='thin', color='B0BEC5'),
        bottom=Side(style='thin', color='B0BEC5'),
    )
    compare = bool(report.get('compare_enabled') and compare_label)

    ws.append(['การวิเคราะห์อัตราส่วนทางการเงิน'])
    ws['A1'].font = Font(bold=True, size=14, color='17385D')
    period = fy_label or 'ปีปัจจุบัน'
    if compare:
        period = f'{fy_label or "ปีปัจจุบัน"} เปรียบเทียบกับ {compare_label}'
    ws.append([period])
    ws.append([f'ณ วันที่ {date.today().strftime("%d/%m/%Y")}'])
    ws.append([])

    inputs = report.get('ratio_inputs') or {}
    ws.append(['ข้อมูลฐานที่ใช้คำนวณ', 'จำนวน (บาท)'])
    for label, key in [
        ('รายได้', 'revenue'),
        ('ต้นทุนขาย', 'cogs'),
        ('ค่าใช้จ่าย', 'expenses'),
        ('กำไรขั้นต้น', 'gross_profit'),
        ('กำไรสุทธิ', 'net_profit'),
        ('สินทรัพย์รวม', 'total_assets'),
        ('หนี้สินรวม', 'total_liabilities'),
        ('ส่วนของผู้ถือหุ้น', 'total_equity'),
        ('เงินสดและรายการเทียบเท่า', 'total_cash'),
        ('สินทรัพย์หมุนเวียน', 'current_assets'),
        ('สินค้าคงเหลือ', 'inventory'),
        ('หนี้สินหมุนเวียน', 'current_liabilities'),
    ]:
        val = inputs.get(key)
        ws.append([label, float(val) if val is not None else 0])
    ws.append([])

    headers = ['กลุ่ม', 'อัตราส่วน', 'ชื่ออังกฤษ', 'สูตร', 'ปีนี้']
    if compare:
        headers += [compare_label or 'ปีก่อน', 'เปลี่ยนแปลง']
    headers.append('หมายเหตุ')
    ws.append(headers)
    header_row = ws.max_row
    for cell in ws[header_row]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(wrap_text=True, vertical='center')

    for group in report.get('ratio_groups') or []:
        for ratio in group.get('ratios') or []:
            row = [
                group.get('title_th') or '',
                ratio.get('name_th') or '',
                ratio.get('name_en') or '',
                ratio.get('formula') or '',
                _fmt_ratio_export(ratio.get('value'), ratio.get('unit') or 'pct'),
            ]
            if compare:
                row.append(_fmt_ratio_export(ratio.get('prior'), ratio.get('unit') or 'pct'))
                change = ratio.get('change')
                if change is None:
                    row.append('—')
                else:
                    sign = '+' if change > 0 else ''
                    row.append(f"{sign}{_fmt_ratio_export(change, ratio.get('unit') or 'pct')}")
            row.append(ratio.get('note') or '')
            ws.append(row)
            for cell in ws[ws.max_row]:
                cell.border = thin
                cell.alignment = Alignment(wrap_text=True, vertical='center')

    widths = [28, 36, 22, 42, 14]
    if compare:
        widths += [14, 14]
    widths.append(28)
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=idx).column_letter].width = width

    # Highlight sheet
    ws2 = wb.create_sheet('Highlights')
    ws2.append(['ไฮไลต์อัตราส่วนสำคัญ'])
    ws2['A1'].font = Font(bold=True, size=12, color='17385D')
    ws2.append(['อัตราส่วน', 'ปีนี้', 'ปีก่อน' if compare else '', 'เปลี่ยนแปลง' if compare else ''])
    for cell in ws2[2]:
        cell.fill = header_fill
        cell.font = header_font
    for ratio in report.get('ratio_highlights') or []:
        row = [
            f"{ratio.get('name_th')} ({ratio.get('name_en')})",
            _fmt_ratio_export(ratio.get('value'), ratio.get('unit') or 'pct'),
        ]
        if compare:
            row.append(_fmt_ratio_export(ratio.get('prior'), ratio.get('unit') or 'pct'))
            change = ratio.get('change')
            if change is None:
                row.append('—')
            else:
                sign = '+' if change > 0 else ''
                row.append(f"{sign}{_fmt_ratio_export(change, ratio.get('unit') or 'pct')}")
        ws2.append(row)
    for col in ws2.columns:
        ws2.column_dimensions[col[0].column_letter].width = 40

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_financial_ratios_pdf(report, *, company_name='', fy_label='', compare_label=''):
    """PDF of financial ratio analysis (A4 portrait)."""
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=12 * mm, rightMargin=12 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
    )
    compare = bool(report.get('compare_enabled') and compare_label)
    period = fy_label or 'ปีปัจจุบัน'
    if compare:
        period = f'{fy_label or "ปีปัจจุบัน"} vs {compare_label}'
    subtitle = [
        company_name or '—',
        period,
        f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}",
    ]
    story = []
    _build_pdf_report_header(story, fn, fnb, 'การวิเคราะห์อัตราส่วนทางการเงิน', subtitle)

    cell = ParagraphStyle('rcell', fontName=fn, fontSize=8, leading=10)
    hdr = ParagraphStyle('rhdr', fontName=fnb, fontSize=8, leading=10, textColor=colors.white)
    section = ParagraphStyle('rsec', fontName=fnb, fontSize=9, leading=11, textColor=colors.HexColor('#17385D'))
    muted = ParagraphStyle('rmuted', fontName=fn, fontSize=7.5, leading=9, textColor=colors.grey)

    # Highlights
    story.append(Paragraph('ไฮไลต์', section))
    story.append(Spacer(1, 3 * mm))
    hi_headers = [
        Paragraph('อัตราส่วน', hdr),
        Paragraph('ปีนี้', hdr),
    ]
    if compare:
        hi_headers += [Paragraph(compare_label or 'ปีก่อน', hdr), Paragraph('Δ', hdr)]
    hi_data = [hi_headers]
    for ratio in report.get('ratio_highlights') or []:
        row = [
            Paragraph(f"{ratio.get('name_th')}<br/><font size='7' color='#64748b'>{ratio.get('name_en')}</font>", cell),
            Paragraph(_fmt_ratio_export(ratio.get('value'), ratio.get('unit') or 'pct'), cell),
        ]
        if compare:
            row.append(Paragraph(_fmt_ratio_export(ratio.get('prior'), ratio.get('unit') or 'pct'), cell))
            change = ratio.get('change')
            if change is None:
                delta = '—'
            else:
                sign = '+' if change > 0 else ''
                delta = f"{sign}{_fmt_ratio_export(change, ratio.get('unit') or 'pct')}"
            row.append(Paragraph(delta, cell))
        hi_data.append(row)
    hi_widths = [90 * mm, 30 * mm] + ([30 * mm, 28 * mm] if compare else [])
    hi_table = Table(hi_data, colWidths=hi_widths, repeatRows=1)
    hi_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (1, 1), (-1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(hi_table)
    story.append(Spacer(1, 6 * mm))

    inputs = report.get('ratio_inputs') or {}
    story.append(Paragraph(
        f"ฐาน: รายได้ {_fmt_decimal(inputs.get('revenue'))} · "
        f"กำไรขั้นต้น {_fmt_decimal(inputs.get('gross_profit'))} · "
        f"กำไรสุทธิ {_fmt_decimal(inputs.get('net_profit'))} · "
        f"สินทรัพย์ {_fmt_decimal(inputs.get('total_assets'))} · "
        f"ทุน {_fmt_decimal(inputs.get('total_equity'))}",
        muted,
    ))
    story.append(Spacer(1, 4 * mm))

    for group in report.get('ratio_groups') or []:
        story.append(Paragraph(group.get('title_th') or '', section))
        story.append(Spacer(1, 2 * mm))
        headers = [
            Paragraph('อัตราส่วน', hdr),
            Paragraph('สูตร', hdr),
            Paragraph('ปีนี้', hdr),
        ]
        if compare:
            headers += [Paragraph(compare_label or 'ปีก่อน', hdr), Paragraph('Δ', hdr)]
        data = [headers]
        for ratio in group.get('ratios') or []:
            name = ratio.get('name_th') or ''
            if ratio.get('note'):
                name = f"{name}<br/><font size='6.5' color='#64748b'>{ratio.get('note')}</font>"
            row = [
                Paragraph(name, cell),
                Paragraph(ratio.get('formula') or '', muted),
                Paragraph(_fmt_ratio_export(ratio.get('value'), ratio.get('unit') or 'pct'), cell),
            ]
            if compare:
                row.append(Paragraph(_fmt_ratio_export(ratio.get('prior'), ratio.get('unit') or 'pct'), cell))
                change = ratio.get('change')
                if change is None:
                    delta = '—'
                else:
                    sign = '+' if change > 0 else ''
                    delta = f"{sign}{_fmt_ratio_export(change, ratio.get('unit') or 'pct')}"
                row.append(Paragraph(delta, cell))
            data.append(row)
        col_w = [52 * mm, 70 * mm, 22 * mm] + ([22 * mm, 20 * mm] if compare else [])
        table = Table(data, colWidths=col_w, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('ALIGN', (2, 1), (-1, -1), 'RIGHT'),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('GRID', (0, 0), (-1, -1), 0.25, colors.grey),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F8FAFC')]),
            ('LEFTPADDING', (0, 0), (-1, -1), 2),
            ('RIGHTPADDING', (0, 0), (-1, -1), 2),
            ('TOPPADDING', (0, 0), (-1, -1), 2),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(table)
        story.append(Spacer(1, 5 * mm))

    story.append(Paragraph(
        'หมายเหตุ: N/A = หารด้วยศูนย์ · สินทรัพย์หมุนเวียนโดยประมาณจากบัญชี 11–14xx · '
        'หนี้สินหมุนเวียนจาก 21xx · ใช้เพื่อวิเคราะห์ภายใน',
        muted,
    ))
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def export_monthly_vat_excel(report):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Monthly VAT'

    ws.append(['รายงานภาษีซื้อ-ภาษีขายประจำเดือน'])
    ws.append([f"งวด {report['tax_month_label']} ({report['tax_period_start'].strftime('%d/%m/%Y')} - {report['tax_period_end'].strftime('%d/%m/%Y')})"])
    ws.append([])
    ws.append(['สรุป', 'ยอดก่อนภาษี', 'VAT', 'ยอดรวม'])
    ws.append(['ภาษีขาย', float(report['sales_taxable_total']), float(report['sales_vat_total']), float(report['sales_total'])])
    ws.append(['ภาษีซื้อ', float(report['purchase_taxable_total']), float(report['purchase_vat_total']), float(report['purchase_total'])])
    ws.append(['VAT สุทธิ (ขาย-ซื้อ)', '', float(report['net_vat_payable']), ''])
    ws.append(['ภาษีที่ชำระเกินยกมา', '', float(report.get('vat_excess_brought_forward') or 0), ''])
    ws.append(['ยอดที่ต้องชำระใหม่', '', float(report.get('vat_amount_to_pay') or 0), ''])
    ws.append(['ภาษีที่ชำระเกินยกไป', '', float(report.get('vat_excess_carry_forward') or 0), ''])
    ws.append([])

    def append_section(title, rows):
        ws.append([title])
        header_row = ws.max_row + 1
        ws.append(['วันที่', 'เลขที่เอกสาร', 'เลขที่บันทึกบัญชี', 'ชื่อคู่ค้า', 'เลขประจำตัวผู้เสียภาษี', 'สาขา', 'ยอดก่อนภาษี', 'VAT', 'ยอดรวม', 'สถานะ'])
        for row in rows:
            ws.append([
                row['date'].strftime('%d/%m/%Y'),
                row['doc_no'],
                row.get('gl_entry_no') or '',
                row['party_name'],
                row['tax_id'],
                row.get('branch_code') or '00000',
                float(row['taxable_amount']),
                float(row['vat']),
                float(row['total']),
                row['status'],
            ])
        return header_row

    header_rows = [4, append_section('ภาษีขาย', report['sales_vat_rows'])]
    ws.append([])
    header_rows.append(append_section('ภาษีซื้อ', report['purchase_vat_rows']))

    header_fill = PatternFill('solid', fgColor='17385D')
    for row_idx in header_rows:
        for cell in ws[row_idx]:
            cell.fill = header_fill
            cell.font = Font(color='FFFFFF', bold=True)
            cell.alignment = Alignment(horizontal='center')

    for row_idx in [1, 2, 9 + len(report['sales_vat_rows'])]:
        for cell in ws[row_idx]:
            cell.font = Font(bold=True)

    for row in ws.iter_rows(min_row=5):
        for cell in row:
            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0.00'
                cell.alignment = Alignment(horizontal='right')

    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 42)

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


RD_PREP_DELIMITER = '|'

RD_PREP_SALES_HEADERS = [
    'ลำดับที่',
    'วัน',
    'เดือน',
    'ปี',
    'เลขที่ใบกำกับภาษี',
    'ชื่อผู้ซื้อสินค้า/ผู้รับบริการ',
    'เลขประจำตัวผู้เสียภาษี',
    'สาขา',
    'มูลค่าสินค้าหรือบริการ',
    'ภาษีขาย',
]

RD_PREP_PURCHASE_HEADERS = [
    'ลำดับที่',
    'วัน',
    'เดือน',
    'ปี',
    'เลขที่ใบกำกับภาษี',
    'ชื่อผู้ขายสินค้า/ผู้ให้บริการ',
    'เลขประจำตัวผู้เสียภาษี',
    'สาขา',
    'มูลค่าสินค้าหรือบริการ',
    'ภาษีซื้อ',
]

RD_PREP_SUMMARY_HEADERS = [
    'ประเภทรายการ',
    'เลขประจำตัวผู้เสียภาษี',
    'สาขาที่',
    'เดือนที่ยื่น',
    'ปีพ.ศ.',
    'ยอดขายในเดือนนี้',
    'ยอดขายที่เสียภาษีในอัตราร้อยละ 0',
    'ภาษีชำระเกินยกมา',
    'ยอดขายที่ต้องเสียภาษี',
    'ภาษีขายเดือนนี้',
    'ยอดซื้อ',
    'ภาษีซื้อเดือนนี้',
    'ภาษีต้องชำระ',
    'ภาษีชำระเกิน',
    'เงินเพิ่ม',
    'เบี้ยปรับ',
    'ยอดชำระจริง',
]

RD_PREP_README = """คำแนะนำการนำเข้า RD Prep สำหรับแบบ ภ.พ.30
================================================

ไฟล์หลัก: vat_summary_rd_prep.txt
- ตามคู่มือ: นำภาษีชำระเกินยกมา มา map ที่ข้อ 3
- ข้อ 4 = ข้อ 1 − ข้อ 2 − ข้อ 3
- ข้อ 8/9 = |ภาษีขาย − ภาษีซื้อ|
- ตั้งค่า: ตัวคั่น | , เปิด "บรรทัดแรกชื่อคอลัมน์"
- สำนักงานใหญ่: สาขาที่ = 00000

ก่อนดาวน์โหลด: ตั้งเลขประจำตัวผู้เสียภาษี 13 หลักในเมนูตั้งค่าบริษัท
และตรวจยอดภาษีชำระเกินยกมาในรายงานภาษีซื้อ-ขาย

ไฟล์เสริม (ใบแนบรายการ):
- rdprep_sales_vat_*.txt
- rdprep_purchase_vat_*.txt
"""


def _split_tax_id_and_branch(tax_id_raw):
    if not tax_id_raw:
        return '', '00000'
    cleaned = re.sub(r'[^\d]', '', str(tax_id_raw))
    if len(cleaned) >= 18:
        return cleaned[:13], _format_rd_prep_branch(cleaned[13:18])
    if len(cleaned) >= 13:
        return cleaned[:13], '00000'
    return cleaned, '00000'


def _format_rd_prep_branch(branch):
    digits = re.sub(r'[^\d]', '', str(branch or ''))
    if not digits or set(digits) == {'0'}:
        return '00000'
    return digits.zfill(5)[-5:]


def _format_rd_prep_money(value):
    amount = Decimal(str(value or 0))
    return f'{amount:.2f}'


def _rd_prep_date_parts(value):
    if not value:
        return '', '', ''
    return (
        f'{value.day:02d}',
        f'{value.month:02d}',
        str(value.year + 543),
    )


def _rd_prep_vat_dataset(report, report_type):
    if report_type == 'sales':
        return report['sales_vat_rows'], RD_PREP_SALES_HEADERS
    if report_type == 'purchase':
        return report['purchase_vat_rows'], RD_PREP_PURCHASE_HEADERS
    raise ValueError(f'Unsupported RD Prep report type: {report_type}')


def _build_rd_prep_vat_records(report, report_type):
    rows, headers = _rd_prep_vat_dataset(report, report_type)
    records = []
    for seq, row in enumerate(rows, start=1):
        tax_id, branch_from_tax = _split_tax_id_and_branch(row.get('tax_id'))
        branch = _format_rd_prep_branch(row.get('branch_code') or branch_from_tax)
        day, month, year = _rd_prep_date_parts(row['date'])
        records.append([
            str(seq),
            day,
            month,
            year,
            str(row.get('doc_no') or ''),
            str(row.get('party_name') or '').replace('|', ' '),
            tax_id,
            branch,
            _format_rd_prep_money(row.get('taxable_amount')),
            _format_rd_prep_money(row.get('vat')),
        ])
    return headers, records


def _rd_prep_summary_amounts(report):
    """
    ข้อ 8 = ภาษีต้องชำระ, ข้อ 9 = ภาษีชำระเกิน, ยอดชำระจริง = ข้อ 8 (หรือ 0)
    ต้องเท่ากับ |ภาษีขาย − ภาษีซื้อ| — ไม่หักภาษีชำระเกินยกมาในไฟล์นี้
    """
    zero = Decimal('0.00')
    sales_vat = Decimal(str(report.get('sales_vat_total') or 0)).quantize(Decimal('0.01'))
    purchase_vat = Decimal(str(report.get('purchase_vat_total') or 0)).quantize(Decimal('0.01'))
    net = (sales_vat - purchase_vat).quantize(Decimal('0.01'))
    if net >= zero:
        return net, zero, net
    return zero, abs(net), zero


def export_rd_prep_vat_summary_txt(report, company_setting=None, entry_type='1'):
    tax_id_raw = getattr(company_setting, 'tax_id', '') if company_setting else ''
    tax_id, branch = _split_tax_id_and_branch(tax_id_raw)
    period_start = report['tax_period_start']
    zero = Decimal('0.00')
    # ตามคู่มือ RD Prep: ภาษีชำระเกินยกมา → ข้อ 3, ข้อ 4 = ข้อ1 − ข้อ2 − ข้อ3
    sales_this_month = Decimal(str(report.get('sales_taxable_total') or 0)).quantize(Decimal('0.01'))
    sales_zero_rated = zero  # ข้อ 2
    excess_bf = Decimal(str(report.get('vat_excess_brought_forward') or 0)).quantize(Decimal('0.01'))
    if excess_bf < zero:
        excess_bf = zero
    taxable_sales = (sales_this_month - sales_zero_rated - excess_bf).quantize(Decimal('0.01'))  # ข้อ 4
    if taxable_sales < zero:
        taxable_sales = zero

    purchase_base = Decimal(str(report.get('purchase_taxable_total') or 0)).quantize(Decimal('0.01'))
    sales_vat = Decimal(str(report.get('sales_vat_total') or 0)).quantize(Decimal('0.01'))
    purchase_vat = Decimal(str(report.get('purchase_vat_total') or 0)).quantize(Decimal('0.01'))
    vat_payable, vat_excess, actual_payment = _rd_prep_summary_amounts(report)
    record = [
        str(entry_type),
        tax_id,
        branch,
        f'{period_start.month:02d}',
        str(period_start.year + 543),
        _format_rd_prep_money(sales_this_month),
        _format_rd_prep_money(sales_zero_rated),
        _format_rd_prep_money(excess_bf),
        _format_rd_prep_money(taxable_sales),
        _format_rd_prep_money(sales_vat),
        _format_rd_prep_money(purchase_base),
        _format_rd_prep_money(purchase_vat),
        _format_rd_prep_money(vat_payable),
        _format_rd_prep_money(vat_excess),
        _format_rd_prep_money(zero),
        _format_rd_prep_money(zero),
        _format_rd_prep_money(actual_payment),
    ]
    lines = [
        RD_PREP_DELIMITER.join(RD_PREP_SUMMARY_HEADERS),
        RD_PREP_DELIMITER.join(record),
    ]
    return '\r\n'.join(lines).encode('utf-8-sig')


def export_rd_prep_vat_txt(report, report_type):
    headers, records = _build_rd_prep_vat_records(report, report_type)
    lines = [RD_PREP_DELIMITER.join(headers)]
    lines.extend(RD_PREP_DELIMITER.join(record) for record in records)
    return '\r\n'.join(lines).encode('utf-8-sig')


def export_rd_prep_vat_csv(report, report_type):
    headers, records = _build_rd_prep_vat_records(report, report_type)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\r\n')
    writer.writerow(headers)
    writer.writerows(records)
    return buf.getvalue().encode('utf-8-sig')


def export_rd_prep_vat_zip(report, company_setting=None):
    month = report['tax_month_value']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            'vat_summary_rd_prep.txt',
            export_rd_prep_vat_summary_txt(report, company_setting),
        )
        archive.writestr(
            f'rdprep_sales_vat_{month}.txt',
            export_rd_prep_vat_txt(report, 'sales'),
        )
        archive.writestr(
            f'rdprep_purchase_vat_{month}.txt',
            export_rd_prep_vat_txt(report, 'purchase'),
        )
        archive.writestr('README.txt', RD_PREP_README.encode('utf-8-sig'))
    buf.seek(0)
    return buf.getvalue()


def export_account_ledger_excel(account, ledger_rows):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    _write_account_ledger_excel_sheet(ws, account, ledger_rows, title='Account Ledger')
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _write_account_ledger_excel_sheet(ws, account, ledger_rows, title=None):
    from openpyxl.styles import Alignment, Font, PatternFill

    ws.title = (title or f'{account.code}')[:31]
    ws.append(['สมุดบัญชีแยกประเภท'])
    ws.append([f'{account.code} - {account.name}'])
    ws.append([])
    ws.append(['วันที่', 'เลขที่', 'รายการ', 'รายละเอียด', 'เดบิต', 'เครดิต', 'ยอดคงเหลือ'])
    for row in ledger_rows:
        ws.append([
            row['line'].journal.jdate.strftime('%d/%m/%Y') if getattr(row['line'].journal, 'jdate', None) else str(row['line'].journal.jdate),
            row['line'].journal.entry_no,
            row['line'].journal.description,
            row['line'].description,
            float(row['line'].debit),
            float(row['line'].credit),
            float(row['running_balance']),
        ])
    for cell in ws[4]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 40)
    for row in ws.iter_rows(min_row=5, min_col=5, max_col=7):
        for cell in row:
            cell.number_format = '#,##0.00'
            cell.alignment = Alignment(horizontal='right')


def export_account_ledgers_excel(ledger_packs):
    """Export multiple account ledgers into one workbook (one sheet per account)."""
    import openpyxl

    if not ledger_packs:
        return b''
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    used_names = set()
    for account, ledger_rows in ledger_packs:
        base = f'{account.code}'[:31] or 'Ledger'
        sheet_name = base
        suffix = 2
        while sheet_name in used_names:
            sheet_name = f'{base[:28]}-{suffix}'[:31]
            suffix += 1
        used_names.add(sheet_name)
        ws = wb.create_sheet(sheet_name)
        _write_account_ledger_excel_sheet(ws, account, ledger_rows, title=sheet_name)
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_account_ledger_pdf(account, ledger_rows, company_setting=None):
    company_name = (getattr(company_setting, 'company_name', '') or '').strip()
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    page_size = landscape(A4)
    margin = 12 * mm
    doc = SimpleDocTemplate(
        buf, pagesize=page_size, leftMargin=margin, rightMargin=margin, topMargin=12 * mm, bottomMargin=12 * mm,
    )
    story = []
    _build_pdf_report_header(
        story,
        fn,
        fnb,
        'สมุดบัญชีแยกประเภท',
        [
            company_name or '—',
            f'{account.code} — {account.name}',
            f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}",
        ],
    )
    cell_style = ParagraphStyle(f'led{account.code}cell', fontName=fn, fontSize=8, leading=10)
    header_style = ParagraphStyle(f'led{account.code}hdr', fontName=fnb, fontSize=8, leading=10, textColor=colors.white)
    data = [[
        Paragraph('วันที่', header_style),
        Paragraph('เลขที่', header_style),
        Paragraph('รายการ', header_style),
        Paragraph('รายละเอียด', header_style),
        Paragraph('เดบิต', header_style),
        Paragraph('เครดิต', header_style),
        Paragraph('ยอดคงเหลือ', header_style),
    ]]
    total_dr = Decimal('0.00')
    total_cr = Decimal('0.00')
    for row in ledger_rows:
        line = row['line']
        total_dr += Decimal(str(line.debit or 0))
        total_cr += Decimal(str(line.credit or 0))
        data.append([
            Paragraph(line.journal.jdate.strftime('%d/%m/%Y'), cell_style),
            Paragraph(line.journal.entry_no or '—', cell_style),
            Paragraph(line.journal.description or '—', cell_style),
            Paragraph(line.description or '—', cell_style),
            Paragraph(_fmt_decimal(line.debit), cell_style),
            Paragraph(_fmt_decimal(line.credit), cell_style),
            Paragraph(_fmt_decimal(row['running_balance']), cell_style),
        ])
    if not ledger_rows:
        data.append([
            Paragraph('—', cell_style),
            Paragraph('—', cell_style),
            Paragraph('ยังไม่มีรายการในบัญชีนี้', cell_style),
            Paragraph('—', cell_style),
            Paragraph('0.00', cell_style),
            Paragraph('0.00', cell_style),
            Paragraph('0.00', cell_style),
        ])
    bold_style = ParagraphStyle(f'led{account.code}tot', fontName=fnb, fontSize=8, leading=10)
    data.append([
        '', '', '',
        Paragraph('รวม', bold_style),
        Paragraph(_fmt_decimal(total_dr), bold_style),
        Paragraph(_fmt_decimal(total_cr), bold_style),
        '',
    ])
    col_widths = _pdf_col_widths(page_size, margin, [1.1, 1.3, 2.6, 2.4, 1.2, 1.2, 1.3])
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E7F1FF')),
        ('ALIGN', (4, 0), (-1, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 4),
        ('RIGHTPADDING', (0, 0), (-1, -1), 4),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def export_account_ledgers_pdf(ledger_packs, company_setting=None):
    pdf_chunks = []
    for account, ledger_rows in ledger_packs:
        pdf_chunks.append(export_account_ledger_pdf(account, ledger_rows, company_setting))
    return _merge_pdf_bytes_list(pdf_chunks)


def export_stock_moves_excel(moves):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Stock Movements'
    ws.append(['วันที่', 'สินค้า', 'ประเภท', 'จำนวน', 'ต้นทุน', 'Lot/Batch', 'อ้างอิง', 'หมายเหตุ'])
    for move in moves:
        ws.append([
            str(move.sdate),
            f'{move.product.code} — {move.product.name}',
            move.get_move_type_display(),
            float(move.qty),
            float(move.cost),
            getattr(move, 'lot_number', '') or '',
            f'{move.ref_type} {move.ref_id}'.strip(),
            move.note,
        ])
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 40)
    for row in ws.iter_rows(min_row=2, min_col=4, max_col=5):
        for cell in row:
            cell.number_format = '#,##0.00'
            cell.alignment = Alignment(horizontal='right')
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_trial_balance_pdf(rows, total_dr, total_cr, total_opening=None, total_ending=None):
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12*mm, rightMargin=12*mm, topMargin=12*mm, bottomMargin=12*mm)
    story = [
        Paragraph('Trial Balance — งบทดลอง', ParagraphStyle('h', fontName=fnb, fontSize=14, textColor=colors.HexColor('#17385D'), spaceAfter=4)),
        Paragraph(f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}", ParagraphStyle('s', fontName=fn, fontSize=9, textColor=colors.grey, spaceAfter=10)),
    ]
    if total_opening is None:
        total_opening = sum(Decimal(str(row.get('opening_balance') or 0)) for row in rows)
    if total_ending is None:
        total_ending = sum(Decimal(str(row.get('ending_balance', row.get('balance') or 0))) for row in rows)
    data = [['รหัส', 'ชื่อบัญชี', 'ประเภท', 'ยอดยกมาต้นงวด', 'เดบิต', 'เครดิต', 'ยอดยกมางวดนี้']]
    for row in rows:
        opening = Decimal(str(row.get('opening_balance') or 0))
        ending = Decimal(str(row.get('ending_balance', row.get('balance') or 0)))
        data.append([
            row['code'], row['name'], row['type'],
            f"{opening:,.2f}", f"{row['debit']:,.2f}", f"{row['credit']:,.2f}", f"{ending:,.2f}",
        ])
    data.append([
        '', 'รวมทั้งสิ้น', '',
        f"{total_opening:,.2f}", f"{total_dr:,.2f}", f"{total_cr:,.2f}", f"{total_ending:,.2f}",
    ])
    table = Table(data, colWidths=[18*mm, 55*mm, 22*mm, 28*mm, 28*mm, 28*mm, 28*mm], repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn), ('FONTNAME', (0, 0), (-1, 0), fnb), ('FONTNAME', (0, -1), (-1, -1), fnb),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E7F1FF')), ('ALIGN', (3, 0), (-1, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey), ('FONTSIZE', (0, 0), (-1, -1), 8),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def _build_pdf_report_header(story, fn, fnb, title, subtitle_lines=None):
    story.append(Paragraph(title, ParagraphStyle('h', fontName=fnb, fontSize=14, textColor=colors.HexColor('#17385D'), spaceAfter=4)))
    for line in subtitle_lines or []:
        story.append(Paragraph(line, ParagraphStyle('s', fontName=fn, fontSize=9, textColor=colors.grey, spaceAfter=2)))
    story.append(Spacer(1, 8))


def _pdf_col_widths(page_size, margin_mm, ratios):
    usable = page_size[0] - (2 * margin_mm)
    total = sum(ratios)
    return [usable * ratio / total for ratio in ratios]


def export_job_cost_summary_pdf(rows, totals, company_name='', period_label='', gl_linked=False):
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    page_size = landscape(A4)
    margin = 10 * mm
    doc = SimpleDocTemplate(
        buf, pagesize=page_size, leftMargin=margin, rightMargin=margin, topMargin=10*mm, bottomMargin=10*mm,
    )
    subtitle = [
        company_name or '—',
        period_label or f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}",
        'เชื่อมโยงบัญชี GL' if gl_linked else 'ไม่เชื่อมโยงบัญชี',
    ]
    story = []
    _build_pdf_report_header(story, fn, fnb, 'รายงาน Job Costing — สรุปตามงาน', subtitle)
    cell_style = ParagraphStyle('cell', fontName=fn, fontSize=7, leading=9)
    header_style = ParagraphStyle('hdr', fontName=fnb, fontSize=7, leading=9, textColor=colors.white)
    data = [[
        Paragraph('เลขที่งาน', header_style),
        Paragraph('รายละเอียด', header_style),
        Paragraph('วัตถุดิบ', header_style),
        Paragraph('ค่าแรง', header_style),
        Paragraph('ค่าโสหุ้ย', header_style),
        Paragraph('อื่น ๆ', header_style),
        Paragraph('ต้นทุนรวม', header_style),
        Paragraph('รายได้', header_style),
        Paragraph('กำไร', header_style),
        Paragraph('% กำไร', header_style),
    ]]
    for row in rows:
        job = row['job']
        desc = job.description or (job.product.name if job.product else '') or '—'
        revenue_text = _fmt_decimal(row['revenue'])
        if row.get('revenue_is_estimated'):
            revenue_text = f"{revenue_text} (ประมาณการ)"
        data.append([
            Paragraph(job.job_no, cell_style),
            Paragraph(desc, cell_style),
            Paragraph(_fmt_decimal(row['material']), cell_style),
            Paragraph(_fmt_decimal(row['labor']), cell_style),
            Paragraph(_fmt_decimal(row['overhead']), cell_style),
            Paragraph(_fmt_decimal(row['other']), cell_style),
            Paragraph(_fmt_decimal(row['total_cost']), cell_style),
            Paragraph(revenue_text, cell_style),
            Paragraph(_fmt_decimal(row['profit']), cell_style),
            Paragraph(f"{row['margin_pct']:.2f}%", cell_style),
        ])
    if rows:
        bold_style = ParagraphStyle('bold', fontName=fnb, fontSize=7, leading=9)
        data.append([
            Paragraph('รวม', bold_style), Paragraph('', cell_style),
            Paragraph(_fmt_decimal(totals['material']), bold_style),
            Paragraph(_fmt_decimal(totals['labor']), bold_style),
            Paragraph(_fmt_decimal(totals['overhead']), bold_style),
            Paragraph(_fmt_decimal(totals['other']), bold_style),
            Paragraph(_fmt_decimal(totals['total_cost']), bold_style),
            Paragraph(_fmt_decimal(totals['revenue']), bold_style),
            Paragraph(_fmt_decimal(totals['profit']), bold_style),
            Paragraph('', cell_style),
        ])
    col_widths = _pdf_col_widths(page_size, margin, [1.0, 2.4, 1.0, 1.0, 1.0, 0.9, 1.1, 1.1, 1.1, 0.8])
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E7F1FF')),
        ('ALIGN', (2, 0), (-1, -1), 'RIGHT'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def export_job_cost_detail_pdf(detail_rows, detail_total, company_name='', period_label='', gl_linked=False):
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    page_size = landscape(A4)
    margin = 10 * mm
    doc = SimpleDocTemplate(
        buf, pagesize=page_size, leftMargin=margin, rightMargin=margin, topMargin=10*mm, bottomMargin=10*mm,
    )
    subtitle = [
        company_name or '—',
        period_label or f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}",
        'เชื่อมโยงบัญชี GL' if gl_linked else 'ไม่เชื่อมโยงบัญชี',
    ]
    story = []
    _build_pdf_report_header(story, fn, fnb, 'รายงาน Job Costing — แยกรายการ', subtitle)
    cell_style = ParagraphStyle('cell', fontName=fn, fontSize=7, leading=9)
    header_style = ParagraphStyle('hdr', fontName=fnb, fontSize=7, leading=9, textColor=colors.white)
    data = [[
        Paragraph('วันที่', header_style),
        Paragraph('เลขที่งาน', header_style),
        Paragraph('ประเภท', header_style),
        Paragraph('รายละเอียด', header_style),
        Paragraph('ผู้จำหน่าย', header_style),
        Paragraph('พนักงาน', header_style),
        Paragraph('จำนวนเงิน', header_style),
        Paragraph('อ้างอิง', header_style),
        Paragraph('GL', header_style),
    ]]
    for row in detail_rows:
        cost = row['cost']
        ref = ''
        if cost.ref_type:
            ref = cost.ref_type
            if cost.ref_id:
                ref = f'{ref}: {cost.ref_id}'
        data.append([
            Paragraph(cost.cdate.strftime('%d/%m/%Y'), cell_style),
            Paragraph(row['job'].job_no, cell_style),
            Paragraph(cost.get_cost_type_display(), cell_style),
            Paragraph(cost.description or '—', cell_style),
            Paragraph(row.get('supplier_name') or '—', cell_style),
            Paragraph(cost.employee.name if cost.employee else '—', cell_style),
            Paragraph(_fmt_decimal(cost.amount), cell_style),
            Paragraph(ref or '—', cell_style),
            Paragraph('✓' if row['posted_gl'] else '—', cell_style),
        ])
    if detail_rows:
        bold_style = ParagraphStyle('bold', fontName=fnb, fontSize=7, leading=9)
        data.append([
            Paragraph('', cell_style), Paragraph('', cell_style), Paragraph('', cell_style),
            Paragraph('', cell_style), Paragraph('', cell_style),
            Paragraph(f'รวม {len(detail_rows)} รายการ', bold_style),
            Paragraph(_fmt_decimal(detail_total), bold_style),
            Paragraph('', cell_style), Paragraph('', cell_style),
        ])
    col_widths = _pdf_col_widths(page_size, margin, [1.0, 1.0, 0.9, 2.2, 1.5, 1.3, 1.0, 1.5, 0.5])
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E7F1FF')),
        ('ALIGN', (6, 0), (6, -1), 'RIGHT'),
        ('ALIGN', (8, 0), (8, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
        ('TOPPADDING', (0, 0), (-1, -1), 3),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def export_product_detail_pdf(product, *, company_setting=None, recent_moves=None, detail_url=''):
    """PDF sheet for a single inventory product."""
    import os
    from decimal import Decimal
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image as RLImage

    def _collect_product_image_paths(max_images=4):
        paths = []
        seen = set()

        def _add(field):
            if not field or not getattr(field, 'name', None):
                return
            try:
                path = field.path
            except Exception:
                return
            if path and os.path.isfile(path) and path not in seen:
                paths.append(path)
                seen.add(path)

        _add(getattr(product, 'image', None))
        gallery = getattr(product, 'gallery_images', None)
        if gallery is not None:
            for item in gallery.all().order_by('sort_order', 'id')[:3]:
                _add(getattr(item, 'image', None))
        return paths[:max_images]

    def _append_product_images(story):
        image_paths = _collect_product_image_paths()
        if not image_paths:
            return
        story.append(Paragraph('รูปภาพสินค้า', ParagraphStyle(
            'pdImgH', fontName=fnb, fontSize=11, textColor=colors.HexColor('#17385D'), spaceAfter=6,
        )))
        usable_w = 165 * mm
        gap = 5 * mm
        box_h = 42 * mm
        count = len(image_paths)
        cols = min(count, 4)
        box_w = (usable_w - (cols - 1) * gap) / cols
        img_flowables = []
        for path in image_paths:
            try:
                img_flowables.append(RLImage(path, width=box_w, height=box_h, kind='bound'))
            except Exception:
                continue
        if not img_flowables:
            return
        if len(img_flowables) == 1:
            story.append(img_flowables[0])
        else:
            col_widths = [box_w] * len(img_flowables)
            img_table = Table([img_flowables], colWidths=col_widths, rowHeights=[box_h + 2 * mm])
            img_table.setStyle(TableStyle([
                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                ('LEFTPADDING', (0, 0), (-1, -1), 4),
                ('RIGHTPADDING', (0, 0), (-1, -1), 4),
                ('TOPPADDING', (0, 0), (-1, -1), 4),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ]))
            story.append(img_table)
        story.append(Spacer(1, 8))

    def _append_product_qr(story, detail_url):
        if not detail_url:
            return
        try:
            import qrcode
        except ImportError:
            story.append(Spacer(1, 8))
            story.append(Paragraph('ลิงก์หน้ารายละเอียด', label_style))
            story.append(Paragraph(detail_url.replace('&', '&amp;'), body_style))
            return
        qr_size = 40 * mm
        qr_buf = io.BytesIO()
        qrcode.make(detail_url).save(qr_buf, format='PNG')
        qr_buf.seek(0)
        qr_img = RLImage(qr_buf, width=qr_size, height=qr_size)
        qr_text = [
            Paragraph('QR Code', ParagraphStyle(
                'pdQrH', fontName=fnb, fontSize=11, textColor=colors.HexColor('#17385D'), spaceAfter=4,
            )),
            Paragraph('สแกนเพื่อเปิดหน้ารายละเอียดสินค้านี้', body_style),
            Spacer(1, 4),
            Paragraph(detail_url.replace('&', '&amp;'), body_style),
        ]
        qr_table = Table([[qr_img, qr_text]], colWidths=[qr_size + 8 * mm, 117 * mm])
        qr_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]))
        story.append(Spacer(1, 8))
        story.append(qr_table)

    buf = io.BytesIO()
    fn, fnb = _thai_font()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
    )
    company_name = (getattr(company_setting, 'company_name', '') or '').strip()
    story = []
    _build_pdf_report_header(
        story,
        fn,
        fnb,
        'รายละเอียดสินค้า',
        [
            company_name or '—',
            f'{product.code} — {product.name}',
            f"พิมพ์เมื่อ {date.today().strftime('%d/%m/%Y')}",
        ],
    )
    _append_product_images(story)
    body_style = ParagraphStyle('pdBody', fontName=fn, fontSize=9, leading=12)
    label_style = ParagraphStyle('pdLabel', fontName=fnb, fontSize=9, leading=12)

    def _cell(text):
        return Paragraph((text or '—').replace('\n', '<br/>'), body_style)

    ptype = 'บริการ' if product.product_type == 'service' else 'สินค้า'
    stock_status = 'ต่ำกว่าขั้นต่ำ' if Decimal(product.qty or 0) <= Decimal(product.min_qty or 0) else 'ปกติ'
    online = 'เปิด' if getattr(product, 'online_visible', False) else 'ปิด'
    active = 'เปิดใช้' if getattr(product, 'is_active', True) else 'ปิดใช้'
    rows = [
        ('รหัสสินค้า', product.code),
        ('ชื่อสินค้า', product.name),
        ('ประเภท', ptype),
        ('หน่วย', product.unit),
        ('Barcode', product.barcode or '—'),
        ('สถานที่เก็บ', product.storage_location or '—'),
        ('ต้นทุน', f'{Decimal(product.cost or 0):,.2f}'),
        ('ราคาขาย', f'{Decimal(product.price or 0):,.2f}'),
    ]
    if hasattr(product, 'promo_price'):
        rows.append(('ราคาโปร', f'{Decimal(product.promo_price or 0):,.2f}'))
    rows.extend([
        ('คงเหลือ', f'{Decimal(product.qty or 0):,.2f} {product.unit}'),
        ('ขั้นต่ำสต็อค', f'{Decimal(product.min_qty or 0):,.2f} {product.unit}'),
        ('สถานะสต็อค', stock_status),
        ('สถานะใช้งาน', active),
        ('แสดงขายออนไลน์', online),
    ])
    data = [[Paragraph('รายการ', label_style), Paragraph('รายละเอียด', label_style)]]
    for label, value in rows:
        data.append([Paragraph(label, label_style), _cell(str(value))])
    if (product.description or '').strip():
        data.append([Paragraph('รายละเอียด', label_style), _cell(product.description)])
    if (product.specs or '').strip():
        data.append([Paragraph('สเป็ก', label_style), _cell(product.specs)])
    table = Table(data, colWidths=[45 * mm, 120 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('FONTNAME', (0, 0), (-1, 0), fnb),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('FONTSIZE', (0, 0), (-1, -1), 9),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(table)
    _append_product_qr(story, detail_url)

    if recent_moves:
        story.append(Spacer(1, 10))
        story.append(Paragraph('ความเคลื่อนไหวล่าสุด', ParagraphStyle(
            'pdH', fontName=fnb, fontSize=11, textColor=colors.HexColor('#17385D'), spaceAfter=6,
        )))
        move_data = [[
            Paragraph('วันที่', label_style),
            Paragraph('ประเภท', label_style),
            Paragraph('จำนวน', label_style),
            Paragraph('คลัง', label_style),
            Paragraph('หมายเหตุ', label_style),
        ]]
        for move in recent_moves:
            wh = move.warehouse.code if move.warehouse_id else '—'
            move_data.append([
                _cell(move.sdate.strftime('%d/%m/%Y')),
                _cell(move.get_move_type_display() if hasattr(move, 'get_move_type_display') else move.move_type),
                _cell(f'{Decimal(move.qty or 0):,.2f}'),
                _cell(wh),
                _cell(move.note or '—'),
            ])
        move_table = Table(move_data, colWidths=[22 * mm, 28 * mm, 22 * mm, 22 * mm, 71 * mm], repeatRows=1)
        move_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), fn),
            ('FONTNAME', (0, 0), (-1, 0), fnb),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
            ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
            ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
            ('FONTSIZE', (0, 0), (-1, -1), 8),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(move_table)

    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


def export_simple_statement_pdf(title, lines, total_label, total_value):
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18*mm, rightMargin=18*mm, topMargin=15*mm, bottomMargin=15*mm)
    story = [
        Paragraph(title, ParagraphStyle('h', fontName=fnb, fontSize=14, textColor=colors.HexColor('#17385D'), spaceAfter=4)),
        Paragraph(f"ณ วันที่ {date.today().strftime('%d/%m/%Y')}", ParagraphStyle('s', fontName=fn, fontSize=9, textColor=colors.grey, spaceAfter=10)),
    ]
    data = [['รายการ', 'จำนวน']]
    for label, value in lines:
        data.append([label, f'{value:,.2f}'])
    data.append([total_label, f'{total_value:,.2f}'])
    table = Table(data, colWidths=[120*mm, 45*mm], repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn), ('FONTNAME', (0, 0), (-1, 0), fnb), ('FONTNAME', (0, -1), (-1, -1), fnb),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')), ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('ALIGN', (1, 1), (1, -1), 'RIGHT'), ('GRID', (0, 0), (-1, -1), 0.3, colors.grey), ('FONTSIZE', (0, 0), (-1, -1), 9),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return buf.getvalue()


# Official RD withholding-tax certificate (ใบ 50 ทวิ) — layout for assets/wht/wht_form_blank.pdf (wht2)
WHT_CERTIFICATE_LAYOUT = {
    'certificate_no': (520, 768),
    'payer_name': (95, 733),
    'payer_address': (95, 708),
    'payer_tax_id_y': 748.5,
    'payer_tax_id_xs': [
        380.92, 398.00, 409.85, 421.63, 433.56,
        453.30, 465.15, 476.98, 488.86, 500.62,
        518.45, 530.14, 550.07,
    ],
    # Lowered: payee name/address and tax-id sat too high on blank form
    'payee_name': (95, 658),
    'payee_address': (95, 633),
    'payee_tax_id_y': 680.5,
    'payee_tax_id_xs': [
        380.92, 398.00, 409.85, 421.63, 433.56,
        453.30, 465.15, 476.98, 488.86, 500.62,
        518.45, 530.14, 550.07,
    ],
    'seq_no': (105, 607),
    'form_type_marks': {
        'pnd3': (478, 606),
        'pnd53': (402, 587),
    },
    'income_rows': {
        # Y = PDF points จากล่างขึ้นบน ให้ตรง 6 แถวบนแบบ 50 ทวิ
        '1': 536,      # แถว 1 เงินเดือน ค่าจ้าง
        '2': 522,      # แถว 2 ค่าธรรมเนียม ค่านายหน้า
        '3': 507,      # แถว 3 ค่าแห่งลิขสิทธิ์
        '4': 485,      # แถว 4 (ก) ดอกเบี้ย (ข) เงินปันผล
        '5': 248,      # แถว 5 มาตรา 3 เตรส / รางวัล แข่งขัน ชิงโชค
        '6': 207,      # แถว 6 อื่น ๆ (ระบุ)
        '40_1': 536,
        '40_2': 522,
        '40_3': 507,
        '40_4a': 485,
        '40_4b': 485,
        '40_4': 485,
        '40_5': 207,
        '40_6': 207,
        '40_7_8': 207,
        'other': 207,
    },
    'other_description': (118, 207),
    'date_x': 335,
    'gross_int_x': 472,
    'gross_sat_x': 478,
    'tax_int_x': 543,
    'tax_sat_x': 549,
    'totals_y': 183,
    'amount_words': (195, 160),
    'condition_marks': {
        'withhold': (93, 124),
        'ongoing': (184, 124),
        'once': (292, 124),
    },
    # Bottom issuance date slots (วัน / เดือน / ปี) under signature — not the signature line
    'issue_date_day': (350, 76),
    'issue_date_month': (380, 76),
    'issue_date_year': (425, 76),
    # Electronic signature centered on "ลงชื่อ …… ผู้จ่ายเงิน"; stamp centered in legal-entity circle
    # Coordinates are CENTER of the image (not bottom-left).
    'signature_pos': (400, 92),
    'signature_max_w': 100,
    'signature_max_h': 18,
    'stamp_pos': (520, 82),
    'stamp_max_w': 44,
    'stamp_max_h': 44,
}

WHT_FORM_TEMPLATE = Path(__file__).resolve().parent.parent / 'assets' / 'wht' / 'wht_form_blank.pdf'
WHT_FORM_BACKGROUND = Path(__file__).resolve().parent.parent / 'assets' / 'wht' / 'wht_form_blank.png'


def _draw_tax_id_at_slots(c, xs, y, tax_id, font_name, font_size):
    digits = _digits_only(tax_id)[:13]
    c.setFont(font_name, font_size)
    for index, digit in enumerate(digits):
        if index >= len(xs):
            break
        c.drawCentredString(xs[index], y, digit)


def _draw_checkmark(c, x, y, size=7.5):
    """Draw a clear ✓ mark (avoids missing-glyph tofu squares from some fonts)."""
    c.saveState()
    c.setStrokeColor(colors.black)
    c.setLineWidth(1.35)
    c.setLineCap(1)
    c.setLineJoin(1)
    c.line(x - size * 0.40, y + size * 0.05, x - size * 0.08, y - size * 0.38)
    c.line(x - size * 0.08, y - size * 0.38, x + size * 0.48, y + size * 0.42)
    c.restoreState()


def _split_money_parts(value):
    amount = Decimal(value or '0').quantize(Decimal('0.01'))
    negative = amount < 0
    amount = abs(amount)
    integer_part = int(amount)
    satang = int((amount - Decimal(integer_part)) * 100)
    prefix = '-' if negative else ''
    return f'{prefix}{integer_part:,}', f'{satang:02d}'


def _income_row_y(income_type, layout):
    from .models import normalize_wht_income_type
    key = normalize_wht_income_type(income_type)
    return layout['income_rows'].get(key, layout['income_rows']['6'])


def _wht_pillow_font_paths():
    return [
        Path(r'C:\Windows\Fonts\tahoma.ttf'),
        Path(r'C:\Windows\Fonts\tahomabd.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Tahoma.ttf'),
        Path('/usr/share/fonts/truetype/tlwg/Garuda.ttf'),
        Path('/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf'),
        Path('/usr/share/fonts/opentype/noto/NotoSansThai-Regular.otf'),
        Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
    ]


def _wht_load_fonts():
    from PIL import ImageFont

    regular = bold = None
    for path in _wht_pillow_font_paths():
        if not path.exists():
            continue
        try:
            if regular is None:
                regular = str(path)
            name = path.name.lower()
            if bold is None and ('bd' in name or 'bold' in name):
                bold = str(path)
        except Exception:
            continue
    if regular is None:
        raise RuntimeError(
            f'No Thai-capable font found for WHT print [{WHT_EXPORT_REV}]. '
            'Install fonts-tlwg-tahoma or Noto Sans Thai on the server.'
        )
    if bold is None:
        bold = regular

    def font(size, heavy=False):
        return ImageFont.truetype(bold if heavy else regular, size)

    return font


def _wht_pdf_to_px(x, y, scale, font_px=0):
    """Convert ReportLab PDF coords (origin bottom-left) to Pillow (origin top-left)."""
    page_h = 841.92
    return x * scale, (page_h - y) * scale - font_px


def _wht_load_company_image(field_file):
    """Return a Pillow RGBA image from a Django ImageField, or None."""
    if not field_file:
        return None
    try:
        from PIL import Image
        path = getattr(field_file, 'path', None)
        if not path:
            return None
        img = Image.open(path)
        if img.mode != 'RGBA':
            img = img.convert('RGBA')
        return img
    except Exception:
        return None


def _wht_paste_image(base_img, overlay, pdf_x, pdf_y, max_w_pt, max_h_pt, scale, anchor='center'):
    """Paste overlay onto base. pdf_x/pdf_y are center (default) or bottom-left of image box."""
    if overlay is None:
        return
    from PIL import Image
    max_w = max(1, int(round(max_w_pt * scale)))
    max_h = max(1, int(round(max_h_pt * scale)))
    ow, oh = overlay.size
    ratio = min(max_w / ow, max_h / oh, 1.0)
    nw = max(1, int(round(ow * ratio)))
    nh = max(1, int(round(oh * ratio)))
    resample = Image.Resampling.LANCZOS if hasattr(Image, 'Resampling') else Image.LANCZOS
    if (nw, nh) != (ow, oh):
        overlay = overlay.resize((nw, nh), resample=resample)
    page_h = 841.92
    if anchor == 'center':
        px = int(round(pdf_x * scale - nw / 2))
        py = int(round((page_h - pdf_y) * scale - nh / 2))
    else:
        px = int(round(pdf_x * scale))
        py = int(round((page_h - pdf_y) * scale - nh))
    composed = base_img.convert('RGBA')
    composed.paste(overlay, (px, py), overlay)
    base_img.paste(composed.convert('RGB'))


def export_wht_certificate_pdf(certificate, template_path=None):
    """Fill official หนังสือรับรองการหักภาษี ณ ที่จ่าย via Pillow (no reportlab/pypdf/md5)."""
    from PIL import Image, ImageDraw

    from .amount_words import amount_to_thai_words

    background_path = WHT_FORM_BACKGROUND
    if not background_path.exists():
        # Fallback may still hit broken md5 on some hosts.
        return _export_wht_certificate_pdf_via_merge(
            certificate, Path(template_path) if template_path else WHT_FORM_TEMPLATE,
        )

    img = Image.open(str(background_path)).convert('RGB')
    draw = ImageDraw.Draw(img)
    scale = img.width / 595.32
    font_for = _wht_load_fonts()
    layout = WHT_CERTIFICATE_LAYOUT

    def text_at(pdf_x, pdf_y, text, size=9, heavy=False, center=False, right=False):
        text = str(text or '')
        if not text:
            return
        font_px = max(1, int(round(size * scale)))
        fnt = font_for(font_px, heavy=heavy)
        x, y = _wht_pdf_to_px(pdf_x, pdf_y, scale, font_px=0)
        # Pillow text uses top-left of glyph box; nudge down slightly for baseline-ish look
        y = y - font_px
        if center or right:
            bbox = draw.textbbox((0, 0), text, font=fnt)
            width = bbox[2] - bbox[0]
            if center:
                x -= width / 2
            elif right:
                x -= width
        draw.text((x, y), text, fill='black', font=fnt)

    def check_at(pdf_x, pdf_y, size=7.5):
        s = size * scale
        x, y = _wht_pdf_to_px(pdf_x, pdf_y, scale, font_px=0)
        # y is near baseline; center the check around it
        cx, cy = x, y - s * 0.15
        draw.line((cx - s * 0.40, cy + s * 0.05, cx - s * 0.08, cy + s * 0.38), fill='black', width=max(2, int(s * 0.18)))
        draw.line((cx - s * 0.08, cy + s * 0.38, cx + s * 0.48, cy - s * 0.42), fill='black', width=max(2, int(s * 0.18)))

    def tax_id_at(xs, pdf_y, tax_id, size=9):
        digits = _digits_only(tax_id)[:13]
        for index, digit in enumerate(digits):
            if index >= len(xs):
                break
            text_at(xs[index], pdf_y, digit, size=size, center=True)

    pay_date = certificate.payment_date or certificate.certificate_date
    from .models import is_wht_income_type_other, normalize_wht_income_type
    income_type = normalize_wht_income_type(certificate.income_type)
    row_y = _income_row_y(income_type, layout)

    text_at(*layout['certificate_no'], certificate.certificate_no or '', size=9)
    text_at(*layout['payer_name'], _clip_text(certificate.payer_name, 55), size=9)
    if certificate.payer_address:
        # Keep address on one line; allow at least 100 characters.
        text_at(*layout['payer_address'], _clip_text(certificate.payer_address, 100), size=7.5)
    tax_id_at(layout['payer_tax_id_xs'], layout['payer_tax_id_y'], certificate.payer_tax_id)

    text_at(*layout['payee_name'], _clip_text(certificate.payee_name, 55), size=9)
    if certificate.payee_address:
        text_at(*layout['payee_address'], _clip_text(certificate.payee_address, 100), size=7.5)
    tax_id_at(layout['payee_tax_id_xs'], layout['payee_tax_id_y'], certificate.payee_tax_id)

    text_at(*layout['seq_no'], (getattr(certificate, 'attachment_seq_no', None) or '').strip(), size=9, center=True)

    form_mark = layout['form_type_marks'].get(certificate.form_type)
    if form_mark:
        check_at(*form_mark, size=7.5)

    if is_wht_income_type_other(income_type) and certificate.income_description:
        text_at(*layout['other_description'], _clip_text(certificate.income_description, 40), size=8)

    date_text = pay_date.strftime('%d/%m/%Y') if pay_date else ''
    gross_int, gross_sat = _split_money_parts(certificate.gross_amount)
    tax_int, tax_sat = _split_money_parts(certificate.withheld_amount)

    text_at(layout['date_x'], row_y, date_text, size=9)
    text_at(layout['gross_int_x'], row_y, gross_int, size=9, right=True)
    text_at(layout['gross_sat_x'], row_y, gross_sat, size=9)
    text_at(layout['tax_int_x'], row_y, tax_int, size=9, right=True)
    text_at(layout['tax_sat_x'], row_y, tax_sat, size=9)

    totals_y = layout['totals_y']
    text_at(layout['gross_int_x'], totals_y, gross_int, size=9, heavy=True, right=True)
    text_at(layout['gross_sat_x'], totals_y, gross_sat, size=9, heavy=True)
    text_at(layout['tax_int_x'], totals_y, tax_int, size=9, heavy=True, right=True)
    text_at(layout['tax_sat_x'], totals_y, tax_sat, size=9, heavy=True)

    words = amount_to_thai_words(certificate.withheld_amount)
    text_at(*layout['amount_words'], words, size=9)

    condition_mark = layout['condition_marks'].get(certificate.payer_condition)
    if condition_mark:
        check_at(*condition_mark, size=7.0)

    issue_date = certificate.certificate_date
    if issue_date:
        text_at(*layout['issue_date_day'], issue_date.day, size=9, center=True)
        text_at(*layout['issue_date_month'], issue_date.month, size=9, center=True)
        text_at(*layout['issue_date_year'], issue_date.year, size=9, center=True)

    # Electronic signature / company stamp (optional per certificate)
    company = None
    tenant = getattr(certificate, 'tenant', None)
    if tenant is not None:
        try:
            from .models import CompanySetting
            company = CompanySetting.objects.filter(tenant=tenant).first()
        except Exception:
            company = None
    want_sig = bool(getattr(certificate, 'show_signature', True))
    want_stamp = bool(getattr(certificate, 'show_stamp', True))
    if company and want_sig and getattr(company, 'signature_image', None):
        sig = _wht_load_company_image(company.signature_image)
        _wht_paste_image(
            img, sig,
            layout['signature_pos'][0], layout['signature_pos'][1],
            layout['signature_max_w'], layout['signature_max_h'],
            scale,
        )
    if company and want_stamp and getattr(company, 'stamp_image', None):
        stamp = _wht_load_company_image(company.stamp_image)
        _wht_paste_image(
            img, stamp,
            layout['stamp_pos'][0], layout['stamp_pos'][1],
            layout['stamp_max_w'], layout['stamp_max_h'],
            scale,
        )

    out = io.BytesIO()
    # PNG is 2× A4@72dpi → resolution 144 keeps physical page size ≈ A4
    img.save(out, format='PDF', resolution=144.0)
    out.seek(0)
    return out.getvalue()


def _export_wht_certificate_pdf_via_merge(certificate, template_path):
    """Legacy PDF-overlay path (uses reportlab/pypdf). Avoid on broken openssl_md5 hosts."""
    _ensure_hashlib_md5_compat()
    raise RuntimeError(
        f'WHT PNG background missing ({WHT_FORM_BACKGROUND}). '
        f'Upload assets/wht/wht_form_blank.png [{WHT_EXPORT_REV}]'
    )


def _journal_ref_type_label(ref_type):
    labels = {
        'manual': 'บันทึกด้วยตนเอง',
        'reverse_entry': 'Reverse Entry',
        'quick_cash': 'เงินสด/ธนาคาร',
    }
    return labels.get(ref_type, ref_type or '—')


def _journal_lines_totals(lines):
    total_dr = sum(Decimal(str(line.debit or 0)) for line in lines)
    total_cr = sum(Decimal(str(line.credit or 0)) for line in lines)
    return total_dr, total_cr


def _attachment_file_path(attachment):
    try:
        path = Path(attachment.file.path)
    except Exception:
        return None
    if path.exists():
        return path
    return None


def _scaled_image_flowable(path, max_width, max_height):
    from reportlab.lib.utils import ImageReader
    from reportlab.platypus import Image

    path = str(path)
    reader = ImageReader(path)
    iw, ih = reader.getSize()
    if iw and ih:
        ratio = min(max_width / iw, max_height / ih, 1.0)
        width = iw * ratio
        height = ih * ratio
    else:
        width = max_width
        height = max_height
    return Image(path, width=width, height=height)


def _merge_pdf_bytes_list(pdf_bytes_list):
    pdf_bytes_list = [chunk for chunk in pdf_bytes_list if chunk]
    if not pdf_bytes_list:
        return b''
    if len(pdf_bytes_list) == 1:
        return pdf_bytes_list[0]
    try:
        import fitz

        merged = fitz.open(stream=pdf_bytes_list[0], filetype='pdf')
        try:
            for chunk in pdf_bytes_list[1:]:
                doc = fitz.open(stream=bytes(chunk), filetype='pdf')
                try:
                    merged.insert_pdf(doc)
                finally:
                    doc.close()
            return merged.tobytes(deflate=True)
        finally:
            merged.close()
    except Exception:
        pass
    try:
        _ensure_hashlib_md5_compat()
        from pypdf import PdfReader, PdfWriter

        writer = PdfWriter()
        for chunk in pdf_bytes_list:
            reader = PdfReader(io.BytesIO(chunk))
            for page in reader.pages:
                writer.add_page(page)
        output = io.BytesIO()
        writer.write(output)
        output.seek(0)
        return output.getvalue()
    except Exception:
        return pdf_bytes_list[0]


def _append_pdf_documents(base_bytes, pdf_sources):
    if not pdf_sources:
        return base_bytes
    extra_chunks = []
    for source in pdf_sources:
        if isinstance(source, (bytes, bytearray)):
            extra_chunks.append(bytes(source))
        else:
            try:
                extra_chunks.append(Path(source).read_bytes())
            except Exception:
                continue
    return _merge_pdf_bytes_list([base_bytes, *extra_chunks])


def _add_journal_image_sheets_to_workbook(wb, attachments, sheet_prefix):
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Font

    image_index = 0
    for attachment in attachments:
        if not attachment.is_image:
            continue
        file_path = _attachment_file_path(attachment)
        if not file_path:
            continue
        image_index += 1
        sheet_name = f'{sheet_prefix}{image_index}'[:31]
        ws_img = wb.create_sheet(sheet_name)
        ws_img['A1'] = attachment.original_name
        ws_img['A1'].font = Font(bold=True)
        try:
            img = XLImage(str(file_path))
            max_width = 720
            max_height = 900
            if img.width and img.height:
                ratio = min(max_width / img.width, max_height / img.height, 1.0)
                img.width = int(img.width * ratio)
                img.height = int(img.height * ratio)
            ws_img.add_image(img, 'A3')
        except Exception:
            ws_img['A3'] = f'ไม่สามารถแสดงรูปภาพ: {attachment.original_name}'


def export_journal_entry_excel(journal, lines, attachments, company_setting=None):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    company_name = (getattr(company_setting, 'company_name', '') or '').strip()
    total_dr, total_cr = _journal_lines_totals(lines)
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'รายการ'
    ws.append(['ใบบันทึกรายการ — Journal Entry'])
    if company_name:
        ws.append([company_name])
    ws.append([])
    ws.append(['เลขที่', journal.entry_no])
    ws.append(['วันที่', journal.jdate.strftime('%d/%m/%Y')])
    ws.append(['รายละเอียด', journal.description])
    ws.append(['ประเภทอ้างอิง', _journal_ref_type_label(journal.ref_type)])
    if journal.ref_id:
        ws.append(['เลขอ้างอิง', journal.ref_id])
    ws.append([])
    ws.append(['ลำดับ', 'รหัสบัญชี', 'ชื่อบัญชี', 'รายละเอียด', 'เดบิต', 'เครดิต'])
    header_row = ws.max_row
    for index, line in enumerate(lines, start=1):
        ws.append([
            index,
            line.account.code,
            line.account.name,
            line.description,
            float(line.debit),
            float(line.credit),
        ])
    ws.append(['', '', '', 'รวม', float(total_dr), float(total_cr)])
    total_row = ws.max_row

    hdr_fill = PatternFill('solid', fgColor='17385D')
    hdr_font = Font(color='FFFFFF', bold=True)
    for cell in ws[header_row]:
        cell.fill = hdr_fill
        cell.font = hdr_font
    for cell in ws[total_row]:
        cell.font = Font(bold=True)
        cell.fill = PatternFill('solid', fgColor='E7F1FF')
    ws['A1'].font = Font(bold=True, size=14)
    if company_name:
        ws['A2'].font = Font(bold=True)
    for row in ws.iter_rows(min_row=header_row + 1, min_col=5, max_col=6):
        for cell in row:
            cell.number_format = '#,##0.00'
            cell.alignment = Alignment(horizontal='right')
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 45)

    if attachments:
        ws_att = wb.create_sheet('เอกสารแนบ')
        ws_att.append(['ลำดับ', 'ชื่อไฟล์', 'ประเภท', 'วันที่อัปโหลด', 'หมายเหตุ'])
        for cell in ws_att[1]:
            cell.fill = hdr_fill
            cell.font = hdr_font
        for index, attachment in enumerate(attachments, start=1):
            file_type = 'รูปภาพ' if attachment.is_image else ('PDF' if attachment.is_pdf else 'ไฟล์')
            note = 'แสดงในแผ่นงานถัดไป' if attachment.is_image else 'รวมในไฟล์ PDF export'
            ws_att.append([
                index,
                attachment.original_name,
                file_type,
                attachment.uploaded_at.strftime('%d/%m/%Y %H:%M'),
                note,
            ])
        for col in ws_att.columns:
            ws_att.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 45)

        _add_journal_image_sheets_to_workbook(wb, attachments, 'แนบ-')

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def export_journal_entry_pdf(journal, lines, attachments, company_setting=None):
    from reportlab.platypus import PageBreak

    company_name = (getattr(company_setting, 'company_name', '') or '').strip()
    total_dr, total_cr = _journal_lines_totals(lines)
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
    )
    subtitle = [
        company_name or '—',
        f"เลขที่ {journal.entry_no} | วันที่ {journal.jdate.strftime('%d/%m/%Y')}",
        journal.description,
    ]
    if journal.ref_type or journal.ref_id:
        subtitle.append(
            f"อ้างอิง: {_journal_ref_type_label(journal.ref_type)}"
            + (f' ({journal.ref_id})' if journal.ref_id else '')
        )
    story = []
    _build_pdf_report_header(story, fn, fnb, 'ใบบันทึกรายการ — Journal Entry', subtitle)

    style_key = f'je{journal.id}_'
    cell_style = ParagraphStyle(f'{style_key}cell', fontName=fn, fontSize=9, leading=11)
    header_style = ParagraphStyle(f'{style_key}hdr', fontName=fnb, fontSize=9, leading=11, textColor=colors.white)
    data = [[
        Paragraph('ลำดับ', header_style),
        Paragraph('รหัสบัญชี', header_style),
        Paragraph('ชื่อบัญชี', header_style),
        Paragraph('รายละเอียด', header_style),
        Paragraph('เดบิต', header_style),
        Paragraph('เครดิต', header_style),
    ]]
    for index, line in enumerate(lines, start=1):
        data.append([
            Paragraph(str(index), cell_style),
            Paragraph(line.account.code, cell_style),
            Paragraph(line.account.name, cell_style),
            Paragraph(line.description or '—', cell_style),
            Paragraph(_fmt_decimal(line.debit), cell_style),
            Paragraph(_fmt_decimal(line.credit), cell_style),
        ])
    data.append([
        '', '', '',
        Paragraph('รวม', header_style),
        Paragraph(_fmt_decimal(total_dr), cell_style),
        Paragraph(_fmt_decimal(total_cr), cell_style),
    ])
    col_widths = _pdf_col_widths(A4, 15 * mm, [0.7, 1.4, 2.8, 3.0, 1.5, 1.5])
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
        ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E7F1FF')),
        ('ALIGN', (4, 0), (-1, -1), 'RIGHT'),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
    ]))
    story.append(table)

    pdf_attachments = []
    if attachments:
        story.append(Spacer(1, 12))
        story.append(Paragraph(
            'เอกสารแนบ',
            ParagraphStyle(f'{style_key}att', fontName=fnb, fontSize=11, textColor=colors.HexColor('#17385D')),
        ))
        att_style = ParagraphStyle(f'{style_key}att_item', fontName=fn, fontSize=9, leading=11, spaceAfter=4)
        for index, attachment in enumerate(attachments, start=1):
            label = f'{index}. {attachment.original_name}'
            if attachment.is_image:
                file_path = _attachment_file_path(attachment)
                if file_path:
                    story.append(PageBreak())
                    story.append(Paragraph(label, att_style))
                    story.append(Spacer(1, 6))
                    story.append(_scaled_image_flowable(file_path, 180 * mm, 250 * mm))
                else:
                    story.append(Paragraph(f'{label} — ไม่พบไฟล์', att_style))
            elif attachment.is_pdf:
                story.append(Paragraph(f'{label} (PDF)', att_style))
                file_path = _attachment_file_path(attachment)
                if file_path:
                    pdf_attachments.append(file_path)
                else:
                    story.append(Paragraph(f'{label} — ไม่พบไฟล์', att_style))
            else:
                story.append(Paragraph(label, att_style))

    doc.build(story)
    buf.seek(0)
    main_pdf = buf.getvalue()
    return _append_pdf_documents(main_pdf, pdf_attachments)


def export_journal_entries_pdf(journals, company_setting=None):
    pdf_chunks = []
    for journal in journals:
        lines = list(journal.lines.all())
        attachments = list(journal.attachments.all())
        pdf_chunks.append(export_journal_entry_pdf(journal, lines, attachments, company_setting))
    return _merge_pdf_bytes_list(pdf_chunks)


def export_journal_entries_excel(journals, company_setting=None):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws_summary = wb.active
    ws_summary.title = 'สรุปรายการ'
    ws_summary.append(['เลขที่', 'วันที่', 'รายละเอียด', 'เดบิตรวม', 'เครดิตรวม', 'จำนวนไฟล์แนบ'])
    for journal in journals:
        lines = list(journal.lines.all())
        attachments = list(journal.attachments.all())
        total_dr, total_cr = _journal_lines_totals(lines)
        ws_summary.append([
            journal.entry_no,
            journal.jdate.strftime('%d/%m/%Y'),
            journal.description,
            float(total_dr),
            float(total_cr),
            len(attachments),
        ])
    for cell in ws_summary[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for row in ws_summary.iter_rows(min_row=2, min_col=4, max_col=5):
        for cell in row:
            cell.number_format = '#,##0.00'
            cell.alignment = Alignment(horizontal='right')
    for col in ws_summary.columns:
        ws_summary.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 45)

    for index, journal in enumerate(journals, start=1):
        lines = list(journal.lines.all())
        attachments = list(journal.attachments.all())
        sheet_name = f'{index:02d}-{journal.entry_no}'[:31]
        ws = wb.create_sheet(sheet_name)
        ws.append(['ใบบันทึกรายการ'])
        ws.append(['เลขที่', journal.entry_no])
        ws.append(['วันที่', journal.jdate.strftime('%d/%m/%Y')])
        ws.append(['รายละเอียด', journal.description])
        ws.append([])
        ws.append(['ลำดับ', 'รหัสบัญชี', 'ชื่อบัญชี', 'รายละเอียด', 'เดบิต', 'เครดิต'])
        header_row = ws.max_row
        for line_no, line in enumerate(lines, start=1):
            ws.append([
                line_no,
                line.account.code,
                line.account.name,
                line.description or '',
                float(line.debit),
                float(line.credit),
            ])
        total_dr, total_cr = _journal_lines_totals(lines)
        ws.append(['', '', '', 'รวม', float(total_dr), float(total_cr)])
        for cell in ws[header_row]:
            cell.fill = PatternFill('solid', fgColor='17385D')
            cell.font = Font(color='FFFFFF', bold=True)
        for row in ws.iter_rows(min_row=header_row + 1, min_col=5, max_col=6):
            for cell in row:
                cell.number_format = '#,##0.00'
                cell.alignment = Alignment(horizontal='right')
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 45)

        ws_att = wb.create_sheet(f'แนบ-{index:02d}'[:31])
        ws_att.append(['ชื่อไฟล์', 'ประเภท', 'วันที่อัปโหลด'])
        for cell in ws_att[1]:
            cell.fill = PatternFill('solid', fgColor='17385D')
            cell.font = Font(color='FFFFFF', bold=True)
        for attachment in attachments:
            file_type = 'รูปภาพ' if attachment.is_image else ('PDF' if attachment.is_pdf else 'ไฟล์')
            ws_att.append([
                attachment.original_name,
                file_type,
                attachment.uploaded_at.strftime('%d/%m/%Y %H:%M'),
            ])
        for col in ws_att.columns:
            ws_att.column_dimensions[col[0].column_letter].width = min(max(len(str(c.value or '')) for c in col) + 3, 45)

        _add_journal_image_sheets_to_workbook(wb, attachments, f'รูป{index:02d}-')

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _electricity_bill_file_path(bill):
    if not bill.bill_file:
        return None
    try:
        path = Path(bill.bill_file.path)
    except Exception:
        return None
    if path.exists():
        return path
    return None


def _electricity_bill_detail_rows(bill, payment_account_name=''):
    pay_label = bill.payment_account
    if payment_account_name:
        pay_label = f'{bill.payment_account} — {payment_account_name}'
    energy_charge, service_charge, ft_charge, peak_demand_charge = bill.exclusive_charge_components()
    rows = [
        ('เลขที่', bill.bill_no),
        ('วันที่', bill.bill_date.strftime('%d/%m/%Y')),
        ('งวดบิล', bill.billing_period or '—'),
        ('เลขมิเตอร์เริ่มต้น', _fmt_decimal(bill.meter_start) if bill.meter_start is not None else '—'),
        ('เลขมิเตอร์สิ้นสุด', _fmt_decimal(bill.meter_end) if bill.meter_end is not None else '—'),
        ('หน่วยไฟฟ้า (kWh)', _fmt_decimal(bill.kwh)),
        ('Peak Demand (kW)', _fmt_decimal(getattr(bill, 'peak_demand', None) or 0)),
        ('ค่าพลังงานไฟฟ้า', _fmt_decimal(energy_charge)),
        ('ค่าบริการ', _fmt_decimal(service_charge)),
        ('ค่า Ft', _fmt_decimal(ft_charge)),
        ('ค่า Peak Demand', _fmt_decimal(peak_demand_charge)),
        ('ยอดก่อน VAT', _fmt_decimal(bill.subtotal)),
        ('VAT', _fmt_decimal(bill.vat)),
        ('ยอดรวมสุทธิ', _fmt_decimal(bill.total)),
        ('บัญชีเจ้าหนี้/จ่าย', pay_label),
    ]
    if bill.note:
        rows.append(('หมายเหตุ', bill.note))
    return rows


def export_electricity_bill_pdf(bill, company_setting=None, journal_lines=None, payment_account_name=''):
    company_name = (getattr(company_setting, 'company_name', '') or '').strip()
    journal_lines = journal_lines or []
    buf = io.BytesIO()
    fn, fnb = _thai_font()
    doc = SimpleDocTemplate(
        buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=15 * mm,
    )
    subtitle = [
        company_name or '—',
        f"เลขที่ {bill.bill_no} | วันที่ {bill.bill_date.strftime('%d/%m/%Y')}",
    ]
    if bill.billing_period:
        subtitle.append(f'งวดบิล: {bill.billing_period}')
    story = []
    _build_pdf_report_header(story, fn, fnb, 'รายงานค่าไฟฟ้า', subtitle)

    label_style = ParagraphStyle(f'elec{bill.id}lbl', fontName=fnb, fontSize=9, leading=11)
    value_style = ParagraphStyle(f'elec{bill.id}val', fontName=fn, fontSize=9, leading=11)
    detail_data = []
    for label, value in _electricity_bill_detail_rows(bill, payment_account_name):
        detail_data.append([Paragraph(label, label_style), Paragraph(str(value), value_style)])
    detail_table = Table(detail_data, colWidths=[38 * mm, 58 * mm])
    detail_table.setStyle(TableStyle([
        ('FONTNAME', (0, 0), (-1, -1), fn),
        ('BACKGROUND', (0, 0), (0, -1), colors.HexColor('#F8F9FA')),
        ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 6),
        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
    ]))

    file_path = _electricity_bill_file_path(bill) if bill.bill_file else None
    pdf_attachments = []
    if bill.bill_file and bill.bill_file_is_image and file_path:
        bill_caption = Paragraph(
            bill.bill_file_name or 'บิลค่าไฟฟ้า',
            ParagraphStyle(f'elec{bill.id}imgcap', fontName=fnb, fontSize=8, leading=10, textColor=colors.HexColor('#17385D')),
        )
        image_block = [
            bill_caption,
            Spacer(1, 4),
            _scaled_image_flowable(file_path, 78 * mm, 115 * mm),
        ]
        layout_table = Table([[detail_table, image_block]], colWidths=[100 * mm, 80 * mm])
        layout_table.setStyle(TableStyle([
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 0),
            ('RIGHTPADDING', (0, 0), (-1, -1), 0),
            ('TOPPADDING', (0, 0), (-1, -1), 0),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 0),
        ]))
        story.append(layout_table)
    else:
        story.append(detail_table)
        if bill.bill_file and bill.bill_file_is_pdf and file_path:
            story.append(Spacer(1, 8))
            story.append(Paragraph(
                f'เอกสารแนบ: {bill.bill_file_name or "บิลค่าไฟฟ้า"} (PDF)',
                ParagraphStyle(f'elec{bill.id}att', fontName=fn, fontSize=9, leading=11, textColor=colors.grey),
            ))
            pdf_attachments.append(file_path)
        elif bill.bill_file and not file_path:
            story.append(Spacer(1, 8))
            story.append(Paragraph(
                f'{bill.bill_file_name or "บิลค่าไฟฟ้า"} — ไม่พบไฟล์',
                ParagraphStyle(f'elec{bill.id}miss', fontName=fn, fontSize=9, leading=11, textColor=colors.grey),
            ))

    if journal_lines:
        story.append(Spacer(1, 12))
        story.append(Paragraph(
            'รายการลงบัญชี',
            ParagraphStyle(f'elec{bill.id}jl', fontName=fnb, fontSize=11, textColor=colors.HexColor('#17385D')),
        ))
        story.append(Spacer(1, 6))
        cell_style = ParagraphStyle(f'elec{bill.id}cell', fontName=fn, fontSize=9, leading=11)
        header_style = ParagraphStyle(f'elec{bill.id}hdr', fontName=fnb, fontSize=9, leading=11, textColor=colors.white)
        journal_data = [[
            Paragraph('รหัสบัญชี', header_style),
            Paragraph('ชื่อบัญชี', header_style),
            Paragraph('รายละเอียด', header_style),
            Paragraph('เดบิต', header_style),
            Paragraph('เครดิต', header_style),
        ]]
        total_dr = Decimal('0.00')
        total_cr = Decimal('0.00')
        for line in journal_lines:
            total_dr += Decimal(str(line.debit or 0))
            total_cr += Decimal(str(line.credit or 0))
            journal_data.append([
                Paragraph(line.account.code, cell_style),
                Paragraph(line.account.name, cell_style),
                Paragraph(line.description or '—', cell_style),
                Paragraph(_fmt_decimal(line.debit), cell_style),
                Paragraph(_fmt_decimal(line.credit), cell_style),
            ])
        journal_data.append([
            '', '', Paragraph('รวม', header_style),
            Paragraph(_fmt_decimal(total_dr), cell_style),
            Paragraph(_fmt_decimal(total_cr), cell_style),
        ])
        col_widths = _pdf_col_widths(A4, 15 * mm, [1.4, 2.6, 3.0, 1.5, 1.5])
        journal_table = Table(journal_data, colWidths=col_widths, repeatRows=1)
        journal_table.setStyle(TableStyle([
            ('FONTNAME', (0, 0), (-1, -1), fn),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#17385D')),
            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#E7F1FF')),
            ('ALIGN', (3, 0), (-1, -1), 'RIGHT'),
            ('GRID', (0, 0), (-1, -1), 0.3, colors.grey),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ]))
        story.append(journal_table)

    doc.build(story)
    buf.seek(0)
    main_pdf = buf.getvalue()
    return _append_pdf_documents(main_pdf, pdf_attachments)


def export_electricity_bills_pdf(bills, company_setting=None, payment_account_names=None):
    payment_account_names = payment_account_names or {}
    pdf_chunks = []
    for bill in bills:
        journal_lines = list(bill.journal.lines.all()) if bill.journal_id else []
        pay_name = payment_account_names.get(bill.payment_account, '')
        pdf_chunks.append(export_electricity_bill_pdf(bill, company_setting, journal_lines, pay_name))
    return _merge_pdf_bytes_list(pdf_chunks)
