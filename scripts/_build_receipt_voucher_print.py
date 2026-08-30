"""Transform payment_voucher_print.html -> receipt_voucher_print.html."""
from pathlib import Path
import re

ROOT = Path(r'E:\accounting_2-pos')
text = (ROOT / 'templates/accounting/payment_voucher_print.html').read_text(encoding='utf-8')

replacements = [
    ('settlements', 'collections'),
    ('{% for s in collections %}', '{% for col in collections %}'),
    ('voucher.payee_name', 'voucher.payer_name'),
    ('voucher.supplier.name', 'voucher.customer.name'),
    ('voucher.purchase.pur_no', 'voucher.invoice.inv_no'),
    ('voucher.purchase', 'voucher.invoice'),
    ('voucher.expense_account', 'voucher.revenue_account'),
    ('voucher.ap_account', 'voucher.ar_account'),
    ("voucher.kind == 'expense'", "voucher.kind == 'income'"),
    ("voucher.kind == 'ap'", "voucher.kind == 'ar'"),
    ('voucher.paid_amount', 'voucher.received_amount'),
    ('s.pay_no', 'col.rec_no'),
    ('s.pdate', 'col.pdate'),
    ('s.amount', 'col.amount'),
    ('s.method', 'col.method'),
    ('s.dest_account', 'col.dest_account'),
    ('ผู้รับเงิน', 'ผู้จ่ายเงิน'),
    ('อ้างอิงใบซื้อ', 'อ้างอิงใบขาย'),
    ('บัญชีค่าใช้จ่าย', 'บัญชีรายได้'),
    ('บัญชีเจ้าหนี้', 'บัญชีลูกหนี้'),
    ('ยอดสุทธิจ่าย', 'ยอดสุทธิรับ'),
    ('จ่ายแล้ว / คงเหลือ', 'รับแล้ว / คงเหลือ'),
    ('ประวัติการจ่าย', 'ประวัติการรับ'),
    ('จ่ายจาก', 'รับเข้า'),
]
for old, new in replacements:
    text = text.replace(old, new)

text = re.sub(r'\s*{% if voucher\.job_order %}.*?{% endif %}\s*', '\n', text, flags=re.DOTALL)

(ROOT / 'templates/accounting/receipt_voucher_print.html').write_text(text, encoding='utf-8')
print('OK')
