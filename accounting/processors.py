"""External personal-data processors inventory (PDPA / DPA)."""

from __future__ import annotations

from django.conf import settings


def _configured_ocr_webhook_url():
    try:
        from .models import AppSetting
        db_url = (getattr(AppSetting.get_singleton(), 'ai_ocr_webhook_url', '') or '').strip()
        if db_url:
            return db_url
    except Exception:
        pass
    return (getattr(settings, 'N8N_INVOICE_OCR_WEBHOOK_URL', '') or '').strip()


def external_processors():
    """Return the list of sub-processors Biz-Flow may use."""
    ocr_url = _configured_ocr_webhook_url()
    site = (getattr(settings, 'SITE_URL', '') or 'https://biz-flow.org').rstrip('/')
    return [
        {
            'key': 'hosting',
            'name': 'ผู้ให้บริการโฮสติ้ง / คลาวด์เซิร์ฟเวอร์',
            'role': 'ผู้ประมวลผล',
            'purpose': 'เก็บและประมวลผลระบบบัญชีออนไลน์ ฐานข้อมูล ไฟล์ และบันทึกการทำงาน',
            'data_categories': 'ข้อมูลบัญชีองค์กร ผู้ใช้ ลูกค้า/ผู้ขาย พนักงาน เอกสารธุรกิจ',
            'location': 'เซิร์ฟเวอร์ที่ผู้ให้บริการกำหนด (ปัจจุบัน: โครงสร้างคลาวด์ของ Biz-Flow)',
            'transfer_safeguard': 'HTTPS / การเข้ารหัสการสื่อสาร และการควบคุมการเข้าถึง',
            'dpa_status': 'ต้องมีข้อตกลงประมวลผลข้อมูล (DPA) หรือเงื่อนไขสัญญาที่เทียบเท่า',
        },
        {
            'key': 'smtp',
            'name': 'ผู้ให้บริการอีเมล (SMTP)',
            'role': 'ผู้ประมวลผล',
            'purpose': 'ส่งอีเมลแจ้งเตือน สมัครใช้งาน การชำระเงิน และการติดต่อ',
            'data_categories': 'ชื่อ อีเมล เบอร์โทร เนื้อหาอีเมลที่เกี่ยวข้องกับการให้บริการ',
            'location': 'ตามผู้ให้บริการ SMTP ที่ตั้งค่า (เช่น Gmail / ผู้ให้บริการองค์กร)',
            'transfer_safeguard': 'บังคับใช้ TLS/SSL เมื่อส่งอีเมล',
            'dpa_status': 'ต้องมี DPA หรือข้อกำหนดความเป็นส่วนตัวของผู้ให้บริการ SMTP',
        },
        {
            'key': 'google_oauth',
            'name': 'Google Identity / OAuth',
            'role': 'ผู้ประมวลผล (เมื่อเปิดใช้สมัคร/เข้าสู่ระบบด้วย Google)',
            'purpose': 'ยืนยันตัวตนผู้ใช้ผ่านบัญชี Google',
            'data_categories': 'อีเมล ชื่อโปรไฟล์ รหัสผู้ใช้ Google (subject)',
            'location': 'บริการ Google',
            'transfer_safeguard': 'HTTPS เท่านั้น · OAuth redirect ไปที่ ' + site,
            'dpa_status': 'ใช้ภายใต้ข้อกำหนด Google และขอบเขตที่จำเป็นต่อการยืนยันตัวตน',
        },
        {
            'key': 'ai_ocr',
            'name': 'ผู้ประมวลผลเอกสาร AI-OCR (n8n / workflow)',
            'role': 'ผู้ประมวลผล (เมื่อเปิดใช้ฟีเจอร์ AI-OCR)',
            'purpose': 'อ่านใบเสร็จ/ใบกำกับเพื่อร่างรายการบัญชี',
            'data_categories': 'ไฟล์เอกสาร ข้อความที่อ่านได้จากเอกสาร ยอดเงิน ภาษี ชื่อคู่ค้า',
            'location': ocr_url or 'ตั้งค่าใน ตั้งค่าบริษัท (Super Admin) หรือ N8N_INVOICE_OCR_WEBHOOK_URL',
            'transfer_safeguard': 'บังคับส่งผ่าน HTTPS เท่านั้น (ปฏิเสธ http://)',
            'dpa_status': 'ต้องมี DPA กับผู้ให้บริการ OCR/workflow ก่อนเปิดใช้จริง',
        },
        {
            'key': 'cdn',
            'name': 'CDN / ฟอนต์ / สคริปต์สาธารณะ',
            'role': 'ผู้ประมวลผลทางเทคนิค (จำกัด)',
            'purpose': 'โหลดสไตล์ ฟอนต์ และไลบรารี UI',
            'data_categories': 'โดยทั่วไปเป็นข้อมูลทางเทคนิค (IP / User-Agent) ตามการทำงานของเบราว์เซอร์',
            'location': 'เช่น jsDelivr, Google Fonts',
            'transfer_safeguard': 'HTTPS',
            'dpa_status': 'ใช้บริการสาธารณะที่จำเป็นต่อการแสดงผล',
        },
    ]
