"""
สร้างไฟล์ PowerPoint Tutorial สำหรับ Managerial Accounting
รัน: python scripts/build_tutorial_pptx.py
"""
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

BASE_DIR = Path(__file__).resolve().parent.parent
ASSETS = BASE_DIR / 'assets' / 'tutorial'
OUTPUT = BASE_DIR / 'assets' / 'Managerial_Accounting_Tutorial.pptx'

PRIMARY = RGBColor(0x17, 0x38, 0x5D)
ACCENT = RGBColor(0xF5, 0xB8, 0x2E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DARK = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x64, 0x74, 0x8B)
FONT = 'Tahoma'


def _set_slide_bg(slide, rgb=PRIMARY):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb


def _add_textbox(slide, left, top, width, height, text, size=18, bold=False,
                 color=DARK, align=PP_ALIGN.LEFT, font=FONT):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = MSO_ANCHOR.TOP
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.name = font
    p.font.color.rgb = color
    p.alignment = align
    return box


def _add_bullets(slide, left, top, width, height, title, items, title_size=22, body_size=16):
    box = slide.shapes.add_textbox(left, top, width, height)
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    if title:
        p.text = title
        p.font.size = Pt(title_size)
        p.font.bold = True
        p.font.name = FONT
        p.font.color.rgb = PRIMARY
        p.space_after = Pt(10)
        first = False
    else:
        p.text = items[0] if items else ''
        p.level = 0
        p.font.size = Pt(body_size)
        p.font.name = FONT
        p.font.color.rgb = DARK
        p.space_after = Pt(6)
        items = items[1:]
        first = True
    for item in items:
        bp = tf.add_paragraph()
        bp.text = item
        bp.level = 0
        bp.font.size = Pt(body_size)
        bp.font.name = FONT
        bp.font.color.rgb = DARK
        bp.space_after = Pt(6)
    return box


def _add_image_slide(prs, layout_idx, image_name, title, bullets):
    slide = prs.slides.add_slide(prs.slide_layouts[layout_idx])
    _set_slide_bg(slide, WHITE)
    path = ASSETS / image_name
    if path.exists():
        slide.shapes.add_picture(str(path), Inches(0.5), Inches(1.0), width=Inches(6.2))
        _add_bullets(slide, Inches(6.9), Inches(0.6), Inches(6.0), Inches(6.2), title, bullets)
    else:
        _add_bullets(slide, Inches(0.6), Inches(1.0), Inches(12.0), Inches(5.5), title, bullets)
    _add_footer_bar(slide, title)
    return slide


def _add_title_slide(prs, title, subtitle, image_name=None):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, PRIMARY)
    if image_name:
        path = ASSETS / image_name
        if path.exists():
            slide.shapes.add_picture(str(path), Inches(0), Inches(0), width=Inches(13.333))
            overlay = slide.shapes.add_shape(1, Inches(0), Inches(0), Inches(13.333), Inches(7.5))
            overlay.fill.solid()
            overlay.fill.fore_color.rgb = PRIMARY
            overlay.fill.transparency = 0.35
            overlay.line.fill.background()
    _add_textbox(slide, Inches(0.8), Inches(2.2), Inches(11.5), Inches(1.2),
                 title, size=40, bold=True, color=WHITE, align=PP_ALIGN.LEFT)
    _add_textbox(slide, Inches(0.8), Inches(3.5), Inches(11.0), Inches(1.5),
                 subtitle, size=20, color=WHITE, align=PP_ALIGN.LEFT)
    bar = slide.shapes.add_shape(1, Inches(0.8), Inches(5.2), Inches(2.5), Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = ACCENT
    bar.line.fill.background()
    return slide


def _add_content_slide(prs, title, bullets, subtitle=None):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, WHITE)
    _add_textbox(slide, Inches(0.6), Inches(0.35), Inches(12.0), Inches(0.7),
                 title, size=28, bold=True, color=PRIMARY)
    if subtitle:
        _add_textbox(slide, Inches(0.6), Inches(1.0), Inches(12.0), Inches(0.5),
                     subtitle, size=14, color=MUTED)
        top = Inches(1.55)
    else:
        top = Inches(1.15)
    _add_bullets(slide, Inches(0.7), top, Inches(12.0), Inches(5.5), '', bullets, body_size=17)
    _add_footer_bar(slide, title)
    return slide


def _add_two_column_slide(prs, title, left_title, left_items, right_title, right_items):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    _set_slide_bg(slide, WHITE)
    _add_textbox(slide, Inches(0.6), Inches(0.35), Inches(12.0), Inches(0.7),
                 title, size=28, bold=True, color=PRIMARY)
    _add_bullets(slide, Inches(0.6), Inches(1.2), Inches(5.9), Inches(5.8), left_title, left_items)
    _add_bullets(slide, Inches(6.8), Inches(1.2), Inches(5.9), Inches(5.8), right_title, right_items)
    _add_footer_bar(slide, title)
    return slide


def _add_footer_bar(slide, title):
    bar = slide.shapes.add_shape(1, Inches(0), Inches(7.1), Inches(13.333), Inches(0.4))
    bar.fill.solid()
    bar.fill.fore_color.rgb = PRIMARY
    bar.line.fill.background()
    _add_textbox(slide, Inches(0.5), Inches(7.12), Inches(10), Inches(0.35),
                 'Managerial Accounting — Tutorial', size=10, color=WHITE)
    _add_textbox(slide, Inches(9.5), Inches(7.12), Inches(3.5), Inches(0.35),
                 title[:40], size=10, color=WHITE, align=PP_ALIGN.RIGHT)


def build():
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)

    # 1 ปก
    _add_title_slide(
        prs,
        'Managerial Accounting',
        'คู่มือ Tutorial — หลักการทำงานและฟีเจอร์ของระบบบัญชีบริหาร\nDjango 5 · Multi-Tenant · ภาษีไทย · RD Prep',
        'tutorial_cover.png',
    )

    # 2 สารบัญ
    _add_content_slide(prs, 'สารบัญ', [
        '1. ภาพรวมระบบและสถาปัตยกรรม',
        '2. การเริ่มต้นใช้งาน — Login, Tenant, ปีงบประมาณ',
        '3. เมนูหลักและ Dashboard',
        '4. ตั้งค่า — บริษัท, ผังบัญชี, สินทรัพย์ถาวร',
        '5. บันทึกบัญชี — Journal ด้วยตนเอง / อัตโนมัติ / AI',
        '6. ลูกค้า สินค้า สต็อค และรายงานสินค้า',
        '7. การขาย — ใบเสนอราคา ใบกำกับ รับชำระ',
        '8. การซื้อ — เจ้าหนี้ หัก ณ ที่จ่าย',
        '9. การเงิน — รับจ่าย มัดจำ เงินเดือน',
        '10. ภาษี — VAT, หัก ณ ที่จ่าย, ส่งออก RD Prep',
        '11. รายงานวิเคราะห์ — Aging, งบการเงิน, Job Costing',
        '12. แนวทางปฏิบัติและทรัพยากร',
    ])

    # 3 ภาพรวม
    _add_content_slide(prs, 'ภาพรวมระบบ', [
        'Managerial Accounting เป็นเว็บแอปบัญชีบริหารสำหรับ SME ไทย',
        'รองรับหลาย Tenant (หลายบริษัท) แยกข้อมูลตามองค์กร',
        'ครอบคลุมตั้งแต่เอกสารธุรกิจ → บันทึกบัญชี → ภาษี → งบการเงิน',
        'ออกแบบสำหรับบัญชีไทย: VAT 7%, หัก ณ ที่จ่าย, ประกันสังคม, ภ.พ.30, ภ.ง.ด.',
        'ส่งออกไฟล์ RD Prep สำหรับอัปโหลดกรมสรรพากรได้โดยตรง',
        'มี Job Costing สำหรับธุรกิจผลิต และรายงานวิเคราะห์ธุรกิจ',
    ], subtitle='ระบบบัญชีครบวงจรบน Django 5 + PostgreSQL')

    # 4 สถาปัตยกรรม
    _add_two_column_slide(
        prs,
        'สถาปัตยกรรมหลัก',
        'โครงสร้างข้อมูล',
        [
            'Tenant — แยกข้อมูลแต่ละบริษัท',
            'Fiscal Year — ปีงบประมาณที่เลือกใช้',
            'User + Profile — ผูกผู้ใช้กับ Tenant',
            'ทุกเอกสารกรองตาม Tenant อัตโนมัติ',
            'URL รูปแบบ /{tenant_slug}/...',
        ],
        'หลักการบันทึกบัญชี',
        [
            'เอกสารธุรกิจ → สร้าง Journal อัตโนมัติ',
            'Journal Line — เดบิต/เครดิตต่อบัญชี',
            'Double-entry — ยอดเดบิต = เครดิต',
            'เลือกบัญชีจาก dropdown ก่อนบันทึก',
            'รายงานดึงจาก Journal + ผังบัญชี',
        ],
    )

    # 5 เริ่มต้น
    _add_content_slide(prs, 'การเริ่มต้นใช้งาน', [
        '1. เข้าสู่ระบบด้วย Username / Password',
        '2. ระบบนำไปยัง Tenant ที่กำหนดใน User Profile',
        '3. เลือกปีงบประมาณจากแถบด้านซ้าย (หรือสร้างใหม่ที่เมนูปีงบประมาณ)',
        '4. ตั้งค่าบริษัท: ชื่อ, เลขผู้เสียภาษี 13 หลัก, อัตรา VAT, ประกันสังคม',
        '5. ตรวจผังบัญชี — นำเข้า/ส่งออก Excel ได้',
        '6. เพิ่มลูกค้า คู่ค้า และสินค้า/บริการ',
        '7. พร้อมบันทึกเอกสารขาย-ซื้อและรายงานภาษี',
    ], subtitle='Checklist ก่อนใช้งานจริง')

    # 6 Dashboard
    _add_image_slide(
        prs, 6, 'tutorial_dashboard.png',
        'Dashboard — ภาพรวมการเงิน',
        [
            'KPI: เงินสด, รายได้, กำไร, สต็อค, ลูกหนี้, เจ้าหนี้',
            'กราฟยอดขาย กระแสเงินสด รับชำระ ค่าใช้จ่าย จ่ายชำระ',
            'เลือกช่วงเวลา: เดือนนี้, 3/6/12 เดือน, ปีที่แล้ว',
            'ลิงก์ไป AR Aging และศูนย์การเงิน/ภาษี',
            'รายการ Journal และใบค้างชำระล่าสุด',
        ],
    )

    # 7 เมนู
    _add_two_column_slide(
        prs,
        'โครงสร้างเมนูหลัก',
        'กลุ่มเมนู (แถบซ้าย)',
        [
            'หน้าหลัก — Dashboard',
            'ตั้งค่า — บริษัท, ผังบัญชี, สินทรัพย์',
            'บันทึกบัญชี — Journal, Auto Journal',
            'ลูกค้า & สินค้า — Contacts, สต็อค, รายงานสินค้า',
            'การขาย / การซื้อ',
            'ต้นทุนการผลิต — Job Orders',
            'การเงิน — รับจ่าย, มัดจำ, ค่าจ้าง, ภาษี',
            'รายงานและการวิเคราะห์',
        ],
        'ฟีเจอร์เด่น',
        [
            'ซ่อน/ขยายเมนูได้',
            'Quick Tutorial modal',
            'AI Accounting Advisor (มุมล่างขวา)',
            'เลือกปีงบประมาณทุกหน้า',
            'ธีมสีปรับได้ในตั้งค่าบริษัท',
        ],
    )

    # 8 ตั้งค่า
    _add_content_slide(prs, 'ตั้งค่าบริษัท & ผังบัญชี', [
        'ตั้งค่าบริษัท: ข้อมูลทะเบียน, เลขผู้เสียภาษี, VAT %, ประกันสังคม',
        'Job Costing เชื่อมโยง GL — เปิด/ปิดตามนโยบาย',
        'ผังบัญชี: รหัส, ชื่อ, ประเภท, ด้านปกติ, ยอดยกมา',
        'นำเข้า/ส่งออกผังบัญชี Excel, ตั้งงบประมาณรายบัญชี',
        'Financial Statement Mapping — จัดกลุ่มบัญชีในงบการเงิน',
        'ทะเบียนสินทรัพย์ถาวร — คำนวณค่าเสื่อมเส้นตรง',
    ])

    # 9 Journal
    _add_content_slide(prs, 'บันทึกบัญชี (Journal)', [
        'บันทึกรายการ — สร้าง Journal แบบ Manual พร้อมหลายบรรทัด',
        'บันทึกอัตโนมัติ — จากเอกสารที่มีรูปแบบชัดเจน',
        'AI Accounting Advisor — ช่วยร่างเดบิต/เครดิต (ต้องตรวจก่อนบันทึก)',
        'ทุก Journal มี entry_no, วันที่, คำอธิบาย, อ้างอิงเอกสาร',
        'ตรวจสมดุล: ยอดเดบิตรวม = ยอดเครดิตรวมเสมอ',
        'ดูสมุดบัญชีแยกประเภท (Ledger) และ Export Excel รายบัญชี',
    ])

    # 10 สต็อค
    _add_image_slide(
        prs, 6, 'tutorial_inventory.png',
        'สต็อคสินค้า & รายงาน',
        [
            'จัดการสินค้า/บริการ: รหัส, ราคา, ต้นทุน, จุดสั่งซื้อ',
            'Stock Movement: รับเข้า, จ่ายออก, ปรับปรุง',
            'รายงานสินค้า: คงเหลือ, มูลค่าสต็อค, สถานที่จัดเก็บ',
            'สินค้าไม่เคลื่อนไหว 12 เดือน',
            'สินค้าค้างสต็อค 24 เดือน',
            'Stock Aging — วิเคราะห์อายุสต็อค',
        ],
    )

    # 11 ขาย
    _add_image_slide(
        prs, 6, 'tutorial_workflow.png',
        'ขั้นตอนการขาย',
        [
            'สร้างใบเสนอราคา → แปลงเป็นใบกำกับ/Invoice',
            'หรือออก Invoice โดยตรงจากรายการขาย',
            'ระบบคำนวณ VAT (Inclusive/Exclusive)',
            'เลือกบัญชีลูกหนี้ รายได้ ภาษีขาย COGS ก่อนบันทึก',
            'พิมพ์: ใบกำกับ, ใบวางบิล, ใบส่งของ, ใบเสร็จ',
            'รับชำระ → อัปเดตสถานะ → สร้าง Journal',
            'ออกหนังสือรับรองหัก ณ ที่จ่าย (ภงด.3) ได้',
        ],
    )

    # 12 ซื้อ
    _add_content_slide(prs, 'การซื้อ & เจ้าหนี้', [
        'บันทึก Purchase พร้อมรายการสินค้า/บริการและ VAT',
        'เลือกบัญชี: สินค้าคงเหลือ, ค่าใช้จ่าย, ภาษีซื้อ, เจ้าหนี้',
        'จ่ายเงินเจ้าหนี้ผ่านเมนูรับ-จ่ายชำระ',
        'สร้างหนังสือรับรองหัก ณ ที่จ่าย (ภงด.53) จากใบซื้อ',
        'ค่าไฟฟ้า (KWH) — บันทึกหน่วยไฟและค่าใช้จ่าย',
        'เครดิต/เดบิตโน้ต — ปรับมูลค่าจากใบกำกับเดิม',
    ])

    # 13 การเงิน
    _add_two_column_slide(
        prs,
        'การเงิน — รับจ่าย & มัดจำ',
        'รับ-จ่ายชำระ',
        [
            'รับเงินจากลูกหนี้ (ตัด Invoice)',
            'จ่ายเงินให้เจ้าหนี้ (ตัด Purchase)',
            'รองรับโอน เงินสด เช็ค บัตร',
            'หัก ณ ที่จ่ายตอนรับชำระได้',
            'สร้าง Journal อัตโนมัติ',
        ],
        'เงินมัดจำ',
        [
            'เงินมัดจำลูกค้า — รับ, ตัดเข้า Invoice, คืน',
            'จ่ายเงินมัดจำเจ้าหนี้ — จ่าย, ตัดเข้าใบซื้อ, คืน',
            'ติดตามยอดคงเหลือและสถานะ',
            'พิมพ์ใบรับ/ใบจ่ายมัดจำ',
            'ลงบัญชีบัญชีมัดจำ (2205) อัตโนมัติ',
        ],
    )

    # 14 เงินเดือน
    _add_content_slide(prs, 'ค่าจ้าง & ภาษีเงินเดือน', [
        'จัดการพนักงาน: เงินเดือน, เลขผู้เสียภาษี, ค่าลดหย่อน',
        'สร้างงวด Payroll รายเดือน',
        'คำนวณเงินเดือน/ค่าแรง ภาษีหัก ณ ที่จ่าย ประกันสังคม',
        'อัตราภาษีเงินได้บุคคลธรรมดาแบบขั้นบันได',
        'พิมพ์สลิปเงินเดือน',
        'รายการเงินเดือน → ส่งออก ภ.ง.ด.1 ผ่าน RD Prep',
        'ทำเครื่องหมายนำส่งภาษีเมื่อดำเนินการแล้ว',
    ])

    # 15 VAT
    _add_content_slide(prs, 'ภาษีมูลค่าเพิ่ม (ภ.พ.30)', [
        'รายงานภาษีซื้อ-ภาษีขาย รายเดือน',
        'ดึงจาก Invoice (ขาย) และ Purchase (ซื้อ) ในเดือนที่เลือก',
        'สรุปยอดขาย ภาษีขาย ภาษีซื้อ VAT สุทธิ',
        'Export Excel, PDF แบบฟอร์มภาษีขาย/ซื้อ',
        'ปรับตำแหน่งข้อมูลบน PDF แบบฟอร์มได้',
        'ส่งออก RD Prep: vat_summary_rd_prep.txt + ใบแนบ',
        'สาขาสำนักงานใหญ่ VAT: 00000 (5 หลัก)',
    ])

    # 16 WHT
    _add_content_slide(prs, 'ภาษีหัก ณ ที่จ่าย', [
        'ภ.ง.ด.3 — บุคคลธรรมดา (จากหนังสือรับรอง)',
        'ภ.ง.ด.53 — นิติบุคคล (จากหนังสือรับรอง)',
        'ภ.ง.ด.1 — เงินเดือน (จาก Payroll)',
        'สร้างหนังสือรับรองจากรับชำระหรือใบซื้อ',
        'รายงานรายเดือนแยกแท็บ ภ.ง.ด.1 / 3 / 53',
        'ส่งออก pnd1/3/53_rd_prep.txt',
        'สาขาสำนักงานใหญ่ หัก ณ ที่จ่าย: 000000 (6 หลัก)',
    ])

    # 17 RD Prep
    _add_image_slide(
        prs, 6, 'tutorial_rdprep.png',
        'ส่งออก RD Prep — กรมสรรพากร',
        [
            'ศูนย์การเงินและภาษี — จุดรวมดาวน์โหลด',
            'ZIP รวม: โฟลเดอร์ vat/ + wht/ + README',
            'รูปแบบไฟล์: .txt ตัวคั่น | (pipe)',
            'บรรทัดแรก = ชื่อคอลัมน์',
            'วันที่ในไฟล์: dd/mm/yyyy (ปี พ.ศ.)',
            'ตั้งค่า RD Prep: ตัวคั่น | , เปิดบรรทัดแรกเป็นหัวคอลัมน์',
            'ตรวจยอดและเลขผู้เสียภาษีก่อนยื่นแบบ',
        ],
    )

    # 18 Aging
    _add_two_column_slide(
        prs,
        'ลูกหนี้ & Aging',
        'รายงานลูกหนี้',
        [
            'ลูกหนี้/ขาย — ใบค้างชำระ',
            'AR Aging — แยกช่วงอายุหนี้',
            'ยังไม่ครบ / 1-30 / 31-60 / 61-90 / >90 วัน',
            'สรุปตามลูกค้า + รายละเอียดใบกำกับ',
            'จาก Invoice status = issued',
        ],
        'เจ้าหนี้ & วิเคราะห์',
        [
            'AP Aging — ใบซื้อค้างชำระ',
            'วิเคราะห์ยอดขายตามลูกค้า/สินค้า/เดือน',
            'งบประมาณ vs จริง (Variance)',
            'ภาพรวมวิเคราะห์ — KPI ศูนย์กลาง',
            'Dashboard กราฟตามช่วงเวลา',
        ],
    )

    # 19 งบการเงิน
    _add_content_slide(prs, 'งบการเงิน & รายงาน', [
        'งบทดลอง (Trial Balance) — Export Excel/PDF',
        'งบกำไร-ขาดทุน — เทียบงบประมาณ, % รายได้',
        'งบดุล (Balance Sheet)',
        'งบกระแสเงินสด (Cash Flow)',
        'โหมด Default หรือ Financial Statement Mapping',
        'รายงานภาษีซื้อ-ขายรายเดือน',
        'สมุดบัญชีแยกประเภท Export Excel',
    ])

    # 20 Job Costing
    _add_image_slide(
        prs, 6, 'tutorial_jobcost.png',
        'Job Costing — ต้นทุนการผลิต',
        [
            'สร้างใบสั่งงาน (Job Order)',
            'บันทึกต้นทุน: วัตถุดิบ, ค่าแรง, โสหุ้ย, อื่นๆ',
            'เบิกวัตถุดิบจากสต็อคเข้างาน',
            'ค่าโสหุ้ย (Overhead Pool) + จัดสรรตามงาน',
            'เชื่อมโยง GL (ถ้าเปิดในตั้งค่าบริษัท)',
            'รายงานกำไรต่องาน — สรุป/แยกรายการ',
            'Export PDF รายงาน Job Costing',
        ],
    )

    # 21 AI
    _add_content_slide(prs, 'AI Accounting Advisor', [
        'ปุ่ม AI มุมล่างขวาของทุกหน้า',
        'ถามเรื่องการลงบัญชี ภาษี งบการเงิน — พิมพ์ หรือกดไมค์พูด (พื้นเขียว = เปิด, ปุ่มหยุดพื้นแดง = ปิด)',
        'ช่วยร่าง Journal entry (ต้องตรวจก่อนบันทึก)',
        'ตั้งค่า Webhook URL ใน Django Admin',
        'ระบุเงื่อนไขในคำถาม: VAT 7%, หัก ณ ที่จ่าย, เงินสด',
        'AI เป็นผู้ช่วย — ไม่ใช่ผู้อนุมัติบัญชี',
    ])

    # 22 ขั้นตอน RD Prep
    _add_content_slide(prs, 'ขั้นตอนยื่นภาษีผ่าน RD Prep (รายเดือน)', [
        '1. ตรวจเอกสารในเดือน: ใบกำกับ, หนังสือรับรอง, เงินเดือน',
        '2. เปิดศูนย์การเงินและภาษี → เลือกเดือน',
        '3. ตรวจยอด ภ.พ.30 และรายการ ภ.ง.ด.',
        '4. ดาวน์โหลด ZIP รวม หรือไฟล์แยกตามแบบ',
        '5. เปิด RD Prep → นำเข้าไฟล์ .txt',
        '6. ตั้งตัวคั่น | และบรรทัดแรกเป็นชื่อคอลัมน์',
        '7. ตรวจสอบยอดก่อนส่งแบบอิเล็กทรอนิกส์',
    ])

    # 23 แนวทาง
    _add_content_slide(prs, 'แนวทางปฏิบัติที่ดี', [
        'ตั้งเลขผู้เสียภาษี 13 หลักในลูกค้า/คู่ค้า/พนักงานให้ครบ',
        'ตรวจ Journal สมดุลก่อนปิดงวดทุกครั้ง',
        'ไม่ลบเอกสารหลังส่งภาษี — ใช้เครดิต/เดบิตโน้ตแทน',
        'สำรองฐานข้อมูล PostgreSQL เป็นประจำ',
        'ใช้ปีงบประมาณให้ถูกต้องก่อนออกรายงาน',
        'ตรวจ AR/AP Aging ทุกสิ้นเดือน',
        'อ่านคู่มือ HTML: /manual-accounting.html',
    ])

    # 24 ทรัพยากร
    _add_two_column_slide(
        prs,
        'ทรัพยากรและเอกสาร',
        'ในระบบ',
        [
            'Quick Tutorial (ปุ่มเหลืองแถบซ้าย)',
            'คู่มือ HTML — manual-accounting.html',
            'ศูนย์การเงินและภาษี — /finance/',
            'Download Document (superuser)',
            'App Version & Release Notes',
        ],
        'ไฟล์ส่งออกหลัก',
        [
            'vat_summary_rd_prep.txt',
            'rdprep_sales/purchase_vat_*.txt',
            'pnd1/3/53_rd_prep.txt',
            'rdprep_all_YYYY-MM.zip (รวม)',
            'งบการเงิน Excel/PDF',
            'Job Cost Report PDF',
        ],
    )

    # 25 ปิด
    _add_title_slide(
        prs,
        'ขอบคุณ',
        'Managerial Accounting — ระบบบัญชีบริหารครบวงจร\nคู่มือ HTML · Tutorial PowerPoint · RD Prep Export',
        'tutorial_cover.png',
    )

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUTPUT))
    print(f'Saved: {OUTPUT}')
    print(f'Slides: {len(prs.slides)}')


if __name__ == '__main__':
    build()
