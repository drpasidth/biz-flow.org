# -*- coding: utf-8 -*-
"""Generate DATA_DICTIONARY.md from Django accounting models."""
from __future__ import annotations

import os
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.apps import apps
from django.db import models as dj_models

# Model → (module_th, module_key, entity_description_th)
MODULE_MAP: dict[str, tuple[str, str, str]] = {
    # Platform / tenancy
    "Tenant": ("แพลตฟอร์ม / Multi-tenant", "platform", "บริษัท (tenant) ในระบบ SaaS — แยกข้อมูลต่อองค์กร"),
    "Package": ("แพลตฟอร์ม / แพ็กเกจ", "platform", "แพ็กเกจฟีเจอร์และราคาที่ขายให้ลูกค้า"),
    "PackageApplicant": ("แพลตฟอร์ม / สมัครใช้งาน", "platform", "ใบสมัครใช้แพ็กเกจ / trial"),
    "PackageApplicantEvent": ("แพลตฟอร์ม / สมัครใช้งาน", "platform", "ประวัติเหตุการณ์ของใบสมัคร"),
    "PackagePayment": ("แพลตฟอร์ม / ชำระแพ็กเกจ", "platform", "การชำระเงินค่าแพ็กเกจ"),
    "ContactMessage": ("แพลตฟอร์ม / ติดต่อ", "platform", "ข้อความสอบถามจากหน้าเว็บ"),
    "EcommerceContactMessage": ("Ecommerce / E-Shop", "ecommerce", "ข้อความติดต่อจากหน้าร้านออนไลน์"),
    "AppVersion": ("แพลตฟอร์ม / ระบบ", "platform", "เวอร์ชันแอปที่เผยแพร่"),
    "AppSetting": ("แพลตฟอร์ม / ระบบ", "platform", "การตั้งค่าระดับระบบ (global)"),
    "QuickTutorial": ("แพลตฟอร์ม / คู่มือ", "platform", "ขั้นตอนสอนใช้งานแบบย่อ"),
    "AIChatSetting": ("แพลตฟอร์ม / AI", "platform", "ตั้งค่า AI Chat / Assistant"),
    "AIChatQAEntry": ("แพลตฟอร์ม / AI", "platform", "คลังคำถาม–คำตอบสำหรับ AI"),
    "TenantActivityLog": ("ความปลอดภัย / Audit", "security", "บันทึกกิจกรรมของผู้ใช้ใน tenant"),
    "TaxAuditTrail": ("ความปลอดภัย / Audit", "security", "Audit trail สำหรับเอกสารภาษี"),
    "ConsentRecord": ("ความปลอดภัย / PDPA", "security", "บันทึกความยินยอม PDPA"),
    "SecurityIncident": ("ความปลอดภัย / PDPA", "security", "เหตุการณ์ด้านความปลอดภัย (นาฬิกา 72 ชม.)"),
    # Users / permissions
    "UserProfile": ("ตั้งค่า / ผู้ใช้และสิทธิ์", "settings", "โปรไฟล์ผู้ใช้ผูกกับ tenant และบทบาท"),
    "UserTwoFactor": ("ตั้งค่า / ความปลอดภัยผู้ใช้", "settings", "การยืนยันตัวตนสองชั้น (2FA)"),
    "UserFeaturePermission": ("ตั้งค่า / ผู้ใช้และสิทธิ์", "settings", "สิทธิ์ CRUD ต่อฟีเจอร์ของผู้ใช้"),
    # Settings / master
    "CompanySetting": ("ตั้งค่า / บริษัท", "settings", "ตั้งค่าบริษัท โลโก้ VAT SMTP รูปแบบเอกสาร ฯลฯ"),
    "FiscalYear": ("ตั้งค่า / ปีงบประมาณ", "settings", "ปีงบประมาณของบริษัท"),
    "FiscalMonthClose": ("ตั้งค่า / ปีงบประมาณ", "settings", "การปิดเดือนบัญชี (ล็อกงวด)"),
    "TaxMonthClose": ("การเงินและภาษี", "tax", "การปิดงวดภาษีรายเดือน"),
    "Currency": ("ตั้งค่า / สกุลเงิน", "settings", "สกุลเงินที่ระบบรองรับ"),
    "ExchangeRate": ("ตั้งค่า / สกุลเงิน", "settings", "อัตราแลกเปลี่ยน ณ วันที่"),
    "Account": ("บันทึกบัญชี / ผังบัญชี", "gl", "บัญชีในผังบัญชี (Chart of Accounts)"),
    "FinancialStatementMapping": ("บันทึกบัญชี / งบการเงิน", "gl", "การจับคู่บัญชีเข้าแถวงบการเงิน"),
    "ProductUnit": ("ลูกค้าและสินค้า / หน่วย", "master", "หน่วยนับสินค้า/บริการ"),
    "Warehouse": ("ลูกค้าและสินค้า / คลัง", "inventory", "คลังสินค้า / location"),
    "EcommerceProductCategory": ("Ecommerce / หมวดสินค้า", "ecommerce", "หมวดสินค้าหน้าร้านออนไลน์"),
    # Parties / products
    "Customer": ("ลูกค้าและสินค้า", "master", "ข้อมูลลูกค้า / ลูกหนี้"),
    "Supplier": ("ลูกค้าและสินค้า", "master", "ข้อมูลผู้ขาย / เจ้าหนี้"),
    "Product": ("ลูกค้าและสินค้า", "master", "สินค้าหรือบริการ"),
    "ProductImage": ("Ecommerce / สินค้า", "ecommerce", "รูปภาพสินค้าสำหรับ E-Shop"),
    "StockBalance": ("ลูกค้าและสินค้า / สต็อก", "inventory", "ยอดคงเหลือสินค้าต่อคลัง"),
    "StockMove": ("ลูกค้าและสินค้า / สต็อก", "inventory", "รายการเคลื่อนไหวสต็อก"),
    # GL
    "Journal": ("บันทึกบัญชี / สมุดรายวัน", "gl", "หัวเอกสารสมุดรายวัน (JV)"),
    "JournalLine": ("บันทึกบัญชี / สมุดรายวัน", "gl", "บรรทัดเดบิต/เครดิตของสมุดรายวัน"),
    "JournalAttachment": ("บันทึกบัญชี / สมุดรายวัน", "gl", "ไฟล์แนบสมุดรายวัน"),
    # Sales
    "Quotation": ("การขาย / ใบเสนอราคา", "sales", "ใบเสนอราคา"),
    "QuotationItem": ("การขาย / ใบเสนอราคา", "sales", "รายการในใบเสนอราคา"),
    "SalesOrder": ("การขาย / ใบสั่งขาย", "sales", "ใบสั่งขาย (SO)"),
    "SalesOrderItem": ("การขาย / ใบสั่งขาย", "sales", "รายการในใบสั่งขาย"),
    "DeliveryNote": ("การขาย / ใบส่งของ", "sales", "ใบส่งของ / Delivery Note (DN)"),
    "DeliveryNoteItem": ("การขาย / ใบส่งของ", "sales", "รายการในใบส่งของ"),
    "Invoice": ("การขาย / ใบแจ้งหนี้", "sales", "ใบแจ้งหนี้ / ใบกำกับภาษีขาย"),
    "InvoiceItem": ("การขาย / ใบแจ้งหนี้", "sales", "รายการในใบแจ้งหนี้"),
    "Receipt": ("การขาย / ใบเสร็จ", "sales", "ใบเสร็จรับเงิน"),
    "ReceiptAllocation": ("การขาย / ใบเสร็จ", "sales", "การจัดสรรใบเสร็จเข้าใบแจ้งหนี้"),
    "CombinedBillingNote": ("การขาย / ใบวางบิล", "sales", "ใบวางบิลรวม"),
    "CombinedBillingNoteLine": ("การขาย / ใบวางบิล", "sales", "บรรทัดใบวางบิลรวม"),
    "SalesContract": ("การขาย / สัญญาผ่อนชำระ", "sales", "สัญญาขายผ่อนชำระ"),
    "InstallmentLine": ("การขาย / สัญญาผ่อนชำระ", "sales", "งวดผ่อนชำระ"),
    "CreditDebitNote": ("การขาย / ใบลดหนี้-เพิ่มหนี้", "sales", "ใบลดหนี้ / ใบเพิ่มหนี้"),
    "CreditDebitNoteItem": ("การขาย / ใบลดหนี้-เพิ่มหนี้", "sales", "รายการในใบลดหนี้/เพิ่มหนี้"),
    "CustomerDeposit": ("การขาย / เงินมัดจำลูกค้า", "sales", "เงินมัดจำรับจากลูกค้า"),
    "CustomerDepositApplication": ("การขาย / เงินมัดจำลูกค้า", "sales", "การใช้มัดจำหักกับเอกสารขาย"),
    "ETaxDocument": ("การขาย / e-Tax", "sales", "เอกสาร e-Tax Invoice / e-Receipt (ลงนามดิจิทัล)"),
    # Purchases
    "Purchase": ("การซื้อ / ใบซื้อ", "purchase", "ใบซื้อ / ใบแจ้งหนี้ซื้อ"),
    "PurchaseItem": ("การซื้อ / ใบซื้อ", "purchase", "รายการในใบซื้อ"),
    "GoodsReceiptNote": ("การซื้อ / ใบรับสินค้า", "purchase", "ใบรับสินค้า (GRN)"),
    "GoodsReceiptItem": ("การซื้อ / ใบรับสินค้า", "purchase", "รายการในใบรับสินค้า"),
    "Payment": ("การซื้อ / ชำระเจ้าหนี้", "purchase", "การจ่ายชำระให้ผู้ขาย"),
    "VendorDeposit": ("การซื้อ / เงินมัดจำผู้ขาย", "purchase", "เงินมัดจำจ่ายให้ผู้ขาย"),
    "VendorDepositApplication": ("การซื้อ / เงินมัดจำผู้ขาย", "purchase", "การใช้มัดจำหักกับใบซื้อ"),
    # Finance / tax / assets
    "Budget": ("การเงินและภาษี / งบประมาณ", "tax", "งบประมาณรายบัญชี/งวด"),
    "ElectricityBill": ("การเงินและภาษี / ค่าไฟฟ้า", "tax", "บิลค่าไฟฟ้า"),
    "FixedAsset": ("การเงินและภาษี / สินทรัพย์ถาวร", "tax", "ทะเบียนสินทรัพย์ถาวร"),
    "DepreciationRun": ("การเงินและภาษี / ค่าเสื่อม", "tax", "รอบคำนวณค่าเสื่อมราคา"),
    "DepreciationRunLine": ("การเงินและภาษี / ค่าเสื่อม", "tax", "รายการค่าเสื่อมต่อสินทรัพย์ในรอบ"),
    "WithholdingTaxCertificate": ("การเงินและภาษี / หัก ณ ที่จ่าย", "tax", "หนังสือรับรองหัก ณ ที่จ่าย"),
    "BankReconciliation": ("การเงินและภาษี / กระทบยอดธนาคาร", "tax", "หัวเอกสารกระทบยอดเงินฝากธนาคาร"),
    "BankClearedLine": ("การเงินและภาษี / กระทบยอดธนาคาร", "tax", "รายการที่ clear แล้วในงบธนาคาร"),
    "BankReconciliationAdjustment": ("การเงินและภาษี / กระทบยอดธนาคาร", "tax", "รายการปรับปรุงกระทบยอด"),
    "PettyCashFund": ("การเงินและภาษี / เงินสดย่อย", "tax", "กองทุนเงินสดย่อย"),
    "PettyCashVoucher": ("การเงินและภาษี / เงินสดย่อย", "tax", "ใบเบิกเงินสดย่อย"),
    "PettyCashVoucherAttachment": ("การเงินและภาษี / เงินสดย่อย", "tax", "ไฟล์แนบใบเบิกเงินสดย่อย"),
    "PettyCashReplenishment": ("การเงินและภาษี / เงินสดย่อย", "tax", "การเติมเงินสดย่อย"),
    "PettyCashCount": ("การเงินและภาษี / เงินสดย่อย", "tax", "การนับเงินสดย่อย"),
    "PaymentVoucher": ("การเงินและภาษี / ใบสำคัญจ่าย", "tax", "ใบสำคัญจ่าย (PV)"),
    "PaymentVoucherAttachment": ("การเงินและภาษี / ใบสำคัญจ่าย", "tax", "ไฟล์แนบใบสำคัญจ่าย"),
    "PaymentVoucherPayment": ("การเงินและภาษี / ใบสำคัญจ่าย", "tax", "รายการชำระของใบสำคัญจ่าย"),
    "ReceiptVoucher": ("การเงินและภาษี / ใบสำคัญรับ", "tax", "ใบสำคัญรับ (RV)"),
    "ReceiptVoucherAttachment": ("การเงินและภาษี / ใบสำคัญรับ", "tax", "ไฟล์แนบใบสำคัญรับ"),
    "ReceiptVoucherCollection": ("การเงินและภาษี / ใบสำคัญรับ", "tax", "รายการรับเงินของใบสำคัญรับ"),
    "AiOcrSavedDocument": ("การเงินและภาษี / AI-OCR", "tax", "เอกสารที่บันทึกจาก AI-OCR"),
    # Ecommerce
    "EcommerceSetting": ("Ecommerce / ตั้งค่าร้าน", "ecommerce", "ตั้งค่าหน้าร้านออนไลน์"),
    "OnlineOrder": ("Ecommerce / คำสั่งซื้อ", "ecommerce", "คำสั่งซื้อออนไลน์"),
    "OnlineOrderItem": ("Ecommerce / คำสั่งซื้อ", "ecommerce", "รายการในคำสั่งซื้อออนไลน์"),
    # Payroll
    "Employee": ("เงินเดือน / พนักงาน", "payroll", "ข้อมูลพนักงาน"),
    "PayrollPeriod": ("เงินเดือน / งวด", "payroll", "งวดเงินเดือน"),
    "PayrollRecord": ("เงินเดือน / รายการ", "payroll", "รายการเงินเดือนต่อพนักงานต่องวด"),
    "PayrollPayment": ("เงินเดือน / จ่ายเงินเดือน", "payroll", "การจ่ายเงินเดือน"),
    # Job costing
    "JobOrder": ("ต้นทุนการผลิต / Job Order", "job", "ใบสั่งงาน / โครงการผลิต"),
    "JobOrderEmployee": ("ต้นทุนการผลิต / Job Order", "job", "พนักงานที่ผูกกับใบสั่งงาน"),
    "JobCost": ("ต้นทุนการผลิต / ต้นทุน", "job", "รายการต้นทุนของใบสั่งงาน"),
    "OverheadPool": ("ต้นทุนการผลิต / Overhead", "job", "กลุ่มค่าโสหุ้ย"),
    "OverheadPoolAccount": ("ต้นทุนการผลิต / Overhead", "job", "บัญชีที่รวมในกลุ่มค่าโสหุ้ย"),
    "OverheadAllocationRun": ("ต้นทุนการผลิต / Overhead", "job", "รอบปันส่วนค่าโสหุ้ย"),
    "OverheadAllocationLine": ("ต้นทุนการผลิต / Overhead", "job", "ผลการปันส่วนค่าโสหุ้ยต่อ job"),
}

MODULE_ORDER = [
    "platform",
    "settings",
    "master",
    "inventory",
    "gl",
    "sales",
    "purchase",
    "tax",
    "ecommerce",
    "payroll",
    "job",
    "security",
    "other",
]

MODULE_TITLE = {
    "platform": "1. แพลตฟอร์ม / Multi-tenant / SaaS",
    "settings": "2. ตั้งค่าบริษัท ผู้ใช้ ปีงบประมาณ สกุลเงิน",
    "master": "3. มาสเตอร์ข้อมูล — ลูกค้า ผู้ขาย สินค้า",
    "inventory": "4. คลังสินค้าและสต็อก",
    "gl": "5. บันทึกบัญชี (GL) และผังบัญชี",
    "sales": "6. การขาย (Quotation → SO → DN → Invoice → Receipt / e-Tax)",
    "purchase": "7. การซื้อ (PO/ซื้อ → GRN → Payment)",
    "tax": "8. การเงิน ภาษี สินทรัพย์ เงินสดย่อย กระทบยอดธนาคาร",
    "ecommerce": "9. Ecommerce / E-Shop",
    "payroll": "10. เงินเดือนและพนักงาน",
    "job": "11. ต้นทุนการผลิต (Job Costing)",
    "security": "12. ความปลอดภัย Audit และ PDPA",
    "other": "13. อื่น ๆ",
}


def field_type_label(field) -> str:
    if field.many_to_many:
        return f"M2M → {field.related_model.__name__}"
    if field.one_to_many:
        return f"reverse 1→N → {field.related_model.__name__}"
    if field.many_to_one or field.one_to_one:
        rel = field.related_model.__name__ if field.related_model else "?"
        kind = "OneToOne" if field.one_to_one else "FK"
        return f"{kind} → {rel}"
    name = field.get_internal_type()
    extras = []
    if getattr(field, "max_length", None):
        extras.append(f"len={field.max_length}")
    if getattr(field, "max_digits", None) is not None:
        extras.append(f"{field.max_digits},{getattr(field, 'decimal_places', 0)}")
    if extras:
        return f"{name} ({', '.join(extras)})"
    return name


def field_flags(field) -> str:
    flags = []
    if getattr(field, "primary_key", False):
        flags.append("PK")
    if getattr(field, "unique", False) and not getattr(field, "primary_key", False):
        flags.append("unique")
    if getattr(field, "null", False):
        flags.append("null")
    if getattr(field, "blank", False):
        flags.append("blank")
    if getattr(field, "db_index", False):
        flags.append("indexed")
    choices = getattr(field, "choices", None)
    if choices:
        try:
            labels = [str(c[0]) for c in list(choices)[:8]]
            flags.append("choices: " + ", ".join(labels) + ("…" if len(list(choices)) > 8 else ""))
        except Exception:
            flags.append("choices")
    return ", ".join(flags)


def describe_field(field) -> str:
    help_text = (getattr(field, "help_text", None) or "").strip()
    verbose = str(getattr(field, "verbose_name", "") or "").strip()
    # Prefer help_text; else verbose_name if it differs from field name
    if help_text:
        return help_text
    if verbose and verbose.replace(" ", "_").lower() != field.name.lower():
        return verbose
    # Fallback short descriptions for common names
    COMMON = {
        "id": "คีย์หลัก (auto)",
        "created_at": "วันเวลาที่สร้างรายการ",
        "updated_at": "วันเวลาที่แก้ไขล่าสุด",
        "created_by": "ผู้ใช้ที่สร้าง",
        "updated_by": "ผู้ใช้ที่แก้ไขล่าสุด",
        "tenant": "บริษัท (tenant) เจ้าของข้อมูล",
        "fiscal_year": "ปีงบประมาณที่เกี่ยวข้อง",
        "is_active": "สถานะใช้งาน",
        "notes": "หมายเหตุ",
        "note": "หมายเหตุ",
        "remark": "หมายเหตุ",
        "remarks": "หมายเหตุ",
        "description": "รายละเอียด / คำอธิบาย",
        "status": "สถานะเอกสารหรือรายการ",
        "amount": "จำนวนเงิน",
        "quantity": "จำนวน",
        "qty": "จำนวน",
        "price": "ราคาต่อหน่วย",
        "unit_price": "ราคาต่อหน่วย",
        "total": "ยอดรวม",
        "subtotal": "ยอดก่อนภาษี",
        "discount": "ส่วนลด",
        "vat": "ภาษีมูลค่าเพิ่ม (จำนวนเงิน)",
        "vat_amount": "ภาษีมูลค่าเพิ่ม",
        "vat_rate": "อัตรา VAT (%)",
        "currency": "สกุลเงิน",
        "exchange_rate": "อัตราแลกเปลี่ยน",
        "document_no": "เลขที่เอกสาร",
        "doc_no": "เลขที่เอกสาร",
        "number": "เลขที่เอกสาร",
        "inv_no": "เลขที่ใบแจ้งหนี้ / ใบกำกับภาษี",
        "po_no": "เลขที่ใบสั่งซื้อ / ใบซื้อ",
        "so_no": "เลขที่ใบสั่งขาย",
        "dn_no": "เลขที่ใบส่งของ",
        "grn_no": "เลขที่ใบรับสินค้า",
        "qt_no": "เลขที่ใบเสนอราคา",
        "job_no": "เลขที่ใบสั่งงาน",
        "receipt_no": "เลขที่ใบเสร็จ",
        "payment_no": "เลขที่รายการชำระ",
        "voucher_no": "เลขที่ใบสำคัญ",
        "idate": "วันที่ใบแจ้งหนี้",
        "pdate": "วันที่ใบซื้อ",
        "odate": "วันที่เอกสาร",
        "qdate": "วันที่ใบเสนอราคา",
        "date": "วันที่เอกสาร",
        "due_date": "วันครบกำหนด",
        "payment_date": "วันที่ชำระเงิน",
        "customer": "ลูกค้า",
        "supplier": "ผู้ขาย",
        "product": "สินค้า/บริการ",
        "account": "บัญชีในผังบัญชี",
        "debit": "ยอดเดบิต",
        "credit": "ยอดเครดิต",
        "journal": "สมุดรายวันอ้างอิง",
        "invoice": "ใบแจ้งหนี้อ้างอิง",
        "purchase": "ใบซื้ออ้างอิง",
        "warehouse": "คลังสินค้า",
        "job_order": "ใบสั่งงานอ้างอิง",
        "code": "รหัส",
        "name": "ชื่อ",
        "name_th": "ชื่อภาษาไทย",
        "name_en": "ชื่อภาษาอังกฤษ",
        "email": "อีเมล",
        "phone": "โทรศัพท์",
        "address": "ที่อยู่",
        "tax_id": "เลขประจำตัวผู้เสียภาษี",
        "file": "ไฟล์แนบ",
        "original_name": "ชื่อไฟล์เดิม",
        "content_type": "MIME type ของไฟล์",
        "uploaded_at": "วันเวลาที่อัปโหลด",
        "unit": "หน่วยนับ",
        "line_no": "ลำดับบรรทัด / หมายเลขหัวข้อ",
        "slug": "Slug / URL key",
        "user": "ผู้ใช้ระบบ",
        "employee": "พนักงาน",
        "period": "งวด",
        "year": "ปี",
        "month": "เดือน",
        "balance": "ยอดคงเหลือ",
        "opening_balance": "ยอดยกมา",
        "closing_balance": "ยอดยกไป",
        "statement_balance": "ยอดตามใบแจ้งยอดธนาคาร",
        "book_balance": "ยอดตามบัญชี",
        "cleared_amount": "ยอดที่ clear แล้ว",
        "pdf_file": "ไฟล์ PDF",
        "signed_pdf": "ไฟล์ PDF ที่ลงนามดิจิทัลแล้ว",
        "certificate": "ใบรับรอง / ใบสำคัญ",
    }
    if field.name in COMMON:
        return COMMON[field.name]
    # Humanize snake_case when verbose equals field name
    if not verbose or verbose.replace(" ", "_").lower() == field.name.lower():
        return field.name.replace("_", " ")
    return verbose


def concrete_fields(model):
    """Local concrete + FK/O2O fields (skip reverse relations & M2M through noise)."""
    out = []
    for f in model._meta.get_fields():
        if f.auto_created and not f.concrete:
            continue  # skip reverse
        if f.many_to_many and not f.concrete:
            continue
        if not hasattr(f, "attname") and not f.many_to_many:
            continue
        out.append(f)
    # Prefer declaration order via _meta.fields + local M2M
    ordered = list(model._meta.fields) + list(model._meta.local_many_to_many)
    seen = {f.name for f in ordered}
    for f in out:
        if f.name not in seen:
            ordered.append(f)
    return ordered


def esc(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def main() -> None:
    models = list(apps.get_app_config("accounting").get_models())
    # Group
    groups: OrderedDict[str, list] = OrderedDict((k, []) for k in MODULE_ORDER)
    for m in models:
        info = MODULE_MAP.get(m.__name__)
        if info:
            module_th, key, desc = info
        else:
            module_th, key, desc = ("อื่น ๆ", "other", str(m._meta.verbose_name))
        groups.setdefault(key, []).append((m, module_th, desc))

    lines: list[str] = []
    lines.append("# Biz-Flow — Data Dictionary")
    lines.append("")
    lines.append("พจนานุกรมข้อมูล (Data Dictionary) ของแอป **Biz-Flow Accounting** — สรุป entity / ฟิลด์ที่เก็บในฐานข้อมูล tenant")
    lines.append("")
    lines.append("| รายการ | รายละเอียด |")
    lines.append("|--------|------------|")
    lines.append("| ผลิตภัณฑ์ | Biz-Flow Accounting / Ecommerce |")
    lines.append("| แหล่งข้อมูล | `accounting/models.py` (Django ORM) |")
    lines.append("| จำนวน Entity | PLACEHOLDER |")
    lines.append("| อัปเดตเอกสาร | ก.ย. 2026 |")
    lines.append("")
    lines.append(
        "> คอลัมน์ **Module** หมายถึงโมดูลฟังก์ชันในแอป (ไม่ใช่ชื่อ Django app)"
    )
    lines.append(
        "> ข้อมูลแต่ละ tenant แยกตาม `Tenant` / การเชื่อมต่อฐานข้อมูลขององค์กร"
    )
    lines.append("")
    lines.append("## สารบัญ")
    lines.append("")
    lines.append("- [0. เอกสารและ Data Flow หลัก](#0-เอกสารและ-data-flow-หลัก)")
    lines.append("- [1. ภาพรวม Entity ทั้งหมด](#1-ภาพรวม-entity-ทั้งหมด)")
    import re

    for key in MODULE_ORDER:
        if not groups.get(key):
            continue
        title = MODULE_TITLE[key]
        anchor = re.sub(r"[^\w\s\-ก-๙]", "", title.lower(), flags=re.UNICODE)
        anchor = re.sub(r"\s+", "-", anchor.strip())
        lines.append(f"- [{title}](#{anchor})")
    lines.append("")
    lines.append("## 0. เอกสารและ Data Flow หลัก")
    lines.append("")
    lines.append("| Flow | Entities ที่เกี่ยวข้อง | Module |")
    lines.append("|------|------------------------|--------|")
    lines.append(
        "| ขาย | `Quotation` → `SalesOrder` → `DeliveryNote` → `Invoice` → `Receipt` / `ETaxDocument` | การขาย |"
    )
    lines.append(
        "| ซื้อ | `Purchase` → `GoodsReceiptNote` → `Payment` | การซื้อ |"
    )
    lines.append(
        "| GL | เอกสารยืนยัน → `Journal` + `JournalLine` (+ `Account`) | บันทึกบัญชี |"
    )
    lines.append(
        "| สต็อก | `Invoice` / `Purchase` / `StockMove` → `StockBalance` | คลังสินค้า |"
    )
    lines.append(
        "| Job Cost | `JobOrder` + `JobCost` / `OverheadAllocation*` | ต้นทุนการผลิต |"
    )
    lines.append(
        "| กระทบยอดธนาคาร | `BankReconciliation` + `BankClearedLine` + `BankReconciliationAdjustment` | การเงิน |"
    )
    lines.append(
        "| ค่าเสื่อม | `FixedAsset` → `DepreciationRun` + `DepreciationRunLine` | สินทรัพย์ถาวร |"
    )
    lines.append(
        "| สิทธิ์ | `Package` / `UserFeaturePermission` ควบคุมการเข้าถึงโมดูล | แพลตฟอร์ม |"
    )
    lines.append("")

    # Section 1 overview
    lines.append("## 1. ภาพรวม Entity ทั้งหมด")
    lines.append("")
    lines.append("| Entity (Model) | Table | Description | Module |")
    lines.append("|----------------|-------|-------------|--------|")
    total = 0
    for key in MODULE_ORDER:
        for m, module_th, desc in groups.get(key, []):
            total += 1
            lines.append(
                f"| `{m.__name__}` | `{m._meta.db_table}` | {esc(desc)} | {esc(module_th)} |"
            )
    for i, row in enumerate(lines):
        if "| จำนวน Entity | PLACEHOLDER |" in row:
            lines[i] = f"| จำนวน Entity | {total} |"
            break
    lines.append("")

    # Per-module sections
    for key in MODULE_ORDER:
        items = groups.get(key) or []
        if not items:
            continue
        lines.append(f"## {MODULE_TITLE[key]}")
        lines.append("")
        for m, module_th, desc in items:
            lines.append(f"### `{m.__name__}`")
            lines.append("")
            lines.append(f"- **Description:** {esc(desc)}")
            lines.append(f"- **DB table:** `{m._meta.db_table}`")
            lines.append(f"- **Module:** {esc(module_th)}")
            vn = str(m._meta.verbose_name)
            if vn and vn.lower() != m.__name__.lower():
                lines.append(f"- **Verbose name:** {esc(vn)}")
            lines.append("")
            lines.append("| Data name (Field) | Type | Description | Constraints / Notes |")
            lines.append("|-------------------|------|-------------|---------------------|")
            for f in concrete_fields(m):
                try:
                    ftype = field_type_label(f)
                except Exception:
                    ftype = type(f).__name__
                lines.append(
                    f"| `{f.name}` | {esc(ftype)} | {esc(describe_field(f))} | {esc(field_flags(f))} |"
                )
            lines.append("")

    lines.append("---")
    lines.append("")
    lines.append("## หมายเหตุ")
    lines.append("")
    lines.append("| หัวข้อ | คำอธิบาย |")
    lines.append("|--------|----------|")
    lines.append("| Multi-tenant | ข้อมูลธุรกิจอยู่ต่อ tenant; ตารางแพลตฟอร์มบางส่วนอยู่ DB กลาง |")
    lines.append("| Soft conventions | เอกสารขาย/ซื้อมักมีเลขที่, วันที่, สถานะ, ลูกค้า/ผู้ขาย, ยอดเงิน, VAT |")
    lines.append("| GL link | หลายเอกสารโพสต์เข้า `Journal` / `JournalLine` เมื่อยืนยัน |")
    lines.append("| Feature gate | การมองเห็นโมดูลขึ้นกับ Feature key + CRUD ใน `UserFeaturePermission` / Package |")
    lines.append("| สร้างเอกสารนี้ | `python scripts/generate_data_dictionary.py` → `DATA_DICTIONARY.md` + `.xlsx` |")
    lines.append("")

    out = ROOT / "DATA_DICTIONARY.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Wrote {out} ({total} entities, {out.stat().st_size} bytes)")

    xlsx_path = write_excel(groups, total)
    print(f"Wrote {xlsx_path} ({xlsx_path.stat().st_size} bytes)")


def write_excel(groups: OrderedDict, total: int) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.table import Table, TableStyleInfo

    wb = Workbook()

    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(color="FFFFFF", bold=True, name="Calibri", size=11)
    title_font = Font(bold=True, name="Calibri", size=14, color="1F4E79")
    thin = Border(
        left=Side(style="thin", color="D9D9D9"),
        right=Side(style="thin", color="D9D9D9"),
        top=Side(style="thin", color="D9D9D9"),
        bottom=Side(style="thin", color="D9D9D9"),
    )
    wrap = Alignment(wrap_text=True, vertical="top")
    alt_fill = PatternFill("solid", fgColor="F2F2F2")

    def style_header(ws, row: int, cols: int) -> None:
        for c in range(1, cols + 1):
            cell = ws.cell(row=row, column=c)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(wrap_text=True, vertical="center")
            cell.border = thin

    def autosize(ws, widths: list[int]) -> None:
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    def add_table(ws, name: str, ref: str) -> None:
        # Table names must be unique and alphanumeric-ish
        safe = "".join(ch if ch.isalnum() else "_" for ch in name)[:80]
        table = Table(displayName=safe, ref=ref)
        table.tableStyleInfo = TableStyleInfo(
            name="TableStyleMedium2",
            showFirstColumn=False,
            showLastColumn=False,
            showRowStripes=True,
            showColumnStripes=False,
        )
        ws.add_table(table)

    # --- Cover ---
    ws0 = wb.active
    ws0.title = "Cover"
    ws0["A1"] = "Biz-Flow — Data Dictionary"
    ws0["A1"].font = title_font
    ws0["A3"] = "ผลิตภัณฑ์"
    ws0["B3"] = "Biz-Flow Accounting / Ecommerce"
    ws0["A4"] = "แหล่งข้อมูล"
    ws0["B4"] = "accounting/models.py (Django ORM)"
    ws0["A5"] = "จำนวน Entity"
    ws0["B5"] = total
    ws0["A6"] = "อัปเดตเอกสาร"
    ws0["B6"] = "ก.ย. 2026"
    ws0["A8"] = "ชีตในไฟล์นี้"
    ws0["A8"].font = Font(bold=True)
    ws0["A9"] = "1. Overview — สรุป Entity ทั้งหมด"
    ws0["A10"] = "2. All Fields — ฟิลด์ทั้งหมด (กรอง/ค้นหาใน Excel ได้)"
    ws0["A11"] = "3. Data Flows — ความสัมพันธ์เอกสารหลัก"
    ws0["A12"] = "4. ชีตแยกตาม Module"
    autosize(ws0, [28, 70])

    # --- Overview ---
    ws_ov = wb.create_sheet("Overview")
    ov_headers = ["No.", "Entity (Model)", "DB Table", "Description", "Module", "Module Key"]
    ws_ov.append(ov_headers)
    style_header(ws_ov, 1, len(ov_headers))
    n = 0
    for key in MODULE_ORDER:
        for m, module_th, desc in groups.get(key, []):
            n += 1
            ws_ov.append([n, m.__name__, m._meta.db_table, desc, module_th, key])
    for r in range(2, n + 2):
        for c in range(1, 7):
            cell = ws_ov.cell(row=r, column=c)
            cell.border = thin
            cell.alignment = wrap
            if r % 2 == 0:
                cell.fill = alt_fill
    if n:
        add_table(ws_ov, "OverviewEntities", f"A1:F{n + 1}")
    autosize(ws_ov, [6, 32, 42, 55, 36, 14])
    ws_ov.auto_filter.ref = f"A1:F{n + 1}" if n else "A1:F1"
    ws_ov.freeze_panes = "A2"

    # --- All Fields ---
    ws_af = wb.create_sheet("All Fields")
    af_headers = [
        "Module",
        "Entity",
        "DB Table",
        "Entity Description",
        "Data Name (Field)",
        "Type",
        "Description",
        "Constraints / Notes",
    ]
    ws_af.append(af_headers)
    style_header(ws_af, 1, len(af_headers))
    field_rows = 0
    for key in MODULE_ORDER:
        for m, module_th, desc in groups.get(key, []):
            for f in concrete_fields(m):
                try:
                    ftype = field_type_label(f)
                except Exception:
                    ftype = type(f).__name__
                field_rows += 1
                ws_af.append(
                    [
                        module_th,
                        m.__name__,
                        m._meta.db_table,
                        desc,
                        f.name,
                        ftype,
                        describe_field(f),
                        field_flags(f),
                    ]
                )
    for r in range(2, field_rows + 2):
        for c in range(1, 9):
            cell = ws_af.cell(row=r, column=c)
            cell.border = thin
            cell.alignment = wrap
    if field_rows:
        add_table(ws_af, "AllDataFields", f"A1:H{field_rows + 1}")
    autosize(ws_af, [32, 28, 36, 40, 28, 28, 50, 28])
    ws_af.auto_filter.ref = f"A1:H{field_rows + 1}" if field_rows else "A1:H1"
    ws_af.freeze_panes = "A2"

    # --- Data Flows ---
    ws_fl = wb.create_sheet("Data Flows")
    fl_headers = ["Flow", "Entities", "Module"]
    ws_fl.append(fl_headers)
    style_header(ws_fl, 1, 3)
    flows = [
        ("ขาย", "Quotation → SalesOrder → DeliveryNote → Invoice → Receipt / ETaxDocument", "การขาย"),
        ("ซื้อ", "Purchase → GoodsReceiptNote → Payment", "การซื้อ"),
        ("GL", "เอกสารยืนยัน → Journal + JournalLine (+ Account)", "บันทึกบัญชี"),
        ("สต็อก", "Invoice / Purchase / StockMove → StockBalance", "คลังสินค้า"),
        ("Job Cost", "JobOrder + JobCost / OverheadAllocation*", "ต้นทุนการผลิต"),
        ("กระทบยอดธนาคาร", "BankReconciliation + BankClearedLine + BankReconciliationAdjustment", "การเงิน"),
        ("ค่าเสื่อม", "FixedAsset → DepreciationRun + DepreciationRunLine", "สินทรัพย์ถาวร"),
        ("สิทธิ์", "Package / UserFeaturePermission", "แพลตฟอร์ม"),
    ]
    for row in flows:
        ws_fl.append(list(row))
    for r in range(2, len(flows) + 2):
        for c in range(1, 4):
            cell = ws_fl.cell(row=r, column=c)
            cell.border = thin
            cell.alignment = wrap
    add_table(ws_fl, "DataFlows", f"A1:C{len(flows) + 1}")
    autosize(ws_fl, [18, 75, 20])
    ws_fl.freeze_panes = "A2"

    # --- Per-module sheets ---
    SHEET_NAME = {
        "platform": "01 Platform",
        "settings": "02 Settings",
        "master": "03 Master",
        "inventory": "04 Inventory",
        "gl": "05 GL",
        "sales": "06 Sales",
        "purchase": "07 Purchase",
        "tax": "08 Finance Tax",
        "ecommerce": "09 Ecommerce",
        "payroll": "10 Payroll",
        "job": "11 Job Costing",
        "security": "12 Security PDPA",
        "other": "13 Other",
    }
    mod_headers = [
        "Entity",
        "DB Table",
        "Entity Description",
        "Data Name (Field)",
        "Type",
        "Description",
        "Constraints / Notes",
    ]
    for key in MODULE_ORDER:
        items = groups.get(key) or []
        if not items:
            continue
        ws = wb.create_sheet(SHEET_NAME.get(key, key)[:31])
        ws.append(mod_headers)
        style_header(ws, 1, len(mod_headers))
        rows = 0
        for m, module_th, desc in items:
            for f in concrete_fields(m):
                try:
                    ftype = field_type_label(f)
                except Exception:
                    ftype = type(f).__name__
                rows += 1
                ws.append(
                    [
                        m.__name__,
                        m._meta.db_table,
                        desc,
                        f.name,
                        ftype,
                        describe_field(f),
                        field_flags(f),
                    ]
                )
        for r in range(2, rows + 2):
            for c in range(1, 8):
                cell = ws.cell(row=r, column=c)
                cell.border = thin
                cell.alignment = wrap
        if rows:
            add_table(ws, f"Mod_{key}", f"A1:G{rows + 1}")
        autosize(ws, [26, 36, 40, 28, 28, 50, 28])
        ws.auto_filter.ref = f"A1:G{rows + 1}" if rows else "A1:G1"
        ws.freeze_panes = "A2"

    out = ROOT / "DATA_DICTIONARY.xlsx"
    wb.save(out)
    return out


if __name__ == "__main__":
    main()
