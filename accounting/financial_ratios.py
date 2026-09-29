"""Financial ratio analysis from income statement + balance sheet totals."""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP


ZERO = Decimal('0.00')
HUNDRED = Decimal('100')


def _d(value) -> Decimal:
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except Exception:
        return ZERO


def _q(value: Decimal, places: str = '0.01') -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _pct(numerator, denominator) -> Decimal | None:
    num, den = _d(numerator), _d(denominator)
    if den == 0:
        return None
    return _q(num / den * HUNDRED)


def _times(numerator, denominator) -> Decimal | None:
    num, den = _d(numerator), _d(denominator)
    if den == 0:
        return None
    return _q(num / den, '0.001')


def _sum_items(items, key='balance') -> Decimal:
    return _d(sum((_d(item.get(key)) for item in (items or [])), ZERO))


def _is_current_asset(item: dict) -> bool:
    code = str(item.get('code') or '')
    name = (item.get('name') or '').lower()
    if code.startswith(('11', '12', '13', '14')):
        return True
    keywords = (
        'เงินสด', 'ธนาคาร', 'ลูกหนี้', 'สินค้าคงเหลือ', 'สินค้าคงคลัง',
        'วัสดุสิ้นเปลือง', 'เงินจ่ายล่วงหน้า', 'ภาษีซื้อ', 'เงินฝาก',
        'cash', 'bank', 'receivable', 'inventory', 'prepaid',
    )
    return any(k in name for k in keywords)


def _is_inventory(item: dict) -> bool:
    code = str(item.get('code') or '')
    name = (item.get('name') or '').lower()
    if code.startswith('13'):
        return True
    keywords = ('สินค้าคงเหลือ', 'สินค้าคงคลัง', 'วัตถุดิบ', 'งานระหว่างทำ', 'inventory', 'stock')
    return any(k in name for k in keywords)


def _is_current_liability(item: dict) -> bool:
    code = str(item.get('code') or '')
    name = (item.get('name') or '').lower()
    if code.startswith('21'):
        return True
    # Long-term style codes (22xx+) stay non-current unless keyword says otherwise
    if code.startswith('22') or code.startswith('23'):
        lt_keywords = ('ระยะยาว', 'long-term', 'long term', 'หุ้นกู้')
        if any(k in name for k in lt_keywords):
            return False
    keywords = (
        'เจ้าหนี้', 'ค้างจ่าย', 'เงินรับล่วงหน้า', 'ภาษีขาย', 'ภาษีหัก',
        'เงินกู้ยืมระยะสั้น', 'overdraft', 'payable', 'accrued', 'short-term',
    )
    return any(k in name for k in keywords)


def _ratio_row(key, name_th, name_en, formula, value, unit, prior=None, *, better='higher', note=''):
    """unit: 'pct' | 'x' | 'days'"""
    change = None
    change_pct = None
    if value is not None and prior is not None:
        change = _q(value - prior, '0.001' if unit == 'x' else '0.01')
        if prior != 0:
            change_pct = _q((value - prior) / abs(prior) * HUNDRED)
    return {
        'key': key,
        'name_th': name_th,
        'name_en': name_en,
        'formula': formula,
        'value': value,
        'prior': prior,
        'change': change,
        'change_pct': change_pct,
        'unit': unit,
        'better': better,  # higher | lower | neutral
        'note': note,
    }


def classify_bs_buckets(assets, liabilities):
    """Split BS lines into current / inventory using Thai CoA heuristics."""
    current_assets = [i for i in (assets or []) if _is_current_asset(i)]
    inventory = [i for i in (assets or []) if _is_inventory(i)]
    current_liabilities = [i for i in (liabilities or []) if _is_current_liability(i)]

    # Fallback: if heuristics find nothing, treat all as current so ratios still compute
    if not current_assets and assets:
        current_assets = list(assets)
    if not current_liabilities and liabilities:
        current_liabilities = list(liabilities)

    return {
        'current_assets': _sum_items(current_assets),
        'inventory': _sum_items(inventory),
        'current_liabilities': _sum_items(current_liabilities),
        'current_assets_prior': _sum_items(current_assets, 'prior_balance'),
        'inventory_prior': _sum_items(inventory, 'prior_balance'),
        'current_liabilities_prior': _sum_items(current_liabilities, 'prior_balance'),
        'used_fallback_ca': bool(assets) and not any(_is_current_asset(i) for i in assets),
        'used_fallback_cl': bool(liabilities) and not any(_is_current_liability(i) for i in liabilities),
    }


def build_financial_ratios(
    *,
    revenue,
    cogs,
    expenses,
    gross_profit,
    net_profit,
    total_assets,
    total_liabilities,
    total_equity,
    total_cash,
    assets=None,
    liabilities=None,
    prior_revenue=None,
    prior_cogs=None,
    prior_expenses=None,
    prior_gross_profit=None,
    prior_net_profit=None,
    prior_total_assets=None,
    prior_total_liabilities=None,
    prior_total_equity=None,
    prior_total_cash=None,
    compare_enabled=False,
):
    buckets = classify_bs_buckets(assets, liabilities)
    ca = buckets['current_assets']
    inv = buckets['inventory']
    cl = buckets['current_liabilities']
    cash = _d(total_cash)

    # Prior buckets prefer prior_balance on same lines; fall back to prior totals when no compare lines
    if compare_enabled:
        ca_p = buckets['current_assets_prior']
        inv_p = buckets['inventory_prior']
        cl_p = buckets['current_liabilities_prior']
        if ca_p == 0 and _d(prior_total_assets):
            # when compare merge didn't fill prior on CA subset, leave as computed
            pass
        cash_p = _d(prior_total_cash)
    else:
        ca_p = inv_p = cl_p = cash_p = None

    rev = _d(revenue)
    gp = _d(gross_profit)
    np_ = _d(net_profit)
    exp = _d(expenses)
    ta = _d(total_assets)
    tl = _d(total_liabilities)
    te = _d(total_equity)
    cogs_v = _d(cogs)

    # Averages for ROA/ROE when prior available (beginning+ending)/2
    avg_assets = None
    avg_equity = None
    if compare_enabled and _d(prior_total_assets) != 0:
        avg_assets = _q((_d(prior_total_assets) + ta) / 2)
    if compare_enabled and _d(prior_total_equity) != 0:
        avg_equity = _q((_d(prior_total_equity) + te) / 2)

    roa_den = avg_assets if avg_assets else ta
    roe_den = avg_equity if avg_equity else te

    profitability = [
        _ratio_row(
            'gross_margin', 'อัตรากำไรขั้นต้น', 'Gross Profit Margin',
            'กำไรขั้นต้น ÷ รายได้ × 100',
            _pct(gp, rev), 'pct',
            _pct(prior_gross_profit, prior_revenue) if compare_enabled else None,
        ),
        _ratio_row(
            'net_margin', 'อัตรากำไรสุทธิ', 'Net Profit Margin',
            'กำไรสุทธิ ÷ รายได้ × 100',
            _pct(np_, rev), 'pct',
            _pct(prior_net_profit, prior_revenue) if compare_enabled else None,
        ),
        _ratio_row(
            'expense_ratio', 'อัตราส่วนค่าใช้จ่ายต่อรายได้', 'Expense Ratio',
            'ค่าใช้จ่าย ÷ รายได้ × 100',
            _pct(exp, rev), 'pct',
            _pct(prior_expenses, prior_revenue) if compare_enabled else None,
            better='lower',
        ),
        _ratio_row(
            'cogs_ratio', 'อัตราส่วนต้นทุนขายต่อรายได้', 'COGS Ratio',
            'ต้นทุนขาย ÷ รายได้ × 100',
            _pct(cogs_v, rev), 'pct',
            _pct(prior_cogs, prior_revenue) if compare_enabled else None,
            better='lower',
        ),
        _ratio_row(
            'roa', 'อัตราผลตอบแทนจากสินทรัพย์ (ROA)', 'Return on Assets',
            'กำไรสุทธิ ÷ สินทรัพย์รวม' + (' (เฉลี่ย)' if avg_assets else '') + ' × 100',
            _pct(np_, roa_den), 'pct',
            _pct(prior_net_profit, prior_total_assets) if compare_enabled else None,
            note='ใช้สินทรัพย์เฉลี่ยเมื่อมีปีเปรียบเทียบ' if avg_assets else '',
        ),
        _ratio_row(
            'roe', 'อัตราผลตอบแทนผู้ถือหุ้น (ROE)', 'Return on Equity',
            'กำไรสุทธิ ÷ ส่วนของผู้ถือหุ้น' + (' (เฉลี่ย)' if avg_equity else '') + ' × 100',
            _pct(np_, roe_den), 'pct',
            _pct(prior_net_profit, prior_total_equity) if compare_enabled else None,
            note='ใช้ส่วนของผู้ถือหุ้นเฉลี่ยเมื่อมีปีเปรียบเทียบ' if avg_equity else '',
        ),
    ]

    liquidity = [
        _ratio_row(
            'current_ratio', 'อัตราส่วนสภาพคล่อง (Current Ratio)', 'Current Ratio',
            'สินทรัพย์หมุนเวียน ÷ หนี้สินหมุนเวียน',
            _times(ca, cl), 'x',
            _times(ca_p, cl_p) if compare_enabled else None,
        ),
        _ratio_row(
            'quick_ratio', 'อัตราส่วนสภาพคล่องหมุนเร็ว (Quick Ratio)', 'Quick / Acid-test',
            '(สินทรัพย์หมุนเวียน − สินค้าคงเหลือ) ÷ หนี้สินหมุนเวียน',
            _times(ca - inv, cl), 'x',
            _times((ca_p or ZERO) - (inv_p or ZERO), cl_p) if compare_enabled else None,
        ),
        _ratio_row(
            'cash_ratio', 'อัตราส่วนเงินสด (Cash Ratio)', 'Cash Ratio',
            'เงินสดและรายการเทียบเท่า ÷ หนี้สินหมุนเวียน',
            _times(cash, cl), 'x',
            _times(cash_p, cl_p) if compare_enabled else None,
        ),
    ]

    leverage = [
        _ratio_row(
            'debt_to_equity', 'อัตราส่วนหนี้สินต่อทุน (D/E)', 'Debt to Equity',
            'หนี้สินรวม ÷ ส่วนของผู้ถือหุ้น',
            _times(tl, te), 'x',
            _times(prior_total_liabilities, prior_total_equity) if compare_enabled else None,
            better='lower',
        ),
        _ratio_row(
            'debt_ratio', 'อัตราส่วนหนี้สินต่อสินทรัพย์', 'Debt Ratio',
            'หนี้สินรวม ÷ สินทรัพย์รวม × 100',
            _pct(tl, ta), 'pct',
            _pct(prior_total_liabilities, prior_total_assets) if compare_enabled else None,
            better='lower',
        ),
        _ratio_row(
            'equity_ratio', 'อัตราส่วนส่วนของผู้ถือหุ้นต่อสินทรัพย์', 'Equity Ratio',
            'ส่วนของผู้ถือหุ้น ÷ สินทรัพย์รวม × 100',
            _pct(te, ta), 'pct',
            _pct(prior_total_equity, prior_total_assets) if compare_enabled else None,
        ),
    ]

    efficiency = [
        _ratio_row(
            'asset_turnover', 'อัตราหมุนเวียนสินทรัพย์', 'Asset Turnover',
            'รายได้ ÷ สินทรัพย์รวม',
            _times(rev, roa_den), 'x',
            _times(prior_revenue, prior_total_assets) if compare_enabled else None,
        ),
        _ratio_row(
            'inventory_turnover', 'อัตราหมุนเวียนสินค้าคงเหลือ', 'Inventory Turnover',
            'ต้นทุนขาย ÷ สินค้าคงเหลือ',
            _times(cogs_v, inv), 'x',
            _times(prior_cogs, inv_p) if compare_enabled and inv_p else None,
            note='ต้องการยอดสินค้าคงเหลือ (บัญชี 13xx) ในงบดุล',
        ),
    ]

    groups = [
        {'key': 'profitability', 'title_th': 'ความสามารถทำกำไร (Profitability)', 'title_en': 'Profitability', 'ratios': profitability},
        {'key': 'liquidity', 'title_th': 'สภาพคล่อง (Liquidity)', 'title_en': 'Liquidity', 'ratios': liquidity},
        {'key': 'leverage', 'title_th': 'โครงสร้างเงินทุน (Leverage)', 'title_en': 'Leverage', 'ratios': leverage},
        {'key': 'efficiency', 'title_th': 'ประสิทธิภาพ (Efficiency)', 'title_en': 'Efficiency', 'ratios': efficiency},
    ]

    highlights = [
        next(r for r in profitability if r['key'] == 'gross_margin'),
        next(r for r in profitability if r['key'] == 'net_margin'),
        next(r for r in profitability if r['key'] == 'roe'),
        next(r for r in profitability if r['key'] == 'roa'),
        next(r for r in liquidity if r['key'] == 'current_ratio'),
        next(r for r in leverage if r['key'] == 'debt_to_equity'),
    ]

    return {
        'ratio_groups': groups,
        'ratio_highlights': highlights,
        'ratio_inputs': {
            'revenue': rev,
            'cogs': cogs_v,
            'expenses': exp,
            'gross_profit': gp,
            'net_profit': np_,
            'total_assets': ta,
            'total_liabilities': tl,
            'total_equity': te,
            'total_cash': cash,
            'current_assets': ca,
            'inventory': inv,
            'current_liabilities': cl,
            'avg_assets': avg_assets,
            'avg_equity': avg_equity,
            'used_fallback_ca': buckets['used_fallback_ca'],
            'used_fallback_cl': buckets['used_fallback_cl'],
        },
    }
