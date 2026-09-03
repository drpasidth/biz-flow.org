"""Print document labels — Thai / English for billing note, tax invoice, receipt."""

DOC_TYPES = {
    'billing_note': {'title_th': 'ใบวางบิล', 'title_en': 'Billing Note'},
    'combined_billing_note': {'title_th': 'ใบวางบิลรวม', 'title_en': 'Combined Billing Note'},
    'tax_invoice': {'title_th': 'ใบกำกับภาษี', 'title_en': 'Tax Invoice'},
    'abb_tax_invoice': {'title_th': 'ใบกำกับภาษีอย่างย่อ', 'title_en': 'Abbreviated Tax Invoice'},
    'delivery_note': {'title_th': 'ใบส่งของ', 'title_en': 'Delivery Note'},
    'warehouse_issue': {'title_th': 'ใบเบิกของจากคลังสินค้า', 'title_en': 'Warehouse Issue / Pick List'},
    'receipt': {'title_th': 'ใบเสร็จรับเงิน', 'title_en': 'Receipt'},
    'combined_receipt': {'title_th': 'ใบเสร็จรับเงินรวม', 'title_en': 'Combined Receipt'},
    'receipt_voucher': {'title_th': 'ใบสำคัญรับเงิน', 'title_en': 'Receipt Voucher'},
    'payment_voucher': {'title_th': 'ใบสำคัญจ่าย', 'title_en': 'Payment Voucher'},
}

LABELS = {
    'original': ('ต้นฉบับ', 'Original'),
    'copy': ('สำเนา', 'Copy'),
    'tax_id': ('เลขประจำตัวผู้เสียภาษี', 'Tax ID'),
    'phone': ('โทรศัพท์', 'Phone'),
    'customer': ('ลูกค้า', 'Customer'),
    'doc_no': ('เลขที่เอกสาร', 'Document No.'),
    'rec_no': ('เลขที่', 'No.'),
    'date': ('วันที่', 'Date'),
    'due_date': ('วันครบกำหนด', 'Due Date'),
    'seller': ('ผู้ขาย', 'Seller'),
    'reference': ('อ้างอิง', 'Reference'),
    'no': ('#', '#'),
    'description': ('รายละเอียด', 'Description'),
    'qty': ('จำนวน', 'Qty'),
    'unit': ('หน่วย', 'Unit'),
    'unit_price': ('ราคาต่อหน่วย', 'Unit Price'),
    'discount': ('ส่วนลด', 'Discount'),
    'amount': ('จำนวนเงิน', 'Amount'),
    'value': ('มูลค่า', 'Value'),
    'subtotal': ('รวมเป็นเงิน', 'Subtotal'),
    'vat': ('ภาษีมูลค่าเพิ่ม', 'VAT'),
    'ex_vat': ('ราคาไม่รวมภาษีมูลค่าเพิ่ม', 'Amount Excl. VAT'),
    'grand_total': ('ยอดรวมสุทธิ', 'Grand Total'),
    'received_amount': ('จำนวนเงินที่รับ', 'Amount Received'),
    'deposit_deduct': ('หักเงินมัดจำ', 'Less Deposit'),
    'receiver': ('ผู้รับสินค้า', 'Received By'),
    'approver': ('ผู้อนุมัติ', 'Approved By'),
    'payer': ('ผู้จ่ายเงิน', 'Payer'),
    'cashier': ('ผู้รับเงิน', 'Cashier'),
    'on_behalf': ('ในนาม', 'On behalf of'),
    'back': ('ย้อนกลับ', 'Back'),
    'print': ('พิมพ์เอกสาร', 'Print'),
    'print_receipt': ('พิมพ์ใบเสร็จ', 'Print Receipt'),
    'show_payment': ('แสดงรายการรับเงิน', 'Show Payment Details'),
    'paid_by': ('รับชำระโดย:', 'Paid by:'),
    'deposit': ('เงินมัดจำ', 'Deposit'),
    'cash': ('เงินสด', 'Cash'),
    'item': ('รายการ', 'Item'),
    'service_payment': ('รับชำระค่าสินค้า/บริการ', 'Payment for goods/services'),
    'lang_th': ('ไทย', 'ไทย'),
    'lang_en': ('English', 'English'),
    'lang_both': ('ทั้งสองภาษา', 'Bilingual'),
    'default_company_th': ('บริษัท ของท่าน จำกัด', 'บริษัท ของท่าน จำกัด'),
    'default_company_en': ('Your Company Ltd.', 'Your Company Ltd.'),
    'default_address_th': ('ที่อยู่บริษัท', 'ที่อยู่บริษัท'),
    'default_address_en': ('Company Address', 'Company Address'),
    'default_customer': ('ลูกค้า', 'Customer'),
    'work_unit': ('งาน', 'Unit'),
    'zero_baht': ('0.00 บาท', '0.00 THB'),
}


def label(key, lang='th'):
    pair = LABELS.get(key)
    if not pair:
        return key
    return pair[0] if lang == 'th' else pair[1]


def doc_title(doc_type, lang='th'):
    meta = DOC_TYPES.get(doc_type, DOC_TYPES['tax_invoice'])
    return meta['title_th'] if lang == 'th' else meta['title_en']


def company_print_names(company_settings):
    default_th = LABELS['default_company_th'][0]
    default_en = LABELS['default_company_en'][1]
    default_addr_th = LABELS['default_address_th'][0]
    default_addr_en = LABELS['default_address_en'][1]
    if not company_settings:
        return {
            'name_th': default_th,
            'name_en': default_en,
            'address_th': default_addr_th,
            'address_en': default_addr_en,
        }
    name_th = company_settings.company_name or default_th
    name_en = company_settings.company_name_en or name_th or default_en
    address_th = company_settings.address or default_addr_th
    address_en = company_settings.address_en or address_th or default_addr_en
    return {
        'name_th': name_th,
        'name_en': name_en,
        'address_th': address_th,
        'address_en': address_en,
    }
