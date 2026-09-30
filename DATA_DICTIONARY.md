# Biz-Flow — Data Dictionary

พจนานุกรมข้อมูล (Data Dictionary) ของแอป **Biz-Flow Accounting** — สรุป entity / ฟิลด์ที่เก็บในฐานข้อมูล tenant

| รายการ | รายละเอียด |
|--------|------------|
| ผลิตภัณฑ์ | Biz-Flow Accounting / Ecommerce |
| แหล่งข้อมูล | `accounting/models.py` (Django ORM) |
| จำนวน Entity | 100 |
| อัปเดตเอกสาร | ก.ย. 2026 |

> คอลัมน์ **Module** หมายถึงโมดูลฟังก์ชันในแอป (ไม่ใช่ชื่อ Django app)
> ข้อมูลแต่ละ tenant แยกตาม `Tenant` / การเชื่อมต่อฐานข้อมูลขององค์กร

## สารบัญ

- [0. เอกสารและ Data Flow หลัก](#0-เอกสารและ-data-flow-หลัก)
- [1. ภาพรวม Entity ทั้งหมด](#1-ภาพรวม-entity-ทั้งหมด)
- [1. แพลตฟอร์ม / Multi-tenant / SaaS](#1-แพลตฟอร์ม-multi-tenant-saas)
- [2. ตั้งค่าบริษัท ผู้ใช้ ปีงบประมาณ สกุลเงิน](#2-ตั้งค่าบริษัท-ผู้ใช้-ปีงบประมาณ-สกุลเงิน)
- [3. มาสเตอร์ข้อมูล — ลูกค้า ผู้ขาย สินค้า](#3-มาสเตอร์ข้อมูล-ลูกค้า-ผู้ขาย-สินค้า)
- [4. คลังสินค้าและสต็อก](#4-คลังสินค้าและสต็อก)
- [5. บันทึกบัญชี (GL) และผังบัญชี](#5-บันทึกบัญชี-gl-และผังบัญชี)
- [6. การขาย (Quotation → SO → DN → Invoice → Receipt / e-Tax)](#6-การขาย-quotation-so-dn-invoice-receipt-e-tax)
- [7. การซื้อ (PO/ซื้อ → GRN → Payment)](#7-การซื้อ-poซื้อ-grn-payment)
- [8. การเงิน ภาษี สินทรัพย์ เงินสดย่อย กระทบยอดธนาคาร](#8-การเงิน-ภาษี-สินทรัพย์-เงินสดย่อย-กระทบยอดธนาคาร)
- [9. Ecommerce / E-Shop](#9-ecommerce-e-shop)
- [10. เงินเดือนและพนักงาน](#10-เงินเดือนและพนักงาน)
- [11. ต้นทุนการผลิต (Job Costing)](#11-ต้นทุนการผลิต-job-costing)
- [12. ความปลอดภัย Audit และ PDPA](#12-ความปลอดภัย-audit-และ-pdpa)

## 0. เอกสารและ Data Flow หลัก

| Flow | Entities ที่เกี่ยวข้อง | Module |
|------|------------------------|--------|
| ขาย | `Quotation` → `SalesOrder` → `DeliveryNote` → `Invoice` → `Receipt` / `ETaxDocument` | การขาย |
| ซื้อ | `Purchase` → `GoodsReceiptNote` → `Payment` | การซื้อ |
| GL | เอกสารยืนยัน → `Journal` + `JournalLine` (+ `Account`) | บันทึกบัญชี |
| สต็อก | `Invoice` / `Purchase` / `StockMove` → `StockBalance` | คลังสินค้า |
| Job Cost | `JobOrder` + `JobCost` / `OverheadAllocation*` | ต้นทุนการผลิต |
| กระทบยอดธนาคาร | `BankReconciliation` + `BankClearedLine` + `BankReconciliationAdjustment` | การเงิน |
| ค่าเสื่อม | `FixedAsset` → `DepreciationRun` + `DepreciationRunLine` | สินทรัพย์ถาวร |
| สิทธิ์ | `Package` / `UserFeaturePermission` ควบคุมการเข้าถึงโมดูล | แพลตฟอร์ม |

## 1. ภาพรวม Entity ทั้งหมด

| Entity (Model) | Table | Description | Module |
|----------------|-------|-------------|--------|
| `AppVersion` | `accounting_appversion` | เวอร์ชันแอปที่เผยแพร่ | แพลตฟอร์ม / ระบบ |
| `AppSetting` | `accounting_appsetting` | การตั้งค่าระดับระบบ (global) | แพลตฟอร์ม / ระบบ |
| `QuickTutorial` | `accounting_quicktutorial` | ขั้นตอนสอนใช้งานแบบย่อ | แพลตฟอร์ม / คู่มือ |
| `AIChatSetting` | `accounting_aichatsetting` | ตั้งค่า AI Chat / Assistant | แพลตฟอร์ม / AI |
| `AIChatQAEntry` | `accounting_aichatqaentry` | คลังคำถาม–คำตอบสำหรับ AI | แพลตฟอร์ม / AI |
| `Tenant` | `accounting_tenant` | บริษัท (tenant) ในระบบ SaaS — แยกข้อมูลต่อองค์กร | แพลตฟอร์ม / Multi-tenant |
| `Package` | `accounting_package` | แพ็กเกจฟีเจอร์และราคาที่ขายให้ลูกค้า | แพลตฟอร์ม / แพ็กเกจ |
| `PackageApplicant` | `accounting_packageapplicant` | ใบสมัครใช้แพ็กเกจ / trial | แพลตฟอร์ม / สมัครใช้งาน |
| `PackageApplicantEvent` | `accounting_packageapplicantevent` | ประวัติเหตุการณ์ของใบสมัคร | แพลตฟอร์ม / สมัครใช้งาน |
| `PackagePayment` | `accounting_packagepayment` | การชำระเงินค่าแพ็กเกจ | แพลตฟอร์ม / ชำระแพ็กเกจ |
| `ContactMessage` | `accounting_contactmessage` | ข้อความสอบถามจากหน้าเว็บ | แพลตฟอร์ม / ติดต่อ |
| `UserProfile` | `accounting_userprofile` | โปรไฟล์ผู้ใช้ผูกกับ tenant และบทบาท | ตั้งค่า / ผู้ใช้และสิทธิ์ |
| `UserTwoFactor` | `accounting_usertwofactor` | การยืนยันตัวตนสองชั้น (2FA) | ตั้งค่า / ความปลอดภัยผู้ใช้ |
| `UserFeaturePermission` | `accounting_userfeaturepermission` | สิทธิ์ CRUD ต่อฟีเจอร์ของผู้ใช้ | ตั้งค่า / ผู้ใช้และสิทธิ์ |
| `FiscalYear` | `accounting_fiscalyear` | ปีงบประมาณของบริษัท | ตั้งค่า / ปีงบประมาณ |
| `FiscalMonthClose` | `accounting_fiscalmonthclose` | การปิดเดือนบัญชี (ล็อกงวด) | ตั้งค่า / ปีงบประมาณ |
| `Currency` | `accounting_currency` | สกุลเงินที่ระบบรองรับ | ตั้งค่า / สกุลเงิน |
| `ExchangeRate` | `accounting_exchangerate` | อัตราแลกเปลี่ยน ณ วันที่ | ตั้งค่า / สกุลเงิน |
| `CompanySetting` | `accounting_companysetting` | ตั้งค่าบริษัท โลโก้ VAT SMTP รูปแบบเอกสาร ฯลฯ | ตั้งค่า / บริษัท |
| `Customer` | `accounting_customer` | ข้อมูลลูกค้า / ลูกหนี้ | ลูกค้าและสินค้า |
| `Supplier` | `accounting_supplier` | ข้อมูลผู้ขาย / เจ้าหนี้ | ลูกค้าและสินค้า |
| `Product` | `accounting_product` | สินค้าหรือบริการ | ลูกค้าและสินค้า |
| `ProductUnit` | `accounting_productunit` | หน่วยนับสินค้า/บริการ | ลูกค้าและสินค้า / หน่วย |
| `Warehouse` | `accounting_warehouse` | คลังสินค้า / location | ลูกค้าและสินค้า / คลัง |
| `StockBalance` | `accounting_stockbalance` | ยอดคงเหลือสินค้าต่อคลัง | ลูกค้าและสินค้า / สต็อก |
| `StockMove` | `accounting_stockmove` | รายการเคลื่อนไหวสต็อก | ลูกค้าและสินค้า / สต็อก |
| `Account` | `accounting_account` | บัญชีในผังบัญชี (Chart of Accounts) | บันทึกบัญชี / ผังบัญชี |
| `FinancialStatementMapping` | `accounting_financialstatementmapping` | การจับคู่บัญชีเข้าแถวงบการเงิน | บันทึกบัญชี / งบการเงิน |
| `Journal` | `accounting_journal` | หัวเอกสารสมุดรายวัน (JV) | บันทึกบัญชี / สมุดรายวัน |
| `JournalLine` | `accounting_journalline` | บรรทัดเดบิต/เครดิตของสมุดรายวัน | บันทึกบัญชี / สมุดรายวัน |
| `JournalAttachment` | `accounting_journalattachment` | ไฟล์แนบสมุดรายวัน | บันทึกบัญชี / สมุดรายวัน |
| `Invoice` | `accounting_invoice` | ใบแจ้งหนี้ / ใบกำกับภาษีขาย | การขาย / ใบแจ้งหนี้ |
| `InvoiceItem` | `accounting_invoiceitem` | รายการในใบแจ้งหนี้ | การขาย / ใบแจ้งหนี้ |
| `Receipt` | `accounting_receipt` | ใบเสร็จรับเงิน | การขาย / ใบเสร็จ |
| `ReceiptAllocation` | `accounting_receiptallocation` | การจัดสรรใบเสร็จเข้าใบแจ้งหนี้ | การขาย / ใบเสร็จ |
| `ETaxDocument` | `accounting_etaxdocument` | เอกสาร e-Tax Invoice / e-Receipt (ลงนามดิจิทัล) | การขาย / e-Tax |
| `CombinedBillingNote` | `accounting_combinedbillingnote` | ใบวางบิลรวม | การขาย / ใบวางบิล |
| `CombinedBillingNoteLine` | `accounting_combinedbillingnoteline` | บรรทัดใบวางบิลรวม | การขาย / ใบวางบิล |
| `SalesContract` | `accounting_salescontract` | สัญญาขายผ่อนชำระ | การขาย / สัญญาผ่อนชำระ |
| `InstallmentLine` | `accounting_installmentline` | งวดผ่อนชำระ | การขาย / สัญญาผ่อนชำระ |
| `CreditDebitNote` | `accounting_creditdebitnote` | ใบลดหนี้ / ใบเพิ่มหนี้ | การขาย / ใบลดหนี้-เพิ่มหนี้ |
| `CreditDebitNoteItem` | `accounting_creditdebitnoteitem` | รายการในใบลดหนี้/เพิ่มหนี้ | การขาย / ใบลดหนี้-เพิ่มหนี้ |
| `CustomerDeposit` | `accounting_customerdeposit` | เงินมัดจำรับจากลูกค้า | การขาย / เงินมัดจำลูกค้า |
| `CustomerDepositApplication` | `accounting_customerdepositapplication` | การใช้มัดจำหักกับเอกสารขาย | การขาย / เงินมัดจำลูกค้า |
| `Quotation` | `accounting_quotation` | ใบเสนอราคา | การขาย / ใบเสนอราคา |
| `QuotationItem` | `accounting_quotationitem` | รายการในใบเสนอราคา | การขาย / ใบเสนอราคา |
| `SalesOrder` | `accounting_salesorder` | ใบสั่งขาย (SO) | การขาย / ใบสั่งขาย |
| `SalesOrderItem` | `accounting_salesorderitem` | รายการในใบสั่งขาย | การขาย / ใบสั่งขาย |
| `DeliveryNote` | `accounting_deliverynote` | ใบส่งของ / Delivery Note (DN) | การขาย / ใบส่งของ |
| `DeliveryNoteItem` | `accounting_deliverynoteitem` | รายการในใบส่งของ | การขาย / ใบส่งของ |
| `Purchase` | `accounting_purchase` | ใบซื้อ / ใบแจ้งหนี้ซื้อ | การซื้อ / ใบซื้อ |
| `PurchaseItem` | `accounting_purchaseitem` | รายการในใบซื้อ | การซื้อ / ใบซื้อ |
| `Payment` | `accounting_payment` | การจ่ายชำระให้ผู้ขาย | การซื้อ / ชำระเจ้าหนี้ |
| `VendorDeposit` | `accounting_vendordeposit` | เงินมัดจำจ่ายให้ผู้ขาย | การซื้อ / เงินมัดจำผู้ขาย |
| `VendorDepositApplication` | `accounting_vendordepositapplication` | การใช้มัดจำหักกับใบซื้อ | การซื้อ / เงินมัดจำผู้ขาย |
| `GoodsReceiptNote` | `accounting_goodsreceiptnote` | ใบรับสินค้า (GRN) | การซื้อ / ใบรับสินค้า |
| `GoodsReceiptItem` | `accounting_goodsreceiptitem` | รายการในใบรับสินค้า | การซื้อ / ใบรับสินค้า |
| `TaxMonthClose` | `accounting_taxmonthclose` | การปิดงวดภาษีรายเดือน | การเงินและภาษี |
| `Budget` | `accounting_budget` | งบประมาณรายบัญชี/งวด | การเงินและภาษี / งบประมาณ |
| `ElectricityBill` | `accounting_electricitybill` | บิลค่าไฟฟ้า | การเงินและภาษี / ค่าไฟฟ้า |
| `FixedAsset` | `accounting_fixedasset` | ทะเบียนสินทรัพย์ถาวร | การเงินและภาษี / สินทรัพย์ถาวร |
| `DepreciationRun` | `accounting_depreciationrun` | รอบคำนวณค่าเสื่อมราคา | การเงินและภาษี / ค่าเสื่อม |
| `DepreciationRunLine` | `accounting_depreciationrunline` | รายการค่าเสื่อมต่อสินทรัพย์ในรอบ | การเงินและภาษี / ค่าเสื่อม |
| `WithholdingTaxCertificate` | `accounting_withholdingtaxcertificate` | หนังสือรับรองหัก ณ ที่จ่าย | การเงินและภาษี / หัก ณ ที่จ่าย |
| `PettyCashFund` | `accounting_pettycashfund` | กองทุนเงินสดย่อย | การเงินและภาษี / เงินสดย่อย |
| `PettyCashVoucher` | `accounting_pettycashvoucher` | ใบเบิกเงินสดย่อย | การเงินและภาษี / เงินสดย่อย |
| `PettyCashVoucherAttachment` | `accounting_pettycashvoucherattachment` | ไฟล์แนบใบเบิกเงินสดย่อย | การเงินและภาษี / เงินสดย่อย |
| `PettyCashReplenishment` | `accounting_pettycashreplenishment` | การเติมเงินสดย่อย | การเงินและภาษี / เงินสดย่อย |
| `PettyCashCount` | `accounting_pettycashcount` | การนับเงินสดย่อย | การเงินและภาษี / เงินสดย่อย |
| `PaymentVoucher` | `accounting_paymentvoucher` | ใบสำคัญจ่าย (PV) | การเงินและภาษี / ใบสำคัญจ่าย |
| `PaymentVoucherAttachment` | `accounting_paymentvoucherattachment` | ไฟล์แนบใบสำคัญจ่าย | การเงินและภาษี / ใบสำคัญจ่าย |
| `PaymentVoucherPayment` | `accounting_paymentvoucherpayment` | รายการชำระของใบสำคัญจ่าย | การเงินและภาษี / ใบสำคัญจ่าย |
| `ReceiptVoucher` | `accounting_receiptvoucher` | ใบสำคัญรับ (RV) | การเงินและภาษี / ใบสำคัญรับ |
| `ReceiptVoucherAttachment` | `accounting_receiptvoucherattachment` | ไฟล์แนบใบสำคัญรับ | การเงินและภาษี / ใบสำคัญรับ |
| `ReceiptVoucherCollection` | `accounting_receiptvouchercollection` | รายการรับเงินของใบสำคัญรับ | การเงินและภาษี / ใบสำคัญรับ |
| `AiOcrSavedDocument` | `accounting_aiocrsaveddocument` | เอกสารที่บันทึกจาก AI-OCR | การเงินและภาษี / AI-OCR |
| `BankReconciliation` | `accounting_bankreconciliation` | หัวเอกสารกระทบยอดเงินฝากธนาคาร | การเงินและภาษี / กระทบยอดธนาคาร |
| `BankClearedLine` | `accounting_bankclearedline` | รายการที่ clear แล้วในงบธนาคาร | การเงินและภาษี / กระทบยอดธนาคาร |
| `BankReconciliationAdjustment` | `accounting_bankreconciliationadjustment` | รายการปรับปรุงกระทบยอด | การเงินและภาษี / กระทบยอดธนาคาร |
| `EcommerceProductCategory` | `accounting_ecommerceproductcategory` | หมวดสินค้าหน้าร้านออนไลน์ | Ecommerce / หมวดสินค้า |
| `ProductImage` | `accounting_productimage` | รูปภาพสินค้าสำหรับ E-Shop | Ecommerce / สินค้า |
| `OnlineOrder` | `accounting_onlineorder` | คำสั่งซื้อออนไลน์ | Ecommerce / คำสั่งซื้อ |
| `OnlineOrderItem` | `accounting_onlineorderitem` | รายการในคำสั่งซื้อออนไลน์ | Ecommerce / คำสั่งซื้อ |
| `EcommerceSetting` | `accounting_ecommercesetting` | ตั้งค่าหน้าร้านออนไลน์ | Ecommerce / ตั้งค่าร้าน |
| `EcommerceContactMessage` | `accounting_ecommercecontactmessage` | ข้อความติดต่อจากหน้าร้านออนไลน์ | Ecommerce / E-Shop |
| `Employee` | `accounting_employee` | ข้อมูลพนักงาน | เงินเดือน / พนักงาน |
| `PayrollPeriod` | `accounting_payrollperiod` | งวดเงินเดือน | เงินเดือน / งวด |
| `PayrollRecord` | `accounting_payrollrecord` | รายการเงินเดือนต่อพนักงานต่องวด | เงินเดือน / รายการ |
| `PayrollPayment` | `accounting_payrollpayment` | การจ่ายเงินเดือน | เงินเดือน / จ่ายเงินเดือน |
| `JobOrder` | `accounting_joborder` | ใบสั่งงาน / โครงการผลิต | ต้นทุนการผลิต / Job Order |
| `JobOrderEmployee` | `accounting_joborderemployee` | พนักงานที่ผูกกับใบสั่งงาน | ต้นทุนการผลิต / Job Order |
| `JobCost` | `accounting_jobcost` | รายการต้นทุนของใบสั่งงาน | ต้นทุนการผลิต / ต้นทุน |
| `OverheadPool` | `accounting_overheadpool` | กลุ่มค่าโสหุ้ย | ต้นทุนการผลิต / Overhead |
| `OverheadPoolAccount` | `accounting_overheadpoolaccount` | บัญชีที่รวมในกลุ่มค่าโสหุ้ย | ต้นทุนการผลิต / Overhead |
| `OverheadAllocationRun` | `accounting_overheadallocationrun` | รอบปันส่วนค่าโสหุ้ย | ต้นทุนการผลิต / Overhead |
| `OverheadAllocationLine` | `accounting_overheadallocationline` | ผลการปันส่วนค่าโสหุ้ยต่อ job | ต้นทุนการผลิต / Overhead |
| `TenantActivityLog` | `accounting_tenantactivitylog` | บันทึกกิจกรรมของผู้ใช้ใน tenant | ความปลอดภัย / Audit |
| `TaxAuditTrail` | `accounting_taxaudittrail` | Audit trail สำหรับเอกสารภาษี | ความปลอดภัย / Audit |
| `ConsentRecord` | `accounting_consentrecord` | บันทึกความยินยอม PDPA | ความปลอดภัย / PDPA |
| `SecurityIncident` | `accounting_securityincident` | เหตุการณ์ด้านความปลอดภัย (นาฬิกา 72 ชม.) | ความปลอดภัย / PDPA |

## 1. แพลตฟอร์ม / Multi-tenant / SaaS

### `AppVersion`

- **Description:** เวอร์ชันแอปที่เผยแพร่
- **DB table:** `accounting_appversion`
- **Module:** แพลตฟอร์ม / ระบบ
- **Verbose name:** app version

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `version` | CharField (len=50) | version | unique |
| `release_date` | DateField | release date |  |
| `notes` | TextField | หมายเหตุ | blank |
| `is_current` | BooleanField | is current |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `AppSetting`

- **Description:** การตั้งค่าระดับระบบ (global)
- **DB table:** `accounting_appsetting`
- **Module:** แพลตฟอร์ม / ระบบ
- **Verbose name:** App Setting

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `app_title` | CharField (len=255) | ชื่อแอป (ไทย) |  |
| `app_title_en` | CharField (len=255) | App Title (English) | blank |
| `app_subtitle` | CharField (len=255) | คำอธิบายแอป (ไทย) |  |
| `app_subtitle_en` | CharField (len=255) | App Subtitle (English) | blank |
| `notify_email` | CharField (len=254) | ส่งอีเมลถึงที่อยู่นี้เมื่อมีผู้สมัครใหม่ (นอกเหนือจากอีเมล Superuser) | blank |
| `smtp_host` | CharField (len=255) | ใช้ส่งอีเมลแจ้งแอดมินเมื่อมีผู้สมัคร / ติดต่อเรา | blank |
| `smtp_port` | PositiveIntegerField | SMTP Port (ระบบ) |  |
| `smtp_use_tls` | BooleanField | ใช้ TLS |  |
| `smtp_use_ssl` | BooleanField | ใช้ SSL |  |
| `smtp_username` | CharField (len=255) | SMTP Username / Email (ระบบ) | blank |
| `smtp_password` | CharField (len=512) | SMTP App Password (ระบบ) | blank |
| `smtp_from_email` | CharField (len=254) | ถ้าว่าง จะใช้ SMTP Username | blank |
| `billing_company_name` | CharField (len=255) | ชื่อบริษัท (ใบแจ้งชำระ) | blank |
| `billing_address` | TextField | ที่อยู่ (ใบแจ้งชำระ) | blank |
| `billing_tax_id` | CharField (len=50) | เลขประจำตัวผู้เสียภาษีอากร | blank |
| `promptpay_id` | CharField (len=32) | เบอร์โทร (0xxxxxxxxx) หรือเลขประจำตัวผู้เสียภาษี 13 หลัก | blank |
| `promptpay_account_name` | CharField (len=255) | ชื่อบัญชี PromptPay | blank |
| `package_payment_qr_mode` | CharField (len=20) | PromptPay และโอนเข้าบัญชีธนาคาร ใช้ QR PromptPay จากเบอร์โทรที่ตั้งค่า | choices: promptpay, bank_transfer |
| `billing_bank_name` | CharField (len=100) | ธนาคาร (รับชำระแพ็กเกจ) | blank |
| `billing_bank_branch` | CharField (len=100) | สาขาธนาคาร | blank |
| `billing_bank_account_no` | CharField (len=30) | เลขที่บัญชีธนาคาร | blank |
| `billing_bank_account_name` | CharField (len=255) | ชื่อบัญชีธนาคาร | blank |
| `billing_tenant` | FK → Tenant | Tenant ของบริษัทผู้ให้บริการ — ใช้บันทึกลูกค้าและออกใบกำกับภาษีจากการชำระแพ็กเกจ | null, blank, indexed |
| `package_quotation_tenant` | FK → Tenant | ใบเสนอราคาจากหน้าต่ออายุ/ชำระแพ็กเกจจะถูกบันทึกใน Tenant นี้ — ว่าง = ใช้ Tenant ออกใบกำกับ | null, blank, indexed |
| `contact_phone` | CharField (len=50) | เบอร์โทรติดต่อ | blank |
| `contact_email` | CharField (len=254) | ถ้าว่าง จะใช้ค่าอีเมลแจ้งเตือน (notify_email) แทน | blank |
| `contact_website` | CharField (len=255) | เว็บไซต์ | blank |
| `contact_line` | CharField (len=100) | LINE ID | blank |
| `contact_facebook` | CharField (len=255) | ลิงก์เพจ Facebook สำหรับแสดงบนหน้า Home | blank |
| `contact_hours` | CharField (len=255) | เช่น จันทร์–ศุกร์ 09:00–18:00 น. | blank |
| `rd_software_notice` | TextField | แสดงที่หน้าแรกและแถบด้านบนของระบบเมื่อเปิด Show | blank |
| `show_rd_software_notice` | BooleanField | Show = แสดงข้อความรับรองบนหน้าจอ, No Show = ไม่แสดง |  |
| `privacy_document` | FileField (len=100) | PDF / Word / ข้อความ — ผู้ใช้ดาวน์โหลดได้จากหน้า Privacy | null, blank |
| `privacy_document_version` | CharField (len=20) | ว่าง = ใช้เวอร์ชันเริ่มต้นของระบบ | blank |
| `terms_document` | FileField (len=100) | PDF / Word / ข้อความ — ผู้ใช้ดาวน์โหลดได้จากหน้า Terms | null, blank |
| `terms_document_version` | CharField (len=20) | ว่าง = ใช้เวอร์ชันเริ่มต้นของระบบ | blank |
| `security_alert_emails` | TextField | คั่นด้วยจุลภาคหรือขึ้นบรรทัดใหม่ — แจ้งทันทีเมื่อตรวจพบความผิดปกติ | blank |
| `security_telegram_bot_token` | CharField (len=512) | จาก @BotFather เช่น 123456:ABC... | blank |
| `security_telegram_chat_id` | CharField (len=64) | Chat ID ของกลุ่มหรือผู้รับ (เช่น -100xxxx หรือ user id) | blank |
| `security_slack_webhook_url` | CharField (len=500) | Slack Incoming Webhook URL | blank |
| `security_webhook_url` | CharField (len=500) | POST JSON เมื่อมีเหตุ — สำหรับ SOAR / custom IR | blank |
| `security_pii_export_threshold` | PositiveIntegerField | เกินจำนวนนี้ภายในหน้าต่างเวลา → alert ทันที |  |
| `security_pii_export_window_minutes` | PositiveIntegerField | หน้าต่างเวลา export PII (นาที) |  |
| `security_unusual_login_enabled` | BooleanField | แจ้งเตือน login จาก IP ใหม่ |  |
| `security_privilege_alert_enabled` | BooleanField | แจ้งเตือนเมื่อยกระดับสิทธิ์ |  |
| `trial_promo_enabled` | BooleanField | เมื่อเปิด ผู้สมัครกรอกรหัสที่ตรงจะได้ระยะทดลองตามจำนวนเดือนที่กำหนด |  |
| `trial_promo_code` | CharField (len=50) | ไม่สนใจตัวพิมพ์เล็ก-ใหญ่ · ว่าง = ยังไม่พร้อมใช้งานแม้เปิดสวิตช์ | blank |
| `trial_promo_months` | PositiveIntegerField | 1 เดือน ≈ 30 วัน · ค่าเริ่มต้น 6 เดือน |  |
| `ai_ocr_webhook_url` | CharField (len=500) | n8n webhook สำหรับอ่านใบเสร็จ/ใบกำกับ → แนะนำการลงบัญชี (HTTPS เท่านั้น) | blank |
| `ai_chat_webhook_url` | CharField (len=500) | n8n webhook สำหรับ AI Accounting Advisor (HTTPS) — แยกจาก AI-OCR | blank |
| `ai_chat_coa_ingest_webhook_url` | CharField (len=500) | n8n webhook อัปโหลดผังบัญชีเข้า Qdrant (HTTPS) — แยกจาก AI Chat | blank |
| `ai_chat_timeout_seconds` | PositiveIntegerField | เวลารอ n8n ตอบกลับ (30–300 วินาที) |  |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `QuickTutorial`

- **Description:** ขั้นตอนสอนใช้งานแบบย่อ
- **DB table:** `accounting_quicktutorial`
- **Module:** แพลตฟอร์ม / คู่มือ
- **Verbose name:** quick tutorial

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `title` | CharField (len=255) | title |  |
| `content` | TextField | content |  |
| `sort_order` | PositiveIntegerField | sort order |  |
| `is_active` | BooleanField | สถานะใช้งาน |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `AIChatSetting`

- **Description:** ตั้งค่า AI Chat / Assistant
- **DB table:** `accounting_aichatsetting`
- **Module:** แพลตฟอร์ม / AI
- **Verbose name:** ai chat setting

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `name` | CharField (len=100) | ชื่อ |  |
| `webhook_url` | CharField (len=500) | Chat webhook URL | blank |
| `ingest_webhook_url` | CharField (len=500) | n8n webhook สำหรับอัปโหลดผังบัญชีเข้า Qdrant (เช่น .../webhook/accounting-coa-ingest) | blank |
| `is_enabled` | BooleanField | is enabled |  |
| `timeout_seconds` | PositiveIntegerField | timeout seconds |  |
| `system_prompt` | TextField | system prompt | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `AIChatQAEntry`

- **Description:** คลังคำถาม–คำตอบสำหรับ AI
- **DB table:** `accounting_aichatqaentry`
- **Module:** แพลตฟอร์ม / AI
- **Verbose name:** AI Chat Q&A Library

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `created_by` | FK → User | ผู้บันทึก | null, blank, indexed |
| `title` | CharField (len=200) | หัวข้อ |  |
| `question` | TextField | คำถาม |  |
| `answer` | TextField | คำตอบ |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `Tenant`

- **Description:** บริษัท (tenant) ในระบบ SaaS — แยกข้อมูลต่อองค์กร
- **DB table:** `accounting_tenant`
- **Module:** แพลตฟอร์ม / Multi-tenant
- **Verbose name:** Tenant (ลูกค้า)

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `slug` | CharField (len=50) | URL Slug | unique |
| `name` | CharField (len=255) | ชื่อบริษัท/องค์กร |  |
| `is_active` | BooleanField | ใช้งาน |  |
| `package` | FK → Package | แพ็กเกจ | null, blank, indexed |
| `package_started_at` | DateTimeField | เริ่มแพ็กเกจ | null, blank |
| `trial_ends_at` | DateTimeField | สิ้นสุดทดลองใช้ | null, blank |
| `expiry_warn_14d_sent_for` | DateField | ส่งแจ้งเตือน 14 วันแล้วสำหรับวันหมดอายุ | null, blank |
| `expiry_warn_60d_sent_for` | DateField | ส่งแจ้งเตือน 60 วันแล้วสำหรับวันหมดอายุ | null, blank |
| `lock_warn_sent_for` | DateField | ส่งแจ้งเตือนล็อกแล้วสำหรับวันหมดอายุ | null, blank |
| `has_used_starter` | BooleanField | Tenant ใช้แพ็กเกจ Starter ได้เพียงครั้งเดียว |  |
| `signup_note` | TextField | หมายเหตุตอนสมัคร | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `Package`

- **Description:** แพ็กเกจฟีเจอร์และราคาที่ขายให้ลูกค้า
- **DB table:** `accounting_package`
- **Module:** แพลตฟอร์ม / แพ็กเกจ
- **Verbose name:** แพ็กเกจ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `code` | CharField (len=30) | เช่น starter, business, enterprise หรือรหัสใหม่ที่กำหนดเอง (a-z, 0-9, _, -) | unique |
| `name` | CharField (len=100) | ชื่อแพ็กเกจ |  |
| `tagline` | CharField (len=255) | คำโปรย | blank |
| `description` | TextField | รายละเอียด | blank |
| `price_label` | CharField (len=100) | ป้ายราคา | blank |
| `price_note` | CharField (len=255) | หมายเหตุราคา | blank |
| `price_amount` | DecimalField (12,2) | ยอดเงินสำหรับ PromptPay QR เมื่ออัปเกรด/ต่ออายุ |  |
| `max_users` | PositiveIntegerField | Starter 3 / Business 10 / Enterprise 20 (หรือกำหนดเอง) |  |
| `trial_days` | PositiveIntegerField | ทดลองใช้ (วัน) |  |
| `subscription_days` | PositiveIntegerField | เมื่ออนุมัติการชำระ ระบบต่ออายุตามจำนวนวันนี้ (Starter ใช้ค่าทดลองใช้ถ้าไม่ระบุ) |  |
| `is_featured` | BooleanField | แนะนำ |  |
| `is_active` | BooleanField | แสดงบนหน้าเว็บ |  |
| `sort_order` | PositiveIntegerField | ลำดับ |  |
| `highlight_features` | JSONField | จุดเด่นหน้าเว็บ | blank |
| `overwrite_public_highlights` | BooleanField | ถ้าเปิด ใช้ข้อความที่กรอกเองบนหน้าแรก/อัปเกรด แทนรายการจากช่องติ๊กฟีเจอร์ |  |
| `feature_keys` | JSONField | ฟีเจอร์ในแพ็กเกจ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `PackageApplicant`

- **Description:** ใบสมัครใช้แพ็กเกจ / trial
- **DB table:** `accounting_packageapplicant`
- **Module:** แพลตฟอร์ม / สมัครใช้งาน
- **Verbose name:** ผู้สมัครใช้งาน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | OneToOne → Tenant | บริษัท (tenant) เจ้าของข้อมูล | unique, null, blank, indexed |
| `user` | FK → User | ผู้ใช้ระบบ | null, blank, indexed |
| `package` | FK → Package | package | null, blank, indexed |
| `status` | CharField (len=30) | สถานะเอกสารหรือรายการ | indexed, choices: pending_approval, active_trial, active_paid, expiring_soon, expired, locked, rejected, inactive |
| `company_name` | CharField (len=255) | company name | blank |
| `address` | TextField | ที่อยู่ | blank |
| `tax_id` | CharField (len=50) | เลขประจำตัวผู้เสียภาษี | blank |
| `first_name` | CharField (len=150) | first name | blank |
| `last_name` | CharField (len=150) | last name | blank |
| `email` | CharField (len=254) | อีเมล | blank |
| `phone` | CharField (len=40) | โทรศัพท์ | blank |
| `login_username` | CharField (len=150) | ชื่อผู้ใช้ (ล็อกอิน) | blank |
| `login_password` | CharField (len=128) | รหัสผ่าน (สำเนาสำหรับ Superuser) | blank |
| `note` | TextField | หมายเหตุ | blank |
| `package_name` | CharField (len=100) | package name | blank |
| `package_code` | CharField (len=30) | package code | blank |
| `trial_ends_at` | DateTimeField | trial ends at | null, blank |
| `expiry_date` | DateField | expiry date | null, blank, indexed |
| `approved_at` | DateTimeField | approved at | null, blank |
| `last_renewed_at` | DateTimeField | last renewed at | null, blank |
| `expiry_warn_60d_sent_for` | DateField | ส่งแจ้งเตือน 60 วันแล้วสำหรับวันหมดอายุ | null, blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank, indexed |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `PackageApplicantEvent`

- **Description:** ประวัติเหตุการณ์ของใบสมัคร
- **DB table:** `accounting_packageapplicantevent`
- **Module:** แพลตฟอร์ม / สมัครใช้งาน
- **Verbose name:** ประวัติผู้สมัครใช้งาน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `applicant` | FK → PackageApplicant | applicant | indexed |
| `event_type` | CharField (len=40) | event type | indexed, choices: submitted, approved, rejected, trial_started, renew_requested, payment_submitted, payment_approved, payment_rejected… |
| `title` | CharField (len=255) | title |  |
| `detail` | TextField | detail | blank |
| `package_name` | CharField (len=100) | package name | blank |
| `amount` | DecimalField (12,2) | จำนวนเงิน | null, blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank, indexed |

### `PackagePayment`

- **Description:** การชำระเงินค่าแพ็กเกจ
- **DB table:** `accounting_packagepayment`
- **Module:** แพลตฟอร์ม / ชำระแพ็กเกจ
- **Verbose name:** การชำระแพ็กเกจ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `user` | FK → User | ผู้ใช้ระบบ | null, blank, indexed |
| `package` | FK → Package | package | indexed |
| `amount` | DecimalField (12,2) | จำนวนเงิน |  |
| `list_price` | DecimalField (12,2) | ราคาเต็ม |  |
| `credit_amount` | DecimalField (12,2) | ส่วนลด/เครดิต |  |
| `billing_kind` | CharField (len=20) | ประเภทการคิดเงิน | choices: full, upgrade_diff |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: pending_payment, pending_approval, approved, rejected |
| `slip` | FileField (len=100) | สลิปโอนเงิน | null, blank |
| `note` | CharField (len=500) | หมายเหตุ | blank |
| `admin_note` | CharField (len=500) | admin note | blank |
| `payer_company_name` | CharField (len=255) | ชื่อบริษัทผู้ชำระ | blank |
| `payer_address` | TextField | ที่อยู่ผู้ชำระ | blank |
| `payer_tax_id` | CharField (len=50) | เลขนิติบุคคลผู้ชำระ | blank |
| `payer_contact_name` | CharField (len=255) | ชื่อผู้ติดต่อ | blank |
| `payer_phone` | CharField (len=50) | เบอร์โทรผู้ติดต่อ | blank |
| `payer_email` | CharField (len=254) | อีเมลผู้ติดต่อ | blank |
| `customer` | FK → Customer | ลูกค้า (ระบบออกใบกำกับ) | null, blank, indexed |
| `invoice` | FK → Invoice | ใบกำกับภาษี | null, blank, indexed |
| `quotation` | FK → Quotation | ใบเสนอราคา | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `submitted_at` | DateTimeField | submitted at | null, blank |
| `reviewed_at` | DateTimeField | reviewed at | null, blank |
| `reviewed_by` | FK → User | reviewed by | null, blank, indexed |

### `ContactMessage`

- **Description:** ข้อความสอบถามจากหน้าเว็บ
- **DB table:** `accounting_contactmessage`
- **Module:** แพลตฟอร์ม / ติดต่อ
- **Verbose name:** ข้อความติดต่อเรา

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `name` | CharField (len=120) | ชื่อ |  |
| `email` | CharField (len=254) | อีเมล |  |
| `phone` | CharField (len=40) | โทรศัพท์ | blank |
| `subject` | CharField (len=200) | subject | blank |
| `message` | TextField | message |  |
| `is_read` | BooleanField | is read |  |
| `email_sent` | BooleanField | email sent |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

## 2. ตั้งค่าบริษัท ผู้ใช้ ปีงบประมาณ สกุลเงิน

### `UserProfile`

- **Description:** โปรไฟล์ผู้ใช้ผูกกับ tenant และบทบาท
- **DB table:** `accounting_userprofile`
- **Module:** ตั้งค่า / ผู้ใช้และสิทธิ์
- **Verbose name:** โปรไฟล์ผู้ใช้ Tenant

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `user` | FK → User | ผู้ใช้ระบบ | indexed |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `role` | CharField (len=20) | บทบาท | choices: user, tenant_admin |
| `phone` | CharField (len=30) | เบอร์โทร | blank |
| `google_sub` | CharField (len=64) | Google Subject ID | blank, indexed |
| `applicant_role` | CharField (len=40) | บทบาทในบริษัท (ผู้สมัคร) | blank, choices: owner, inhouse_accountant, employee, accounting_firm, student |
| `onboarding_completed` | BooleanField | กรอกข้อมูลสมัครครบแล้ว |  |
| `login_password` | CharField (len=128) | เก็บเพื่อให้ Superuser ดู/ช่วยเหลือลูกค้าได้ — อัปเดตเมื่อสร้างหรือเปลี่ยนรหัสผ่าน | blank |
| `editor_password` | CharField (len=128) | รหัสสำหรับบันทึก/แก้ไขรายการภาษีและบัญชี แยกจากรหัสเข้าสู่ระบบ ตามประกาศกรมสรรพากรฉบับที่ 89 | blank |

### `UserTwoFactor`

- **Description:** การยืนยันตัวตนสองชั้น (2FA)
- **DB table:** `accounting_usertwofactor`
- **Module:** ตั้งค่า / ความปลอดภัยผู้ใช้
- **Verbose name:** Two-Factor Auth

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `user` | OneToOne → User | ผู้ใช้ระบบ | unique, indexed |
| `secret` | CharField (len=255) | secret | blank |
| `is_enabled` | BooleanField | is enabled |  |
| `confirmed_at` | DateTimeField | confirmed at | null, blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `UserFeaturePermission`

- **Description:** สิทธิ์ CRUD ต่อฟีเจอร์ของผู้ใช้
- **DB table:** `accounting_userfeaturepermission`
- **Module:** ตั้งค่า / ผู้ใช้และสิทธิ์
- **Verbose name:** user feature permission

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `user` | FK → User | ผู้ใช้ระบบ | indexed |
| `feature_key` | CharField (len=50) | feature key |  |
| `can_view` | BooleanField | can view |  |
| `can_create` | BooleanField | can create |  |
| `can_update` | BooleanField | can update |  |
| `can_delete` | BooleanField | can delete |  |

### `FiscalYear`

- **Description:** ปีงบประมาณของบริษัท
- **DB table:** `accounting_fiscalyear`
- **Module:** ตั้งค่า / ปีงบประมาณ
- **Verbose name:** ปีงบประมาณ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `year_label` | CharField (len=20) | ชื่องวด |  |
| `start_date` | DateField | วันเริ่มต้น |  |
| `end_date` | DateField | วันสิ้นสุด |  |
| `is_active` | BooleanField | งวดปัจจุบัน |  |
| `is_closed` | BooleanField | ปิดงวดแล้ว |  |
| `year_end_status` | CharField (len=20) | สถานะปิดบัญชีสิ้นปี | choices: open, pending_approval, posted |
| `closing_journal` | FK → Journal | ใบปิดบัญชีสิ้นปี | null, blank, indexed |
| `opening_journal` | FK → Journal | ใบยกยอดต้นปีถัดไป | null, blank, indexed |
| `next_fiscal_year` | FK → FiscalYear | ปีงบประมาณถัดไป | null, blank, indexed |
| `closed_at` | DateTimeField | วันเวลาปิดบัญชี | null, blank |
| `closed_by` | FK → User | ผู้ปิดบัญชี | null, blank, indexed |
| `approved_at` | DateTimeField | วันเวลาอนุมัติ | null, blank |
| `approved_by` | FK → User | ผู้อนุมัติปิดบัญชี | null, blank, indexed |
| `net_profit_carried` | DecimalField (14,2) | กำไร(ขาดทุน)สุทธิที่ยกเข้ากำไรสะสม |  |

### `FiscalMonthClose`

- **Description:** การปิดเดือนบัญชี (ล็อกงวด)
- **DB table:** `accounting_fiscalmonthclose`
- **Module:** ตั้งค่า / ปีงบประมาณ
- **Verbose name:** ปิดงบเดือน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `fiscal_year` | FK → FiscalYear | ปีงบประมาณ | indexed |
| `year` | PositiveIntegerField | ปี (ค.ศ.) | indexed |
| `month` | PositiveSmallIntegerField | เดือน | indexed |
| `note` | CharField (len=255) | หมายเหตุ | blank |
| `closed_at` | DateTimeField | วันเวลาปิดงบ | blank |
| `closed_by` | FK → User | ผู้ปิดงบ | null, blank, indexed |

### `Currency`

- **Description:** สกุลเงินที่ระบบรองรับ
- **DB table:** `accounting_currency`
- **Module:** ตั้งค่า / สกุลเงิน
- **Verbose name:** สกุลเงิน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `code` | CharField (len=3) | รหัสสกุลเงิน | unique |
| `name` | CharField (len=80) | ชื่อ |  |
| `symbol` | CharField (len=8) | สัญลักษณ์ | blank |
| `is_active` | BooleanField | ใช้งาน |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `ExchangeRate`

- **Description:** อัตราแลกเปลี่ยน ณ วันที่
- **DB table:** `accounting_exchangerate`
- **Module:** ตั้งค่า / สกุลเงิน
- **Verbose name:** อัตราแลกเปลี่ยน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `currency` | FK → Currency | สกุลเงิน | indexed |
| `rate_date` | DateField | วันที่อัตรา |  |
| `rate_to_base` | DecimalField (18,6) | 1 หน่วยสกุลเงินนี้ = กี่หน่วยสกุลเงินหลัก (เช่น 1 USD = 35.50 THB) |  |
| `note` | CharField (len=255) | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `CompanySetting`

- **Description:** ตั้งค่าบริษัท โลโก้ VAT SMTP รูปแบบเอกสาร ฯลฯ
- **DB table:** `accounting_companysetting`
- **Module:** ตั้งค่า / บริษัท
- **Verbose name:** company setting

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | OneToOne → Tenant | บริษัท (tenant) เจ้าของข้อมูล | unique, null, blank, indexed |
| `base_currency` | FK → Currency | บัญชีแยกประเภทและงบการเงินใช้สกุลเงินนี้ — ค่าเริ่มต้น THB | null, blank, indexed |
| `company_name` | CharField (len=255) | company name | blank |
| `company_name_en` | CharField (len=255) | ชื่อบริษัท (English) | blank |
| `address` | TextField | ที่อยู่ | blank |
| `address_en` | TextField | ที่อยู่ (English) | blank |
| `tax_id` | CharField (len=50) | เลขประจำตัวผู้เสียภาษี | blank |
| `branch_code` | CharField (len=5) | ตามกรมสรรพากร: สำนักงานใหญ่ = 00000, สาขา = รหัส 5 หลัก | blank |
| `is_vat_registered` | BooleanField | เปิดเมื่อกิจการจดทะเบียน VAT — ใช้แสดงบนใบกำกับภาษีและรายงานภาษี |  |
| `phone` | CharField (len=50) | โทรศัพท์ | blank |
| `email` | CharField (len=255) | อีเมล | blank |
| `smtp_host` | CharField (len=255) | เช่น smtp.gmail.com | blank |
| `smtp_port` | PositiveIntegerField | Gmail TLS = 587, SSL = 465 |  |
| `smtp_use_tls` | BooleanField | ใช้ TLS |  |
| `smtp_use_ssl` | BooleanField | ใช้ SSL |  |
| `smtp_username` | CharField (len=255) | ปกติเป็นอีเมล Gmail ที่ใช้ส่ง | blank |
| `smtp_password` | CharField (len=512) | App Password จาก Google Account (ไม่ใช่รหัสผ่านปกติ) — เก็บแบบเข้ารหัส | blank |
| `smtp_from_email` | CharField (len=255) | ถ้าว่าง จะใช้ SMTP Username หรือ Email บริษัท | blank |
| `business_type` | CharField (len=40) | ลักษณะธุรกิจ | blank, choices: retail, service, manufacturing, construction, restaurant, ecommerce, professional, tech… |
| `line_id` | CharField (len=100) | line id | blank |
| `logo` | FileField (len=100) | แสดงมุมซ้ายบนของใบเสนอราคา ใบกำกับภาษี ใบเสร็จ และใบส่งของ | null, blank |
| `logo_height` | PositiveSmallIntegerField | ความสูงสูงสุดของโลโก้บนเอกสารพิมพ์ (แนะนำ 40–120) |  |
| `signature_image` | FileField (len=100) | แสดงในช่องลงนามฝั่งบริษัทบนเอกสารพิมพ์ | null, blank |
| `stamp_image` | FileField (len=100) | แสดงข้างลายเซ็นฝั่งบริษัทบนเอกสารพิมพ์ | null, blank |
| `show_signature_on_docs` | BooleanField | เปิด/ปิดการแสดงลายเซ็นอิเล็กทรอนิกส์บนเอกสารพิมพ์ได้แยกจากตรายาง |  |
| `show_stamp_on_docs` | BooleanField | เปิด/ปิดการแสดงตรายางบนเอกสารพิมพ์ได้แยกจากลายเซ็น |  |
| `etax_pkcs12_blob` | TextField | เก็บ .p12/.pfx แบบเข้ารหัส — ใช้ลงนาม PDF/A-3 | blank |
| `etax_pkcs12_password` | CharField (len=512) | รหัสผ่านใบรับรอง e-Tax | blank |
| `etax_cert_subject` | CharField (len=255) | Subject ใบรับรอง e-Tax | blank |
| `etax_cert_not_after` | DateTimeField | วันหมดอายุใบรับรอง e-Tax | null, blank |
| `etax_cert_fingerprint` | CharField (len=64) | ลายนิ้วมือใบรับรอง (SHA-256) | blank |
| `budget_year` | PositiveIntegerField | budget year |  |
| `vat_rate` | DecimalField (5,2) | อัตรา VAT (%) |  |
| `social_security_rate` | DecimalField (5,2) | social security rate |  |
| `social_security_max` | DecimalField (10,2) | social security max |  |
| `delivery_note_color` | CharField (len=7) | delivery note color |  |
| `billing_note_color` | CharField (len=7) | billing note color |  |
| `tax_invoice_color` | CharField (len=7) | tax invoice color |  |
| `receipt_color` | CharField (len=7) | receipt color |  |
| `customer_deposit_color` | CharField (len=7) | customer deposit color |  |
| `payment_voucher_color` | CharField (len=7) | สีใบสำคัญจ่ายเงิน |  |
| `receipt_voucher_color` | CharField (len=7) | สีใบสำคัญรับเงิน |  |
| `vendor_deposit_color` | CharField (len=7) | สีใบจ่ายเงินมัดจำ |  |
| `pos_print_font_color` | CharField (len=7) | เครื่องพิมพ์สลิปมักไม่พิมพ์สีและเทา — แนะนำสีดำ |  |
| `pos_print_font_size` | PositiveSmallIntegerField | ขนาดตัวอักษรหลักของใบกำกับภาษีอย่างย่อเมื่อพิมพ์ม้วน 80 มม. (แนะนำ 12–16) |  |
| `theme_preset` | CharField (len=30) | theme preset | choices: classic, ocean, forest, sunset, dark, custom |
| `sidebar_color` | CharField (len=7) | sidebar color |  |
| `sidebar_text_color` | CharField (len=7) | sidebar text color |  |
| `screen_background_color` | CharField (len=7) | screen background color |  |
| `panel_background_color` | CharField (len=7) | panel background color |  |
| `primary_color` | CharField (len=7) | primary color |  |
| `table_header_color` | CharField (len=7) | table header color |  |
| `accent_color` | CharField (len=7) | accent color |  |
| `ai_advisor_icon` | CharField (len=30) | ai advisor icon | choices: ai, robot, cpu, stars, lightning, magic, nodes, chat… |
| `job_costing_link_gl` | BooleanField | ถ้าเปิด ระบบจะบันทึกรายการบัญชีเมื่อเบิกวัตถุดิบ บันทึกค่าแรง และจัดสรรค่าโสหุ้ย |  |
| `virtual_journal_enabled` | BooleanField | ถ้าเปิด รายการบัญชีจะลงสมุดเสมือนก่อน แล้ว Post ลง GL จริงทีหลัง — ถ้าปิด จะลงสมุดรายวันทั่วไปทันที |  |
| `date_display_format` | CharField (len=20) | ใช้แสดงวันที่ในรายการ ตาราง และรายงานของ Tenant นี้ | choices: dmy_slash, mdy_slash, ymd_dash |
| `quotation_numbering_mode` | CharField (len=10) | เลขที่ใบเสนอราคา | choices: auto, manual |
| `invoice_numbering_mode` | CharField (len=10) | เลขที่ใบกำกับภาษี | choices: auto, manual |
| `receipt_numbering_mode` | CharField (len=10) | เลขที่ใบเสร็จรับเงิน | choices: auto, manual |
| `delivery_note_numbering_mode` | CharField (len=10) | เลขที่ใบส่งของ | choices: auto, manual |
| `quotation_number_prefix` | CharField (len=20) | Prefix ใบเสนอราคา | blank |
| `invoice_number_prefix` | CharField (len=20) | Prefix ใบกำกับภาษี | blank |
| `receipt_number_prefix` | CharField (len=20) | Prefix ใบเสร็จรับเงิน | blank |
| `delivery_note_number_prefix` | CharField (len=20) | Prefix ใบส่งของ | blank |
| `quotation_number_format` | CharField (len=60) | ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ} | blank |
| `invoice_number_format` | CharField (len=60) | ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ} | blank |
| `receipt_number_format` | CharField (len=60) | ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ} | blank |
| `delivery_note_number_format` | CharField (len=60) | ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ} | blank |
| `quotation_number_digits` | PositiveSmallIntegerField | หลัก Running ใบเสนอราคา | choices: 4, 5 |
| `invoice_number_digits` | PositiveSmallIntegerField | หลัก Running ใบกำกับภาษี | choices: 4, 5 |
| `receipt_number_digits` | PositiveSmallIntegerField | หลัก Running ใบเสร็จรับเงิน | choices: 4, 5 |
| `delivery_note_number_digits` | PositiveSmallIntegerField | หลัก Running ใบส่งของ | choices: 4, 5 |

## 3. มาสเตอร์ข้อมูล — ลูกค้า ผู้ขาย สินค้า

### `Customer`

- **Description:** ข้อมูลลูกค้า / ลูกหนี้
- **DB table:** `accounting_customer`
- **Module:** ลูกค้าและสินค้า

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `code` | CharField (len=20) | รหัส |  |
| `name` | CharField (len=255) | ชื่อ |  |
| `tax_id` | CharField (len=50) | เลขประจำตัวผู้เสียภาษี | blank |
| `branch_code` | CharField (len=5) | สำนักงานใหญ่ = 00000 | blank |
| `address` | TextField | ที่อยู่ | blank |
| `contact_name` | CharField (len=255) | ชื่อผู้ติดต่อ | blank |
| `phone` | CharField (len=50) | โทรศัพท์ | blank |
| `email` | CharField (len=255) | อีเมล | blank |
| `line_id` | CharField (len=100) | line id | blank |
| `bank_name` | CharField (len=100) | Bank | blank |
| `bank_account_name` | CharField (len=255) | Account Name | blank |
| `bank_account_number` | CharField (len=50) | Account Number | blank |
| `bank_account_type` | CharField (len=20) | Account Type | blank, choices: , saving, current |
| `credit_days` | PositiveIntegerField | credit days |  |
| `pdpa_erased_at` | DateTimeField | ลบ/ปกปิดตาม PDPA เมื่อ | null, blank |
| `pdpa_retained_for_tax` | BooleanField | คงข้อมูลระบุตัวตนเพื่อเอกสารภาษี |  |

### `Supplier`

- **Description:** ข้อมูลผู้ขาย / เจ้าหนี้
- **DB table:** `accounting_supplier`
- **Module:** ลูกค้าและสินค้า

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `code` | CharField (len=20) | รหัส |  |
| `name` | CharField (len=255) | ชื่อ |  |
| `tax_id` | CharField (len=50) | เลขประจำตัวผู้เสียภาษี | blank |
| `branch_code` | CharField (len=5) | สำนักงานใหญ่ = 00000 | blank |
| `address` | TextField | ที่อยู่ | blank |
| `contact_name` | CharField (len=255) | ชื่อผู้ติดต่อ | blank |
| `phone` | CharField (len=50) | โทรศัพท์ | blank |
| `email` | CharField (len=255) | อีเมล | blank |
| `line_id` | CharField (len=100) | line id | blank |
| `bank_name` | CharField (len=100) | Bank | blank |
| `bank_account_name` | CharField (len=255) | Account Name | blank |
| `bank_account_number` | CharField (len=50) | Account Number | blank |
| `bank_account_type` | CharField (len=20) | Account Type | blank, choices: , saving, current |
| `credit_days` | PositiveIntegerField | credit days |  |
| `pdpa_erased_at` | DateTimeField | ลบ/ปกปิดตาม PDPA เมื่อ | null, blank |
| `pdpa_retained_for_tax` | BooleanField | คงข้อมูลระบุตัวตนเพื่อเอกสารภาษี |  |

### `Product`

- **Description:** สินค้าหรือบริการ
- **DB table:** `accounting_product`
- **Module:** ลูกค้าและสินค้า

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `code` | CharField (len=50) | รหัส |  |
| `name` | CharField (len=255) | ชื่อ |  |
| `name_en` | CharField (len=255) | ชื่อสินค้า (EN) | blank |
| `unit` | CharField (len=50) | หน่วยนับ |  |
| `cost` | DecimalField (14,2) | cost |  |
| `price` | DecimalField (14,2) | ราคาต่อหน่วย |  |
| `promo_price` | DecimalField (14,2) | promo price |  |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `min_qty` | DecimalField (14,2) | min qty |  |
| `description` | TextField | รายละเอียด / คำอธิบาย | blank |
| `description_en` | TextField | รายละเอียด (EN) | blank |
| `specs` | TextField | specs | blank |
| `specs_en` | TextField | สเป็ก (EN) | blank |
| `storage_location` | CharField (len=100) | storage location | blank |
| `barcode` | CharField (len=100) | barcode | blank |
| `image` | FileField (len=100) | image | null, blank |
| `product_type` | CharField (len=10) | product type | choices: product, service |
| `online_visible` | BooleanField | online visible |  |
| `online_sort_order` | PositiveIntegerField | ลำดับแสดง Ecommerce |  |
| `image_sort_order` | PositiveIntegerField | ลำดับรูปหลัก |  |
| `ecommerce_category` | FK → EcommerceProductCategory | หมวด Ecommerce | null, blank, indexed |
| `online_link_url` | CharField (len=500) | เช่น ลิงก์ไปหน้ารายละเอียดโปรแกรม/สินค้า | blank |
| `online_link_label` | CharField (len=120) | ข้อความลิงก์ (ไทย) | blank |
| `online_link_label_en` | CharField (len=120) | ข้อความลิงก์ (EN) | blank |
| `online_show_cart` | BooleanField | ถ้าปิดและมีลิงก์ จะเปิดเฉพาะลิงก์รายละเอียดโดยไม่ใส่ตะกร้าได้ |  |
| `is_active` | BooleanField | สถานะใช้งาน |  |

### `ProductUnit`

- **Description:** หน่วยนับสินค้า/บริการ
- **DB table:** `accounting_productunit`
- **Module:** ลูกค้าและสินค้า / หน่วย
- **Verbose name:** หน่วยสินค้า/บริการ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `name` | CharField (len=50) | หน่วย |  |
| `sort_order` | PositiveIntegerField | sort order |  |
| `is_active` | BooleanField | สถานะใช้งาน |  |

## 4. คลังสินค้าและสต็อก

### `Warehouse`

- **Description:** คลังสินค้า / location
- **DB table:** `accounting_warehouse`
- **Module:** ลูกค้าและสินค้า / คลัง
- **Verbose name:** คลังสินค้า / Location

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `code` | CharField (len=30) | รหัสคลัง |  |
| `name` | CharField (len=255) | ชื่อคลัง / Location |  |
| `address` | TextField | ที่อยู่ / รายละเอียด | blank |
| `is_default` | BooleanField | คลังหลัก |  |
| `is_active` | BooleanField | ใช้งาน |  |
| `sort_order` | PositiveIntegerField | sort order |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `StockBalance`

- **Description:** ยอดคงเหลือสินค้าต่อคลัง
- **DB table:** `accounting_stockbalance`
- **Module:** ลูกค้าและสินค้า / สต็อก
- **Verbose name:** ยอดคงเหลือตามคลัง

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `product` | FK → Product | สินค้า/บริการ | indexed |
| `warehouse` | FK → Warehouse | คลังสินค้า | indexed |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `StockMove`

- **Description:** รายการเคลื่อนไหวสต็อก
- **DB table:** `accounting_stockmove`
- **Module:** ลูกค้าและสินค้า / สต็อก
- **Verbose name:** stock move

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `sdate` | DateField | sdate |  |
| `product` | FK → Product | สินค้า/บริการ | indexed |
| `warehouse` | FK → Warehouse | คลังสินค้า | null, blank, indexed |
| `transfer_warehouse` | FK → Warehouse | คลังปลายทาง/ต้นทาง | null, blank, indexed |
| `move_type` | CharField (len=20) | move type | choices: in, out, adjust, transfer |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `cost` | DecimalField (14,2) | cost |  |
| `ref_type` | CharField (len=50) | ref type | blank |
| `ref_id` | CharField (len=50) | ref id | blank |
| `lot_number` | CharField (len=100) | Lot / Batch number | blank |
| `note` | CharField (len=255) | หมายเหตุ | blank |

## 5. บันทึกบัญชี (GL) และผังบัญชี

### `Account`

- **Description:** บัญชีในผังบัญชี (Chart of Accounts)
- **DB table:** `accounting_account`
- **Module:** บันทึกบัญชี / ผังบัญชี

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `code` | CharField (len=20) | รหัส |  |
| `name` | CharField (len=255) | ชื่อ |  |
| `type` | CharField (len=20) | type | choices: asset, liability, equity, revenue, cogs, expense |
| `normal` | CharField (len=10) | normal | choices: debit, credit |
| `parent` | CharField (len=20) | parent | blank |
| `is_active` | BooleanField | สถานะใช้งาน |  |
| `opening_balance` | DecimalField (14,2) | ยอดยกมา |  |

### `FinancialStatementMapping`

- **Description:** การจับคู่บัญชีเข้าแถวงบการเงิน
- **DB table:** `accounting_financialstatementmapping`
- **Module:** บันทึกบัญชี / งบการเงิน
- **Verbose name:** financial statement mapping

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `statement` | CharField (len=30) | statement | choices: income_statement, balance_sheet, cash_flow |
| `section` | CharField (len=30) | section | choices: revenue, cogs, expense, asset, liability, equity, cash, operating… |
| `account` | FK → Account | บัญชีในผังบัญชี | indexed |

### `Journal`

- **Description:** หัวเอกสารสมุดรายวัน (JV)
- **DB table:** `accounting_journal`
- **Module:** บันทึกบัญชี / สมุดรายวัน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `fiscal_year` | FK → FiscalYear | ปีงบประมาณ | null, blank, indexed |
| `entry_no` | CharField (len=30) | entry no |  |
| `jdate` | DateField | jdate |  |
| `description` | CharField (len=255) | รายละเอียด / คำอธิบาย |  |
| `ref_type` | CharField (len=50) | ref type |  |
| `ref_id` | CharField (len=50) | ref id | blank |
| `is_posted` | BooleanField | ลงสมุดจริงแล้ว | indexed |
| `posted_at` | DateTimeField | เวลา Post | null, blank |
| `posted_by` | FK → User | ผู้ Post | null, blank, indexed |
| `created_by` | FK → User | ผู้สร้าง | null, blank, indexed |
| `fx_note` | CharField (len=255) | เช่น USD 1,000.00 @ 35.500000 = base 35,500.00 | blank |

### `JournalLine`

- **Description:** บรรทัดเดบิต/เครดิตของสมุดรายวัน
- **DB table:** `accounting_journalline`
- **Module:** บันทึกบัญชี / สมุดรายวัน
- **Verbose name:** journal line

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | indexed |
| `account` | FK → Account | บัญชีในผังบัญชี | indexed |
| `description` | CharField (len=255) | รายละเอียด / คำอธิบาย | blank |
| `debit` | DecimalField (14,2) | ยอดเดบิต |  |
| `credit` | DecimalField (14,2) | ยอดเครดิต |  |
| `job_order` | FK → JobOrder | ใบสั่งงาน | null, blank, indexed |

### `JournalAttachment`

- **Description:** ไฟล์แนบสมุดรายวัน
- **DB table:** `accounting_journalattachment`
- **Module:** บันทึกบัญชี / สมุดรายวัน
- **Verbose name:** journal attachment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | indexed |
| `file` | FileField (len=100) | ไฟล์แนบ |  |
| `original_name` | CharField (len=255) | ชื่อไฟล์เดิม |  |
| `content_type` | CharField (len=100) | MIME type ของไฟล์ | blank |
| `uploaded_at` | DateTimeField | วันเวลาที่อัปโหลด | blank |

## 6. การขาย (Quotation → SO → DN → Invoice → Receipt / e-Tax)

### `Invoice`

- **Description:** ใบแจ้งหนี้ / ใบกำกับภาษีขาย
- **DB table:** `accounting_invoice`
- **Module:** การขาย / ใบแจ้งหนี้

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `inv_no` | CharField (len=30) | เลขที่ใบแจ้งหนี้ / ใบกำกับภาษี |  |
| `delivery_note_no` | CharField (len=40) | เลขที่ใบส่งของ | blank |
| `idate` | DateField | วันที่ใบแจ้งหนี้ |  |
| `due_date` | DateField | วันครบกำหนด |  |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `job_order` | FK → JobOrder | ใบสั่งงาน | null, blank, indexed |
| `warehouse` | FK → Warehouse | คลังตัดสต็อก / Location | null, blank, indexed |
| `subtotal` | DecimalField (14,2) | ยอดก่อนภาษี |  |
| `discount` | DecimalField (14,2) | ส่วนลด |  |
| `discount_type` | CharField (len=10) | ประเภทส่วนลด | choices: amount, percent |
| `discount_percent` | DecimalField (7,2) | ส่วนลด (%) |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `withholding_tax` | DecimalField (14,2) | ภาษีหัก ณ ที่จ่าย |  |
| `other_fees` | DecimalField (14,2) | ค่าดำเนินการ/ค่าธรรมเนียม |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: issued, paid, voided |
| `payment_date` | DateField | วันที่ชำระเงิน | null, blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `project_name` | CharField (len=255) | ชื่อโครงการ | blank |
| `reference_doc` | CharField (len=255) | หมายเลขอ้างอิง | blank |
| `salesperson` | FK → Employee | พนักงานขาย | null, blank, indexed |
| `print_signature` | BooleanField | แสดงลายเซ็นบริษัทบนใบกำกับ ใบวางบิล ใบส่งของ และใบเสร็จ |  |
| `print_stamp` | BooleanField | แสดงตรายางบริษัทบนใบกำกับ ใบวางบิล ใบส่งของ และใบเสร็จ |  |
| `note` | TextField | หมายเหตุ | blank |
| `tax_invoice_print_count` | PositiveIntegerField | จำนวนครั้งที่เปิดพิมพ์ใบกำกับภาษี |  |
| `tax_invoice_original_printed_at` | DateTimeField | เวลาที่พิมพ์ต้นฉบับใบกำกับภาษี | null, blank |
| `currency` | FK → Currency | สกุลเงินเอกสาร | null, blank, indexed |
| `exchange_rate` | DecimalField (18,6) | 1 หน่วยสกุลเงินเอกสาร = กี่หน่วยสกุลเงินหลัก |  |
| `foreign_subtotal` | DecimalField (14,2) | มูลค่าก่อน VAT (สกุลเงินเอกสาร) |  |
| `foreign_vat` | DecimalField (14,2) | VAT (สกุลเงินเอกสาร) |  |
| `foreign_total` | DecimalField (14,2) | ยอดรวม (สกุลเงินเอกสาร) |  |

### `InvoiceItem`

- **Description:** รายการในใบแจ้งหนี้
- **DB table:** `accounting_invoiceitem`
- **Module:** การขาย / ใบแจ้งหนี้
- **Verbose name:** invoice item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | indexed |
| `product` | FK → Product | สินค้า/บริการ | null, blank, indexed |
| `warehouse` | FK → Warehouse | คลังตัดสต็อก / Location | null, blank, indexed |
| `line_no` | CharField (len=30) | หมายเลขหัวข้อ | blank |
| `description` | CharField (len=255) | รายละเอียด / คำอธิบาย |  |
| `unit` | CharField (len=50) | หน่วย | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `price` | DecimalField (14,2) | ราคาต่อหน่วย |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |

### `Receipt`

- **Description:** ใบเสร็จรับเงิน
- **DB table:** `accounting_receipt`
- **Module:** การขาย / ใบเสร็จ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `rec_no` | CharField (len=30) | rec no |  |
| `rdate` | DateField | rdate |  |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | null, blank, indexed |
| `customer` | FK → Customer | ลูกค้า | null, blank, indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `withholding_tax` | DecimalField (14,2) | withholding tax |  |
| `other_fees` | DecimalField (14,2) | other fees |  |
| `method` | CharField (len=50) | method | choices: โอนเงิน, เงินสด, เช็ค, บัตรเครดิต, มัดจำ |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `project_name` | CharField (len=255) | ชื่อโครงการ | blank |
| `reference_doc` | CharField (len=255) | เอกสารอ้างอิง | blank |
| `note` | TextField | หมายเหตุ | blank |
| `is_combined` | BooleanField | ใบเสร็จรวมหลายใบกำกับ |  |

### `ReceiptAllocation`

- **Description:** การจัดสรรใบเสร็จเข้าใบแจ้งหนี้
- **DB table:** `accounting_receiptallocation`
- **Module:** การขาย / ใบเสร็จ
- **Verbose name:** receipt allocation

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `receipt` | FK → Receipt | receipt | indexed |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `line_no` | PositiveIntegerField | ลำดับบรรทัด / หมายเลขหัวข้อ |  |

### `ETaxDocument`

- **Description:** เอกสาร e-Tax Invoice / e-Receipt (ลงนามดิจิทัล)
- **DB table:** `accounting_etaxdocument`
- **Module:** การขาย / e-Tax
- **Verbose name:** เอกสาร e-Tax / e-Receipt

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `source_type` | CharField (len=20) | source type | choices: invoice, receipt |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | null, blank, indexed |
| `receipt` | FK → Receipt | receipt | null, blank, indexed |
| `doc_type_code` | CharField (len=10) | รหัสประเภทเอกสาร | choices: T01, T03 |
| `document_no` | CharField (len=40) | เลขที่เอกสาร |  |
| `issue_date` | DateField | วันที่ออกเอกสาร |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: draft, generated, signed, ready, submitted_stub, failed |
| `payload_json` | JSONField | payload json | blank |
| `xml_content` | TextField | xml content | blank |
| `xml_sha256` | CharField (len=64) | xml sha256 | blank |
| `pdf_content` | BinaryField | ไฟล์ PDF/A-3 | null, blank |
| `pdf_sha256` | CharField (len=64) | pdf sha256 | blank |
| `pdf_signed` | BooleanField | ลงนามดิจิทัลแล้ว |  |
| `signed_at` | DateTimeField | signed at | null, blank |
| `signature_subject` | CharField (len=255) | signature subject | blank |
| `error_message` | TextField | error message | blank |
| `generated_at` | DateTimeField | generated at | null, blank |
| `generated_by` | FK → User | generated by | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `CombinedBillingNote`

- **Description:** ใบวางบิลรวม
- **DB table:** `accounting_combinedbillingnote`
- **Module:** การขาย / ใบวางบิล
- **Verbose name:** ใบวางบิลรวม

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `bn_no` | CharField (len=30) | เลขที่ใบวางบิลรวม |  |
| `bdate` | DateField | วันที่ |  |
| `due_date` | DateField | กำหนดชำระ | null, blank |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `CombinedBillingNoteLine`

- **Description:** บรรทัดใบวางบิลรวม
- **DB table:** `accounting_combinedbillingnoteline`
- **Module:** การขาย / ใบวางบิล
- **Verbose name:** combined billing note line

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `billing_note` | FK → CombinedBillingNote | billing note | indexed |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `line_no` | PositiveIntegerField | ลำดับบรรทัด / หมายเลขหัวข้อ |  |

### `SalesContract`

- **Description:** สัญญาขายผ่อนชำระ
- **DB table:** `accounting_salescontract`
- **Module:** การขาย / สัญญาผ่อนชำระ
- **Verbose name:** แผนเรียกเก็บเป็นงวด

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `contract_no` | CharField (len=30) | เลขที่แผน |  |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `title` | CharField (len=255) | ชื่อแผน / โครงการ |  |
| `contract_date` | DateField | วันที่แผน |  |
| `total` | DecimalField (14,2) | ยอดรวมทั้งสัญญา |  |
| `use_vat` | BooleanField | คิด VAT |  |
| `doc_mode` | CharField (len=30) | รูปแบบเอกสารต่องวด | choices: billing_note, tax_invoice, invoice_receipt |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: draft, active, completed, cancelled |
| `project_name` | CharField (len=255) | project name | blank |
| `reference_doc` | CharField (len=255) | reference doc | blank |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `InstallmentLine`

- **Description:** งวดผ่อนชำระ
- **DB table:** `accounting_installmentline`
- **Module:** การขาย / สัญญาผ่อนชำระ
- **Verbose name:** งวดเรียกเก็บ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `contract` | FK → SalesContract | contract | indexed |
| `seq` | PositiveIntegerField | ลำดับงวด |  |
| `label` | CharField (len=255) | ชื่องวด | blank |
| `due_date` | DateField | กำหนดเรียกเก็บ |  |
| `amount` | DecimalField (14,2) | ยอดงวด |  |
| `doc_mode` | CharField (len=30) | รูปแบบเอกสาร (ว่าง=ใช้ของแผน) | blank, choices: billing_note, tax_invoice, invoice_receipt |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: planned, billed, paid, skipped |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | null, blank, indexed |
| `receipt` | FK → Receipt | receipt | null, blank, indexed |
| `issued_at` | DateField | issued at | null, blank |
| `note` | TextField | หมายเหตุ | blank |

### `CreditDebitNote`

- **Description:** ใบลดหนี้ / ใบเพิ่มหนี้
- **DB table:** `accounting_creditdebitnote`
- **Module:** การขาย / ใบลดหนี้-เพิ่มหนี้
- **Verbose name:** credit debit note

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `note_no` | CharField (len=30) | note no |  |
| `note_type` | CharField (len=10) | note type | choices: credit, debit |
| `ndate` | DateField | ndate |  |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `ref_invoice` | FK → Invoice | อ้างอิงใบกำกับ | null, blank, indexed |
| `reason` | TextField | เหตุผล | blank |
| `subtotal` | DecimalField (14,2) | ยอดก่อนภาษี |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `ref_inv_no` | CharField (len=30) | เลขที่ใบกำกับเดิม | blank |
| `ref_inv_date` | DateField | วันที่ใบกำกับเดิม | null, blank |
| `ref_subtotal` | DecimalField (14,2) | มูลค่าตามใบกำกับเดิม |  |
| `ref_vat` | DecimalField (14,2) | ภาษีตามใบกำกับเดิม |  |
| `ref_total` | DecimalField (14,2) | ยอดรวมตามใบกำกับเดิม |  |
| `print_count` | PositiveIntegerField | จำนวนครั้งที่เปิดพิมพ์ |  |
| `original_printed_at` | DateTimeField | เวลาที่พิมพ์ต้นฉบับ | null, blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |

### `CreditDebitNoteItem`

- **Description:** รายการในใบลดหนี้/เพิ่มหนี้
- **DB table:** `accounting_creditdebitnoteitem`
- **Module:** การขาย / ใบลดหนี้-เพิ่มหนี้
- **Verbose name:** credit debit note item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `note` | FK → CreditDebitNote | หมายเหตุ | indexed |
| `description` | CharField (len=255) | รายละเอียด / คำอธิบาย |  |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `price` | DecimalField (14,2) | ราคาต่อหน่วย |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |

### `CustomerDeposit`

- **Description:** เงินมัดจำรับจากลูกค้า
- **DB table:** `accounting_customerdeposit`
- **Module:** การขาย / เงินมัดจำลูกค้า
- **Verbose name:** customer deposit

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `dep_no` | CharField (len=30) | dep no |  |
| `ddate` | DateField | ddate |  |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `applied_amount` | DecimalField (14,2) | applied amount |  |
| `refunded_amount` | DecimalField (14,2) | refunded amount |  |
| `method` | CharField (len=50) | method | choices: โอนเงิน, เงินสด, เช็ค, บัตรเครดิต, มัดจำ |
| `other_fees` | DecimalField (14,2) | ค่าธรรมเนียมโอน/ธนาคาร |  |
| `other_fee_label` | CharField (len=120) | ประเภทค่าธรรมเนียม | blank |
| `fee_account` | FK → Account | บัญชีค่าธรรมเนียม | null, blank, indexed |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: open, partial, applied, refunded, cancelled |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `refund_journal` | FK → Journal | refund journal | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `document_title` | CharField (len=120) | ชื่อเอกสาร | blank |
| `description` | CharField (len=255) | รายละเอียด | blank |

### `CustomerDepositApplication`

- **Description:** การใช้มัดจำหักกับเอกสารขาย
- **DB table:** `accounting_customerdepositapplication`
- **Module:** การขาย / เงินมัดจำลูกค้า
- **Verbose name:** customer deposit application

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `deposit` | FK → CustomerDeposit | deposit | indexed |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | indexed |
| `adate` | DateField | adate |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |

### `Quotation`

- **Description:** ใบเสนอราคา
- **DB table:** `accounting_quotation`
- **Module:** การขาย / ใบเสนอราคา

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `quot_no` | CharField (len=30) | quot no |  |
| `qdate` | DateField | วันที่ใบเสนอราคา |  |
| `valid_until` | DateField | valid until | null, blank |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `subtotal` | DecimalField (14,2) | ยอดก่อนภาษี |  |
| `discount` | DecimalField (14,2) | ส่วนลด |  |
| `discount_type` | CharField (len=10) | ประเภทส่วนลด | choices: amount, percent |
| `discount_percent` | DecimalField (7,2) | ส่วนลด (%) |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `project_name` | CharField (len=255) | ชื่อโครงการ | blank |
| `reference_doc` | CharField (len=255) | เอกสารอ้างอิง | blank |
| `payment_terms` | TextField | เงื่อนไขชำระเงิน | blank |
| `salesperson` | FK → Employee | พนักงานขาย | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `status` | CharField (len=10) | สถานะเอกสารหรือรายการ | choices: draft, sent, accepted, rejected |
| `vat_type` | CharField (len=10) | vat type | choices: exclusive, inclusive |

### `QuotationItem`

- **Description:** รายการในใบเสนอราคา
- **DB table:** `accounting_quotationitem`
- **Module:** การขาย / ใบเสนอราคา
- **Verbose name:** quotation item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `quotation` | FK → Quotation | quotation | indexed |
| `product` | FK → Product | สินค้า/บริการ | null, blank, indexed |
| `line_no` | CharField (len=30) | หมายเลขหัวข้อ | blank |
| `description` | CharField (len=2000) | รายละเอียด / คำอธิบาย | blank |
| `unit` | CharField (len=50) | หน่วย | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `unit_price` | DecimalField (14,2) | ราคาต่อหน่วย |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |

### `SalesOrder`

- **Description:** ใบสั่งขาย (SO)
- **DB table:** `accounting_salesorder`
- **Module:** การขาย / ใบสั่งขาย
- **Verbose name:** ใบสั่งขาย

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `so_no` | CharField (len=30) | เลขที่ใบสั่งขาย |  |
| `sodate` | DateField | วันที่ |  |
| `expected_date` | DateField | กำหนดส่ง | null, blank |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `quotation` | FK → Quotation | ใบเสนอราคา | null, blank, indexed |
| `warehouse` | FK → Warehouse | คลัง | null, blank, indexed |
| `subtotal` | DecimalField (14,2) | ยอดก่อนภาษี |  |
| `discount` | DecimalField (14,2) | ส่วนลด |  |
| `discount_type` | CharField (len=10) | ประเภทส่วนลด | choices: amount, percent |
| `discount_percent` | DecimalField (7,2) | ส่วนลด (%) |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `vat_type` | CharField (len=10) | vat type | choices: exclusive, inclusive |
| `project_name` | CharField (len=255) | ชื่อโครงการ | blank |
| `reference_doc` | CharField (len=255) | เอกสารอ้างอิง | blank |
| `payment_terms` | TextField | เงื่อนไขชำระเงิน | blank |
| `salesperson` | FK → Employee | พนักงานขาย | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: draft, confirmed, partial, delivered, invoiced, cancelled |
| `invoice` | FK → Invoice | ใบกำกับภาษี | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `SalesOrderItem`

- **Description:** รายการในใบสั่งขาย
- **DB table:** `accounting_salesorderitem`
- **Module:** การขาย / ใบสั่งขาย
- **Verbose name:** sales order item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `sales_order` | FK → SalesOrder | sales order | indexed |
| `product` | FK → Product | สินค้า/บริการ | null, blank, indexed |
| `line_no` | CharField (len=30) | หมายเลขหัวข้อ | blank |
| `description` | CharField (len=2000) | รายละเอียด / คำอธิบาย | blank |
| `unit` | CharField (len=50) | หน่วย | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `qty_delivered` | DecimalField (14,2) | จำนวนที่ส่งแล้ว |  |
| `unit_price` | DecimalField (14,2) | ราคาต่อหน่วย |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |

### `DeliveryNote`

- **Description:** ใบส่งของ / Delivery Note (DN)
- **DB table:** `accounting_deliverynote`
- **Module:** การขาย / ใบส่งของ
- **Verbose name:** ใบส่งของ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `dn_no` | CharField (len=40) | เลขที่ใบส่งของ |  |
| `dndate` | DateField | วันที่ส่ง |  |
| `customer` | FK → Customer | ลูกค้า | indexed |
| `sales_order` | FK → SalesOrder | ใบสั่งขาย | null, blank, indexed |
| `warehouse` | FK → Warehouse | คลังตัดสต็อก | null, blank, indexed |
| `invoice` | FK → Invoice | ใบกำกับภาษี | null, blank, indexed |
| `project_name` | CharField (len=255) | project name | blank |
| `reference_doc` | CharField (len=255) | reference doc | blank |
| `note` | TextField | หมายเหตุ | blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: draft, confirmed, void |
| `confirmed_at` | DateTimeField | confirmed at | null, blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `DeliveryNoteItem`

- **Description:** รายการในใบส่งของ
- **DB table:** `accounting_deliverynoteitem`
- **Module:** การขาย / ใบส่งของ
- **Verbose name:** delivery note item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `delivery_note` | FK → DeliveryNote | delivery note | indexed |
| `sales_order_item` | FK → SalesOrderItem | sales order item | null, blank, indexed |
| `product` | FK → Product | สินค้า/บริการ | null, blank, indexed |
| `line_no` | CharField (len=30) | ลำดับบรรทัด / หมายเลขหัวข้อ | blank |
| `description` | CharField (len=2000) | รายละเอียด / คำอธิบาย | blank |
| `unit` | CharField (len=50) | หน่วยนับ | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |

## 7. การซื้อ (PO/ซื้อ → GRN → Payment)

### `Purchase`

- **Description:** ใบซื้อ / ใบแจ้งหนี้ซื้อ
- **DB table:** `accounting_purchase`
- **Module:** การซื้อ / ใบซื้อ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `pur_no` | CharField (len=30) | pur no |  |
| `pdate` | DateField | วันที่ใบซื้อ |  |
| `due_date` | DateField | วันครบกำหนด |  |
| `supplier` | FK → Supplier | ผู้ขาย | indexed |
| `job_order` | FK → JobOrder | ใบสั่งงาน | null, blank, indexed |
| `warehouse` | FK → Warehouse | คลังรับสินค้า / Location | null, blank, indexed |
| `stock_received` | BooleanField | รับสินค้าเข้าคลังแล้ว |  |
| `received_at` | DateTimeField | วันเวลารับสินค้า | null, blank |
| `doc_kind` | CharField (len=20) | ประเภทเอกสาร | choices: purchase, hire, service |
| `subtotal` | DecimalField (14,2) | ยอดก่อนภาษี |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `withholding_tax` | DecimalField (14,2) | ภาษีหัก ณ ที่จ่าย |  |
| `vat_type` | CharField (len=10) | vat type |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: issued, paid, voided |
| `payment_date` | DateField | วันที่ชำระเงิน | null, blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `supplier_tax_invoice_no` | CharField (len=50) | เลขที่ใบกำกับภาษีจากผู้ขาย (ใช้ในรายงานภาษีซื้อ / ภ.พ.30) | blank |
| `supplier_tax_invoice_date` | DateField | วันที่ใบกำกับภาษีซื้อ | null, blank |
| `currency` | FK → Currency | สกุลเงินเอกสาร | null, blank, indexed |
| `exchange_rate` | DecimalField (18,6) | อัตราแลกเปลี่ยน (→ Base) |  |
| `foreign_subtotal` | DecimalField (14,2) | มูลค่าก่อน VAT (สกุลเงินเอกสาร) |  |
| `foreign_vat` | DecimalField (14,2) | VAT (สกุลเงินเอกสาร) |  |
| `foreign_total` | DecimalField (14,2) | ยอดรวม (สกุลเงินเอกสาร) |  |
| `attachment` | FileField (len=100) | ไฟล์แนบใบสั่งซื้อ | null, blank |
| `attachment_name` | CharField (len=255) | attachment name | blank |
| `attachment_content_type` | CharField (len=100) | attachment content type | blank |
| `payment_proof` | FileField (len=100) | หลักฐานการจ่ายเงิน | null, blank |
| `payment_proof_name` | CharField (len=255) | payment proof name | blank |
| `payment_proof_content_type` | CharField (len=100) | payment proof content type | blank |

### `PurchaseItem`

- **Description:** รายการในใบซื้อ
- **DB table:** `accounting_purchaseitem`
- **Module:** การซื้อ / ใบซื้อ
- **Verbose name:** purchase item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `purchase` | FK → Purchase | ใบซื้ออ้างอิง | indexed |
| `product` | FK → Product | สินค้า/บริการ | null, blank, indexed |
| `description` | CharField (len=255) | รายละเอียด / คำอธิบาย |  |
| `unit` | CharField (len=50) | หน่วย | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `cost` | DecimalField (14,2) | cost |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |

### `Payment`

- **Description:** การจ่ายชำระให้ผู้ขาย
- **DB table:** `accounting_payment`
- **Module:** การซื้อ / ชำระเจ้าหนี้

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `pay_no` | CharField (len=30) | pay no |  |
| `pdate` | DateField | วันที่ใบซื้อ |  |
| `purchase` | FK → Purchase | ใบซื้ออ้างอิง | null, blank, indexed |
| `supplier` | FK → Supplier | ผู้ขาย | null, blank, indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `method` | CharField (len=50) | method | choices: โอนเงิน, เงินสด, เช็ค, บัตรเครดิต, มัดจำ |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `attachment` | FileField (len=100) | หลักฐานการจ่ายเงิน | null, blank |
| `attachment_name` | CharField (len=255) | attachment name | blank |
| `attachment_content_type` | CharField (len=100) | attachment content type | blank |

### `VendorDeposit`

- **Description:** เงินมัดจำจ่ายให้ผู้ขาย
- **DB table:** `accounting_vendordeposit`
- **Module:** การซื้อ / เงินมัดจำผู้ขาย
- **Verbose name:** vendor deposit

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `dep_no` | CharField (len=30) | dep no |  |
| `ddate` | DateField | ddate |  |
| `supplier` | FK → Supplier | ผู้ขาย | indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `applied_amount` | DecimalField (14,2) | applied amount |  |
| `refunded_amount` | DecimalField (14,2) | refunded amount |  |
| `method` | CharField (len=50) | method | choices: โอนเงิน, เงินสด, เช็ค, บัตรเครดิต, มัดจำ |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: open, partial, applied, refunded, cancelled |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `refund_journal` | FK → Journal | refund journal | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |

### `VendorDepositApplication`

- **Description:** การใช้มัดจำหักกับใบซื้อ
- **DB table:** `accounting_vendordepositapplication`
- **Module:** การซื้อ / เงินมัดจำผู้ขาย
- **Verbose name:** vendor deposit application

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `deposit` | FK → VendorDeposit | deposit | indexed |
| `purchase` | FK → Purchase | ใบซื้ออ้างอิง | indexed |
| `adate` | DateField | adate |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |

### `GoodsReceiptNote`

- **Description:** ใบรับสินค้า (GRN)
- **DB table:** `accounting_goodsreceiptnote`
- **Module:** การซื้อ / ใบรับสินค้า
- **Verbose name:** ใบรับสินค้า

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `grn_no` | CharField (len=30) | เลขที่ใบรับสินค้า |  |
| `grndate` | DateField | วันที่รับ |  |
| `supplier` | FK → Supplier | ผู้จำหน่าย | indexed |
| `purchase` | FK → Purchase | ใบสั่งซื้อ | null, blank, indexed |
| `warehouse` | FK → Warehouse | คลังรับสินค้า | null, blank, indexed |
| `supplier_tax_invoice_no` | CharField (len=50) | เลขที่ใบกำกับภาษีซื้อ | blank |
| `supplier_tax_invoice_date` | DateField | วันที่ใบกำกับภาษีซื้อ | null, blank |
| `note` | TextField | หมายเหตุ | blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: draft, confirmed, void |
| `confirmed_at` | DateTimeField | confirmed at | null, blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `GoodsReceiptItem`

- **Description:** รายการในใบรับสินค้า
- **DB table:** `accounting_goodsreceiptitem`
- **Module:** การซื้อ / ใบรับสินค้า
- **Verbose name:** goods receipt item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `goods_receipt` | FK → GoodsReceiptNote | goods receipt | indexed |
| `purchase_item` | FK → PurchaseItem | purchase item | null, blank, indexed |
| `product` | FK → Product | สินค้า/บริการ | null, blank, indexed |
| `description` | CharField (len=2000) | รายละเอียด / คำอธิบาย | blank |
| `unit` | CharField (len=50) | หน่วยนับ | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `unit_cost` | DecimalField (14,2) | unit cost |  |
| `lot_number` | CharField (len=80) | lot number | blank |

## 8. การเงิน ภาษี สินทรัพย์ เงินสดย่อย กระทบยอดธนาคาร

### `TaxMonthClose`

- **Description:** การปิดงวดภาษีรายเดือน
- **DB table:** `accounting_taxmonthclose`
- **Module:** การเงินและภาษี
- **Verbose name:** ปิดงวดภาษีรายเดือน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `year` | PositiveIntegerField | ปี | indexed |
| `month` | PositiveSmallIntegerField | เดือน | indexed |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: open, closed |
| `sales_vat` | DecimalField (14,2) | sales vat |  |
| `purchase_vat` | DecimalField (14,2) | purchase vat |  |
| `net_vat` | DecimalField (14,2) | net vat |  |
| `vat_excess_brought_forward` | DecimalField (14,2) | ภาษีที่ชำระเกินยกมา |  |
| `vat_excess_bf_manual` | BooleanField | True = ใช้ยอดที่ผู้ใช้กรอก, False = ดึงจากยอดยกไปของเดือนก่อน |  |
| `vat_excess_carry_forward` | DecimalField (14,2) | ภาษีที่ชำระเกินยกไป |  |
| `vat_amount_to_pay` | DecimalField (14,2) | ยอดภาษีที่ต้องชำระ (หลังหักยกมา) |  |
| `wht_pnd1` | DecimalField (14,2) | wht pnd1 |  |
| `wht_pnd1k` | DecimalField (14,2) | wht pnd1k |  |
| `wht_pnd2` | DecimalField (14,2) | wht pnd2 |  |
| `wht_pnd3` | DecimalField (14,2) | wht pnd3 |  |
| `wht_pnd53` | DecimalField (14,2) | wht pnd53 |  |
| `wht_pnd54` | DecimalField (14,2) | wht pnd54 |  |
| `wht_total` | DecimalField (14,2) | wht total |  |
| `vat_journal` | FK → Journal | ใบสรุป VAT เข้าบัญชีแยกประเภท | null, blank, indexed |
| `wht_journal` | FK → Journal | ใบนำส่งภาษีหัก ณ ที่จ่าย | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `closed_at` | DateTimeField | closed at | null, blank |
| `closed_by` | FK → User | closed by | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `Budget`

- **Description:** งบประมาณรายบัญชี/งวด
- **DB table:** `accounting_budget`
- **Module:** การเงินและภาษี / งบประมาณ

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `fiscal_year` | FK → FiscalYear | ปีงบประมาณที่เกี่ยวข้อง | null, blank, indexed |
| `account` | FK → Account | บัญชีในผังบัญชี | indexed |
| `amount` | DecimalField (14,2) | งบประมาณ (บาท) |  |

### `ElectricityBill`

- **Description:** บิลค่าไฟฟ้า
- **DB table:** `accounting_electricitybill`
- **Module:** การเงินและภาษี / ค่าไฟฟ้า
- **Verbose name:** electricity bill

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `bill_no` | CharField (len=30) | bill no |  |
| `bill_date` | DateField | bill date |  |
| `billing_period` | CharField (len=50) | งวดบิล | blank |
| `meter_start` | DecimalField (12,2) | เลขมิเตอร์เริ่มต้น | null, blank |
| `meter_end` | DecimalField (12,2) | เลขมิเตอร์สิ้นสุด | null, blank |
| `kwh` | DecimalField (10,2) | หน่วยไฟฟ้า (KWH) |  |
| `peak_demand` | DecimalField (10,2) | Peak Demand (kW) |  |
| `energy_charge` | DecimalField (14,2) | ค่าพลังงานไฟฟ้า |  |
| `service_charge` | DecimalField (14,2) | ค่าบริการ |  |
| `ft_charge` | DecimalField (14,2) | ค่า Ft |  |
| `peak_demand_charge` | DecimalField (14,2) | ค่า Peak Demand |  |
| `subtotal` | DecimalField (14,2) | ยอดก่อน VAT |  |
| `vat` | DecimalField (14,2) | VAT 7% |  |
| `total` | DecimalField (14,2) | ยอดรวมสุทธิ |  |
| `payment_account` | CharField (len=20) | บัญชีเจ้าหนี้/จ่าย |  |
| `note` | TextField | หมายเหตุ | blank |
| `bill_file` | FileField (len=100) | ไฟล์บิลค่าไฟฟ้า | null, blank |
| `bill_file_name` | CharField (len=255) | bill file name | blank |
| `bill_file_content_type` | CharField (len=100) | bill file content type | blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |

### `FixedAsset`

- **Description:** ทะเบียนสินทรัพย์ถาวร
- **DB table:** `accounting_fixedasset`
- **Module:** การเงินและภาษี / สินทรัพย์ถาวร
- **Verbose name:** fixed asset

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `asset_code` | CharField (len=30) | รหัสสินทรัพย์ |  |
| `name` | CharField (len=255) | ชื่อสินทรัพย์ |  |
| `category` | CharField (len=30) | ประเภทสินทรัพย์ | choices: building, temporary_building, machinery, vehicle, office_equipment, computer, other |
| `purchase_date` | DateField | วันที่ซื้อ |  |
| `purchase_price` | DecimalField (14,2) | ราคาซื้อ |  |
| `salvage_value` | DecimalField (14,2) | มูลค่าซาก |  |
| `useful_life_years` | PositiveIntegerField | อายุใช้งาน (ปี) |  |
| `depreciation_method` | CharField (len=30) | วิธีคิดค่าเสื่อม | choices: straight_line |
| `note` | TextField | หมายเหตุ | blank |
| `is_active` | BooleanField | ใช้งาน |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `DepreciationRun`

- **Description:** รอบคำนวณค่าเสื่อมราคา
- **DB table:** `accounting_depreciationrun`
- **Module:** การเงินและภาษี / ค่าเสื่อม
- **Verbose name:** รอบตัดค่าเสื่อม

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `period_year` | PositiveSmallIntegerField | ปี |  |
| `period_month` | PositiveSmallIntegerField | เดือน |  |
| `jdate` | DateField | วันที่ลงบัญชี |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: posted, void |
| `total_amount` | DecimalField (14,2) | total amount |  |
| `expense_account` | FK → Account | บัญชีค่าเสื่อมราคา | indexed |
| `accum_account` | FK → Account | บัญชีค่าเสื่อมราคาสะสม | indexed |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `DepreciationRunLine`

- **Description:** รายการค่าเสื่อมต่อสินทรัพย์ในรอบ
- **DB table:** `accounting_depreciationrunline`
- **Module:** การเงินและภาษี / ค่าเสื่อม
- **Verbose name:** รายการตัดค่าเสื่อม

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `run` | FK → DepreciationRun | run | indexed |
| `asset` | FK → FixedAsset | asset | indexed |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `book_value_after` | DecimalField (14,2) | book value after |  |

### `WithholdingTaxCertificate`

- **Description:** หนังสือรับรองหัก ณ ที่จ่าย
- **DB table:** `accounting_withholdingtaxcertificate`
- **Module:** การเงินและภาษี / หัก ณ ที่จ่าย
- **Verbose name:** withholding tax certificate

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `certificate_no` | CharField (len=30) | certificate no |  |
| `attachment_seq_no` | CharField (len=30) | เว้นว่างได้ — ใส่เมื่อต้องการระบุลำดับบนใบแนบ | blank |
| `certificate_date` | DateField | certificate date |  |
| `form_type` | CharField (len=10) | form type | choices: pnd2, pnd3, pnd53, pnd54 |
| `income_type` | CharField (len=20) | income type | blank, choices: 1, 2, 3, 4, 5, 6 |
| `income_description` | CharField (len=255) | income description | blank |
| `receipt` | FK → Receipt | receipt | null, blank, indexed |
| `purchase` | FK → Purchase | ใบซื้ออ้างอิง | null, blank, indexed |
| `payment_voucher` | FK → PaymentVoucher | ใบสำคัญจ่าย | null, blank, indexed |
| `gross_amount` | DecimalField (14,2) | gross amount |  |
| `withheld_amount` | DecimalField (14,2) | withheld amount |  |
| `tax_rate` | DecimalField (5,2) | tax rate |  |
| `payer_name` | CharField (len=255) | payer name |  |
| `payer_tax_id` | CharField (len=50) | payer tax id |  |
| `payer_branch_code` | CharField (len=6) | รหัสสาขาผู้จ่าย | blank |
| `payer_address` | TextField | payer address | blank |
| `payee_name` | CharField (len=255) | payee name |  |
| `payee_tax_id` | CharField (len=50) | payee tax id |  |
| `payee_branch_code` | CharField (len=6) | รหัสสาขาผู้ถูกหัก | blank |
| `payee_address` | TextField | payee address | blank |
| `payer_condition` | CharField (len=10) | payer condition | choices: withhold, ongoing, once |
| `payment_date` | DateField | วันที่ชำระเงิน | null, blank |
| `note` | TextField | หมายเหตุ | blank |
| `show_signature` | BooleanField | แสดงลายเซ็นจากตั้งค่าบริษัทบนหนังสือรับรอง |  |
| `show_stamp` | BooleanField | แสดงตรายางจากตั้งค่าบริษัทบนหนังสือรับรอง |  |

### `PettyCashFund`

- **Description:** กองทุนเงินสดย่อย
- **DB table:** `accounting_pettycashfund`
- **Module:** การเงินและภาษี / เงินสดย่อย
- **Verbose name:** petty cash fund

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `name` | CharField (len=120) | ชื่อวงเงิน |  |
| `float_amount` | DecimalField (14,2) | วงเงินคงที่ |  |
| `max_per_voucher` | DecimalField (14,2) | รายการที่สูงกว่านี้ควรจ่ายผ่านเช็ค/โอนแทน |  |
| `petty_cash_account` | FK → Account | บัญชีเงินสดย่อย | indexed |
| `source_account` | FK → Account | บัญชีเงินสด/ธนาคาร (ตั้งวงเงิน/เบิกชดเชย) | indexed |
| `custodian_name` | CharField (len=120) | ผู้ดูแลเงินสดย่อย | blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: active, closed |
| `setup_journal` | FK → Journal | รายการตั้งวงเงิน | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `PettyCashVoucher`

- **Description:** ใบเบิกเงินสดย่อย
- **DB table:** `accounting_pettycashvoucher`
- **Module:** การเงินและภาษี / เงินสดย่อย
- **Verbose name:** petty cash voucher

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `fund` | FK → PettyCashFund | fund | indexed |
| `voucher_no` | CharField (len=30) | เลขที่ใบสำคัญ |  |
| `vdate` | DateField | วันที่ |  |
| `requester_name` | CharField (len=120) | ผู้ขอเบิก |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `expense_account` | FK → Account | บัญชีค่าใช้จ่าย | indexed |
| `description` | CharField (len=255) | รายการ |  |
| `has_receipt` | BooleanField | มีใบเสร็จ/ใบกำกับ |  |
| `has_tax_invoice` | BooleanField | มีใบกำกับภาษี (VAT) |  |
| `approved_by_name` | CharField (len=120) | ผู้อนุมัติ | blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: open, replenished, void |
| `replenishment` | FK → PettyCashReplenishment | replenishment | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `PettyCashVoucherAttachment`

- **Description:** ไฟล์แนบใบเบิกเงินสดย่อย
- **DB table:** `accounting_pettycashvoucherattachment`
- **Module:** การเงินและภาษี / เงินสดย่อย
- **Verbose name:** petty cash voucher attachment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `voucher` | FK → PettyCashVoucher | voucher | indexed |
| `file` | FileField (len=100) | ไฟล์แนบ |  |
| `original_name` | CharField (len=255) | ชื่อไฟล์เดิม |  |
| `uploaded_at` | DateTimeField | วันเวลาที่อัปโหลด | blank |

### `PettyCashReplenishment`

- **Description:** การเติมเงินสดย่อย
- **DB table:** `accounting_pettycashreplenishment`
- **Module:** การเงินและภาษี / เงินสดย่อย
- **Verbose name:** petty cash replenishment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `fund` | FK → PettyCashFund | fund | indexed |
| `rep_no` | CharField (len=30) | เลขที่เบิกชดเชย |  |
| `rdate` | DateField | วันที่เบิกชดเชย |  |
| `total_amount` | DecimalField (14,2) | total amount |  |
| `source_account` | FK → Account | จ่ายจากบัญชี | indexed |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `PettyCashCount`

- **Description:** การนับเงินสดย่อย
- **DB table:** `accounting_pettycashcount`
- **Module:** การเงินและภาษี / เงินสดย่อย
- **Verbose name:** petty cash count

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `fund` | FK → PettyCashFund | fund | indexed |
| `count_date` | DateField | วันที่นับ |  |
| `cash_on_hand` | DecimalField (14,2) | เงินสดในมือ |  |
| `vouchers_open_total` | DecimalField (14,2) | ใบสำคัญรอเคลียร์ (ณ วันนับ) |  |
| `float_amount` | DecimalField (14,2) | วงเงินคงที่ (ณ วันนับ) |  |
| `difference` | DecimalField (14,2) | ผลต่าง (เงินสด+ใบสำคัญ − วงเงิน) |  |
| `counted_by` | CharField (len=120) | ผู้นับ/ผู้ตรวจ | blank |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `PaymentVoucher`

- **Description:** ใบสำคัญจ่าย (PV)
- **DB table:** `accounting_paymentvoucher`
- **Module:** การเงินและภาษี / ใบสำคัญจ่าย
- **Verbose name:** payment voucher

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `voucher_no` | CharField (len=30) | เลขที่ใบสำคัญ |  |
| `vdate` | DateField | วันที่ |  |
| `kind` | CharField (len=20) | kind | choices: expense, ap |
| `supplier` | FK → Supplier | ผู้ขาย | null, blank, indexed |
| `customer` | FK → Customer | ลูกค้าผู้รับเงิน | null, blank, indexed |
| `purchase` | FK → Purchase | ใบซื้ออ้างอิง | null, blank, indexed |
| `job_order` | FK → JobOrder | ใบสั่งงาน | null, blank, indexed |
| `payee_name` | CharField (len=120) | ผู้รับเงิน | blank |
| `requester_name` | CharField (len=120) | ผู้ขอเบิก | blank |
| `approved_by_name` | CharField (len=120) | ผู้อนุมัติ | blank |
| `total_amount` | DecimalField (14,2) | ยอดที่ต้องจ่าย |  |
| `paid_amount` | DecimalField (14,2) | ยอดจ่ายแล้ว |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: open, partial, paid, void |
| `description` | CharField (len=255) | รายการ |  |
| `expense_account` | FK → Account | บัญชีค่าใช้จ่าย | null, blank, indexed |
| `ap_account` | FK → Account | บัญชีเจ้าหนี้ | null, blank, indexed |
| `subtotal` | DecimalField (14,2) | มูลค่าก่อน VAT |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `vat_type` | CharField (len=10) | ประเภท VAT | choices: none, exclusive, inclusive |
| `withholding_tax` | DecimalField (14,2) | ภาษีหัก ณ ที่จ่าย |  |
| `wht_rate_percent` | DecimalField (5,2) | อัตราหัก ณ ที่จ่าย (%) |  |
| `tax_invoice_no` | CharField (len=50) | เลขที่ใบกำกับภาษี | blank |
| `tax_invoice_date` | DateField | วันที่ใบกำกับภาษี | null, blank |
| `has_receipt` | BooleanField | มีใบเสร็จ/ใบกำกับ |  |
| `claim_vat` | BooleanField | ปิดสำหรับค่าอาหาร/บันเทิงที่สรรพากรไม่อนุญาตให้หักภาษีซื้อ — VAT จะรวมในค่าใช้จ่าย |  |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `PaymentVoucherAttachment`

- **Description:** ไฟล์แนบใบสำคัญจ่าย
- **DB table:** `accounting_paymentvoucherattachment`
- **Module:** การเงินและภาษี / ใบสำคัญจ่าย
- **Verbose name:** payment voucher attachment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `voucher` | FK → PaymentVoucher | voucher | indexed |
| `file` | FileField (len=100) | ไฟล์แนบ |  |
| `original_name` | CharField (len=255) | ชื่อไฟล์เดิม |  |
| `uploaded_at` | DateTimeField | วันเวลาที่อัปโหลด | blank |

### `PaymentVoucherPayment`

- **Description:** รายการชำระของใบสำคัญจ่าย
- **DB table:** `accounting_paymentvoucherpayment`
- **Module:** การเงินและภาษี / ใบสำคัญจ่าย
- **Verbose name:** payment voucher payment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `voucher` | FK → PaymentVoucher | voucher | indexed |
| `pay_no` | CharField (len=30) | เลขที่การจ่าย |  |
| `pdate` | DateField | วันที่จ่าย |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `method` | CharField (len=50) | method | choices: เงินสด, โอนเงิน, เช็ค |
| `source_account` | FK → Account | จ่ายจากบัญชี | indexed |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `attachment` | FileField (len=100) | หลักฐานการจ่าย | null, blank |
| `attachment_name` | CharField (len=255) | attachment name | blank |
| `is_void` | BooleanField | is void |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `ReceiptVoucher`

- **Description:** ใบสำคัญรับ (RV)
- **DB table:** `accounting_receiptvoucher`
- **Module:** การเงินและภาษี / ใบสำคัญรับ
- **Verbose name:** receipt voucher

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `voucher_no` | CharField (len=30) | เลขที่ใบสำคัญ |  |
| `vdate` | DateField | วันที่ |  |
| `kind` | CharField (len=20) | kind | choices: income, ar, capital, deposit |
| `customer` | FK → Customer | ลูกค้า | null, blank, indexed |
| `supplier` | FK → Supplier | คู่ค้า (กรณีรับจากผู้จำหน่าย) | null, blank, indexed |
| `invoice` | FK → Invoice | ใบแจ้งหนี้อ้างอิง | null, blank, indexed |
| `job_order` | FK → JobOrder | ใบสั่งงาน | null, blank, indexed |
| `payer_name` | CharField (len=120) | ผู้จ่ายเงิน | blank |
| `receiver_name` | CharField (len=120) | ผู้รับเงิน | blank |
| `approved_by_name` | CharField (len=120) | ผู้อนุมัติ | blank |
| `total_amount` | DecimalField (14,2) | ยอดที่ต้องรับ |  |
| `received_amount` | DecimalField (14,2) | ยอดรับแล้ว |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: open, partial, received, void |
| `description` | CharField (len=255) | รายการ |  |
| `revenue_account` | FK → Account | บัญชีรายได้ | null, blank, indexed |
| `ar_account` | FK → Account | บัญชีลูกหนี้ | null, blank, indexed |
| `equity_account` | FK → Account | บัญชีทุน | null, blank, indexed |
| `deposit_account` | FK → Account | บัญชีเงินมัดจำ | null, blank, indexed |
| `subtotal` | DecimalField (14,2) | มูลค่าก่อน VAT |  |
| `vat` | DecimalField (14,2) | ภาษีมูลค่าเพิ่ม (จำนวนเงิน) |  |
| `vat_type` | CharField (len=10) | ประเภท VAT | choices: none, exclusive, inclusive |
| `withholding_tax` | DecimalField (14,2) | ภาษีหัก ณ ที่จ่าย (ลูกค้าหัก) |  |
| `wht_rate_percent` | DecimalField (5,2) | อัตราหัก ณ ที่จ่าย (%) |  |
| `tax_invoice_no` | CharField (len=50) | เลขที่ใบกำกับภาษี | blank |
| `tax_invoice_date` | DateField | วันที่ใบกำกับภาษี | null, blank |
| `has_receipt` | BooleanField | มีใบเสร็จ/ใบกำกับ |  |
| `claim_vat` | BooleanField | ปิดแล้ว VAT จะรวมในรายได้ |  |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `ReceiptVoucherAttachment`

- **Description:** ไฟล์แนบใบสำคัญรับ
- **DB table:** `accounting_receiptvoucherattachment`
- **Module:** การเงินและภาษี / ใบสำคัญรับ
- **Verbose name:** receipt voucher attachment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `voucher` | FK → ReceiptVoucher | voucher | indexed |
| `file` | FileField (len=100) | ไฟล์แนบ |  |
| `original_name` | CharField (len=255) | ชื่อไฟล์เดิม |  |
| `uploaded_at` | DateTimeField | วันเวลาที่อัปโหลด | blank |

### `ReceiptVoucherCollection`

- **Description:** รายการรับเงินของใบสำคัญรับ
- **DB table:** `accounting_receiptvouchercollection`
- **Module:** การเงินและภาษี / ใบสำคัญรับ
- **Verbose name:** receipt voucher collection

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `voucher` | FK → ReceiptVoucher | voucher | indexed |
| `rec_no` | CharField (len=30) | เลขที่การรับ |  |
| `pdate` | DateField | วันที่รับ |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `method` | CharField (len=50) | method | choices: เงินสด, โอนเงิน, เช็ค |
| `other_fees` | DecimalField (14,2) | ค่าธรรมเนียมโอน/ธนาคาร |  |
| `other_fee_label` | CharField (len=120) | ประเภทค่าธรรมเนียม | blank |
| `fee_account` | FK → Account | บัญชีค่าธรรมเนียม | null, blank, indexed |
| `dest_account` | FK → Account | รับเข้าบัญชี | indexed |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `note` | TextField | หมายเหตุ | blank |
| `attachment` | FileField (len=100) | หลักฐานการรับ | null, blank |
| `attachment_name` | CharField (len=255) | attachment name | blank |
| `is_void` | BooleanField | is void |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |

### `AiOcrSavedDocument`

- **Description:** เอกสารที่บันทึกจาก AI-OCR
- **DB table:** `accounting_aiocrsaveddocument`
- **Module:** การเงินและภาษี / AI-OCR
- **Verbose name:** เอกสาร AI-OCR ที่บันทึกค้าง

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `uploaded_by` | FK → User | uploaded by | null, blank, indexed |
| `file` | FileField (len=100) | ไฟล์แนบ |  |
| `original_name` | CharField (len=255) | ชื่อไฟล์เดิม |  |
| `content_type` | CharField (len=100) | MIME type ของไฟล์ | blank |
| `note` | CharField (len=255) | หมายเหตุ | blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: saved, processed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `processed_at` | DateTimeField | processed at | null, blank |

### `BankReconciliation`

- **Description:** หัวเอกสารกระทบยอดเงินฝากธนาคาร
- **DB table:** `accounting_bankreconciliation`
- **Module:** การเงินและภาษี / กระทบยอดธนาคาร
- **Verbose name:** งบกระทบยอดธนาคาร

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `account` | FK → Account | บัญชีเงินฝากธนาคาร | indexed |
| `statement_date` | DateField | วันที่ Statement |  |
| `statement_ending_balance` | DecimalField (14,2) | ยอดตาม Statement |  |
| `book_balance` | DecimalField (14,2) | ยอดตามบัญชี (ณ วัน Statement) |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: draft, completed, void |
| `note` | TextField | หมายเหตุ | blank |
| `statement_file` | FileField (len=100) | ไฟล์ Statement | null, blank |
| `created_by` | FK → User | ผู้ใช้ที่สร้าง | null, blank, indexed |
| `completed_by` | FK → User | completed by | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `completed_at` | DateTimeField | completed at | null, blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `BankClearedLine`

- **Description:** รายการที่ clear แล้วในงบธนาคาร
- **DB table:** `accounting_bankclearedline`
- **Module:** การเงินและภาษี / กระทบยอดธนาคาร
- **Verbose name:** รายการกระทบยอดแล้ว

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `reconciliation` | FK → BankReconciliation | reconciliation | indexed |
| `journal_line` | FK → JournalLine | journal line | indexed |
| `cleared_at` | DateTimeField | cleared at | blank |

### `BankReconciliationAdjustment`

- **Description:** รายการปรับปรุงกระทบยอด
- **DB table:** `accounting_bankreconciliationadjustment`
- **Module:** การเงินและภาษี / กระทบยอดธนาคาร
- **Verbose name:** รายการปรับกระทบยอด

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `reconciliation` | FK → BankReconciliation | reconciliation | indexed |
| `adj_type` | CharField (len=30) | ประเภท | choices: outstanding_deposit, outstanding_check, bank_charge, bank_interest, other_add, other_sub |
| `adj_date` | DateField | วันที่ | null, blank |
| `description` | CharField (len=255) | รายละเอียด |  |
| `amount` | DecimalField (14,2) | ใส่จำนวนบวกเสมอ — ทิศทางบวก/ลบขึ้นกับประเภท |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

## 9. Ecommerce / E-Shop

### `EcommerceProductCategory`

- **Description:** หมวดสินค้าหน้าร้านออนไลน์
- **DB table:** `accounting_ecommerceproductcategory`
- **Module:** Ecommerce / หมวดสินค้า
- **Verbose name:** หมวดสินค้า Ecommerce

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `name` | CharField (len=120) | ชื่อหมวด (ไทย) |  |
| `name_en` | CharField (len=120) | ชื่อหมวด (EN) | blank |
| `eyebrow` | CharField (len=120) | Eyebrow (ไทย) | blank |
| `eyebrow_en` | CharField (len=120) | Eyebrow (EN) | blank |
| `sort_order` | PositiveIntegerField | ลำดับ |  |
| `is_active` | BooleanField | สถานะใช้งาน |  |

### `ProductImage`

- **Description:** รูปภาพสินค้าสำหรับ E-Shop
- **DB table:** `accounting_productimage`
- **Module:** Ecommerce / สินค้า
- **Verbose name:** product image

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `product` | FK → Product | สินค้า/บริการ | indexed |
| `image` | FileField (len=100) | image |  |
| `sort_order` | PositiveIntegerField | sort order |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `OnlineOrder`

- **Description:** คำสั่งซื้อออนไลน์
- **DB table:** `accounting_onlineorder`
- **Module:** Ecommerce / คำสั่งซื้อ
- **Verbose name:** online order

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `order_no` | CharField (len=30) | order no | indexed |
| `customer_name` | CharField (len=255) | customer name | blank |
| `customer_email` | CharField (len=255) | customer email | blank |
| `customer_tax_id` | CharField (len=20) | เลขประจำตัวนิติบุคคล | blank |
| `customer_phone` | CharField (len=50) | customer phone | blank |
| `customer_address` | TextField | customer address | blank |
| `note` | TextField | หมายเหตุ | blank |
| `subtotal` | DecimalField (14,2) | ยอดก่อนภาษี |  |
| `total` | DecimalField (14,2) | ยอดรวม |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: pending, pending_approval, approved, cancelled |
| `payment_note` | CharField (len=255) | payment note | blank |
| `payment_slip` | FileField (len=100) | payment slip | null, blank |
| `approved_at` | DateTimeField | approved at | null, blank |
| `approved_by` | FK → User | approved by | null, blank, indexed |
| `approved_invoice` | FK → Invoice | approved invoice | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `OnlineOrderItem`

- **Description:** รายการในคำสั่งซื้อออนไลน์
- **DB table:** `accounting_onlineorderitem`
- **Module:** Ecommerce / คำสั่งซื้อ
- **Verbose name:** online order item

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `order` | FK → OnlineOrder | order | indexed |
| `product` | FK → Product | สินค้า/บริการ | indexed |
| `product_code` | CharField (len=50) | product code | blank |
| `product_name` | CharField (len=255) | product name | blank |
| `unit` | CharField (len=50) | หน่วยนับ | blank |
| `qty` | DecimalField (14,2) | จำนวน |  |
| `normal_price` | DecimalField (14,2) | normal price |  |
| `promo_price` | DecimalField (14,2) | promo price |  |
| `unit_price` | DecimalField (14,2) | ราคาต่อหน่วย |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |

### `EcommerceSetting`

- **Description:** ตั้งค่าหน้าร้านออนไลน์
- **DB table:** `accounting_ecommercesetting`
- **Module:** Ecommerce / ตั้งค่าร้าน
- **Verbose name:** ตั้งค่า Ecommerce

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `storefront_style` | CharField (len=30) | รูปแบบหน้าร้าน | choices: editorial, fresh_market, software |
| `is_active_style` | BooleanField | รูปแบบที่ใช้งานอยู่ |  |
| `store_name` | CharField (len=255) | store name | blank |
| `store_name_en` | CharField (len=255) | store name en | blank |
| `logo` | FileField (len=100) | logo | null, blank |
| `logo_height` | PositiveSmallIntegerField | ความสูงโลโก้บนแถบหัวหน้าร้าน (แนะนำ 24–96) |  |
| `brand_font` | CharField (len=80) | brand font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `brand_color` | CharField (len=20) | brand color | blank |
| `brand_size` | PositiveIntegerField | ขนาดตัวอักษรชื่อแบรนด์ (px) |  |
| `announcement_text` | CharField (len=255) | announcement text | blank |
| `announcement_text_en` | CharField (len=255) | announcement text en | blank |
| `ecommerce_vat_mode` | CharField (len=10) | ecommerce vat mode | blank, choices: inclusive, exclusive |
| `ecommerce_vat_rate_percent` | DecimalField (5,2) | ecommerce vat rate percent |  |
| `promptpay_mobile` | CharField (len=20) | promptpay mobile | blank |
| `promptpay_qr_image` | FileField (len=100) | promptpay qr image | null, blank |
| `nav_items` | TextField | เมนูภาษาไทย หนึ่งบรรทัดต่อเมนู เช่น หน้าแรก\|# | blank |
| `nav_items_en` | TextField | English nav, one line per item e.g. Home\|# | blank |
| `hero_image` | FileField (len=100) | hero image | null, blank |
| `hero_eyebrow` | CharField (len=120) | hero eyebrow | blank |
| `hero_eyebrow_en` | CharField (len=120) | hero eyebrow en | blank |
| `hero_title` | CharField (len=255) | hero title | blank |
| `hero_title_en` | CharField (len=255) | hero title en | blank |
| `hero_title_font` | CharField (len=80) | hero title font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `hero_title_color` | CharField (len=20) | hero title color | blank |
| `hero_title_size` | PositiveIntegerField | ขนาดตัวอักษร (px) |  |
| `hero_subtitle` | TextField | hero subtitle | blank |
| `hero_subtitle_en` | TextField | hero subtitle en | blank |
| `hero_subtitle_font` | CharField (len=80) | hero subtitle font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `hero_subtitle_color` | CharField (len=20) | hero subtitle color | blank |
| `hero_subtitle_size` | PositiveIntegerField | ขนาดตัวอักษร (px) |  |
| `hero_cta_label` | CharField (len=120) | hero cta label | blank |
| `hero_cta_label_en` | CharField (len=120) | hero cta label en | blank |
| `banner_1_order` | PositiveIntegerField | ลำดับ Banner 1 |  |
| `banner_1_title` | CharField (len=120) | banner 1 title | blank |
| `banner_1_title_en` | CharField (len=120) | banner 1 title en | blank |
| `banner_1_title_font` | CharField (len=80) | banner 1 title font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `banner_1_title_color` | CharField (len=20) | banner 1 title color | blank |
| `banner_1_title_size` | PositiveIntegerField | banner 1 title size |  |
| `banner_1_title_align` | CharField (len=10) | banner 1 title align | blank, choices: left, center, right |
| `banner_1_title_valign` | CharField (len=10) | banner 1 title valign | blank, choices: top, center, bottom |
| `banner_1_image` | FileField (len=100) | banner 1 image | null, blank |
| `banner_2_order` | PositiveIntegerField | ลำดับ Banner 2 |  |
| `banner_2_title` | CharField (len=120) | banner 2 title | blank |
| `banner_2_title_en` | CharField (len=120) | banner 2 title en | blank |
| `banner_2_title_font` | CharField (len=80) | banner 2 title font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `banner_2_title_color` | CharField (len=20) | banner 2 title color | blank |
| `banner_2_title_size` | PositiveIntegerField | banner 2 title size |  |
| `banner_2_title_align` | CharField (len=10) | banner 2 title align | blank, choices: left, center, right |
| `banner_2_title_valign` | CharField (len=10) | banner 2 title valign | blank, choices: top, center, bottom |
| `banner_2_image` | FileField (len=100) | banner 2 image | null, blank |
| `banner_3_order` | PositiveIntegerField | ลำดับ Banner 3 |  |
| `banner_3_title` | CharField (len=120) | banner 3 title | blank |
| `banner_3_title_en` | CharField (len=120) | banner 3 title en | blank |
| `banner_3_title_font` | CharField (len=80) | banner 3 title font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `banner_3_title_color` | CharField (len=20) | banner 3 title color | blank |
| `banner_3_title_size` | PositiveIntegerField | banner 3 title size |  |
| `banner_3_title_align` | CharField (len=10) | banner 3 title align | blank, choices: left, center, right |
| `banner_3_title_valign` | CharField (len=10) | banner 3 title valign | blank, choices: top, center, bottom |
| `banner_3_image` | FileField (len=100) | banner 3 image | null, blank |
| `banner_4_order` | PositiveIntegerField | ลำดับ Banner 4 |  |
| `banner_4_title` | CharField (len=120) | banner 4 title | blank |
| `banner_4_title_en` | CharField (len=120) | banner 4 title en | blank |
| `banner_4_title_font` | CharField (len=80) | banner 4 title font | blank, choices: Cormorant Garamond, Playfair Display, Inter, Montserrat, Lora, Roboto Slab, Prompt, Kanit… |
| `banner_4_title_color` | CharField (len=20) | banner 4 title color | blank |
| `banner_4_title_size` | PositiveIntegerField | banner 4 title size |  |
| `banner_4_title_align` | CharField (len=10) | banner 4 title align | blank, choices: left, center, right |
| `banner_4_title_valign` | CharField (len=10) | banner 4 title valign | blank, choices: top, center, bottom |
| `banner_4_image` | FileField (len=100) | banner 4 image | null, blank |
| `new_in_title` | CharField (len=120) | new in title | blank |
| `featured_title` | CharField (len=120) | featured title | blank |
| `featured_title_en` | CharField (len=120) | featured title en | blank |
| `featured_eyebrow` | CharField (len=120) | featured eyebrow | blank |
| `featured_eyebrow_en` | CharField (len=120) | featured eyebrow en | blank |
| `promo_1_eyebrow` | CharField (len=120) | promo 1 eyebrow | blank |
| `promo_1_title` | CharField (len=255) | promo 1 title | blank |
| `promo_1_image` | FileField (len=100) | promo 1 image | null, blank |
| `promo_2_eyebrow` | CharField (len=120) | promo 2 eyebrow | blank |
| `promo_2_title` | CharField (len=255) | promo 2 title | blank |
| `promo_2_image` | FileField (len=100) | promo 2 image | null, blank |
| `carousel_1_order` | PositiveIntegerField | ลำดับสไลด์ 1 |  |
| `carousel_1_image` | FileField (len=100) | carousel 1 image | null, blank |
| `carousel_1_title` | CharField (len=160) | carousel 1 title | blank |
| `carousel_1_title_en` | CharField (len=160) | carousel 1 title en | blank |
| `carousel_1_subtitle` | CharField (len=255) | carousel 1 subtitle | blank |
| `carousel_1_subtitle_en` | CharField (len=255) | carousel 1 subtitle en | blank |
| `carousel_2_order` | PositiveIntegerField | ลำดับสไลด์ 2 |  |
| `carousel_2_image` | FileField (len=100) | carousel 2 image | null, blank |
| `carousel_2_title` | CharField (len=160) | carousel 2 title | blank |
| `carousel_2_title_en` | CharField (len=160) | carousel 2 title en | blank |
| `carousel_2_subtitle` | CharField (len=255) | carousel 2 subtitle | blank |
| `carousel_2_subtitle_en` | CharField (len=255) | carousel 2 subtitle en | blank |
| `carousel_3_order` | PositiveIntegerField | ลำดับสไลด์ 3 |  |
| `carousel_3_image` | FileField (len=100) | carousel 3 image | null, blank |
| `carousel_3_title` | CharField (len=160) | carousel 3 title | blank |
| `carousel_3_title_en` | CharField (len=160) | carousel 3 title en | blank |
| `carousel_3_subtitle` | CharField (len=255) | carousel 3 subtitle | blank |
| `carousel_3_subtitle_en` | CharField (len=255) | carousel 3 subtitle en | blank |
| `carousel_interval_ms` | PositiveIntegerField | เวลาแสดงต่อสไลด์ เช่น 3000 = 3 วินาที |  |
| `world_title` | CharField (len=255) | world title | blank |
| `world_title_en` | CharField (len=255) | world title en | blank |
| `world_subtitle` | TextField | world subtitle | blank |
| `world_subtitle_en` | TextField | world subtitle en | blank |
| `world_cta_label` | CharField (len=120) | world cta label | blank |
| `world_cta_label_en` | CharField (len=120) | world cta label en | blank |
| `world_image` | FileField (len=100) | world image | null, blank |
| `service_1_order` | PositiveIntegerField | ลำดับ Service 1 |  |
| `service_1_title` | CharField (len=120) | service 1 title | blank |
| `service_1_title_en` | CharField (len=120) | service 1 title en | blank |
| `service_1_text` | CharField (len=255) | service 1 text | blank |
| `service_1_text_en` | CharField (len=255) | service 1 text en | blank |
| `service_2_order` | PositiveIntegerField | ลำดับ Service 2 |  |
| `service_2_title` | CharField (len=120) | service 2 title | blank |
| `service_2_title_en` | CharField (len=120) | service 2 title en | blank |
| `service_2_text` | CharField (len=255) | service 2 text | blank |
| `service_2_text_en` | CharField (len=255) | service 2 text en | blank |
| `service_3_order` | PositiveIntegerField | ลำดับ Service 3 |  |
| `service_3_title` | CharField (len=120) | service 3 title | blank |
| `service_3_title_en` | CharField (len=120) | service 3 title en | blank |
| `service_3_text` | CharField (len=255) | service 3 text | blank |
| `service_3_text_en` | CharField (len=255) | service 3 text en | blank |
| `service_4_order` | PositiveIntegerField | ลำดับ Service 4 |  |
| `service_4_title` | CharField (len=120) | service 4 title | blank |
| `service_4_title_en` | CharField (len=120) | service 4 title en | blank |
| `service_4_text` | CharField (len=255) | service 4 text | blank |
| `service_4_text_en` | CharField (len=255) | service 4 text en | blank |
| `about_title` | CharField (len=255) | about title | blank |
| `about_title_en` | CharField (len=255) | about title en | blank |
| `about_title_size` | PositiveIntegerField | ขนาดตัวอักษรหัวข้อ About บนหน้าร้าน (แนะนำ 24–72) |  |
| `about_text` | TextField | about text | blank |
| `about_text_en` | TextField | about text en | blank |
| `contact_text` | TextField | contact text | blank |
| `contact_text_en` | TextField | contact text en | blank |
| `newsletter_title` | CharField (len=120) | newsletter title | blank |
| `newsletter_title_en` | CharField (len=120) | newsletter title en | blank |
| `newsletter_text` | CharField (len=255) | newsletter text | blank |
| `newsletter_text_en` | CharField (len=255) | newsletter text en | blank |
| `footer_note` | CharField (len=255) | footer note | blank |
| `footer_note_en` | CharField (len=255) | footer note en | blank |
| `copyright_text` | CharField (len=255) | copyright text | blank |
| `copyright_text_en` | CharField (len=255) | copyright text en | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

### `EcommerceContactMessage`

- **Description:** ข้อความติดต่อจากหน้าร้านออนไลน์
- **DB table:** `accounting_ecommercecontactmessage`
- **Module:** Ecommerce / E-Shop
- **Verbose name:** ข้อความติดต่อ E-Shop

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `name` | CharField (len=120) | ชื่อ |  |
| `email` | CharField (len=254) | อีเมล |  |
| `phone` | CharField (len=40) | โทรศัพท์ | blank |
| `subject` | CharField (len=200) | subject | blank |
| `message` | TextField | message |  |
| `is_read` | BooleanField | is read |  |
| `email_sent` | BooleanField | email sent |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

## 10. เงินเดือนและพนักงาน

### `Employee`

- **Description:** ข้อมูลพนักงาน
- **DB table:** `accounting_employee`
- **Module:** เงินเดือน / พนักงาน

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `emp_no` | CharField (len=30) | emp no |  |
| `name` | CharField (len=255) | ชื่อ |  |
| `position` | CharField (len=100) | position |  |
| `department` | CharField (len=100) | department | blank |
| `employment_type` | CharField (len=20) | employment type | choices: monthly, daily |
| `salary` | DecimalField (14,2) | salary |  |
| `tax_id` | CharField (len=50) | เลขประจำตัวผู้เสียภาษี | blank |
| `bank_name` | CharField (len=100) | bank name | blank |
| `bank_account` | CharField (len=50) | bank account | blank |
| `start_date` | DateField | start date |  |
| `is_active` | BooleanField | สถานะใช้งาน |  |
| `address` | TextField | ที่อยู่ | blank |
| `phone` | CharField (len=50) | โทรศัพท์ | blank |
| `commute_type` | CharField (len=20) | วิธีเดินทาง | blank, choices: car, motorcycle, taxi, moto_taxi, bts_mrt, bus, other |
| `vehicle_brand` | CharField (len=100) | ยี่ห้อรถ | blank |
| `vehicle_age` | PositiveSmallIntegerField | อายุรถ (ปี) | null, blank |
| `fuel_type` | CharField (len=10) | ประเภทเชื้อเพลิง | blank, choices: benzin, diesel, lpg, ngv, ev |
| `commute_distance_km` | DecimalField (7,2) | ระยะทางบ้าน-ที่ทำงาน (KM) | null, blank |
| `annual_allowance` | DecimalField (12,2) | รวมค่าลดหย่อนส่วนตัว คู่สมรส บุตร ประกันชีวิต ฯลฯ (ค่าลดหย่อนส่วนตัว 60,000 บาท/ปี) |  |
| `deduct_social_security` | BooleanField | ยกเลิกเมื่อเป็นผู้บริหารหรือผู้ที่ไม่ต้องหักประกันสังคม |  |
| `pdpa_erased_at` | DateTimeField | ลบ/ปกปิดตาม PDPA เมื่อ | null, blank |
| `pdpa_retained_for_tax` | BooleanField | คงข้อมูลระบุตัวตนเพื่อเอกสารภาษี |  |

### `PayrollPeriod`

- **Description:** งวดเงินเดือน
- **DB table:** `accounting_payrollperiod`
- **Module:** เงินเดือน / งวด
- **Verbose name:** payroll period

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `month` | IntegerField | เดือน |  |
| `year` | IntegerField | ปี |  |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: draft, calculated, paid |
| `note` | TextField | หมายเหตุ | blank |

### `PayrollRecord`

- **Description:** รายการเงินเดือนต่อพนักงานต่องวด
- **DB table:** `accounting_payrollrecord`
- **Module:** เงินเดือน / รายการ
- **Verbose name:** payroll record

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `period` | FK → PayrollPeriod | งวด | indexed |
| `employee` | FK → Employee | พนักงาน | indexed |
| `basic_salary` | DecimalField (14,2) | basic salary |  |
| `overtime` | DecimalField (14,2) | overtime |  |
| `bonus` | DecimalField (14,2) | bonus |  |
| `allowance` | DecimalField (14,2) | allowance |  |
| `ssf_employee` | DecimalField (14,2) | ssf employee |  |
| `ssf_employer` | DecimalField (14,2) | ssf employer |  |
| `tax` | DecimalField (14,2) | tax |  |
| `other_deductions` | DecimalField (14,2) | other deductions |  |
| `net_salary` | DecimalField (14,2) | net salary |  |
| `pay_date` | DateField | pay date | null, blank |
| `note` | TextField | หมายเหตุ | blank |

### `PayrollPayment`

- **Description:** การจ่ายเงินเดือน
- **DB table:** `accounting_payrollpayment`
- **Module:** เงินเดือน / จ่ายเงินเดือน
- **Verbose name:** payroll payment

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `period` | FK → PayrollPeriod | งวด | indexed |
| `employee` | FK → Employee | พนักงาน | indexed |
| `payment_type` | CharField (len=20) | payment type | choices: salary, wage |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `days_worked` | IntegerField | จำนวนวันทำงานสำหรับพนักงานรายวัน |  |
| `calculation_date` | DateField | calculation date | blank |
| `note` | TextField | หมายเหตุ | blank |
| `withholding_tax` | DecimalField (14,2) | ภาษีหัก ณ ที่จ่าย |  |
| `social_security_deduction` | DecimalField (14,2) | หักประกันสังคม |  |
| `wht_remitted` | BooleanField | นำส่งภาษีแล้ว |  |
| `is_paid` | BooleanField | is paid |  |

## 11. ต้นทุนการผลิต (Job Costing)

### `JobOrder`

- **Description:** ใบสั่งงาน / โครงการผลิต
- **DB table:** `accounting_joborder`
- **Module:** ต้นทุนการผลิต / Job Order
- **Verbose name:** job order

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `job_no` | CharField (len=30) | เลขที่งาน |  |
| `customer` | FK → Customer | ลูกค้า | null, blank, indexed |
| `product` | FK → Product | สินค้าที่ผลิต | null, blank, indexed |
| `description` | CharField (len=500) | รายละเอียดงาน | blank |
| `qty_ordered` | DecimalField (14,2) | จำนวนที่สั่งผลิต |  |
| `start_date` | DateField | วันเริ่มงาน |  |
| `due_date` | DateField | กำหนดส่งมอบ | null, blank |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | choices: open, in_progress, completed, cancelled |
| `budget_amount` | DecimalField (14,2) | ประมาณการรายได้ |  |
| `note` | TextField | หมายเหตุ | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `JobOrderEmployee`

- **Description:** พนักงานที่ผูกกับใบสั่งงาน
- **DB table:** `accounting_joborderemployee`
- **Module:** ต้นทุนการผลิต / Job Order
- **Verbose name:** job order employee

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `job_order` | FK → JobOrder | ใบสั่งงานอ้างอิง | indexed |
| `employee` | FK → Employee | พนักงาน | indexed |
| `labor_rate` | DecimalField (14,2) | อัตราค่าแรง/ชม. |  |
| `planned_hours` | DecimalField (10,2) | ชั่วโมงแผน |  |
| `actual_hours` | DecimalField (10,2) | ชั่วโมงจริง |  |

### `JobCost`

- **Description:** รายการต้นทุนของใบสั่งงาน
- **DB table:** `accounting_jobcost`
- **Module:** ต้นทุนการผลิต / ต้นทุน
- **Verbose name:** job cost

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `job_order` | FK → JobOrder | ใบสั่งงานอ้างอิง | indexed |
| `employee` | FK → Employee | พนักงาน | null, blank, indexed |
| `cost_type` | CharField (len=20) | cost type | choices: material, labor, overhead, other |
| `cdate` | DateField | วันที่ |  |
| `description` | CharField (len=255) | รายละเอียด / คำอธิบาย | blank |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `ref_type` | CharField (len=50) | ref type | blank |
| `ref_id` | CharField (len=50) | ref id | blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |

### `OverheadPool`

- **Description:** กลุ่มค่าโสหุ้ย
- **DB table:** `accounting_overheadpool`
- **Module:** ต้นทุนการผลิต / Overhead
- **Verbose name:** overhead pool

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `code` | CharField (len=20) | รหัส |  |
| `name` | CharField (len=255) | ชื่อค่าโสหุ้ย |  |
| `allocation_base` | CharField (len=20) | allocation base | choices: direct_labor, direct_material, equal |
| `is_active` | BooleanField | สถานะใช้งาน |  |
| `note` | TextField | หมายเหตุ | blank |

### `OverheadPoolAccount`

- **Description:** บัญชีที่รวมในกลุ่มค่าโสหุ้ย
- **DB table:** `accounting_overheadpoolaccount`
- **Module:** ต้นทุนการผลิต / Overhead
- **Verbose name:** overhead pool account

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `pool` | FK → OverheadPool | pool | indexed |
| `account` | FK → Account | บัญชีในผังบัญชี | indexed |

### `OverheadAllocationRun`

- **Description:** รอบปันส่วนค่าโสหุ้ย
- **DB table:** `accounting_overheadallocationrun`
- **Module:** ต้นทุนการผลิต / Overhead
- **Verbose name:** overhead allocation run

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `pool` | FK → OverheadPool | pool | indexed |
| `period_month` | PositiveSmallIntegerField | period month |  |
| `period_year` | PositiveSmallIntegerField | period year |  |
| `allocation_date` | DateField | allocation date |  |
| `total_amount` | DecimalField (14,2) | total amount |  |
| `note` | TextField | หมายเหตุ | blank |
| `journal` | FK → Journal | สมุดรายวันอ้างอิง | null, blank, indexed |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |

### `OverheadAllocationLine`

- **Description:** ผลการปันส่วนค่าโสหุ้ยต่อ job
- **DB table:** `accounting_overheadallocationline`
- **Module:** ต้นทุนการผลิต / Overhead
- **Verbose name:** overhead allocation line

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `run` | FK → OverheadAllocationRun | run | indexed |
| `job_order` | FK → JobOrder | ใบสั่งงานอ้างอิง | indexed |
| `base_amount` | DecimalField (14,2) | ฐานจัดสรร |  |
| `allocation_rate` | DecimalField (8,4) | allocation rate |  |
| `amount` | DecimalField (14,2) | จำนวนเงิน |  |
| `job_cost` | FK → JobCost | job cost | null, blank, indexed |

## 12. ความปลอดภัย Audit และ PDPA

### `TenantActivityLog`

- **Description:** บันทึกกิจกรรมของผู้ใช้ใน tenant
- **DB table:** `accounting_tenantactivitylog`
- **Module:** ความปลอดภัย / Audit
- **Verbose name:** บันทึกกิจกรรม Tenant

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `user` | FK → User | ผู้ใช้ระบบ | null, blank, indexed |
| `username` | CharField (len=150) | username | blank |
| `category` | CharField (len=20) | category | indexed, choices: user, account, package, document |
| `action` | CharField (len=64) | action | indexed |
| `summary` | CharField (len=500) | summary |  |
| `object_type` | CharField (len=80) | object type | blank |
| `object_id` | CharField (len=80) | object id | blank |
| `object_label` | CharField (len=255) | object label | blank |
| `detail` | TextField | detail | blank |
| `ip_address` | CharField (len=64) | ip address | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank, indexed |

### `TaxAuditTrail`

- **Description:** Audit trail สำหรับเอกสารภาษี
- **DB table:** `accounting_taxaudittrail`
- **Module:** ความปลอดภัย / Audit
- **Verbose name:** Audit Trail (ภาษี/บัญชี)

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | indexed |
| `user` | FK → User | ผู้ใช้ระบบ | null, blank, indexed |
| `username` | CharField (len=150) | username | blank |
| `action` | CharField (len=20) | action | indexed, choices: create, update, adjust, reverse, delete_blocked |
| `scopes` | CharField (len=80) | comma-separated: sales_vat,purchase_vat,wht,gl | blank |
| `object_type` | CharField (len=80) | object type | indexed |
| `object_id` | CharField (len=80) | object id | blank, indexed |
| `object_label` | CharField (len=255) | object label | blank |
| `summary` | CharField (len=500) | summary |  |
| `reason` | TextField | จำเป็นสำหรับรายการปรับปรุง / กลับรายการ ตามข้อกำหนดกรมสรรพากร | blank |
| `before_data` | JSONField | before data | null, blank |
| `after_data` | JSONField | after data | null, blank |
| `ip_address` | CharField (len=64) | ip address | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank, indexed |

### `ConsentRecord`

- **Description:** บันทึกความยินยอม PDPA
- **DB table:** `accounting_consentrecord`
- **Module:** ความปลอดภัย / PDPA
- **Verbose name:** บันทึกความยินยอม (PDPA)

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `purpose` | CharField (len=40) | purpose | indexed, choices: signup, checkout, ocr, package_payment, dsar_export, dsar_erase |
| `granted` | BooleanField | granted |  |
| `privacy_version` | CharField (len=20) | privacy version | blank |
| `terms_version` | CharField (len=20) | terms version | blank |
| `subject_name` | CharField (len=255) | subject name | blank |
| `subject_email` | CharField (len=254) | subject email | blank |
| `subject_phone` | CharField (len=40) | subject phone | blank |
| `user` | FK → User | ผู้ใช้ระบบ | null, blank, indexed |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `ip_address` | CharField (len=64) | ip address | blank |
| `user_agent` | CharField (len=500) | user agent | blank |
| `evidence` | CharField (len=255) | เช่น accepted_privacy+accepted_terms / checkbox_ocr | blank |
| `source_path` | CharField (len=255) | source path | blank |
| `related_object_type` | CharField (len=60) | related object type | blank |
| `related_object_id` | CharField (len=60) | related object id | blank |
| `meta` | JSONField | meta | blank |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank, indexed |

### `SecurityIncident`

- **Description:** เหตุการณ์ด้านความปลอดภัย (นาฬิกา 72 ชม.)
- **DB table:** `accounting_securityincident`
- **Module:** ความปลอดภัย / PDPA
- **Verbose name:** เหตุการณ์ความปลอดภัย

| Data name (Field) | Type | Description | Constraints / Notes |
|-------------------|------|-------------|---------------------|
| `id` | BigAutoField | คีย์หลัก (auto) | PK, blank |
| `tenant` | FK → Tenant | บริษัท (tenant) เจ้าของข้อมูล | null, blank, indexed |
| `category` | CharField (len=40) | category | indexed, choices: bulk_export, unusual_login, privilege_escalation, threshold_breach |
| `severity` | CharField (len=20) | severity | indexed, choices: low, medium, high, critical |
| `title` | CharField (len=255) | title |  |
| `summary` | TextField | summary | blank |
| `detail` | JSONField | detail | blank |
| `detected_at` | DateTimeField | detected at | indexed |
| `notified_at` | DateTimeField | notified at | null, blank, indexed |
| `notification_status` | CharField (len=40) | notification status | blank |
| `notification_results` | JSONField | notification results | blank |
| `timeline` | JSONField | timeline | blank |
| `actor_user` | FK → User | actor user | null, blank, indexed |
| `actor_username` | CharField (len=150) | actor username | blank |
| `ip_address` | CharField (len=64) | ip address | blank |
| `record_count` | PositiveIntegerField | record count |  |
| `threshold_key` | CharField (len=80) | threshold key | blank, indexed |
| `status` | CharField (len=20) | สถานะเอกสารหรือรายการ | indexed, choices: open, pending_review, acknowledged, resolved |
| `last_escalation_at` | DateTimeField | ครั้งล่าสุดที่ส่ง escalation เมื่อใกล้ครบ 72 ชม. | null, blank, indexed |
| `escalation_count` | PositiveIntegerField | จำนวนครั้งที่ escalate |  |
| `created_at` | DateTimeField | วันเวลาที่สร้างรายการ | blank |
| `updated_at` | DateTimeField | วันเวลาที่แก้ไขล่าสุด | blank |

---

## หมายเหตุ

| หัวข้อ | คำอธิบาย |
|--------|----------|
| Multi-tenant | ข้อมูลธุรกิจอยู่ต่อ tenant; ตารางแพลตฟอร์มบางส่วนอยู่ DB กลาง |
| Soft conventions | เอกสารขาย/ซื้อมักมีเลขที่, วันที่, สถานะ, ลูกค้า/ผู้ขาย, ยอดเงิน, VAT |
| GL link | หลายเอกสารโพสต์เข้า `Journal` / `JournalLine` เมื่อยืนยัน |
| Feature gate | การมองเห็นโมดูลขึ้นกับ Feature key + CRUD ใน `UserFeaturePermission` / Package |
| สร้างเอกสารนี้ | `python scripts/generate_data_dictionary.py` |
