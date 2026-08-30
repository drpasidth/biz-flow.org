"""Transform payment_vouchers.html -> receipt_vouchers.html."""
from pathlib import Path
import re

ROOT = Path(r'E:\accounting_2-pos')
text = (ROOT / 'templates/accounting/payment_vouchers.html').read_text(encoding='utf-8')

replacements = [
    ('accounting:payment_vouchers', 'accounting:receipt_vouchers'),
    ('accounting:payment_voucher_print', 'accounting:receipt_voucher_print'),
    ('accounting:payment_voucher_edit_qr', 'accounting:receipt_voucher_edit_qr'),
    ('accounting:payment_voucher_attach_qr', 'accounting:receipt_voucher_attach_qr'),
    ('open_purchases', 'open_invoices'),
    ('expense_accounts', 'revenue_accounts'),
    ('ap_accounts', 'ar_accounts'),
    ('default_ap', 'default_ar'),
    ('{% for s in suppliers %}', '{% for cust in customers %}'),
    ('paid_in_period', 'received_in_period'),
    ('paid_period_label', 'received_period_label'),
    ('{% for s in settlements %}', '{% for col in collections %}'),
    ('v.paid_amount', 'v.received_amount'),
    ('v.payee_name', 'v.payer_name'),
    ('v.supplier_id', 'v.customer_id'),
    ('v.supplier.name', 'v.customer.name'),
    ('v.purchase.pur_no', 'v.invoice.inv_no'),
    ('v.purchase', 'v.invoice'),
    ('v.expense_account', 'v.revenue_account'),
    ('v.ap_account', 'v.ar_account'),
    ("v.kind == 'expense'", "v.kind == 'income'"),
    ("v.kind == 'ap'", "v.kind == 'ar'"),
    ("v.status == 'paid'", "v.status == 'received'"),
    ('p.pv_remaining', 'p.rv_remaining'),
    ('p.pv_paid', 'p.rv_received'),
    ('p.pur_no', 'p.inv_no'),
    ('p.supplier.name', 'p.customer.name'),
    ('p.supplier', 'p.customer'),
    ('data-purchase-id', 'data-invoice-id'),
    ('data-purchase-no', 'data-invoice-no'),
    ('expense_account_code', 'revenue_account_code'),
    ('ap_account_code', 'ar_account_code'),
    ('supplier_id', 'customer_id'),
    ('purchase_id', 'invoice_id'),
    ('pay_now', 'collect_now'),
    ('source_account_code', 'dest_account_code'),
    ('record_payment', 'record_collection'),
    ('void_payment', 'void_collection'),
    ('payment_id', 'collection_id'),
    ('payment_proof', 'collection_proof'),
    ('s.pay_no', 'col.rec_no'),
    ('createExpenseModal', 'createIncomeModal'),
    ('createApModal', 'createArModal'),
    ('expSupplierId', 'expCustomerId'),
    ('expSupplierSelect', 'expCustomerSelect'),
    ('apPurchaseId', 'arInvoiceId'),
    ('apPurchaseHint', 'arInvoiceHint'),
    ('apPurchaseSelect', 'arInvoiceSelect'),
    ('apDescription', 'arDescription'),
    ('apPayee', 'arPayer'),
    ('apPayNow', 'arCollectNow'),
    ('apPayAmount', 'arCollectAmount'),
    ('expPayee', 'expPayer'),
    ('expPayNow', 'expCollectNow'),
    ('payModal', 'collectModal'),
    ('payVoucherId', 'collectVoucherId'),
    ('payVoucherNo', 'collectVoucherNo'),
    ('payBalanceLabel', 'collectBalanceLabel'),
    ('payAmount', 'collectAmount'),
    ('edit-expense-only', 'edit-income-only'),
    ('editExpenseCode', 'editRevenueCode'),
    ('editApCode', 'editArCode'),
    ('data-expense-code', 'data-revenue-code'),
    ('data-ap-code', 'data-ar-code'),
    ('data-payee', 'data-payer'),
    ('data-supplier-id', 'data-customer-id'),
    ('data-sort-payee', 'data-sort-payer'),
    ('data-sort-supplier', 'data-sort-customer'),
    ('editSupplierId', 'editCustomerId'),
    ('editPayee', 'editPayer'),
    ('editRequester', 'editReceiver'),
    ('data-requester', 'data-receiver'),
    ('requester_name', 'receiver_name'),
    ('pvDateFilterForm', 'rvDateFilterForm'),
    ('pvFilter', 'rvFilter'),
    ('pvMonthSelect', 'rvMonthSelect'),
    ('open=create-expense', 'open=create-income'),
    ('open=create-ap', 'open=create-ar'),
    ("kind\" value=\"expense\"", "kind\" value=\"income\""),
    ("kind\" value=\"ap\"", "kind\" value=\"ar\""),
    ("data-kind=\"expense\"", "data-kind=\"income\""),
    ("data-kind=\"ap\"", "data-kind=\"ar\""),
    ("kind !== 'expense'", "kind !== 'income'"),
    ("kind === 'expense'", "kind === 'income'"),
    ("kind === 'ap'", "kind === 'ar'"),
    ("openTarget === 'create-expense'", "openTarget === 'create-income'"),
    ('recalcEditExpense', 'recalcEditIncome'),
    ('recalcExpense', 'recalcIncome'),
    ('name="payee_name"', 'name="payer_name"'),
    ('{{ s.id }}', '{{ cust.id }}'),
    ('{{ s.name }}', '{{ cust.name }}'),
    ('{{ s.code }}', '{{ cust.code }}'),
    ('data-name="{{ cust.name }}"', 'data-name="{{ cust.name }}"'),
]
for old, new in replacements:
    text = text.replace(old, new)

# Settlement row fields (loop var col)
for old, new in [
    ('{% if s.is_void %}', '{% if col.is_void %}'),
    ('s.pdate', 'col.pdate'),
    ('s.amount', 'col.amount'),
    ('s.method', 'col.method'),
    ('s.dest_account', 'col.dest_account'),
    ('s.journal', 'col.journal'),
    ('s.note', 'col.note'),
    ('s.id', 'col.id'),
    ('s.voucher', 'col.voucher'),
]:
    text = text.replace(old, new)

thai = [
    ('ใบสำคัญจ่าย', 'ใบสำคัญรับ'),
    ('ยอดรอจ่าย / ค้างจ่าย', 'ยอดรอรับ / ค้างรับ'),
    ('จ่ายจากบัญชีเงินสด/ธนาคารใดก็ได้ · รองรับทยอยจ่ายเจ้าหนี้พร้อมประวัติ',
     'รับเข้าบัญชีเงินสด/ธนาคารใดก็ได้ · รองรับทยอยรับลูกหนี้พร้อมประวัติ'),
    ('+ จ่ายค่าใช้จ่าย', '+ รับรายได้'),
    ('+ จ่ายเจ้าหนี้', '+ รับลูกหนี้'),
    ('ใบสำคัญจ่ายนี้จ่ายจากบัญชีเงินสด/ธนาคารที่เลือก และ<strong>ลงบัญชีทันทีทุกครั้งที่จ่าย</strong>',
     'ใบสำคัญรับนี้รับเข้าบัญชีเงินสด/ธนาคารที่เลือก และ<strong>ลงบัญชีทันทีทุกครั้งที่รับ</strong>'),
    ('(Dr ค่าใช้จ่ายหรือเจ้าหนี้ / Cr เงินสด-ธนาคาร)',
     '(Dr เงินสด-ธนาคาร / Cr รายได้หรือลูกหนี้)'),
    ('กรณีเจ้าหนี้สามารถทยอยจ่ายเป็นเงินสดหรือโอนได้ — ประวัติการจ่ายจะถูกเก็บไว้ทุกงวด',
     'กรณีลูกหนี้สามารถทยอยรับเป็นเงินสดหรือโอนได้ — ประวัติการรับจะถูกเก็บไว้ทุกงวด'),
    ('ประวัติการจ่าย', 'ประวัติการรับ'),
    ('รอจ่ายเจ้าหนี้', 'รอรับลูกหนี้'),
    ('ผู้รับ / รายการ', 'ผู้จ่าย / รายการ'),
    ('จ่ายแล้ว', 'รับแล้ว'),
    ('<span class="badge text-bg-primary">เจ้าหนี้</span>', '<span class="badge text-bg-primary">ลูกหนี้</span>'),
    ('<span class="badge text-bg-secondary">ค่าใช้จ่าย</span>', '<span class="badge text-bg-secondary">รายได้</span>'),
    ('<span class="badge text-bg-success">จ่ายครบ</span>', '<span class="badge text-bg-success">รับครบ</span>'),
    ('<span class="badge text-bg-warning text-dark">จ่ายบางส่วน</span>', '<span class="badge text-bg-warning text-dark">รับบางส่วน</span>'),
    ('<span class="badge text-bg-light text-dark border">รอจ่าย</span>', '<span class="badge text-bg-light text-dark border">รอรับ</span>'),
    ('">จ่าย</button>', '">รับ</button>'),
    ('จะกลับรายการจ่ายและบัญชีด้วย', 'จะกลับรายการรับและบัญชีด้วย'),
    ('ยังไม่มีใบสำคัญจ่าย', 'ยังไม่มีใบสำคัญรับ'),
    ('เลขที่จ่าย', 'เลขที่รับ'),
    ('ยกเลิกการจ่ายนี้และกลับรายการบัญชี', 'ยกเลิกการรับนี้และกลับรายการบัญชี'),
    ('ยังไม่มีประวัติการจ่าย', 'ยังไม่มีประวัติการรับ'),
    ('สร้างใบสำคัญ / จ่าย', 'สร้างใบสำคัญ / รับ'),
    ('ไม่มีใบซื้อค้างจ่าย', 'ไม่มีใบขายค้างรับ'),
    ('สร้างใบสำคัญจ่ายค่าใช้จ่าย', 'สร้างใบสำคัญรับรายได้'),
    ('บัญชีค่าใช้จ่าย', 'บัญชีรายได้'),
    ('ผู้รับเงิน (จากลูกค้า)', 'ลูกค้า'),
    ('ชื่อผู้รับเงิน', 'ชื่อผู้จ่ายเงิน'),
    ('เลือกจากคู่ค้าด้านบน หรือพิมพ์เอง', 'เลือกจากลูกค้าด้านบน หรือพิมพ์เอง'),
    ('ไม่เครดิตภาษีซื้อ', 'ไม่แยกภาษีขาย'),
    ('นำไปคำนวณภาษีซื้อ (เครดิต VAT)', 'แยกบัญชีภาษีขาย (Cr VAT output)'),
    ('ไม่แยกบัญชีภาษีซื้อ', 'ไม่แยกบัญชีภาษีขาย'),
    ('สุทธิจ่ายจากบัญชี', 'สุทธิรับเข้าบัญชี'),
    ('จ่ายทันทีจากบัญชีด้านล่าง', 'รับทันทีเข้าบัญชีด้านล่าง'),
    ('Dr ค่าใช้จ่าย (+ ภาษีซื้อถ้าเครดิต VAT) / Cr เงินสด-ธนาคาร (+ หัก ณ ที่จ่ายถ้ามี)',
     'Dr เงินสด-ธนาคาร (+ หัก ณ ที่จ่ายค้างรับถ้ามี) / Cr รายได้ (+ ภาษีขายถ้าแยก VAT)'),
    ('วิธีจ่าย', 'วิธีรับ'),
    ('จ่ายจากบัญชี', 'รับเข้าบัญชี'),
    ('หลักฐานสลิปแนบตอนกด <strong>จ่าย</strong>', 'หลักฐานสลิปแนบตอนกด <strong>รับ</strong>'),
    ('สร้างใบสำคัญจ่ายเจ้าหนี้', 'สร้างใบสำคัญรับลูกหนี้'),
    ('จ่ายเจ้าหนี้', 'รับลูกหนี้'),
    ('ใบซื้อค้างจ่าย', 'ใบขายค้างรับ'),
    ('เลือกใบซื้อเพื่อทยอยจ่ายและเก็บประวัติ', 'เลือกใบขายเพื่อทยอยรับและเก็บประวัติ'),
    ('บัญชีเจ้าหนี้', 'บัญชีลูกหนี้'),
    ('ยอดใบสำคัญ (ยอดที่ต้องจ่ายทั้งหมด)', 'ยอดใบสำคัญ (ยอดที่ต้องรับทั้งหมด)'),
    ('บันทึกการจ่ายงวดนี้ทันที', 'บันทึกการรับงวดนี้ทันที'),
    ('จำนวนที่จ่ายงวดนี้', 'จำนวนที่รับงวดนี้'),
    ('ถ้าว่าง = จ่ายเต็มยอดใบสำคัญ', 'ถ้าว่าง = รับเต็มยอดใบสำคัญ'),
    ('แนบไฟล์ใบสำคัญจ่าย', 'แนบไฟล์ใบสำคัญรับ'),
    ('ส่งเข้าใบสำคัญจ่ายใบนี้', 'ส่งเข้าใบสำคัญรับใบนี้'),
    ('บันทึกการจ่าย —', 'บันทึกการรับ —'),
    ('วันที่จ่าย', 'วันที่รับ'),
    ('บันทึกการจ่าย', 'บันทึกการรับ'),
    ('Payment voucher date filters', 'Receipt voucher date filters'),
    ('ผู้ขอเบิก', 'ผู้รับเงิน'),
    ('ใช้ยอดรวม VAT เป็นค่าใช้จ่าย', 'ใช้ยอดรวม VAT เป็นรายได้'),
    ('รวม VAT เป็นค่าใช้จ่าย ตอนจ่ายไม่แยกบัญชีภาษีขาย', 'รวม VAT เป็นรายได้ ตอนรับไม่แยกบัญชีภาษีขาย'),
    ('ลงบัญชีจ่าย: Dr ค่าใช้จ่าย', 'ลงบัญชีรับ: Dr เงินสด-ธนาคาร / Cr รายได้'),
    (' + Dr ภาษีซื้อ ', ' + Cr ภาษีขาย '),
    ('คู่ค้า', 'ลูกค้า'),
]
for old, new in thai:
    text = text.replace(old, new)

# Remove blocks
text = re.sub(r'\s*{% if nav_can\.ai_ocr_journal %}.*?{% endif %}\s*', '\n', text, count=1, flags=re.DOTALL)
text = re.sub(
    r'\s*{% if v\.can_print_wht %}.*?{% endif %}\s*',
    '\n',
    text,
    flags=re.DOTALL,
)
text = re.sub(
    r'\s*{% if v\.job_order %}.*?{% endif %}\s*',
    '\n',
    text,
    flags=re.DOTALL,
)
text = re.sub(r'\s*{% if ocr_attachment %}.*?{% endif %}\s*', '\n', text, flags=re.DOTALL)
text = re.sub(r'\s*<div class="col-12">\s*<label class="form-label">เชื่อมใบสั่งงาน.*?</div>\s*', '\n', text, flags=re.DOTALL)
text = re.sub(r' data-job-order-id="[^"]*"', '', text)

# pv_prefill cleanup
text = re.sub(r'{% if pv_prefill and pv_prefill\.[^%]+%}\{\{ pv_prefill\.[^}]+\}\}{% else %}', '', text)
text = re.sub(r'{% if pv_prefill %}\{\{ pv_prefill\.[^}]+\}\}{% endif %}', '', text)
text = re.sub(r'{% if pv_prefill and pv_prefill\.[^%]+%}selected{% endif %}', '', text)
text = re.sub(r'{% if not pv_prefill or pv_prefill\.[^%]+%}checked{% endif %}', 'checked', text)
text = re.sub(
    r'{% if pv_prefill and pv_prefill\.[^%]+%}selected{% elif not pv_prefill and code == \'เงินสด\' %}selected{% endif %}',
    "{% if code == 'เงินสด' %}selected{% endif %}",
    text,
)
text = re.sub(r' value="{% if pv_prefill %}\{\{ pv_prefill\.[^}]+\}\}{% else %}0{% endif %}"', ' value="0"', text)
text = re.sub(r'\{% endif %\}(?=" required>)', '', text)

text = text.replace('#tabAp', '#tabAr').replace('id="tabAp"', 'id="tabAr"')
text = text.replace('data-bs-target="#tabAp"', 'data-bs-target="#tabAr"')
text = text.replace("kind || 'expense'", "kind || 'income'")
text = text.replace('data-supplier=', 'data-customer=')
text = text.replace("getAttribute('data-supplier')", "getAttribute('data-customer')")
text = text.replace('const supplier =', 'const customerName =')
text = text.replace('if (supplier)', 'if (customerName)')
text = text.replace('arPayer.value = supplier', 'arPayer.value = customerName')

out = ROOT / 'templates/accounting/receipt_vouchers.html'
out.write_text(text, encoding='utf-8')
print('Wrote', out, 'bytes', out.stat().st_size)
