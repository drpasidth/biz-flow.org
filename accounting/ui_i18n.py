"""UI translations — Thai / English (session-based)."""

import re
import threading

SUPPORTED_LANGUAGES = ('th', 'en')
DEFAULT_LANGUAGE = 'th'
SESSION_KEY = 'ui_language'

_thread_lang = threading.local()

MESSAGES = {
    # App chrome
    'app.title': {'th': 'Managerial Accounting', 'en': 'Managerial Accounting'},
    'app.subtitle': {'th': 'Management Accounting System', 'en': 'Management Accounting System'},
    'common.tenant': {'th': 'Tenant', 'en': 'Tenant'},
    'common.quick_tutorial': {'th': 'Quick Tutorial', 'en': 'Quick Tutorial'},
    'common.fiscal_year': {'th': 'ปีงบประมาณ', 'en': 'Fiscal Year'},
    'common.manage': {'th': 'จัดการ', 'en': 'Manage'},
    'common.select_fy': {'th': '— เลือกปีงบประมาณ —', 'en': '— Select Fiscal Year —'},
    'common.current': {'th': 'ปัจจุบัน', 'en': 'Current'},
    'common.create_fy': {'th': '+ สร้างปีงบประมาณ', 'en': '+ Create Fiscal Year'},
    'common.logout': {'th': '🚪 ออกจากระบบ', 'en': '🚪 Logout'},
    'common.hide_menu': {'th': 'ซ่อนเมนู', 'en': 'Hide Menu'},
    'common.show_menu': {'th': 'แสดงเมนู', 'en': 'Show Menu'},
    'common.search_menu': {'th': 'ค้นหาเมนู / หัวข้อ...', 'en': 'Search menu / topic...'},
    'common.search_menu_aria': {'th': 'ค้นหาคำสั่งหรือหัวข้อในเมนู', 'en': 'Search menu commands or topics'},
    'common.expand_all_nav': {'th': 'ขยายทั้งหมด', 'en': 'Expand all'},
    'common.collapse_all_nav': {'th': 'ยุบทั้งหมด', 'en': 'Collapse all'},
    'common.loading': {'th': 'กำลังโหลดข้อมูล...', 'en': 'Loading...'},
    'common.please_wait': {'th': 'กรุณารอสักครู่', 'en': 'Please wait'},
    'common.lang_th': {'th': 'ไทย', 'en': 'ไทย'},
    'common.lang_en': {'th': 'English', 'en': 'English'},
    'unit.baht': {'th': 'บาท', 'en': 'THB'},

    # Nav groups
    'nav.group.home': {'th': 'หน้าหลัก', 'en': 'Home'},
    'nav.group.settings': {'th': 'ตั้งค่า', 'en': 'Settings'},
    'nav.group.journals': {'th': 'บันทึกบัญชี', 'en': 'Journals'},
    'nav.group.contacts': {'th': 'ลูกค้า & สินค้า', 'en': 'Contacts & Inventory'},
    'nav.group.sales': {'th': 'การขาย', 'en': 'Sales'},
    'nav.group.purchases': {'th': 'การซื้อ', 'en': 'Purchases'},
    'nav.group.costing': {'th': 'ต้นทุนการผลิต', 'en': 'Job Costing'},
    'nav.group.finance': {'th': 'การเงิน', 'en': 'Finance'},
    'nav.group.reports': {'th': 'รายงานและการวิเคราะห์', 'en': 'Reports & Analysis'},
    'nav.group.documents': {'th': 'เอกสารระบบ', 'en': 'System Documents'},

    # Short captions under left sidebar icons
    'nav.caption.home': {'th': 'หน้าหลัก', 'en': 'Home'},
    'nav.caption.settings': {'th': 'ตั้งค่า', 'en': 'Settings'},
    'nav.caption.journals': {'th': 'บัญชี', 'en': 'Journals'},
    'nav.caption.contacts': {'th': 'ลูกค้า', 'en': 'Contacts'},
    'nav.caption.sales': {'th': 'ขาย', 'en': 'Sales'},
    'nav.caption.ecommerce': {'th': 'อีคอม', 'en': 'Shop'},
    'nav.caption.purchases': {'th': 'ซื้อ', 'en': 'Buy'},
    'nav.caption.costing': {'th': 'ต้นทุน', 'en': 'Cost'},
    'nav.caption.finance': {'th': 'การเงิน', 'en': 'Finance'},
    'nav.caption.reports': {'th': 'รายงาน', 'en': 'Reports'},
    'nav.caption.documents': {'th': 'เอกสาร', 'en': 'Docs'},
    'nav.caption.tutorial': {'th': 'สอนใช้', 'en': 'Guide'},
    'nav.caption.fiscal_year': {'th': 'ปีงบ', 'en': 'FY'},
    'nav.caption.upgrade': {'th': 'อัปเกรด', 'en': 'Upgrade'},
    'nav.caption.search': {'th': 'ค้นหา', 'en': 'Search'},
    'nav.caption.support': {'th': 'ช่วยเหลือ', 'en': 'Help'},
    'nav.caption.logout': {'th': 'ออก', 'en': 'Logout'},

    # Nav links
    'nav.dashboard': {'th': '📊 Dashboard', 'en': '📊 Dashboard'},
    'nav.user_management': {'th': '👤 จัดการผู้ใช้และสิทธิ์', 'en': '👤 Users & Permissions'},
    'nav.activity_log': {'th': '📒 Log Book', 'en': '📒 Log Book'},
    'nav.tenant_backup': {'th': '🗄️ สำรองข้อมูล', 'en': '🗄️ Tenant Backup'},
    'nav.audit_trail': {'th': '🛡️ Audit Trail', 'en': '🛡️ Audit Trail'},
    'nav.company_settings': {'th': '🏢 ตั้งค่าบริษัท', 'en': '🏢 Company Settings'},
    'nav.custom_menu': {'th': '⭐ Custom Menu', 'en': '⭐ Custom Menu'},
    'nav.security_incidents': {'th': 'Security / PDPA', 'en': 'Security / PDPA'},
    'nav.system_flowchart': {'th': 'ผังการทำงานระบบ (สรรพากร)', 'en': 'System Flowchart (RD)'},
    'nav.accounts': {'th': '📚 ผังบัญชี', 'en': '📚 Chart of Accounts'},
    'nav.currencies': {'th': '💱 สกุลเงิน / FX', 'en': '💱 Currencies / FX'},
    'nav.fixed_assets': {'th': '🏗️ ทะเบียนสินทรัพย์', 'en': '🏗️ Fixed Assets'},
    'nav.journals': {'th': '📝 บันทึกรายการ', 'en': '📝 Journal Entries'},
    'nav.virtual_journals': {'th': '📒 สมุดรายวันเสมือน', 'en': '📒 Virtual Journal'},
    'nav.auto_journal': {'th': '⚡ บันทึกอัตโนมัติ', 'en': '⚡ Auto Journal'},
    'nav.ai_ocr_journal': {'th': '🤖 AI-OCR → Draft', 'en': '🤖 AI-OCR → Draft'},
    'nav.contacts': {'th': '👥 รายชื่อลูกค้า/คู่ค้า', 'en': '👥 Contacts'},
    'nav.inventory': {'th': '📦 สต็อคสินค้า', 'en': '📦 Inventory'},
    'nav.stock_issue_receive': {'th': '⇅ เบิก/รับ/ย้ายคลัง', 'en': '⇅ Issue / Receive / Transfer'},
    'nav.inventory_reports': {'th': '📊 รายงานสินค้า', 'en': '📊 Inventory Reports'},
    'nav.sales': {'th': '🛒 รายการขาย', 'en': '🛒 Sales'},
    'nav.sales_receivables': {'th': '💰 ลูกหนี้/ขาย', 'en': '💰 Receivables'},
    'nav.installment_plans': {'th': '📅 เรียกเก็บเป็นงวด', 'en': '📅 Installment Billing'},
    'nav.quotations': {'th': '📄 ใบเสนอราคา', 'en': '📄 Quotations'},
    'nav.sales_orders': {'th': '📋 ใบสั่งขาย', 'en': '📋 Sales Orders'},
    'nav.delivery_notes': {'th': '🚚 ใบส่งของ', 'en': '🚚 Delivery Notes'},
    'nav.goods_receipts': {'th': '📦 ใบรับสินค้า', 'en': '📦 Goods Receipts'},
    'nav.sales_history': {'th': '📜 ประวัติการขาย', 'en': '📜 Sales History'},
    'nav.credit_debit_notes': {'th': '📋 เครดิต/เดบิตโน้ต', 'en': '📋 Credit/Debit Notes'},
    'nav.tax_reports_sales': {'th': '🧾 รายงานภาษีขาย', 'en': '🧾 Output VAT Reports'},
    'nav.purchases': {'th': '🏪 เจ้าหนี้/ซื้อ', 'en': '🏪 Purchases'},
    'nav.purchase_history': {'th': '📋 ประวัติการซื้อ', 'en': '📋 Purchase History'},
    'nav.purchase_orders': {'th': '🛒 รายการสั่งซื้อ', 'en': '🛒 Purchase Orders'},
    'nav.electricity_bills': {'th': '⚡ ค่าไฟฟ้า (KWH)', 'en': '⚡ Electricity (KWH)'},
    'nav.tax_reports_purchase': {'th': '🧾 รายงานภาษีซื้อ', 'en': '🧾 Input VAT Reports'},
    'nav.job_orders': {'th': '🏭 ใบสั่งงาน', 'en': '🏭 Job Orders'},
    'nav.overhead_pools': {'th': '⚙️ ค่าโสหุ้ย', 'en': '⚙️ Overhead Pools'},
    'nav.overhead_allocate': {'th': '📊 จัดสรรค่าใช้จ่ายทางอ้อม', 'en': '📊 Overhead Allocation'},
    'nav.finance_hub': {'th': '🏛️ ศูนย์การเงินและภาษี', 'en': '🏛️ Finance & Tax Hub'},
    'nav.payments': {'th': '💳 รับ-จ่ายชำระ', 'en': '💳 Receipts & Payments'},
    'nav.customer_deposits': {'th': '💵 เงินมัดจำลูกค้า', 'en': '💵 Customer Deposits'},
    'nav.vendor_deposits': {'th': '💸 จ่ายเงินมัดจำ', 'en': '💸 Vendor Deposits'},
    'nav.petty_cash': {'th': '🪙 เงินสดย่อย', 'en': '🪙 Petty Cash'},
    'nav.bank_reconciliation': {'th': '🏦 งบกระทบยอดธนาคาร', 'en': '🏦 Bank Reconciliation'},
    'nav.payment_vouchers': {'th': '🧾 ใบสำคัญจ่าย', 'en': '🧾 Payment Vouchers'},
    'nav.receipt_vouchers': {'th': '💰 ใบสำคัญรับ', 'en': '💰 Receipt Vouchers'},
    'nav.payroll': {'th': '👥 ค่าจ้าง', 'en': '👥 Payroll'},
    'nav.wht_reports': {'th': '📋 จัดการภาษีหัก ณ ที่จ่าย', 'en': '📋 Withholding Tax'},
    'nav.etax_documents': {'th': '📄 e-Tax / e-Receipt', 'en': '📄 e-Tax / e-Receipt'},
    'nav.business_analysis': {'th': '📊 ภาพรวมวิเคราะห์', 'en': '📊 Business Overview'},
    'nav.sales_analysis': {'th': '📈 วิเคราะห์ยอดขาย', 'en': '📈 Sales Analysis'},
    'nav.ar_aging': {'th': '📋 อายุลูกหนี้', 'en': '📋 AR Aging'},
    'nav.ap_aging': {'th': '📋 อายุเจ้าหนี้', 'en': '📋 AP Aging'},
    'nav.budget_analysis': {'th': '🎯 งบประมาณ vs จริง', 'en': '🎯 Budget vs Actual'},
    'nav.reports': {'th': '📑 งบการเงิน', 'en': '📑 Financial Statements'},
    'nav.auditor_pack': {'th': '🧳 สรุปรายงานผู้ตรวจสอบ', 'en': '🧳 Auditor Pack'},
    'nav.dbd_xbrl': {'th': '📦 XBRL (DBD)', 'en': '📦 XBRL (DBD)'},
    'nav.job_cost_report': {'th': '🏭 กำไรต่องาน', 'en': '🏭 Job Profitability'},
    'nav.manual': {'th': '📘 คู่มือการใช้งาน', 'en': '📘 User Manual'},
    'nav.support_feedback': {'th': '💬 สอบถาม / แจ้งปัญหา', 'en': '💬 Ask / Report issue'},
    'nav.doc_download': {'th': '⬇️ Download Document', 'en': '⬇️ Download Document'},
    'nav.doc_upload': {'th': '⬆️ Upload Document', 'en': '⬆️ Upload Document'},
    'nav.app_version': {'th': '🏷️ App Version', 'en': '🏷️ App Version'},
    'nav.ecommerce_settings': {'th': 'ตั้งค่า Ecommerce', 'en': 'Ecommerce Settings'},
    'nav.ecommerce_inbox': {'th': 'Inbox E-Shop', 'en': 'E-Shop Inbox'},
    'nav.online_orders': {'th': 'ออเดอร์ออนไลน์', 'en': 'Online Orders'},
    'nav.ecommerce_products': {'th': 'จัดการสินค้า Ecommerce', 'en': 'Ecommerce Products'},
    'nav.ecommerce_sales_report': {'th': 'รายงานขาย Ecommerce', 'en': 'Ecommerce Sales Report'},
    'nav.ecommerce_home': {'th': 'Ecommerce Home', 'en': 'Ecommerce Home'},
    'nav.manual_word': {'th': 'คู่มือ Word', 'en': 'Word Manual'},
    'nav.group.ecommerce': {'th': 'Ecommerce', 'en': 'Ecommerce'},

    # Permission matrix
    'perm.feature': {'th': 'ฟีเจอร์', 'en': 'Feature'},
    'perm.view': {'th': 'ดู', 'en': 'View'},
    'perm.create': {'th': 'สร้าง', 'en': 'Create'},
    'perm.update': {'th': 'แก้ไข', 'en': 'Update'},
    'perm.delete': {'th': 'ลบ', 'en': 'Delete'},
    'perm.select_all': {'th': 'เลือกทั้งหมด', 'en': 'Select All'},
    'perm.clear_all': {'th': 'ล้างทั้งหมด', 'en': 'Clear All'},
    'perm.crud_title': {'th': 'สิทธิ์ต่อฟีเจอร์ (CRUD)', 'en': 'Feature Permissions (CRUD)'},
    'perm.default_title': {'th': 'สิทธิ์เริ่มต้น', 'en': 'Default Permissions'},
    'perm.admin_note': {'th': 'Tenant Admin มีสิทธิ์เต็มทุกฟีเจอร์โดยอัตโนมัติ', 'en': 'Tenant Admin has full access to all features automatically.'},

    # Feature labels (permission matrix)
    'feat.dashboard': {'th': 'Dashboard', 'en': 'Dashboard'},
    'feat.company_settings': {'th': 'ตั้งค่าบริษัท', 'en': 'Company Settings'},
    'feat.fiscal_years': {'th': 'ปีงบประมาณ', 'en': 'Fiscal Years'},
    'feat.accounts': {'th': 'ผังบัญชี', 'en': 'Chart of Accounts'},
    'feat.currencies': {'th': 'สกุลเงิน / อัตราแลกเปลี่ยน', 'en': 'Currencies / FX'},
    'feat.fixed_assets': {'th': 'ทะเบียนสินทรัพย์', 'en': 'Fixed Assets'},
    'feat.journals': {'th': 'บันทึกรายการ', 'en': 'Journal Entries'},
    'feat.virtual_journals': {'th': 'สมุดรายวันเสมือน', 'en': 'Virtual Journal'},
    'feat.auto_journal': {'th': 'บันทึกอัตโนมัติ', 'en': 'Auto Journal'},
    'feat.ai_assistant': {'th': 'AI Assistant', 'en': 'AI Assistant'},
    'feat.ai_ocr_journal': {'th': 'AI-OCR อ่านใบเสร็จ/ใบกำกับ', 'en': 'AI-OCR Receipt/Invoice Draft'},
    'feat.contacts': {'th': 'ลูกค้า/คู่ค้า', 'en': 'Contacts'},
    'feat.inventory': {'th': 'สต็อคสินค้า', 'en': 'Inventory'},
    'feat.inventory_reports': {'th': 'รายงานสินค้า', 'en': 'Inventory Reports'},
    'feat.sales': {'th': 'การขาย', 'en': 'Sales'},
    'feat.ecommerce': {'th': 'Ecommerce', 'en': 'Ecommerce'},
    'feat.purchases': {'th': 'การซื้อ', 'en': 'Purchases'},
    'feat.electricity_bills': {'th': 'ค่าไฟฟ้า', 'en': 'Electricity Bills'},
    'feat.payments': {'th': 'รับ-จ่ายชำระ', 'en': 'Receipts & Payments'},
    'feat.customer_deposits': {'th': 'เงินมัดจำลูกค้า', 'en': 'Customer Deposits'},
    'feat.vendor_deposits': {'th': 'จ่ายเงินมัดจำ', 'en': 'Vendor Deposits'},
    'feat.petty_cash': {'th': 'เงินสดย่อย', 'en': 'Petty Cash'},
    'feat.bank_reconciliation': {'th': 'งบกระทบยอดธนาคาร', 'en': 'Bank Reconciliation'},
    'feat.payment_vouchers': {'th': 'ใบสำคัญจ่าย', 'en': 'Payment Vouchers'},
    'feat.receipt_vouchers': {'th': 'ใบสำคัญรับ', 'en': 'Receipt Vouchers'},
    'feat.payroll': {'th': 'ค่าจ้าง', 'en': 'Payroll'},
    'feat.finance_hub': {'th': 'ศูนย์การเงินและภาษี', 'en': 'Finance & Tax Hub'},
    'feat.tax_reports': {'th': 'รายงานภาษีซื้อ-ขาย', 'en': 'VAT Reports'},
    'feat.etax_ereceipt': {'th': 'e-Tax Invoice / e-Receipt', 'en': 'e-Tax Invoice / e-Receipt'},
    'feat.wht_reports': {'th': 'ภาษีหัก ณ ที่จ่าย', 'en': 'Withholding Tax'},
    'feat.audit_trail': {'th': 'Audit Trail (กรมสรรพากร)', 'en': 'Audit Trail (RD)'},
    'feat.reports': {'th': 'งบการเงิน', 'en': 'Financial Statements'},
    'feat.auditor_pack': {'th': 'สรุปรายงานผู้ตรวจสอบ', 'en': 'Auditor Pack'},
    'feat.dbd_xbrl': {'th': 'สร้างไฟล์ XBRL (DBD)', 'en': 'DBD XBRL Export'},
    'feat.business_analysis': {'th': 'รายงานวิเคราะห์ธุรกิจ', 'en': 'Business Analysis'},
    'feat.job_costing': {'th': 'ต้นทุนการผลิต', 'en': 'Job Costing'},
    'feat.group.home': {'th': 'หน้าหลัก', 'en': 'Home'},
    'feat.group.settings': {'th': 'ตั้งค่า', 'en': 'Settings'},
    'feat.group.journals': {'th': 'บันทึกบัญชี', 'en': 'Journals'},
    'feat.group.contacts': {'th': 'ลูกค้า & สินค้า', 'en': 'Contacts & Inventory'},
    'feat.group.sales': {'th': 'การขาย', 'en': 'Sales'},
    'feat.group.purchases': {'th': 'การซื้อ', 'en': 'Purchases'},
    'feat.group.finance': {'th': 'การเงิน', 'en': 'Finance'},
    'feat.group.costing': {'th': 'ต้นทุนการผลิต', 'en': 'Job Costing'},
    'feat.group.reports': {'th': 'รายงาน', 'en': 'Reports'},

    # User management
    'user_mgmt.title': {'th': '👤 จัดการผู้ใช้และสิทธิ์', 'en': '👤 Users & Permissions'},
    'user_mgmt.subtitle': {'th': 'กำหนดสิทธิ์ CRUD ต่อฟีเจอร์ — เฉพาะ Tenant Admin', 'en': 'Set CRUD permissions per feature — Tenant Admin only'},
    'user_mgmt.quota': {'th': 'ผู้ใช้', 'en': 'Users'},
    'user_mgmt.quota_full': {'th': 'ครบโควต้าแล้ว — อัปเกรดแพ็กเกจเพื่อเพิ่มผู้ใช้', 'en': 'Seat limit reached — upgrade package to add users'},
    'user_mgmt.add_user': {'th': 'เพิ่มผู้ใช้ใหม่', 'en': 'Add New User'},
    'user_mgmt.username': {'th': 'ชื่อผู้ใช้ *', 'en': 'Username *'},
    'user_mgmt.password': {'th': 'รหัสผ่าน *', 'en': 'Password *'},
    'user_mgmt.first_name': {'th': 'ชื่อ', 'en': 'First Name'},
    'user_mgmt.email': {'th': 'อีเมล', 'en': 'Email'},
    'user_mgmt.role': {'th': 'บทบาท', 'en': 'Role'},
    'user_mgmt.role_user': {'th': 'ผู้ใช้งาน', 'en': 'User'},
    'user_mgmt.role_admin': {'th': 'Tenant Admin', 'en': 'Tenant Admin'},
    'user_mgmt.create_btn': {'th': 'สร้างผู้ใช้', 'en': 'Create User'},
    'user_mgmt.tenant_users': {'th': 'ผู้ใช้ใน Tenant', 'en': 'Users in Tenant'},
    'user_mgmt.inactive': {'th': 'ปิดใช้งาน', 'en': 'Inactive'},
    'user_mgmt.no_users': {'th': 'ยังไม่มีผู้ใช้', 'en': 'No users yet'},
    'user_mgmt.edit': {'th': 'แก้ไข:', 'en': 'Edit:'},
    'user_mgmt.change_password': {'th': 'เปลี่ยนรหัสผ่าน', 'en': 'Change Password'},
    'user_mgmt.current_password': {'th': 'รหัสผ่านปัจจุบัน', 'en': 'Current Password'},
    'user_mgmt.current_password_empty': {'th': 'ยังไม่มีบันทึก — ตั้งรหัสผ่านใหม่ด้านล่างเพื่อบันทึกและแสดงได้', 'en': 'Not stored yet — set a new password below to save and display it'},
    'user_mgmt.new_password': {'th': 'รหัสผ่านใหม่', 'en': 'New Password'},
    'user_mgmt.new_password_hint': {'th': 'กรอกรหัสผ่านใหม่แล้วกดบันทึก — เว้นว่างถ้าไม่ต้องการเปลี่ยน', 'en': 'Enter a new password and save — leave blank to keep current'},
    'user_mgmt.show_password': {'th': 'แสดงรหัสผ่าน', 'en': 'Show password'},
    'user_mgmt.hide_password': {'th': 'ซ่อนรหัสผ่าน', 'en': 'Hide password'},
    'user_mgmt.is_active': {'th': 'เปิดใช้งาน', 'en': 'Active'},
    'user_mgmt.save': {'th': 'บันทึก', 'en': 'Save'},
    'user_mgmt.delete': {'th': 'ลบผู้ใช้', 'en': 'Delete User'},
    'user_mgmt.delete_confirm': {'th': 'ลบผู้ใช้', 'en': 'Delete user'},
    'user_mgmt.help_title': {'th': 'คำอธิบายสิทธิ์', 'en': 'Permission Guide'},
    'user_mgmt.help_view': {'th': 'ดู (View) — เปิดหน้าและดูรายงาน', 'en': 'View — open pages and view reports'},
    'user_mgmt.help_create': {'th': 'สร้าง (Create) — เพิ่มรายการใหม่', 'en': 'Create — add new records'},
    'user_mgmt.help_update': {'th': 'แก้ไข (Update) — แก้ไขรายการที่มีอยู่', 'en': 'Update — edit existing records'},
    'user_mgmt.help_delete': {'th': 'ลบ (Delete) — ลบรายการ', 'en': 'Delete — remove records'},
    'user_mgmt.help_default': {'th': 'ผู้ใช้ที่ไม่มีสิทธิ์จะเห็นเฉพาะ Dashboard (อ่านอย่างเดียว)', 'en': 'Users without permissions see Dashboard only (read-only)'},
    'user_mgmt.help_admin': {'th': 'Tenant Admin เข้าถึงทุกฟีเจอร์และหน้านี้ได้เท่านั้น', 'en': 'Only Tenant Admin can access all features and this page'},

    # Dashboard
    'dash.title': {'th': '📊 Dashboard', 'en': '📊 Dashboard'},
    'dash.subtitle': {'th': 'ภาพรวมการเงินของกิจการ', 'en': 'Financial overview'},
    'dash.period': {'th': '📅 ช่วงเวลา', 'en': '📅 Period'},
    'dash.range.current_month': {'th': 'เดือนนี้', 'en': 'This Month'},
    'dash.range.prev_month': {'th': 'เดือนที่แล้ว', 'en': 'Last Month'},
    'dash.range.2months': {'th': '2 เดือน', 'en': '2 Months'},
    'dash.range.3months': {'th': '3 เดือน', 'en': '3 Months'},
    'dash.range.6months': {'th': '6 เดือน', 'en': '6 Months'},
    'dash.range.ytd': {'th': 'YTD (ตั้งแต่ต้นปี)', 'en': 'YTD (Year to Date)'},
    'dash.range.1year': {'th': '1 ปี', 'en': '1 Year'},
    'dash.range.prev_year': {'th': 'ปีที่แล้ว', 'en': 'Last Year'},
    'dash.kpi.cash': {'th': '💰 เงินสด+ธนาคาร', 'en': '💰 Cash & Bank'},
    'dash.kpi.revenue': {'th': '📈 รายได้รวม', 'en': '📈 Total Revenue'},
    'dash.kpi.profit': {'th': '📉 กำไรสุทธิ', 'en': '📉 Net Profit'},
    'dash.kpi.inventory': {'th': '📦 มูลค่าสต็อค', 'en': '📦 Inventory Value'},
    'dash.kpi.ar': {'th': '🧾 ลูกหนี้', 'en': '🧾 Accounts Receivable'},
    'dash.kpi.ap': {'th': '🏪 เจ้าหนี้', 'en': '🏪 Accounts Payable'},
    'dash.view_aging': {'th': 'ดูอายุหนี้ →', 'en': 'View aging →'},
    'dash.finance_hub': {'th': '🏛️ ศูนย์การเงินและภาษี (RD Prep)', 'en': '🏛️ Finance & Tax Hub (RD Prep)'},
    'dash.business_analysis': {'th': '📊 รายงานและการวิเคราะห์ธุรกิจ', 'en': '📊 Business Reports & Analysis'},
    'dash.chart.sales': {'th': '📈 ยอดขาย (Sales)', 'en': '📈 Sales'},
    'dash.chart.cashflow': {'th': '💹 กระแสเงินสด (Cash Flow)', 'en': '💹 Cash Flow'},
    'dash.chart.collections': {'th': '🏦 การรับชำระ (Collections)', 'en': '🏦 Collections'},
    'dash.chart.expense': {'th': '🍩 ค่าใช้จ่ายตามหมวด (Expenses)', 'en': '🍩 Expenses by Category'},
    'dash.chart.payments': {'th': '💸 การจ่ายชำระ (Payments)', 'en': '💸 Payments'},
    'dash.chart.channel_pie': {'th': '🧭 สัดส่วนขาย Online / Offline', 'en': '🧭 Online / Offline Sales Mix'},
    'dash.chart.channel_area': {'th': '📉 ยอดขาย Online vs Offline ตามเดือน', 'en': '📉 Online vs Offline Sales by Month'},
    'dash.chart_label.sales': {'th': 'ยอดขาย', 'en': 'Sales'},
    'dash.chart_label.cash_in': {'th': 'รับเข้า', 'en': 'Cash In'},
    'dash.chart_label.cash_out': {'th': 'จ่ายออก', 'en': 'Cash Out'},
    'dash.chart_label.collections': {'th': 'รับชำระ', 'en': 'Collections'},
    'dash.chart_label.payments': {'th': 'จ่ายชำระ', 'en': 'Payments'},
    'dash.chart_label.online': {'th': 'Online', 'en': 'Online'},
    'dash.chart_label.offline': {'th': 'Offline', 'en': 'Offline'},
    'dash.chart_label.no_data': {'th': 'ไม่มีข้อมูล', 'en': 'No data'},
    'dash.recent_journals': {'th': '📝 รายการบันทึกล่าสุด', 'en': '📝 Recent Journal Entries'},
    'dash.open_invoices': {'th': '⏰ ใบกำกับค้างชำระ', 'en': '⏰ Open Invoices'},
    'dash.no_journals': {'th': 'ยังไม่มีรายการ', 'en': 'No entries yet'},
    'dash.no_invoices': {'th': 'ไม่มีใบกำกับค้างชำระ', 'en': 'No open invoices'},
    'dash.col.date': {'th': 'วันที่', 'en': 'Date'},
    'dash.col.ref': {'th': 'เลขที่', 'en': 'Ref.'},
    'dash.col.desc': {'th': 'รายละเอียด', 'en': 'Description'},
    'dash.col.amount': {'th': 'จำนวนเงิน', 'en': 'Amount'},
    'dash.col.customer': {'th': 'ลูกค้า', 'en': 'Customer'},
    'dash.col.due': {'th': 'ครบกำหนด', 'en': 'Due Date'},

    # Activity log book
    'activity_log.title': {'th': 'Log Book', 'en': 'Log Book'},
    'activity_log.subtitle': {'th': 'บันทึกการเพิ่มผู้ใช้ ผังบัญชี ต่ออายุแพ็กเกจ และการแก้ไขเอกสารสำคัญ', 'en': 'Users, chart of accounts, package renewals, and important document changes'},
    'activity_log.filter_category': {'th': 'หมวด', 'en': 'Category'},
    'activity_log.all_categories': {'th': 'ทุกหมวด', 'en': 'All categories'},
    'activity_log.search': {'th': 'ค้นหา', 'en': 'Search'},
    'activity_log.search_ph': {'th': 'สรุป / เอกสาร / ผู้ใช้', 'en': 'Summary / document / user'},
    'activity_log.filter': {'th': 'กรอง', 'en': 'Filter'},
    'activity_log.reset': {'th': 'ล้าง', 'en': 'Reset'},
    'activity_log.col_time': {'th': 'เวลา', 'en': 'Time'},
    'activity_log.col_category': {'th': 'หมวด', 'en': 'Category'},
    'activity_log.col_user': {'th': 'ผู้ทำรายการ', 'en': 'User'},
    'activity_log.col_summary': {'th': 'รายละเอียด', 'en': 'Summary'},
    'activity_log.col_object': {'th': 'อ้างอิง', 'en': 'Reference'},
    'activity_log.empty': {'th': 'ยังไม่มีบันทึก', 'en': 'No log entries yet'},
    'activity_log.prev': {'th': 'ก่อนหน้า', 'en': 'Prev'},
    'activity_log.next': {'th': 'ถัดไป', 'en': 'Next'},

    # Ecommerce storefront
    'eshop.home': {'th': 'หน้าแรก', 'en': 'Home'},
    'eshop.shop': {'th': 'ร้านค้า', 'en': 'Shop'},
    'eshop.about': {'th': 'เกี่ยวกับเรา', 'en': 'About'},
    'eshop.cart': {'th': 'ตะกร้า', 'en': 'Cart'},
    'eshop.contact': {'th': 'ติดต่อ', 'en': 'Contact'},
    'eshop.contact_us': {'th': 'ติดต่อเรา', 'en': 'Contact us'},
    'eshop.contact_intro': {
        'th': 'ส่งข้อความถึงร้านค้า — ทีมงานจะได้รับในระบบและติดต่อกลับ',
        'en': 'Send a message to the store — the team will receive it in-app and reply.',
    },
    'eshop.contact_subject': {'th': 'หัวข้อ', 'en': 'Subject'},
    'eshop.contact_message': {'th': 'ข้อความ', 'en': 'Message'},
    'eshop.contact_send': {'th': 'ส่งข้อความ', 'en': 'Send message'},
    'eshop.newsletter': {'th': 'จดหมายข่าว', 'en': 'Newsletter'},
    'eshop.newsletter_default': {'th': 'สมัครรับข่าวสารสินค้าใหม่', 'en': 'Subscribe for new arrivals'},
    'eshop.about_house': {'th': 'เกี่ยวกับร้าน', 'en': 'About the house'},
    'eshop.premium_default': {'th': 'ร้านค้าออนไลน์คุณภาพ', 'en': 'Premium online boutique'},
    'eshop.rights': {'th': 'สงวนลิขสิทธิ์', 'en': 'All rights reserved'},
    'eshop.add_to_cart': {'th': 'ใส่ตะกร้า', 'en': 'Add to cart'},
    'eshop.no_image': {'th': 'ไม่มีรูป', 'en': 'No image'},
    'eshop.software_page': {'th': 'หน้า Software', 'en': 'Software page'},
    'eshop.view_all': {'th': 'ดูทั้งหมด →', 'en': 'View all →'},
    'eshop.software_page_arrow': {'th': 'หน้า Software →', 'en': 'Software page →'},
    'eshop.collection': {'th': 'คอลเลกชัน', 'en': 'Collection'},
    'eshop.products': {'th': 'สินค้า', 'en': 'Products'},
    'eshop.no_products_category': {'th': 'ยังไม่มีสินค้าในหมวดนี้', 'en': 'No products in this category yet'},
    'eshop.no_products_online': {'th': 'ยังไม่มีสินค้าที่เปิดขายออนไลน์', 'en': 'No online products yet'},
    'eshop.hero_title_default': {'th': 'ร้านค้าออนไลน์', 'en': 'Online Boutique'},
    'eshop.hero_subtitle_default': {
        'th': 'ค้นพบสินค้าใหม่และคอลเลกชันคัดสรร',
        'en': 'Discover the latest arrivals and curated collections.',
    },
    'eshop.shop_now': {'th': 'เลือกซื้อเลย', 'en': 'Shop now'},
    'eshop.world_default': {'th': 'โลกของเรา', 'en': 'our world'},
    'eshop.world_subtitle_default': {
        'th': 'อิสระ ความกล้า และความคิดสร้างสรรค์',
        'en': 'Independence, boldness, and creativity.',
    },
    'eshop.join_us': {'th': 'ร่วมกับเรา', 'en': 'Join us'},
    'eshop.back_to_shop': {'th': '← กลับร้านค้า', 'en': '← Back to shop'},
    'eshop.specs': {'th': 'สเป็ก', 'en': 'Specs'},
    'eshop.stock': {'th': 'คงเหลือ', 'en': 'Stock'},
    'eshop.qty': {'th': 'จำนวน', 'en': 'Qty'},
    'eshop.vat_mode': {'th': 'โหมด VAT', 'en': 'VAT mode'},
    'eshop.ex_vat': {'th': 'ก่อน VAT', 'en': 'ex VAT'},
    'eshop.vat': {'th': 'VAT', 'en': 'VAT'},
    'eshop.continue_shopping': {'th': 'เลือกซื้อต่อ', 'en': 'Continue shopping'},
    'eshop.product': {'th': 'สินค้า', 'en': 'Product'},
    'eshop.price': {'th': 'ราคา', 'en': 'Price'},
    'eshop.sale': {'th': 'ราคาขาย', 'en': 'Sale'},
    'eshop.total': {'th': 'รวม', 'en': 'Total'},
    'eshop.subtotal': {'th': 'ยอดก่อน VAT', 'en': 'Subtotal (ex VAT)'},
    'eshop.cart_empty': {'th': 'ตะกร้าว่าง', 'en': 'Your cart is empty'},
    'eshop.update_cart': {'th': 'อัปเดตตะกร้า', 'en': 'Update cart'},
    'eshop.clear_cart': {'th': 'ล้างตะกร้า', 'en': 'Clear'},
    'eshop.checkout': {'th': 'ชำระเงิน', 'en': 'Checkout'},
    'eshop.remove_item': {'th': 'ลบรายการ', 'en': 'Remove item'},
    'eshop.checkout_title': {'th': 'ชำระเงิน', 'en': 'Checkout'},
    'eshop.checkout_intro': {
        'th': 'กรอกข้อมูลจัดส่งแล้วยืนยันคำสั่งซื้อ',
        'en': 'Enter delivery details and confirm your order',
    },
    'eshop.customer_details': {'th': 'ข้อมูลลูกค้า', 'en': 'Customer details'},
    'eshop.full_name': {'th': 'ชื่อ-นามสกุล', 'en': 'Full name'},
    'eshop.email': {'th': 'อีเมล', 'en': 'Email'},
    'eshop.tax_id': {'th': 'เลขประจำตัวนิติบุคคล', 'en': 'Company tax ID'},
    'eshop.optional': {'th': 'ไม่บังคับ', 'en': 'optional'},
    'eshop.phone': {'th': 'โทรศัพท์', 'en': 'Phone'},
    'eshop.shipping_address': {'th': 'ที่อยู่จัดส่ง', 'en': 'Shipping address'},
    'eshop.note': {'th': 'หมายเหตุ', 'en': 'Note'},
    'eshop.place_order': {'th': 'ยืนยันสั่งซื้อ', 'en': 'Place order'},
    'eshop.order_summary': {'th': 'สรุปคำสั่งซื้อ', 'en': 'Order summary'},
    'eshop.payment': {'th': 'ชำระเงิน', 'en': 'Payment'},
    'eshop.payment_intro': {
        'th': 'สแกน QR PromptPay แล้วส่งหลักฐานเพื่อรออนุมัติ',
        'en': 'Scan PromptPay QR, then submit for approval',
    },
    'eshop.order': {'th': 'ออเดอร์', 'en': 'Order'},
    'eshop.customer': {'th': 'ลูกค้า', 'en': 'Customer'},
    'eshop.status': {'th': 'สถานะ', 'en': 'Status'},
    'eshop.amount_due': {'th': 'ยอดที่ต้องชำระ', 'en': 'Amount due'},
    'eshop.items': {'th': 'รายการ', 'en': 'Items'},
    'eshop.unit_price': {'th': 'ราคาต่อหน่วย', 'en': 'Unit price'},
    'eshop.transfer_slip': {'th': 'สลิปโอนเงิน', 'en': 'Transfer slip'},
    'eshop.upload_slip': {'th': 'อัพโหลดสลิปโอนเงิน', 'en': 'Upload transfer slip'},
    'eshop.choose_slip': {'th': 'เลือกไฟล์สลิป (รูปภาพ)', 'en': 'Choose slip image'},
    'eshop.transfer_note': {'th': 'หมายเหตุการโอน (ไม่บังคับ)', 'en': 'Transfer note (optional)'},
    'eshop.submit_approval': {'th': 'ส่งเพื่อรออนุมัติ', 'en': 'Submit for approval'},
    'eshop.payment_note_ph': {
        'th': 'หมายเหตุการชำระ เช่น เวลาโอน',
        'en': 'Payment note (e.g. transfer time)',
    },
    'eshop.approved': {
        'th': 'อนุมัติและบันทึกขายแล้ว',
        'en': 'Approved and posted to sales.',
    },
    'eshop.open_invoice': {'th': 'เปิดใบแจ้งหนี้', 'en': 'Open invoice'},
    'eshop.lang_th': {'th': 'ไทย', 'en': 'TH'},
    'eshop.lang_en': {'th': 'EN', 'en': 'EN'},
}

# Bootstrap Icons for sidebar (bi bi-*)
NAV_ICONS = {
    'nav.group.home': 'house',
    'nav.group.settings': 'gear',
    'nav.group.journals': 'journal-text',
    'nav.group.contacts': 'people',
    'nav.group.sales': 'cart3',
    'nav.group.purchases': 'bag',
    'nav.group.costing': 'building-gear',
    'nav.group.finance': 'bank',
    'nav.group.reports': 'bar-chart-line',
    'nav.group.documents': 'folder2-open',
    'nav.group.ecommerce': 'shop-window',
    'nav.dashboard': 'speedometer2',
    'nav.user_management': 'person-gear',
    'nav.activity_log': 'journal-bookmark',
    'nav.tenant_backup': 'hdd-stack',
    'nav.audit_trail': 'shield-check',
    'nav.company_settings': 'building',
    'nav.custom_menu': 'sliders',
    'nav.accounts': 'journals',
    'nav.currencies': 'currency-exchange',
    'nav.fixed_assets': 'buildings',
    'nav.journals': 'journal-plus',
    'nav.virtual_journals': 'journal-bookmark-fill',
    'nav.auto_journal': 'lightning-charge-fill',
    'nav.ai_ocr_journal': 'camera',
    'nav.contacts': 'person-lines-fill',
    'nav.inventory': 'box-seam',
    'nav.stock_issue_receive': 'arrow-down-up',
    'nav.inventory_reports': 'clipboard-data',
    'nav.sales': 'bag-check',
    'nav.sales_receivables': 'cash-coin',
    'nav.installment_plans': 'calendar2-range',
    'nav.quotations': 'file-earmark-text',
    'nav.sales_orders': 'clipboard-check',
    'nav.delivery_notes': 'truck',
    'nav.goods_receipts': 'box-seam',
    'nav.sales_history': 'clock-history',
    'nav.credit_debit_notes': 'file-earmark-diff',
    'nav.tax_reports_sales': 'receipt-cutoff',
    'nav.purchases': 'shop',
    'nav.purchase_history': 'clipboard2-check',
    'nav.purchase_orders': 'cart-check',
    'nav.electricity_bills': 'lightning-charge',
    'nav.tax_reports_purchase': 'receipt',
    'nav.job_orders': 'tools',
    'nav.overhead_pools': 'gear-wide-connected',
    'nav.overhead_allocate': 'pie-chart-fill',
    'nav.finance_hub': 'bank2',
    'nav.payments': 'credit-card-2-front',
    'nav.customer_deposits': 'cash-stack',
    'nav.vendor_deposits': 'wallet2',
    'nav.petty_cash': 'coin',
    'nav.bank_reconciliation': 'bank',
    'nav.payment_vouchers': 'receipt',
    'nav.receipt_vouchers': 'cash-coin',
    'nav.payroll': 'person-badge',
    'nav.wht_reports': 'file-earmark-spreadsheet',
    'nav.etax_documents': 'file-earmark-code',
    'nav.business_analysis': 'graph-up',
    'nav.sales_analysis': 'graph-up-arrow',
    'nav.ar_aging': 'hourglass-split',
    'nav.ap_aging': 'hourglass-bottom',
    'nav.budget_analysis': 'bullseye',
    'nav.reports': 'file-earmark-bar-graph',
    'nav.auditor_pack': 'briefcase',
    'nav.dbd_xbrl': 'box-seam',
    'nav.job_cost_report': 'diagram-3',
    'nav.manual': 'book',
    'nav.support_feedback': 'chat-dots',
    'nav.doc_download': 'download',
    'nav.doc_upload': 'upload',
    'nav.app_version': 'tags',
    'nav.ecommerce_settings': 'gear',
    'nav.ecommerce_inbox': 'inbox',
    'nav.online_orders': 'bag-check',
    'nav.ecommerce_products': 'boxes',
    'nav.ecommerce_sales_report': 'graph-up',
    'nav.ecommerce_home': 'shop-window',
    'nav.manual_word': 'file-earmark-word',
}

_NAV_EMOJI_PREFIX = re.compile(
    r'^[\s\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001FFFF⇅⬇⬆🏷📒🛡️⚙️📬📦🏠⬇️⬆️]+',
)


def nav_icon_class(key):
    return NAV_ICONS.get(key, 'circle')


def nav_label(key, lang=None):
    text = translate(key, lang)
    cleaned = _NAV_EMOJI_PREFIX.sub('', text).strip()
    return cleaned or text


def translate(key, lang=None, default=None):
    lang = lang or get_current_language()
    if lang not in SUPPORTED_LANGUAGES:
        lang = DEFAULT_LANGUAGE
    entry = MESSAGES.get(key)
    if entry:
        return entry.get(lang, entry.get(DEFAULT_LANGUAGE, key))
    return default if default is not None else key


_PHRASE_MAP = None


def _get_phrase_map():
    global _PHRASE_MAP
    if _PHRASE_MAP is None:
        try:
            from .ui_phrases_en import UI_PHRASES_EN
            _PHRASE_MAP = UI_PHRASES_EN
        except Exception:
            _PHRASE_MAP = {}
        # Also index MESSAGES Thai → English for convenience
        for entry in MESSAGES.values():
            th = (entry.get('th') or '').strip()
            en = (entry.get('en') or '').strip()
            if th and en and th not in _PHRASE_MAP:
                _PHRASE_MAP[th] = en
    return _PHRASE_MAP


def translate_phrase(text, lang=None):
    """Translate a Thai UI literal to English when UI language is English."""
    if text is None:
        return ''
    raw = str(text)
    lang = lang or get_current_language()
    if lang != 'en':
        return raw
    core = raw.strip()
    if not core:
        return raw
    phrase_map = _get_phrase_map()
    en = phrase_map.get(core)
    if en is None:
        collapsed = re.sub(r'\s+', ' ', core)
        en = phrase_map.get(collapsed)
    if en is None:
        # Composite flash messages: replace longer known Thai UI fragments.
        # Reject mixed leftovers (keep original Thai) unless most Thai was replaced.
        result = core
        for th, mapped in sorted(phrase_map.items(), key=lambda kv: (-len(kv[0]), kv[0])):
            if len(th) < 8:
                continue
            if th in result:
                result = result.replace(th, mapped)
        thai_orig = len(re.findall(r'[\u0E00-\u0E7F]', core))
        thai_left = len(re.findall(r'[\u0E00-\u0E7F]', result))
        if result != core and thai_orig and (thai_left / thai_orig) <= 0.2:
            en = result
        else:
            en = core
    lead_len = len(raw) - len(raw.lstrip())
    trail_len = len(raw) - len(raw.rstrip())
    return raw[:lead_len] + en + (raw[-trail_len:] if trail_len else '')


def get_request_language(request):
    if request is None:
        return DEFAULT_LANGUAGE
    lang = request.session.get(SESSION_KEY, DEFAULT_LANGUAGE)
    return lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def set_current_language(lang):
    _thread_lang.value = lang if lang in SUPPORTED_LANGUAGES else DEFAULT_LANGUAGE


def get_current_language():
    return getattr(_thread_lang, 'value', DEFAULT_LANGUAGE)
