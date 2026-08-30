"""Build a ZIP package of financial reports for external auditors."""
from __future__ import annotations

import io
import zipfile
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from django.db.models import Prefetch, Sum

from .analysis_services import build_ap_aging_report, build_ar_aging_report
from .exports import (
    export_account_ledgers_excel,
    export_balance_sheet_excel,
    export_cash_flow_excel,
    export_income_statement_excel,
    export_journal_entries_excel,
    export_monthly_vat_excel,
    export_rd_prep_vat_zip,
    export_stock_moves_excel,
    export_trial_balance_excel,
    export_trial_balance_pdf,
)
from .models import (
    Account, CustomerDeposit, FixedAsset, Journal, JournalLine,
    PayrollPayment, Product, StockMove, TaxAuditTrail, VendorDeposit,
)
from .tax_compliance import build_goods_materials_report
from .wht_exports import export_rd_prep_wht_zip


AUDITOR_PACK_OPTIONS = [
    ('financials', 'งบการเงิน (งบทดลอง · กำไรขาดทุน · งบดุล · กระแสเงินสด)', True),
    ('coa', 'ผังบัญชี (Chart of Accounts)', True),
    ('sce', 'งบแสดงการเปลี่ยนแปลงส่วนของเจ้าของ (Phase 2)', True),
    ('notes', 'หมายเหตุประกอบงบ — เทมเพลต + ตัวเลขจากระบบ (Phase 2)', True),
    ('bank_recon', 'งบกระทบยอดธนาคาร — ยอดตามบัญชี + แบบฟอร์มกระทบยอด (Phase 2)', True),
    ('gl', 'บัญชีแยกประเภท (General Ledger) — บัญชีที่มีรายการในปีงบ', True),
    ('aging', 'อายุลูกหนี้ / เจ้าหนี้ (AR / AP Aging)', True),
    ('journals', 'สมุดรายวันที่โพสต์แล้วในปีงบประมาณ', True),
    ('inventory', 'สินค้าคงเหลือ: ยกมา–รับ–จ่าย–คงเหลือ + การเคลื่อนไหว', True),
    ('fixed_assets', 'ทะเบียนสินทรัพย์ถาวร + ค่าเสื่อม', True),
    ('tax_rdprep', 'ภาษี VAT/WHT (Excel รายเดือน + RD Prep)', True),
    ('audit_trail', 'Audit Trail ตามประกาศฯ 89', True),
]

JOURNAL_CHUNK = 2500
GL_SHEETS_PER_FILE = 40


def _safe_label(value, fallback='period'):
    text = ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in str(value or fallback))
    return (text or fallback)[:40]


def _excel_aging(report, title, party_header):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title[:31]
    as_of = report.get('as_of') or date.today()
    ws.append([title])
    ws.append([f'ณ วันที่ {as_of.strftime("%d/%m/%Y")}'])
    ws.append([])
    headers = [party_header, 'ยังไม่ครบกำหนด', '1-30 วัน', '31-60 วัน', '61-90 วัน', 'เกิน 90 วัน', 'รวม']
    ws.append(headers)
    for row in report.get('summary_rows') or []:
        buckets = row.get('buckets') or {}
        ws.append([
            row.get('party_label') or '',
            float(buckets.get('current') or 0),
            float(buckets.get('1_30') or 0),
            float(buckets.get('31_60') or 0),
            float(buckets.get('61_90') or 0),
            float(buckets.get('over_90') or 0),
            float(row.get('total') or 0),
        ])
    totals = report.get('bucket_totals') or {}
    ws.append([
        'รวมทั้งสิ้น',
        float(totals.get('current') or 0),
        float(totals.get('1_30') or 0),
        float(totals.get('31_60') or 0),
        float(totals.get('61_90') or 0),
        float(totals.get('over_90') or 0),
        float(report.get('grand_total') or 0),
    ])
    for cell in ws[4]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(len(str(c.value or '')) for c in col) + 3, 40
        )
    for row in ws.iter_rows(min_row=5, min_col=2, max_col=7):
        for cell in row:
            cell.number_format = '#,##0.00'
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _excel_chart_of_accounts(tenant):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Chart of Accounts'
    ws.append(['code', 'name', 'type', 'normal', 'parent', 'opening_balance', 'is_active'])
    for account in Account.objects.filter(tenant=tenant).order_by('code'):
        ws.append([
            account.code,
            account.name,
            account.type,
            account.normal,
            account.parent,
            float(account.opening_balance or Decimal('0.00')),
            account.is_active,
        ])
    for cell in ws[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(len(str(c.value or '')) for c in col) + 3, 42
        )
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _excel_fixed_assets(tenant, as_of=None):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    as_of = as_of or date.today()
    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Fixed Assets'
    ws.append([f'ทะเบียนสินทรัพย์ถาวร ณ วันที่ {as_of.strftime("%d/%m/%Y")}'])
    ws.append([])
    ws.append([
        'รหัส', 'ชื่อ', 'ประเภท', 'วันที่ซื้อ', 'ราคาซื้อ', 'มูลค่าซาก',
        'อายุใช้งาน(ปี)', 'วิธีคิดค่าเสื่อม', 'ค่าเสื่อม/ปี', 'ค่าเสื่อม/เดือน',
        'ค่าเสื่อมสะสม', 'มูลค่าตามบัญชี', 'สถานะ', 'หมายเหตุ',
    ])
    assets = FixedAsset.objects.filter(tenant=tenant).order_by('asset_code')
    for asset in assets:
        ws.append([
            asset.asset_code,
            asset.name,
            asset.get_category_display(),
            asset.purchase_date.strftime('%d/%m/%Y') if asset.purchase_date else '',
            float(asset.purchase_price or 0),
            float(asset.salvage_value or 0),
            asset.useful_life_years,
            asset.get_depreciation_method_display(),
            float(asset.annual_depreciation or 0),
            float(asset.monthly_depreciation or 0),
            float(asset.accumulated_depreciation or 0),
            float(asset.book_value or 0),
            'ใช้งาน' if asset.is_active else 'เลิกใช้',
            asset.note or '',
        ])
    for cell in ws[3]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(len(str(c.value or '')) for c in col) + 3, 36
        )
    for row in ws.iter_rows(min_row=4, min_col=5, max_col=12):
        for cell in row:
            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0.00'
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _excel_inventory_period(tenant, fiscal_year):
    """Opening / in / out / closing for the whole fiscal year (+ monthly sheets)."""
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()

    # Full-year summary by treating FY as one "month window" via goods report months
    months = _months_in_fiscal_year(fiscal_year)
    start = fiscal_year.start_date if fiscal_year and fiscal_year.start_date else date(date.today().year, 1, 1)
    end = fiscal_year.end_date if fiscal_year and fiscal_year.end_date else date.today()

    ws = wb.active
    ws.title = 'FY Summary'
    ws.append(['รายงานสินค้าและวัตถุดิบ — ยกมา / รับเข้า / จ่ายออก / คงเหลือ'])
    ws.append([f'ช่วง {start.strftime("%d/%m/%Y")} – {end.strftime("%d/%m/%Y")}'])
    ws.append([])
    ws.append([
        'รหัส', 'ชื่อ', 'หน่วย',
        'ยกมา (จำนวน)', 'รับเข้า', 'จ่ายออก', 'ปรับ', 'คงเหลือ',
        'มูลค่ายกมา', 'มูลค่ารับ', 'มูลค่าจ่าย', 'มูลค่าคงเหลือ',
    ])

    products = list(Product.objects.filter(tenant=tenant, product_type='product').order_by('code'))
    for product in products:
        before_qs = StockMove.objects.filter(tenant=tenant, product=product, sdate__lt=start)
        period_qs = StockMove.objects.filter(
            tenant=tenant, product=product, sdate__gte=start, sdate__lte=end,
        )

        def _signed_qty(qs):
            total = Decimal('0.00')
            for move in qs.only('move_type', 'qty'):
                qty = move.qty or Decimal('0.00')
                if move.move_type == 'in':
                    total += qty
                elif move.move_type == 'out':
                    total -= qty
                elif move.move_type == 'adjust':
                    total += qty
            return total

        opening_qty = _signed_qty(before_qs)
        qty_in = period_qs.filter(move_type='in').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty_out = period_qs.filter(move_type='out').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty_adjust = period_qs.filter(move_type='adjust').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        closing_qty = opening_qty + qty_in - qty_out + qty_adjust
        value_in = period_qs.filter(move_type='in').aggregate(s=Sum('cost'))['s'] or Decimal('0.00')
        value_out = period_qs.filter(move_type='out').aggregate(s=Sum('cost'))['s'] or Decimal('0.00')
        unit_cost = product.cost or Decimal('0.00')
        opening_value = (opening_qty * unit_cost).quantize(Decimal('0.01'))
        closing_value = (closing_qty * unit_cost).quantize(Decimal('0.01'))
        if opening_qty == 0 and qty_in == 0 and qty_out == 0 and qty_adjust == 0:
            continue
        ws.append([
            product.code, product.name, product.unit or '',
            float(opening_qty), float(qty_in), float(qty_out), float(qty_adjust), float(closing_qty),
            float(opening_value), float(value_in), float(value_out), float(closing_value),
        ])
    for cell in ws[4]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(len(str(c.value or '')) for c in col) + 3, 28
        )

    for month in months:
        report = build_goods_materials_report(tenant, month_value=month)
        sheet = wb.create_sheet(month[:31])
        sheet.append([f'เดือน {report["goods_month_label"]}'])
        sheet.append([
            'รหัส', 'ชื่อ', 'ยกมา', 'รับเข้า', 'จ่ายออก', 'ปรับ', 'คงเหลือ',
            'มูลค่ายกมา', 'มูลค่ารับ', 'มูลค่าจ่าย', 'มูลค่าคงเหลือ',
        ])
        for row in report.get('goods_materials_rows') or []:
            sheet.append([
                row['code'], row['name'],
                float(row['opening_qty']), float(row['qty_in']), float(row['qty_out']),
                float(row['qty_adjust']), float(row['closing_qty']),
                float(row['opening_value']), float(row['value_in']),
                float(row['value_out']), float(row['closing_value']),
            ])
        for cell in sheet[2]:
            cell.fill = PatternFill('solid', fgColor='17385D')
            cell.font = Font(color='FFFFFF', bold=True)

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _excel_audit_trail(tenant, fiscal_year):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    qs = TaxAuditTrail.objects.filter(tenant=tenant).select_related('user').order_by('created_at', 'id')
    if fiscal_year and fiscal_year.start_date and fiscal_year.end_date:
        qs = qs.filter(
            created_at__date__gte=fiscal_year.start_date,
            created_at__date__lte=fiscal_year.end_date,
        )

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Audit Trail'
    ws.append(['Audit Trail ตามประกาศกรมสรรพากรฉบับที่ 89'])
    ws.append([])
    ws.append([
        'วันเวลา', 'ผู้ใช้', 'การกระทำ', 'ขอบเขต', 'ประเภทเอกสาร',
        'เลขอ้างอิง', 'ป้ายกำกับ', 'สรุป', 'เหตุผล',
    ])
    for entry in qs.iterator(chunk_size=500):
        ws.append([
            entry.created_at.strftime('%d/%m/%Y %H:%M:%S') if entry.created_at else '',
            entry.username or (entry.user.get_username() if entry.user_id else ''),
            entry.get_action_display() if hasattr(entry, 'get_action_display') else entry.action,
            entry.scopes or '',
            entry.object_type or '',
            entry.object_id or '',
            entry.object_label or '',
            (entry.summary or '')[:500],
            (entry.reason or '')[:300],
        ])
    for cell in ws[3]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = min(
            max(len(str(c.value or '')) for c in col) + 3, 40
        )
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _months_in_fiscal_year(fiscal_year):
    if not fiscal_year or not fiscal_year.start_date or not fiscal_year.end_date:
        today = date.today()
        return [today.strftime('%Y-%m')]
    months = []
    cursor = date(fiscal_year.start_date.year, fiscal_year.start_date.month, 1)
    end = date(fiscal_year.end_date.year, fiscal_year.end_date.month, 1)
    while cursor <= end:
        months.append(cursor.strftime('%Y-%m'))
        if cursor.month == 12:
            cursor = date(cursor.year + 1, 1, 1)
        else:
            cursor = date(cursor.year, cursor.month + 1, 1)
    return months


def _posted_journals_for_fy(tenant, fiscal_year):
    qs = (
        Journal.objects.filter(tenant=tenant, is_posted=True)
        .prefetch_related(
            Prefetch('lines', queryset=JournalLine.objects.select_related('account')),
            'attachments',
        )
        .order_by('jdate', 'entry_no')
    )
    if fiscal_year and fiscal_year.start_date and fiscal_year.end_date:
        qs = qs.filter(jdate__gte=fiscal_year.start_date, jdate__lte=fiscal_year.end_date)
    elif fiscal_year:
        qs = qs.filter(fiscal_year=fiscal_year)
    return list(qs)


def _fy_ledger_rows(account, tenant, fiscal_year):
    """Return ledger rows for FY with running balance carried from prior periods."""
    child_accounts = Account.objects.filter(
        tenant=tenant, parent=account.code, is_active=True,
    ).values_list('code', flat=True)
    account_codes = [account.code] + list(child_accounts)
    lines = (
        JournalLine.objects.select_related('journal', 'account')
        .filter(account__code__in=account_codes, journal__is_posted=True, journal__tenant=tenant)
        .order_by('journal__jdate', 'journal_id', 'id')
    )
    start = fiscal_year.start_date if fiscal_year else None
    end = fiscal_year.end_date if fiscal_year else None
    # Match build_account_ledger: start from 0, carry prior-period activity into running balance.
    balance = Decimal('0.00')
    period_rows = []
    for line in lines:
        if account.normal == 'debit':
            balance += (line.debit or Decimal('0')) - (line.credit or Decimal('0'))
        else:
            balance += (line.credit or Decimal('0')) - (line.debit or Decimal('0'))
        jdate = line.journal.jdate
        if start and jdate < start:
            continue
        if end and jdate > end:
            continue
        period_rows.append({'line': line, 'running_balance': balance})
    return period_rows


def _accounts_for_gl(tenant, report, fiscal_year):
    codes = set()
    for item in report.get('balances') or []:
        if (item.get('debit') or 0) or (item.get('credit') or 0):
            codes.add(item['code'])
    line_qs = JournalLine.objects.filter(
        journal__tenant=tenant, journal__is_posted=True,
    )
    if fiscal_year and fiscal_year.start_date and fiscal_year.end_date:
        line_qs = line_qs.filter(
            journal__jdate__gte=fiscal_year.start_date,
            journal__jdate__lte=fiscal_year.end_date,
        )
    codes.update(line_qs.values_list('account__code', flat=True).distinct())
    return list(
        Account.objects.filter(tenant=tenant, code__in=codes).order_by('code')
    )


def _is_cash_or_bank_account(account):
    text = f'{account.code} {account.name}'.lower()
    return any(term in text for term in (
        'เงินสด', 'ธนาคาร', 'เงินฝาก', 'cash', 'bank', 'ออมทรัพย์', 'กระแสรายวัน',
    ))


def _leaf_accounts(tenant, account_type=None):
    qs = Account.objects.filter(tenant=tenant, is_active=True).order_by('code')
    if account_type:
        qs = qs.filter(type=account_type)
    accounts = list(qs)
    parent_codes = {a.parent for a in accounts if a.parent}
    return [a for a in accounts if a.code not in parent_codes]


def _account_balance_through(account, tenant, *, before=None, through=None):
    """Running balance using account.opening_balance + posted lines."""
    bal = Decimal(account.opening_balance or Decimal('0.00'))
    qs = JournalLine.objects.filter(
        journal__tenant=tenant, journal__is_posted=True, account=account,
    )
    if before is not None:
        qs = qs.filter(journal__jdate__lt=before)
    if through is not None:
        qs = qs.filter(journal__jdate__lte=through)
    agg = qs.aggregate(d=Sum('debit'), c=Sum('credit'))
    debit = agg['d'] or Decimal('0.00')
    credit = agg['c'] or Decimal('0.00')
    if account.normal == 'credit':
        return (bal + credit - debit).quantize(Decimal('0.01'))
    return (bal + debit - credit).quantize(Decimal('0.01'))


def _equity_bucket(account):
    text = f'{account.code} {account.name}'.lower()
    if any(t in text for t in ('ทุนจดทะเบียน', 'ทุนเรือนหุ้น', 'ทุนจด', 'share capital', 'paid-in', '3001')):
        return 'capital'
    if any(t in text for t in ('กำไรสะสม', 'ขาดทุนสะสม', 'retained', '3002')):
        return 're'
    if any(t in text for t in ('กำไรสุทธิ', 'ขาดทุนสุทธิ', 'กำไร (ขาดทุน) สุทธิ', '3003')):
        return 'current_pl'
    return 'other'


def _classify_equity_move(line):
    text = f'{line.journal.description or ""} {line.description or ""}'.lower()
    if any(t in text for t in ('ปันผล', 'dividend')):
        return 'dividend'
    if any(t in text for t in ('ทุน', 'capital', 'หุ้น', 'share', 'เพิ่มทุน', 'ลดทุน')):
        return 'capital'
    return 'other'


def _build_sce_data(tenant, fiscal_year, report):
    start = fiscal_year.start_date if fiscal_year else None
    end = fiscal_year.end_date if fiscal_year else date.today()
    equity_accounts = _leaf_accounts(tenant, 'equity')
    cols = {
        'capital': {'opening': Decimal('0.00'), 'capital': Decimal('0.00'), 'profit': Decimal('0.00'),
                    'dividend': Decimal('0.00'), 'other': Decimal('0.00'), 'closing': Decimal('0.00')},
        're': {'opening': Decimal('0.00'), 'capital': Decimal('0.00'), 'profit': Decimal('0.00'),
               'dividend': Decimal('0.00'), 'other': Decimal('0.00'), 'closing': Decimal('0.00')},
        'other': {'opening': Decimal('0.00'), 'capital': Decimal('0.00'), 'profit': Decimal('0.00'),
                  'dividend': Decimal('0.00'), 'other': Decimal('0.00'), 'closing': Decimal('0.00')},
    }
    detail_rows = []
    for account in equity_accounts:
        bucket = _equity_bucket(account)
        if bucket == 'current_pl':
            # Current-year P&L equity account is represented via net_profit row, not double-count.
            continue
        target = 'capital' if bucket == 'capital' else ('re' if bucket == 're' else 'other')
        opening = _account_balance_through(account, tenant, before=start) if start else Decimal(account.opening_balance or 0)
        cols[target]['opening'] += opening
        closing = _account_balance_through(account, tenant, through=end)
        cols[target]['closing'] += closing

        lines = JournalLine.objects.filter(
            journal__tenant=tenant, journal__is_posted=True, account=account,
        ).select_related('journal')
        if start and end:
            lines = lines.filter(journal__jdate__gte=start, journal__jdate__lte=end)
        for line in lines.order_by('journal__jdate', 'id'):
            # Equity credit-normal: credit increases, debit decreases
            delta = (line.credit or Decimal('0')) - (line.debit or Decimal('0'))
            move_kind = _classify_equity_move(line)
            if move_kind == 'dividend':
                cols[target]['dividend'] += delta  # usually negative (debit)
            elif move_kind == 'capital':
                cols[target]['capital'] += delta
            else:
                cols[target]['other'] += delta
            detail_rows.append({
                'date': line.journal.jdate,
                'entry_no': line.journal.entry_no,
                'account': f'{account.code} {account.name}',
                'bucket': target,
                'kind': move_kind,
                'description': line.description or line.journal.description or '',
                'debit': line.debit or Decimal('0'),
                'credit': line.credit or Decimal('0'),
                'delta': delta,
            })

    net_profit = Decimal(report.get('net_profit') or 0)
    cols['re']['profit'] = net_profit
    # Closing for RE should include unclosed current profit (matches BS total_equity convention).
    cols['re']['closing'] = (
        cols['re']['opening'] + cols['re']['capital'] + cols['re']['profit']
        + cols['re']['dividend'] + cols['re']['other']
    ).quantize(Decimal('0.01'))
    for key in ('capital', 'other'):
        cols[key]['closing'] = (
            cols[key]['opening'] + cols[key]['capital'] + cols[key]['profit']
            + cols[key]['dividend'] + cols[key]['other']
        ).quantize(Decimal('0.01'))

    return {
        'start': start,
        'end': end,
        'cols': cols,
        'net_profit': net_profit,
        'detail_rows': detail_rows,
        'bs_total_equity': Decimal(report.get('total_equity') or 0),
    }


def _excel_sce(sce):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'SCE'
    start = sce['start']
    end = sce['end']
    ws.append(['งบแสดงการเปลี่ยนแปลงส่วนของเจ้าของ / ส่วนของผู้ถือหุ้น'])
    ws.append([
        f'สำหรับปีสิ้นสุดวันที่ {end.strftime("%d/%m/%Y")}' if end else '',
    ])
    ws.append([])
    ws.append(['รายการ', 'ทุนจดทะเบียน', 'กำไรสะสม', 'อื่น ๆ', 'รวม'])
    cols = sce['cols']

    def _row(label, field):
        c = cols['capital'][field]
        r = cols['re'][field]
        o = cols['other'][field]
        return [label, float(c), float(r), float(o), float(c + r + o)]

    opening_label = (
        f'ยอดยกมาต้นปี ({start.strftime("%d/%m/%Y")})' if start else 'ยอดยกมาต้นปี'
    )
    for label, field in [
        (opening_label, 'opening'),
        ('เพิ่มขึ้น/(ลดลง) ทุน', 'capital'),
        ('กำไร (ขาดทุน) สุทธิสำหรับปี', 'profit'),
        ('เงินปันผล / จัดสรร', 'dividend'),
        ('รายการอื่นในส่วนของเจ้าของ', 'other'),
        (f'ยอดยกไปปลายปี ({end.strftime("%d/%m/%Y")})' if end else 'ยอดยกไปปลายปี', 'closing'),
    ]:
        ws.append(_row(label, field))

    ws.append([])
    ws.append([
        'ยอดส่วนของเจ้าของตามงบดุล (ตรวจทาน)',
        '', '', '',
        float(sce['bs_total_equity']),
    ])
    ws.append([
        'ผลต่าง (ควรเป็น 0 หลังปิดบัญชี/จัดประเภท)',
        '', '', '',
        float(
            (cols['capital']['closing'] + cols['re']['closing'] + cols['other']['closing'])
            - sce['bs_total_equity']
        ),
    ])
    for cell in ws[4]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for row in ws.iter_rows(min_row=5, min_col=2, max_col=5):
        for cell in row:
            if isinstance(cell.value, (int, float)):
                cell.number_format = '#,##0.00'

    detail = wb.create_sheet('Equity Movements')
    detail.append(['วันที่', 'เลขที่', 'บัญชี', 'กลุ่ม', 'ประเภท', 'รายละเอียด', 'เดบิต', 'เครดิต', 'ผลสุทธิ'])
    for row in sce['detail_rows']:
        detail.append([
            row['date'].strftime('%d/%m/%Y') if row['date'] else '',
            row['entry_no'],
            row['account'],
            row['bucket'],
            row['kind'],
            row['description'][:200],
            float(row['debit']),
            float(row['credit']),
            float(row['delta']),
        ])
    for cell in detail[1]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)

    note = wb.create_sheet('หมายเหตุ')
    note.append(['คำอธิบายการจัดทำ'])
    note.append(['1. ยอดต้นปีคำนวณจากยอดยกมาบัญชี + รายการก่อนวันเริ่มปีงบประมาณ'])
    note.append(['2. กำไรสุทธิปีนี้ดึงจากงบกำไรขาดทุน (ยังไม่ปิดเข้ากำไรสะสมก็แสดงในคอลัมน์กำไรสะสม)'])
    note.append(['3. จัดประเภททุน/ปันผลจากคำสำคัญในคำอธิบายสมุดรายวัน — ควรตรวจทานก่อนส่งผู้สอบบัญชี'])
    note.append(['4. บัญชีประเภท "กำไรสุทธิปีปัจจุบัน" ไม่นับซ้ำกับแถวกำไรสุทธิ'])

    for sheet in wb.worksheets:
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(
                max((len(str(c.value or '')) for c in col), default=8) + 3, 42
            )
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _excel_notes_template(tenant, company, fiscal_year, report, as_of):
    import openpyxl
    from openpyxl.styles import Font

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    company_name = (getattr(company, 'company_name', None) or tenant.name) if company else tenant.name
    tax_id = getattr(company, 'tax_id', '') if company else ''
    address = getattr(company, 'address', '') if company else ''
    fy_label = getattr(fiscal_year, 'year_label', None) or '-'

    cover = wb.active
    cover.title = '00 Cover'
    cover.append(['หมายเหตุประกอบงบการเงิน (เทมเพลตช่วยงานสอบบัญชี)'])
    cover.append(['Notes to the Financial Statements — working template'])
    cover.append([])
    cover.append(['ชื่อกิจการ', company_name])
    cover.append(['เลขประจำตัวผู้เสียภาษี', tax_id or '-'])
    cover.append(['ที่อยู่', address or '-'])
    cover.append(['ปีงบประมาณ', fy_label])
    cover.append(['ณ วันที่', as_of.strftime('%d/%m/%Y')])
    cover.append([])
    cover.append(['คำเตือน', 'เอกสารนี้เป็นเทมเพลต PBC จากข้อมูลในระบบ ไม่ใช่หมายเหตุฉบับทางการที่รับรองแล้ว'])
    cover.append(['', 'ผู้จัดทำควรตรวจทาน เติมนโยบายบัญชีที่เลือกใช้จริง และเปิดเผยรายการสำคัญตามมาตรฐานที่บังคับใช้'])

    policies = wb.create_sheet('01 Policies')
    policies.append(['นโยบายการบัญชีที่สำคัญ (ร่าง — แก้ไขให้ตรงกับกิจการ)'])
    for line in [
        '1. เกณฑ์การจัดทำงบการเงิน: จัดทำตามเกณฑ์คงค้าง (accrual basis)',
        '2. สกุลเงินที่ใช้: บาท',
        '3. การรับรู้รายได้: เมื่อ consigned / ส่งมอบสินค้าหรือให้บริการและสามารถวัดมูลค่าได้อย่างน่าเชื่อถือ',
        '4. สินค้าคงเหลือ: วัดมูลค่าด้วยราคาทุนหรือมูลค่าสุทธิที่จะได้รับ แล้วแต่จำนวนใดจะต่ำกว่า (ตรวจวิธี FIFO/ต้นทุนเฉลี่ย)',
        '5. ที่ดิน อาคาร และอุปกรณ์: ราคาทุนหักค่าเสื่อมราคาสะสม — วิธีเส้นตรงตามอายุใช้งานโดยประมาณ',
        '6. ลูกหนี้การค้า: แสดงด้วยมูลค่าที่จะได้รับ (หักค่าเผื่อหนี้สงสัยจะสูญถ้ามี)',
        '7. ภาษีมูลค่าเพิ่ม / ภาษีเงินได้หัก ณ ที่จ่าย: บันทึกตามกฎหมายสรรพากร',
        '8. ประมาณการหนี้สินและภาระผูกพัน: เปิดเผยในหมายเหตุเมื่อมีสาระสำคัญ (กรอกเพิ่มเอง)',
    ]:
        policies.append([line])

    cash_sheet = wb.create_sheet('02 Cash Bank')
    cash_sheet.append(['เงินสดและรายการเทียบเท่าเงินสด / เงินฝากธนาคาร'])
    cash_sheet.append(['รหัส', 'ชื่อบัญชี', 'ยอด ณ วันสิ้นปี'])
    cash_total = Decimal('0.00')
    for acc in _leaf_accounts(tenant, 'asset'):
        if not _is_cash_or_bank_account(acc):
            continue
        bal = _account_balance_through(acc, tenant, through=as_of)
        if bal == 0:
            continue
        cash_sheet.append([acc.code, acc.name, float(bal)])
        cash_total += bal
    cash_sheet.append(['', 'รวม', float(cash_total)])

    ar = build_ar_aging_report(tenant, fiscal_year=fiscal_year, as_of=as_of)
    ap = build_ap_aging_report(tenant, fiscal_year=fiscal_year, as_of=as_of)
    ar_sheet = wb.create_sheet('03 Trade Receivables')
    ar_sheet.append(['ลูกหนี้การค้า — สรุปอายุลูกหนี้'])
    ar_sheet.append(['ลูกค้า', 'ยังไม่ครบกำหนด', '1-30', '31-60', '61-90', '>90', 'รวม'])
    for row in (ar.get('summary_rows') or [])[:200]:
        b = row.get('buckets') or {}
        ar_sheet.append([
            row.get('party_label') or '',
            float(b.get('current') or 0), float(b.get('1_30') or 0), float(b.get('31_60') or 0),
            float(b.get('61_90') or 0), float(b.get('over_90') or 0), float(row.get('total') or 0),
        ])
    ar_sheet.append(['รวม', '', '', '', '', '', float(ar.get('grand_total') or 0)])

    ap_sheet = wb.create_sheet('04 Trade Payables')
    ap_sheet.append(['เจ้าหนี้การค้า — สรุปอายุเจ้าหนี้'])
    ap_sheet.append(['คู่ค้า', 'ยังไม่ครบกำหนด', '1-30', '31-60', '61-90', '>90', 'รวม'])
    for row in (ap.get('summary_rows') or [])[:200]:
        b = row.get('buckets') or {}
        ap_sheet.append([
            row.get('party_label') or '',
            float(b.get('current') or 0), float(b.get('1_30') or 0), float(b.get('31_60') or 0),
            float(b.get('61_90') or 0), float(b.get('over_90') or 0), float(row.get('total') or 0),
        ])
    ap_sheet.append(['รวม', '', '', '', '', '', float(ap.get('grand_total') or 0)])

    inv = wb.create_sheet('05 Inventory')
    inv.append(['สินค้าคงเหลือ'])
    inv.append(['ดูรายละเอียดเต็มในไฟล์ 11_inventory_opening_in_out_closing.xlsx ของแพ็กเกจนี้'])
    inv.append([])
    inv.append(['รหัส', 'ชื่อ', 'จำนวนคงเหลือโดยประมาณ', 'มูลค่าโดยประมาณ'])
    # Lightweight: only products with any stock move, compute signed qty via aggregates
    product_ids = (
        StockMove.objects.filter(tenant=tenant, sdate__lte=as_of)
        .values_list('product_id', flat=True).distinct()
    )
    products = {
        p.id: p
        for p in Product.objects.filter(tenant=tenant, id__in=product_ids, product_type='product')
    }
    for pid, product in sorted(products.items(), key=lambda x: x[1].code):
        qs = StockMove.objects.filter(tenant=tenant, product_id=pid, sdate__lte=as_of)
        qty_in = qs.filter(move_type='in').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty_out = qs.filter(move_type='out').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty_adj = qs.filter(move_type='adjust').aggregate(s=Sum('qty'))['s'] or Decimal('0.00')
        qty = qty_in - qty_out + qty_adj
        if qty == 0:
            continue
        val = (qty * (product.cost or Decimal('0'))).quantize(Decimal('0.01'))
        inv.append([product.code, product.name, float(qty), float(val)])

    fa = wb.create_sheet('06 Fixed Assets')
    fa.append(['ที่ดิน อาคารและอุปกรณ์'])
    fa.append(['รหัส', 'ชื่อ', 'ราคาทุน', 'ค่าเสื่อมสะสม', 'มูลค่าตามบัญชี'])
    cost_t = acc_t = bv_t = Decimal('0.00')
    for asset in FixedAsset.objects.filter(tenant=tenant).order_by('asset_code'):
        cost_t += asset.purchase_price or 0
        acc_t += asset.accumulated_depreciation or 0
        bv_t += asset.book_value or 0
        fa.append([
            asset.asset_code, asset.name,
            float(asset.purchase_price or 0),
            float(asset.accumulated_depreciation or 0),
            float(asset.book_value or 0),
        ])
    fa.append(['รวม', '', float(cost_t), float(acc_t), float(bv_t)])

    eq = wb.create_sheet('07 Equity')
    eq.append(['ส่วนของเจ้าของ (จากงบดุล)'])
    eq.append(['รหัส/รายการ', 'ยอด'])
    for item in report.get('equity') or []:
        eq.append([f"{item.get('code', '')} {item.get('name', '')}".strip(), float(item.get('balance') or 0)])
    eq.append(['กำไรสุทธิปีปัจจุบัน', float(report.get('net_profit') or 0)])
    eq.append(['รวมส่วนของเจ้าของ', float(report.get('total_equity') or 0)])

    pl = wb.create_sheet('08 Income')
    pl.append(['รายได้และค่าใช้จ่ายหลัก'])
    pl.append(['รายการ', 'จำนวน'])
    pl.append(['รายได้', float(report.get('revenue') or 0)])
    pl.append(['ต้นทุนขาย', float(report.get('cogs') or 0)])
    pl.append(['กำไรขั้นต้น', float(report.get('gross_profit') or 0)])
    pl.append(['ค่าใช้จ่าย', float(report.get('expenses') or 0)])
    pl.append(['กำไรสุทธิ', float(report.get('net_profit') or 0)])

    other = wb.create_sheet('09 Other Disclosures')
    other.append(['รายการที่ต้องเปิดเผยเพิ่ม (กรอกเอง)'])
    for line in [
        'ภาระผูกพัน / คดีความ / หนังสือค้ำประกัน',
        'รายการกับบุคคลหรือกิจการที่เกี่ยวข้องกัน',
        'เหตุการณ์ภายหลังวันสิ้นรอบระยะเวลารายงาน',
        'สินทรัพย์ที่ใช้เป็นหลักประกัน',
        'สัญญาเช่า / สัญญาระยะยาว',
        'เงินเดือนและประมาณการผลประโยชน์พนักงาน (ดูชีต Payroll ถ้ามี)',
    ]:
        other.append([line, ''])

    pay = wb.create_sheet('10 Payroll')
    pay.append(['เงินเดือน / ค่าจ้าง (สรุปจาก PayrollPayment ในปีงบ)'])
    pay.append(['เดือน/ปี', 'จำนวนรายการ', 'ยอดจ่าย', 'ภาษีหัก ณ ที่จ่าย', 'ประกันสังคม'])
    pay_qs = PayrollPayment.objects.filter(tenant=tenant).select_related('period')
    if fiscal_year and fiscal_year.start_date and fiscal_year.end_date:
        # filter by period year/month overlapping FY roughly via calculation_date
        pay_qs = pay_qs.filter(
            calculation_date__gte=fiscal_year.start_date,
            calculation_date__lte=fiscal_year.end_date,
        )
    buckets = defaultdict(lambda: {'n': 0, 'amt': Decimal('0'), 'wht': Decimal('0'), 'ss': Decimal('0')})
    for p in pay_qs:
        key = f'{p.period.month:02d}/{p.period.year}' if p.period_id else '-'
        buckets[key]['n'] += 1
        buckets[key]['amt'] += p.amount or 0
        buckets[key]['wht'] += p.withholding_tax or 0
        buckets[key]['ss'] += p.social_security_deduction or 0
    for key in sorted(buckets.keys()):
        b = buckets[key]
        pay.append([key, b['n'], float(b['amt']), float(b['wht']), float(b['ss'])])

    dep = wb.create_sheet('11 Deposits')
    dep.append(['มัดจำลูกค้าคงเหลือ'])
    dep.append(['เลขที่', 'วันที่', 'ลูกค้า', 'ยอด', 'ใช้แล้ว', 'คืนแล้ว', 'คงเหลือ', 'สถานะ'])
    for d in CustomerDeposit.objects.filter(tenant=tenant).select_related('customer').order_by('-ddate')[:2000]:
        if d.balance <= 0:
            continue
        dep.append([
            d.dep_no, d.ddate.strftime('%d/%m/%Y') if d.ddate else '',
            d.customer.name if d.customer_id else '',
            float(d.amount), float(d.applied_amount), float(d.refunded_amount),
            float(d.balance), d.status,
        ])
    dep.append([])
    dep.append(['มัดจำคู่ค้าคงเหลือ'])
    dep.append(['เลขที่', 'วันที่', 'คู่ค้า', 'ยอด', 'ใช้แล้ว', 'คืนแล้ว', 'คงเหลือ', 'สถานะ'])
    for d in VendorDeposit.objects.filter(tenant=tenant).select_related('supplier').order_by('-ddate')[:2000]:
        if d.balance <= 0:
            continue
        dep.append([
            d.dep_no, d.ddate.strftime('%d/%m/%Y') if d.ddate else '',
            d.supplier.name if d.supplier_id else '',
            float(d.amount), float(d.applied_amount), float(d.refunded_amount),
            float(d.balance), d.status,
        ])

    for sheet in wb.worksheets:
        if sheet.max_row >= 1:
            for cell in sheet[1]:
                cell.font = Font(bold=True, color='17385D')
        for col in sheet.columns:
            sheet.column_dimensions[col[0].column_letter].width = min(
                max((len(str(c.value or '')) for c in col), default=8) + 3, 44
            )

    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _excel_bank_recon(tenant, fiscal_year, as_of):
    import openpyxl
    from openpyxl.styles import Font, PatternFill

    buf = io.BytesIO()
    wb = openpyxl.Workbook()
    summary = wb.active
    summary.title = 'Summary'
    summary.append(['งบกระทบยอดเงินฝากธนาคาร — ยอดตามบัญชีแยกประเภท (Book balance)'])
    summary.append([f'ณ วันที่ {as_of.strftime("%d/%m/%Y")}'])
    summary.append([])
    summary.append([
        'รหัส', 'ชื่อบัญชี', 'ยอดตามบัญชี (Book)',
        'รายการระหว่างทางฝาก (+)', 'เช็คค้างจ่าย (−)', 'ยอดปรับแล้ว',
        'ยอดตาม Statement', 'ผลต่าง', 'หมายเหตุ',
    ])
    summary.append([
        '', '', '',
        '(กรอก)', '(กรอก)', '',
        '(กรอกจากใบ Statement)', '', 'แนบ Bank Statement แยก',
    ])

    bank_accounts = [
        acc for acc in _leaf_accounts(tenant, 'asset')
        if _is_cash_or_bank_account(acc) and 'เงินสด' not in (acc.name or '').lower()
        and 'cash' not in (acc.name or '').lower()
    ]
    # If none classified as bank-only, include all cash/bank
    if not bank_accounts:
        bank_accounts = [acc for acc in _leaf_accounts(tenant, 'asset') if _is_cash_or_bank_account(acc)]

    packs = []
    for acc in bank_accounts:
        book = _account_balance_through(acc, tenant, through=as_of)
        summary.append([
            acc.code, acc.name, float(book),
            None, None, f'=C{summary.max_row}+D{summary.max_row}-E{summary.max_row}',
            None, f'=F{summary.max_row}-G{summary.max_row}', '',
        ])

        sheet_name = f'{acc.code}'[:31]
        ws = wb.create_sheet(sheet_name)
        ws.append([f'กระทบยอด — {acc.code} {acc.name}'])
        ws.append([f'ณ วันที่ {as_of.strftime("%d/%m/%Y")}'])
        ws.append([])
        ws.append(['ส่วนที่ 1: ยอดตามบัญชีแยกประเภท (Book)'])
        ws.append(['ยอดคงเหลือตามบัญชี', float(book)])
        ws.append([])
        ws.append(['ส่วนที่ 2: รายการระหว่างทาง (กรอกจาก Statement / เช็ค)'])
        ws.append(['รายการ', 'วันที่', 'จำนวน', 'หมายเหตุ'])
        for _ in range(8):
            ws.append(['เงินฝากระหว่างทาง / Outstanding deposit', '', None, ''])
        ws.append(['รวมฝากระหว่างทาง', '', None, ''])
        ws.append([])
        for _ in range(8):
            ws.append(['เช็คจ่ายยังไม่ขึ้นเงิน / Outstanding check', '', None, ''])
        ws.append(['รวมเช็คค้างจ่าย', '', None, ''])
        ws.append([])
        ws.append(['ส่วนที่ 3: สรุป'])
        ws.append(['ยอดตามบัญชี (Book)', float(book)])
        ws.append(['บวก: ฝากระหว่างทาง', None])
        ws.append(['หัก: เช็คค้างจ่าย', None])
        ws.append(['ยอดปรับแล้ว (Adjusted book)', None])
        ws.append(['ยอดตามใบ Statement', None])
        ws.append(['ผลต่าง (ต้องเป็น 0)', None])
        ws.append([])
        ws.append(['ส่วนที่ 4: รายการในบัญชีแยกประเภทช่วงปีงบ (อ้างอิง)'])
        ws.append(['วันที่', 'เลขที่', 'รายละเอียด', 'เดบิต', 'เครดิต', 'คงเหลือ'])

        rows = _fy_ledger_rows(acc, tenant, fiscal_year)
        packs.append((acc, rows))
        for row in rows:
            line = row['line']
            ws.append([
                line.journal.jdate.strftime('%d/%m/%Y') if line.journal.jdate else '',
                line.journal.entry_no,
                (line.description or line.journal.description or '')[:120],
                float(line.debit or 0),
                float(line.credit or 0),
                float(row['running_balance']),
            ])
        for cell in ws[1]:
            cell.font = Font(bold=True, color='17385D')

    for cell in summary[4]:
        cell.fill = PatternFill('solid', fgColor='17385D')
        cell.font = Font(color='FFFFFF', bold=True)
    for col in summary.columns:
        summary.column_dimensions[col[0].column_letter].width = min(
            max((len(str(c.value or '')) for c in col), default=8) + 3, 36
        )

    guide = wb.create_sheet('วิธีใช้')
    guide.append(['วิธีใช้งานงบกระทบยอดในแพ็กนี้'])
    guide.append(['1. ระบบใส่ยอด Book จากบัญชีแยกประเภทเงินฝากธนาคาร ณ วันสิ้นปีงบ'])
    guide.append(['2. นำ Bank Statement ณ วันเดียวกันมาเทียบ แล้วกรอกรายการระหว่างทางในชีตแต่ละบัญชี'])
    guide.append(['3. ผลต่างต้องเป็นศูนย์ — ถ้าไม่เป็น ให้หาเช็ค/ฝากค้างหรือรายการผิดบัญชี'])
    guide.append(['4. แนบไฟล์ Statement ต้นฉบับส่งผู้สอบบัญชีแยก (ระบบยังไม่เก็บภาพ Statement)'])

    wb.save(buf)
    buf.seek(0)
    ledger_bytes = export_account_ledgers_excel(packs) if packs else b''
    return buf.getvalue(), ledger_bytes


def build_auditor_pack_readme(*, tenant, company, fiscal_year, selected, generated_at):
    company_name = ''
    tax_id = ''
    if company:
        company_name = getattr(company, 'company_name', '') or ''
        tax_id = getattr(company, 'tax_id', '') or ''
    fy_label = getattr(fiscal_year, 'year_label', None) or 'ทุกปีงบประมาณ'
    fy_range = ''
    if fiscal_year and fiscal_year.start_date and fiscal_year.end_date:
        fy_range = (
            f'{fiscal_year.start_date.strftime("%d/%m/%Y")}'
            f' – {fiscal_year.end_date.strftime("%d/%m/%Y")}'
        )
    option_labels = {key: label for key, label, _ in AUDITOR_PACK_OPTIONS}
    selected_lines = [
        f'- {option_labels.get(key, key)}'
        for key in selected
        if key in option_labels
    ]
    lines = [
        'สรุปรายงานเพื่อส่งให้ผู้ตรวจสอบบัญชี (Phase 1 + Phase 2)',
        'Auditor Working Papers Pack — Biz-Flow / Managerial Accounting System III',
        '',
        f'บริษัท/กิจการ: {company_name or tenant.name}',
        f'Tenant slug: {tenant.slug}',
        f'เลขประจำตัวผู้เสียภาษี: {tax_id or "-"}',
        f'ปีงบประมาณ: {fy_label}' + (f' ({fy_range})' if fy_range else ''),
        f'สร้างเมื่อ: {generated_at.strftime("%d/%m/%Y %H:%M")}',
        '',
        'ไฟล์ที่รวมในแพ็กเกจนี้:',
        *selected_lines,
        '',
        'หมายเหตุ:',
        '- ชุดเอกสารช่วยงานตรวจสอบ (Prepared by Client) ไม่ใช่รายงานรับรองจากผู้สอบบัญชี',
        '- Phase 2: SCE / Notes template / Bank recon worksheet — ต้องตรวจทานและแนบ Statement จริง',
        '- สมุดรายวันแบ่งไฟล์อัตโนมัติทุก 2,500 รายการ',
        '- ควรแนบเอกสารต้นฉบับตามที่ผู้สอบบัญชีร้องขอเพิ่ม',
        '',
    ]
    return '\r\n'.join(lines).encode('utf-8-sig')


def build_auditor_pack_zip(
    *,
    tenant,
    company,
    fiscal_year,
    report,
    selected=None,
    build_monthly_vat_report=None,
    build_monthly_wht_report=None,
):
    """Return (zip_bytes, filename)."""
    selected = set(selected or [key for key, _label, default_on in AUDITOR_PACK_OPTIONS if default_on])
    # backward compat: old "vat" checkbox → tax_rdprep
    if 'vat' in selected:
        selected.add('tax_rdprep')
        selected.discard('vat')

    generated_at = datetime.now()
    fy_tag = _safe_label(getattr(fiscal_year, 'year_label', None) or date.today().isoformat())
    folder = f'Auditor_Pack_{tenant.slug}_{fy_tag}'
    as_of = fiscal_year.end_date if fiscal_year and fiscal_year.end_date else date.today()

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            f'{folder}/00_README.txt',
            build_auditor_pack_readme(
                tenant=tenant,
                company=company,
                fiscal_year=fiscal_year,
                selected=selected,
                generated_at=generated_at,
            ),
        )

        if 'coa' in selected:
            archive.writestr(
                f'{folder}/01_chart_of_accounts.xlsx',
                _excel_chart_of_accounts(tenant),
            )

        if 'financials' in selected:
            archive.writestr(
                f'{folder}/02_trial_balance.xlsx',
                export_trial_balance_excel(
                    report['balances'], report['total_dr'], report['total_cr'],
                    report.get('total_opening'), report.get('total_ending'),
                ),
            )
            archive.writestr(
                f'{folder}/02_trial_balance.pdf',
                export_trial_balance_pdf(
                    report['balances'], report['total_dr'], report['total_cr'],
                    report.get('total_opening'), report.get('total_ending'),
                ),
            )
            archive.writestr(
                f'{folder}/03_income_statement.xlsx',
                export_income_statement_excel(report),
            )
            archive.writestr(
                f'{folder}/04_balance_sheet.xlsx',
                export_balance_sheet_excel(
                    report['assets'], report['liabilities'], report['equity'],
                    report['net_profit'], report['total_assets'],
                    report['total_liabilities'], report['total_equity'],
                    report=report,
                ),
            )
            archive.writestr(
                f'{folder}/05_cash_flow.xlsx',
                export_cash_flow_excel(
                    report['cash_accounts'],
                    report['operating_cash_flow'],
                    report['investing_cash_flow'],
                    report['financing_cash_flow'],
                    report['net_cash_flow'],
                    report['total_cash'],
                ),
            )

        if 'sce' in selected:
            sce = _build_sce_data(tenant, fiscal_year, report)
            archive.writestr(
                f'{folder}/05b_statement_of_changes_in_equity.xlsx',
                _excel_sce(sce),
            )

        if 'notes' in selected:
            archive.writestr(
                f'{folder}/05c_notes_to_financial_statements.xlsx',
                _excel_notes_template(tenant, company, fiscal_year, report, as_of),
            )

        if 'bank_recon' in selected:
            recon_xlsx, bank_ledgers = _excel_bank_recon(tenant, fiscal_year, as_of)
            archive.writestr(f'{folder}/05d_bank_reconciliation.xlsx', recon_xlsx)
            if bank_ledgers:
                archive.writestr(f'{folder}/05d_bank_ledgers.xlsx', bank_ledgers)

        if 'aging' in selected:
            ar = build_ar_aging_report(tenant, fiscal_year=fiscal_year, as_of=as_of)
            ap = build_ap_aging_report(tenant, fiscal_year=fiscal_year, as_of=as_of)
            archive.writestr(
                f'{folder}/06_ar_aging.xlsx',
                _excel_aging(ar, 'อายุลูกหนี้ (AR Aging)', 'ลูกค้า'),
            )
            archive.writestr(
                f'{folder}/07_ap_aging.xlsx',
                _excel_aging(ap, 'อายุเจ้าหนี้ (AP Aging)', 'คู่ค้า'),
            )

        if 'journals' in selected:
            journals = _posted_journals_for_fy(tenant, fiscal_year)
            if not journals:
                archive.writestr(
                    f'{folder}/08_journals_posted.txt',
                    'ไม่มีสมุดรายวันที่โพสต์แล้วในช่วงปีงบประมาณนี้\r\n'.encode('utf-8-sig'),
                )
            else:
                for idx in range(0, len(journals), JOURNAL_CHUNK):
                    chunk = journals[idx:idx + JOURNAL_CHUNK]
                    part = (idx // JOURNAL_CHUNK) + 1
                    name = (
                        f'{folder}/08_journals_posted.xlsx'
                        if part == 1 and len(journals) <= JOURNAL_CHUNK
                        else f'{folder}/08_journals_posted_part{part:02d}.xlsx'
                    )
                    archive.writestr(name, export_journal_entries_excel(chunk, company))

        if 'gl' in selected:
            accounts = _accounts_for_gl(tenant, report, fiscal_year)
            packs = []
            for account in accounts:
                rows = _fy_ledger_rows(account, tenant, fiscal_year)
                if rows:
                    packs.append((account, rows))
            if not packs:
                archive.writestr(
                    f'{folder}/10_general_ledger.txt',
                    'ไม่มีรายการบัญชีแยกประเภทในช่วงปีงบประมาณนี้\r\n'.encode('utf-8-sig'),
                )
            else:
                for idx in range(0, len(packs), GL_SHEETS_PER_FILE):
                    chunk = packs[idx:idx + GL_SHEETS_PER_FILE]
                    part = (idx // GL_SHEETS_PER_FILE) + 1
                    name = (
                        f'{folder}/10_general_ledger.xlsx'
                        if part == 1 and len(packs) <= GL_SHEETS_PER_FILE
                        else f'{folder}/10_general_ledger_part{part:02d}.xlsx'
                    )
                    content = export_account_ledgers_excel(chunk)
                    if content:
                        archive.writestr(name, content)

        if 'inventory' in selected:
            archive.writestr(
                f'{folder}/11_inventory_opening_in_out_closing.xlsx',
                _excel_inventory_period(tenant, fiscal_year),
            )
            moves = StockMove.objects.filter(tenant=tenant).select_related('product')
            if fiscal_year and fiscal_year.start_date and fiscal_year.end_date:
                moves = moves.filter(
                    sdate__gte=fiscal_year.start_date,
                    sdate__lte=fiscal_year.end_date,
                )
            moves = list(moves.order_by('sdate', 'id')[:20000])
            archive.writestr(
                f'{folder}/11_stock_movements.xlsx',
                export_stock_moves_excel(moves),
            )

        if 'fixed_assets' in selected:
            archive.writestr(
                f'{folder}/12_fixed_assets.xlsx',
                _excel_fixed_assets(tenant, as_of=as_of),
            )

        if 'tax_rdprep' in selected and build_monthly_vat_report:
            months = _months_in_fiscal_year(fiscal_year)
            for month in months:
                try:
                    vat_report = build_monthly_vat_report(tenant, month)
                    archive.writestr(
                        f'{folder}/13_tax/vat_{month}.xlsx',
                        export_monthly_vat_excel(vat_report),
                    )
                    archive.writestr(
                        f'{folder}/13_tax/rdprep_vat_{month}.zip',
                        export_rd_prep_vat_zip(vat_report, company),
                    )
                except Exception:
                    continue
            if build_monthly_wht_report and months:
                try:
                    wht_report = build_monthly_wht_report(tenant, months[0], months[-1])
                    archive.writestr(
                        f'{folder}/13_tax/rdprep_wht_{months[0]}_{months[-1]}.zip',
                        export_rd_prep_wht_zip(wht_report),
                    )
                except Exception:
                    pass

        if 'audit_trail' in selected:
            archive.writestr(
                f'{folder}/14_audit_trail.xlsx',
                _excel_audit_trail(tenant, fiscal_year),
            )

    buf.seek(0)
    filename = f'Auditor_Pack_{tenant.slug}_{fy_tag}_{generated_at.strftime("%Y%m%d")}.zip'
    return buf.getvalue(), filename
