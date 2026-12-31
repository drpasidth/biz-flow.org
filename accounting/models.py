from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Sum

from .secret_crypto import EncryptedCharField


VAT_RATE = Decimal('0.07')
ACCOUNT_TYPES = [
    ('asset', 'สินทรัพย์'),
    ('liability', 'หนี้สิน'),
    ('equity', 'ส่วนของผู้ถือหุ้น'),
    ('revenue', 'รายได้'),
    ('cogs', 'ต้นทุนขาย'),
    ('expense', 'ค่าใช้จ่าย'),
]
NORMAL_SIDES = [('debit', 'เดบิต'), ('credit', 'เครดิต')]
STATUS_CHOICES = [
    ('issued', 'Issued'),
    ('paid', 'Paid'),
    ('voided', 'ยกเลิก'),
]
PAYMENT_METHODS = [('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค'), ('บัตรเครดิต', 'บัตรเครดิต'), ('มัดจำ', 'มัดจำ')]
MOVE_TYPES = [('in', 'รับเข้า'), ('out', 'จ่ายออก'), ('adjust', 'ปรับปรุง'), ('transfer', 'ย้ายคลัง')]
WITHHOLDING_FORM_TYPES = [
    ('pnd2', 'ภ.ง.ด.2'),
    ('pnd3', 'ภ.ง.ด.3'),
    ('pnd53', 'ภ.ง.ด.53'),
    ('pnd54', 'ภ.ง.ด.54'),
]
FINANCIAL_STATEMENT_CHOICES = [
    ('income_statement', 'งบกำไร-ขาดทุน'),
    ('balance_sheet', 'งบดุล'),
    ('cash_flow', 'งบกระแสเงินสด'),
]
FINANCIAL_STATEMENT_SECTION_CHOICES = [
    ('revenue', 'รายได้'),
    ('cogs', 'ต้นทุนขาย'),
    ('expense', 'ค่าใช้จ่าย'),
    ('asset', 'สินทรัพย์'),
    ('liability', 'หนี้สิน'),
    ('equity', 'ส่วนของผู้ถือหุ้น'),
    ('cash', 'เงินสดและรายการเทียบเท่าเงินสด'),
    ('operating', 'กิจกรรมดำเนินงาน'),
    ('investing', 'กิจกรรมลงทุน'),
    ('financing', 'กิจกรรมจัดหาเงิน'),
]
WEB_THEME_PRESETS = [
    ('classic', 'Classic Blue'),
    ('ocean', 'Ocean'),
    ('forest', 'Forest'),
    ('sunset', 'Sunset'),
    ('dark', 'Dark Mode'),
    ('custom', 'Custom'),
]
AI_ADVISOR_ICON_CHOICES = [
    ('ai', 'AI Symbol'),
    ('robot', 'Robot'),
    ('cpu', 'AI Chip'),
    ('stars', 'Stars'),
    ('lightning', 'Lightning AI'),
    ('magic', 'Smart Assist'),
    ('nodes', 'Neural Network'),
    ('chat', 'Chat Assistant'),
    ('calculator', 'Calculator'),
    ('gem', 'Premium Advisor'),
    ('scan', 'Document Scan'),
    ('shield', 'Trusted Advisor'),
    ('graph', 'Analytics AI'),
    # legacy values kept for existing tenants
    ('sparkles', 'Sparkles'),
    ('brain', 'Brain'),
]
FIXED_ASSET_CATEGORIES = [
    ('building', 'อาคารถาวร (อัตราสูงสุด 5% ต่อปี)'),
    ('temporary_building', 'อาคารชั่วคราว (อัตราสูงสุด 100% ต่อปี)'),
    ('machinery', 'เครื่องจักร/อุปกรณ์ (อัตราสูงสุด 20% ต่อปี)'),
    ('vehicle', 'ยานพาหนะ (อัตราสูงสุด 20% ต่อปี)'),
    ('office_equipment', 'เครื่องใช้สำนักงาน/เฟอร์นิเจอร์ (อัตราสูงสุด 20% ต่อปี)'),
    ('computer', 'คอมพิวเตอร์/ซอฟต์แวร์ (อัตราสูงสุด 33.33% ต่อปี)'),
    ('other', 'สินทรัพย์อื่น'),
]
FIXED_ASSET_METHODS = [('straight_line', 'เส้นตรง (Straight-line)')]
FIXED_ASSET_DEFAULT_LIFE_YEARS = {
    'building': 20,
    'temporary_building': 1,
    'machinery': 5,
    'vehicle': 5,
    'office_equipment': 5,
    'computer': 3,
    'other': 5,
}


class Account(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='accounts', verbose_name='Tenant', null=True, blank=True)
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=255)
    type = models.CharField(max_length=20, choices=ACCOUNT_TYPES)
    normal = models.CharField(max_length=10, choices=NORMAL_SIDES)
    parent = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    class Meta:
        ordering = ['code']
        unique_together = [['tenant', 'code']]

    def __str__(self):
        return f'{self.code} - {self.name}'


class FinancialStatementMapping(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='financial_statement_mappings', null=True, blank=True)
    statement = models.CharField(max_length=30, choices=FINANCIAL_STATEMENT_CHOICES)
    section = models.CharField(max_length=30, choices=FINANCIAL_STATEMENT_SECTION_CHOICES)
    account = models.ForeignKey(Account, on_delete=models.CASCADE, related_name='financial_statement_mappings')

    class Meta:
        ordering = ['statement', 'section', 'account__code']
        unique_together = [['tenant', 'statement', 'section', 'account']]

    def __str__(self):
        return f'{self.get_statement_display()} / {self.get_section_display()} - {self.account}'


class AppVersion(models.Model):
    version = models.CharField(max_length=50, unique=True)
    release_date = models.DateField(default=date.today)
    notes = models.TextField(blank=True)
    is_current = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-release_date', '-id']

    def __str__(self):
        return self.version


class AppSetting(models.Model):
    """Global application branding — singleton (pk=1), edited by superuser only."""
    app_title = models.CharField(max_length=255, default='Managerial Accounting', verbose_name='ชื่อแอป (ไทย)')
    app_title_en = models.CharField(max_length=255, blank=True, default='Managerial Accounting', verbose_name='App Title (English)')
    app_subtitle = models.CharField(max_length=255, default='Management Accounting System', verbose_name='คำอธิบายแอป (ไทย)')
    app_subtitle_en = models.CharField(max_length=255, blank=True, default='Management Accounting System', verbose_name='App Subtitle (English)')
    notify_email = models.EmailField(
        blank=True,
        default='',
        verbose_name='อีเมลแจ้งเตือนเมื่อมีผู้สมัครแพ็กเกจ',
        help_text='ส่งอีเมลถึงที่อยู่นี้เมื่อมีผู้สมัครใหม่ (นอกเหนือจากอีเมล Superuser)',
    )
    smtp_host = models.CharField(
        max_length=255, blank=True, default='smtp.gmail.com',
        verbose_name='SMTP Host (ระบบ)',
        help_text='ใช้ส่งอีเมลแจ้งแอดมินเมื่อมีผู้สมัคร / ติดต่อเรา',
    )
    smtp_port = models.PositiveIntegerField(default=587, verbose_name='SMTP Port (ระบบ)')
    smtp_use_tls = models.BooleanField(default=True, verbose_name='ใช้ TLS')
    smtp_use_ssl = models.BooleanField(default=False, verbose_name='ใช้ SSL')
    smtp_username = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='SMTP Username / Email (ระบบ)',
    )
    smtp_password = EncryptedCharField(
        max_length=512, blank=True, default='',
        verbose_name='SMTP App Password (ระบบ)',
    )
    smtp_from_email = models.EmailField(
        blank=True, default='',
        verbose_name='From Email (ระบบ)',
        help_text='ถ้าว่าง จะใช้ SMTP Username',
    )
    billing_company_name = models.CharField(
        max_length=255, blank=True, default='', verbose_name='ชื่อบริษัท (ใบแจ้งชำระ)',
    )
    billing_address = models.TextField(blank=True, default='', verbose_name='ที่อยู่ (ใบแจ้งชำระ)')
    billing_tax_id = models.CharField(
        max_length=50, blank=True, default='', verbose_name='เลขประจำตัวผู้เสียภาษีอากร',
    )
    promptpay_id = models.CharField(
        max_length=32, blank=True, default='',
        verbose_name='PromptPay ID',
        help_text='เบอร์โทร (0xxxxxxxxx) หรือเลขประจำตัวผู้เสียภาษี 13 หลัก',
    )
    promptpay_account_name = models.CharField(
        max_length=255, blank=True, default='', verbose_name='ชื่อบัญชี PromptPay',
    )
    PACKAGE_PAYMENT_QR_PROMPTPAY = 'promptpay'
    PACKAGE_PAYMENT_QR_BANK = 'bank_transfer'
    PACKAGE_PAYMENT_QR_MODE_CHOICES = [
        (PACKAGE_PAYMENT_QR_PROMPTPAY, 'PromptPay (สแกน QR)'),
        (PACKAGE_PAYMENT_QR_BANK, 'โอนเข้าบัญชีธนาคาร'),
    ]
    package_payment_qr_mode = models.CharField(
        max_length=20,
        choices=PACKAGE_PAYMENT_QR_MODE_CHOICES,
        default=PACKAGE_PAYMENT_QR_PROMPTPAY,
        verbose_name='รูปแบบ QR ชำระค่าแพ็กเกจ',
        help_text='PromptPay และโอนเข้าบัญชีธนาคาร ใช้ QR PromptPay จากเบอร์โทรที่ตั้งค่า',
    )
    billing_bank_name = models.CharField(
        max_length=100, blank=True, default='', verbose_name='ธนาคาร (รับชำระแพ็กเกจ)',
    )
    billing_bank_branch = models.CharField(
        max_length=100, blank=True, default='', verbose_name='สาขาธนาคาร',
    )
    billing_bank_account_no = models.CharField(
        max_length=30, blank=True, default='', verbose_name='เลขที่บัญชีธนาคาร',
    )
    billing_bank_account_name = models.CharField(
        max_length=255, blank=True, default='', verbose_name='ชื่อบัญชีธนาคาร',
    )
    billing_tenant = models.ForeignKey(
        'Tenant',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='platform_billing_settings',
        verbose_name='Tenant ออกใบกำกับแพ็กเกจ',
        help_text='Tenant ของบริษัทผู้ให้บริการ — ใช้บันทึกลูกค้าและออกใบกำกับภาษีจากการชำระแพ็กเกจ',
    )
    package_quotation_tenant = models.ForeignKey(
        'Tenant',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='platform_quotation_settings',
        verbose_name='Tenant รับใบเสนอราคา (ขอจากแพ็กเกจ)',
        help_text='ใบเสนอราคาจากหน้าต่ออายุ/ชำระแพ็กเกจจะถูกบันทึกใน Tenant นี้ — ว่าง = ใช้ Tenant ออกใบกำกับ',
    )
    contact_phone = models.CharField(max_length=50, blank=True, default='', verbose_name='เบอร์โทรติดต่อ')
    contact_email = models.EmailField(
        blank=True, default='',
        verbose_name='อีเมลติดต่อ (แสดงบนเว็บ)',
        help_text='ถ้าว่าง จะใช้ค่าอีเมลแจ้งเตือน (notify_email) แทน',
    )
    contact_website = models.URLField(max_length=255, blank=True, default='', verbose_name='เว็บไซต์')
    contact_line = models.CharField(max_length=100, blank=True, default='', verbose_name='LINE ID')
    contact_facebook = models.URLField(
        max_length=255, blank=True, default='',
        verbose_name='Facebook Page URL',
        help_text='ลิงก์เพจ Facebook สำหรับแสดงบนหน้า Home',
    )
    contact_hours = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='เวลาทำการ',
        help_text='เช่น จันทร์–ศุกร์ 09:00–18:00 น.',
    )
    rd_software_notice = models.TextField(
        blank=True,
        default=(
            'ซอฟต์แวร์นี้เขียนขึ้นหรือพัฒนาโดยห้างหุ้นส่วนจำกัด พีเอส อีโวลูชั่น '
            '(PS Evolution Limited Partnership) ซึ่งมีเลขประจำตัวซอฟต์แวร์เฮ้าส์เลขที่ ................... '
            'เป็นซอฟต์แวร์เลขที่ ก-0001 และเป็นซอฟต์แวร์ตามมาตรฐานซอฟต์แวร์เพื่อภาษีสรรพากรของกรมสรรพากร ชนิด ก.'
        ),
        verbose_name='ข้อความรับรองซอฟต์แวร์ (กรมสรรพากร)',
        help_text='แสดงที่หน้าแรกและแถบด้านบนของระบบเมื่อเปิด Show',
    )
    show_rd_software_notice = models.BooleanField(
        default=True,
        verbose_name='แสดงเลขประจำตัวซอฟต์แวร์เฮ้าส์',
        help_text='Show = แสดงข้อความรับรองบนหน้าจอ, No Show = ไม่แสดง',
    )
    privacy_document = models.FileField(
        upload_to='legal/privacy/',
        blank=True,
        null=True,
        verbose_name='ไฟล์ประกาศความเป็นส่วนตัว',
        help_text='PDF / Word / ข้อความ — ผู้ใช้ดาวน์โหลดได้จากหน้า Privacy',
    )
    privacy_document_version = models.CharField(
        max_length=20, blank=True, default='',
        verbose_name='เวอร์ชันประกาศความเป็นส่วนตัว (ไฟล์)',
        help_text='ว่าง = ใช้เวอร์ชันเริ่มต้นของระบบ',
    )
    terms_document = models.FileField(
        upload_to='legal/terms/',
        blank=True,
        null=True,
        verbose_name='ไฟล์เงื่อนไขการใช้บริการ',
        help_text='PDF / Word / ข้อความ — ผู้ใช้ดาวน์โหลดได้จากหน้า Terms',
    )
    terms_document_version = models.CharField(
        max_length=20, blank=True, default='',
        verbose_name='เวอร์ชันเงื่อนไขการใช้บริการ (ไฟล์)',
        help_text='ว่าง = ใช้เวอร์ชันเริ่มต้นของระบบ',
    )
    # --- Security anomaly alerts (PDPA incident response) ---
    security_alert_emails = models.TextField(
        blank=True, default='',
        verbose_name='อีเมล Incident Response / DPO',
        help_text='คั่นด้วยจุลภาคหรือขึ้นบรรทัดใหม่ — แจ้งทันทีเมื่อตรวจพบความผิดปกติ',
    )
    security_telegram_bot_token = EncryptedCharField(
        max_length=512, blank=True, default='',
        verbose_name='Telegram Bot Token',
        help_text='จาก @BotFather เช่น 123456:ABC...',
    )
    security_telegram_chat_id = models.CharField(
        max_length=64, blank=True, default='',
        verbose_name='Telegram Chat ID',
        help_text='Chat ID ของกลุ่มหรือผู้รับ (เช่น -100xxxx หรือ user id)',
    )
    security_slack_webhook_url = models.URLField(
        max_length=500, blank=True, default='',
        verbose_name='Slack Incoming Webhook URL',
    )
    security_webhook_url = models.URLField(
        max_length=500, blank=True, default='',
        verbose_name='Generic Webhook URL',
        help_text='POST JSON เมื่อมีเหตุ — สำหรับ SOAR / custom IR',
    )
    security_pii_export_threshold = models.PositiveIntegerField(
        default=1000,
        verbose_name='เกณฑ์ export PII (จำนวนรายการ)',
        help_text='เกินจำนวนนี้ภายในหน้าต่างเวลา → alert ทันที',
    )
    security_pii_export_window_minutes = models.PositiveIntegerField(
        default=5,
        verbose_name='หน้าต่างเวลา export PII (นาที)',
    )
    security_unusual_login_enabled = models.BooleanField(
        default=True, verbose_name='แจ้งเตือน login จาก IP ใหม่',
    )
    security_privilege_alert_enabled = models.BooleanField(
        default=True, verbose_name='แจ้งเตือนเมื่อยกระดับสิทธิ์',
    )
    trial_promo_enabled = models.BooleanField(
        default=False,
        verbose_name='เปิดใช้รหัสโปรโมชันทดลองใช้ฟรี',
        help_text='เมื่อเปิด ผู้สมัครกรอกรหัสที่ตรงจะได้ระยะทดลองตามจำนวนเดือนที่กำหนด',
    )
    trial_promo_code = models.CharField(
        max_length=50,
        blank=True,
        default='',
        verbose_name='รหัสโปรโมชัน',
        help_text='ไม่สนใจตัวพิมพ์เล็ก-ใหญ่ · ว่าง = ยังไม่พร้อมใช้งานแม้เปิดสวิตช์',
    )
    trial_promo_months = models.PositiveIntegerField(
        default=6,
        verbose_name='จำนวนเดือนทดลอง (เมื่อใช้รหัส)',
        help_text='1 เดือน ≈ 30 วัน · ค่าเริ่มต้น 6 เดือน',
    )
    ai_ocr_webhook_url = models.URLField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='AI-OCR Webhook URL',
        help_text='n8n webhook สำหรับอ่านใบเสร็จ/ใบกำกับ → แนะนำการลงบัญชี (HTTPS เท่านั้น)',
    )
    ai_chat_webhook_url = models.URLField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='AI Chat Webhook URL',
        help_text='n8n webhook สำหรับ AI Accounting Advisor (HTTPS) — แยกจาก AI-OCR',
    )
    ai_chat_coa_ingest_webhook_url = models.URLField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='AI Chat CoA Ingest Webhook URL',
        help_text='n8n webhook อัปโหลดผังบัญชีเข้า Qdrant (HTTPS) — แยกจาก AI Chat',
    )
    ai_chat_timeout_seconds = models.PositiveIntegerField(
        default=120,
        verbose_name='AI Chat timeout (วินาที)',
        help_text='เวลารอ n8n ตอบกลับ (30–300 วินาที)',
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'App Setting'

    def __str__(self):
        return self.app_title

    @classmethod
    def get_singleton(cls):
        obj, _ = cls.objects.get_or_create(
            pk=1,
            defaults={
                'app_title': 'Managerial Accounting',
                'app_title_en': 'Managerial Accounting',
                'app_subtitle': 'Management Accounting System',
                'app_subtitle_en': 'Management Accounting System',
            },
        )
        return obj

    def has_smtp_password_stored(self) -> bool:
        """True if DB has a password blob (even when decrypt fails in this process)."""
        if not self.pk:
            return False
        from django.db import connection
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT smtp_password FROM accounting_appsetting WHERE id = %s',
                [self.pk],
            )
            row = cursor.fetchone()
        return bool(row and (row[0] or '').strip())

    def branding(self, lang='th'):
        if lang == 'en':
            return {
                'title': self.app_title_en or self.app_title,
                'subtitle': self.app_subtitle_en or self.app_subtitle,
            }
        return {
            'title': self.app_title,
            'subtitle': self.app_subtitle,
        }


class QuickTutorial(models.Model):
    title = models.CharField(max_length=255)
    content = models.TextField()
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'id']

    def __str__(self):
        return self.title


class AIChatSetting(models.Model):
    name = models.CharField(max_length=100, default='Default AI Advisor')
    webhook_url = models.URLField(max_length=500, blank=True, verbose_name='Chat webhook URL')
    ingest_webhook_url = models.URLField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='Chart-of-accounts ingest webhook URL',
        help_text='n8n webhook สำหรับอัปโหลดผังบัญชีเข้า Qdrant (เช่น .../webhook/accounting-coa-ingest)',
    )
    is_enabled = models.BooleanField(default=True)
    timeout_seconds = models.PositiveIntegerField(default=120)
    system_prompt = models.TextField(
        blank=True,
        default='You are an accounting advisor for a Thai managerial accounting system. Answer clearly and practically.',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-is_enabled', 'name']

    def __str__(self):
        return self.name


class AIChatQAEntry(models.Model):
    tenant = models.ForeignKey(
        'Tenant',
        on_delete=models.CASCADE,
        related_name='ai_chat_qa_entries',
        null=True,
        blank=True,
        verbose_name='Tenant',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='ai_chat_qa_entries',
        verbose_name='ผู้บันทึก',
    )
    title = models.CharField(max_length=200, verbose_name='หัวข้อ')
    question = models.TextField(verbose_name='คำถาม')
    answer = models.TextField(verbose_name='คำตอบ')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'AI Chat Q&A Library'
        verbose_name_plural = 'AI Chat Q&A Library'
        indexes = [
            models.Index(fields=['tenant', '-created_at']),
        ]

    def __str__(self):
        return self.title or self.question[:80]


class Journal(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='journals', verbose_name='Tenant', null=True, blank=True)
    fiscal_year = models.ForeignKey(
        'FiscalYear', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='journals',
        verbose_name='ปีงบประมาณ'
    )
    entry_no = models.CharField(max_length=30)
    jdate = models.DateField()
    description = models.CharField(max_length=255)
    ref_type = models.CharField(max_length=50, default='manual')
    ref_id = models.CharField(max_length=50, blank=True)
    # False = สมุดรายวันเสมือน (ยังไม่กระทบยอดบัญชี); True = ลงสมุดรายวันจริงแล้ว
    is_posted = models.BooleanField(default=True, db_index=True, verbose_name='ลงสมุดจริงแล้ว')
    posted_at = models.DateTimeField(null=True, blank=True, verbose_name='เวลา Post')
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='posted_journals', verbose_name='ผู้ Post',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_journals', verbose_name='ผู้สร้าง',
    )
    fx_note = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='หมายเหตุอัตราแลกเปลี่ยน',
        help_text='เช่น USD 1,000.00 @ 35.500000 = base 35,500.00',
    )

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'entry_no']]


class JournalLine(models.Model):
    journal = models.ForeignKey(Journal, related_name='lines', on_delete=models.CASCADE)
    account = models.ForeignKey(Account, on_delete=models.PROTECT)
    description = models.CharField(max_length=255, blank=True)
    debit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    credit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    job_order = models.ForeignKey(
        'JobOrder', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='journal_lines', verbose_name='ใบสั่งงาน',
    )


def _coerce_date_for_upload(value):
    """FileField upload_to must use a real date; POST/create often leaves strings on the instance."""
    if value is None or value == '':
        return date.today()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw = str(value).strip()
    if not raw:
        return date.today()
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        pass
    for fmt in ('%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d/%m/%y'):
        try:
            return datetime.strptime(raw[:10], fmt).date()
        except ValueError:
            continue
    return date.today()


def journal_attachment_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = 'default'
    if instance.journal and instance.journal.tenant:
        tenant_slug = instance.journal.tenant.slug
    jdate = _coerce_date_for_upload(instance.journal.jdate if instance.journal else None)
    safe_name = get_valid_filename(Path(filename).name)
    return f'journals/{tenant_slug}/{jdate:%Y/%m}/{safe_name}'


class JournalAttachment(models.Model):
    journal = models.ForeignKey(Journal, related_name='attachments', on_delete=models.CASCADE)
    file = models.FileField(upload_to=journal_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['uploaded_at', 'id']

    def __str__(self):
        return self.original_name or self.file.name

    @property
    def is_image(self):
        ct = (self.content_type or '').lower()
        if ct.startswith('image/'):
            return True
        return Path(self.original_name or self.file.name).suffix.lower() in {
            '.jpg', '.jpeg', '.png', '.gif', '.webp', '.bmp',
        }

    @property
    def is_pdf(self):
        ct = (self.content_type or '').lower()
        if ct == 'application/pdf':
            return True
        return (self.original_name or self.file.name).lower().endswith('.pdf')


class Customer(models.Model):
    BANK_ACCOUNT_TYPE_CHOICES = [
        ('', '—'),
        ('saving', 'Saving'),
        ('current', 'Current'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='customers', verbose_name='Tenant', null=True, blank=True)
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=255)
    tax_id = models.CharField(max_length=50, blank=True, verbose_name='เลขประจำตัวผู้เสียภาษี')
    branch_code = models.CharField(
        max_length=5, blank=True, default='00000',
        verbose_name='รหัสสาขา',
        help_text='สำนักงานใหญ่ = 00000',
    )
    address = models.TextField(blank=True)
    contact_name = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='ชื่อผู้ติดต่อ',
    )
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(max_length=255, blank=True, default='', verbose_name='Email')
    line_id = models.CharField(max_length=100, blank=True, default='', verbose_name='Line ID')
    bank_name = models.CharField(max_length=100, blank=True, default='', verbose_name='Bank')
    bank_account_name = models.CharField(max_length=255, blank=True, default='', verbose_name='Account Name')
    bank_account_number = models.CharField(max_length=50, blank=True, default='', verbose_name='Account Number')
    bank_account_type = models.CharField(
        max_length=20, blank=True, default='',
        choices=BANK_ACCOUNT_TYPE_CHOICES,
        verbose_name='Account Type',
    )
    credit_days = models.PositiveIntegerField(default=30)
    pdpa_erased_at = models.DateTimeField(
        null=True, blank=True, verbose_name='ลบ/ปกปิดตาม PDPA เมื่อ',
    )
    pdpa_retained_for_tax = models.BooleanField(
        default=False,
        verbose_name='คงข้อมูลระบุตัวตนเพื่อเอกสารภาษี',
    )

    class Meta:
        ordering = ['name']
        unique_together = [['tenant', 'code']]


class Supplier(models.Model):
    BANK_ACCOUNT_TYPE_CHOICES = [
        ('', '—'),
        ('saving', 'Saving'),
        ('current', 'Current'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='suppliers', verbose_name='Tenant', null=True, blank=True)
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=255)
    tax_id = models.CharField(max_length=50, blank=True, verbose_name='เลขประจำตัวผู้เสียภาษี')
    branch_code = models.CharField(
        max_length=5, blank=True, default='00000',
        verbose_name='รหัสสาขา',
        help_text='สำนักงานใหญ่ = 00000',
    )
    address = models.TextField(blank=True)
    contact_name = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='ชื่อผู้ติดต่อ',
    )
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(max_length=255, blank=True, default='', verbose_name='Email')
    line_id = models.CharField(max_length=100, blank=True, default='', verbose_name='Line ID')
    bank_name = models.CharField(max_length=100, blank=True, default='', verbose_name='Bank')
    bank_account_name = models.CharField(max_length=255, blank=True, default='', verbose_name='Account Name')
    bank_account_number = models.CharField(max_length=50, blank=True, default='', verbose_name='Account Number')
    bank_account_type = models.CharField(
        max_length=20, blank=True, default='',
        choices=BANK_ACCOUNT_TYPE_CHOICES,
        verbose_name='Account Type',
    )
    credit_days = models.PositiveIntegerField(default=30)
    pdpa_erased_at = models.DateTimeField(
        null=True, blank=True, verbose_name='ลบ/ปกปิดตาม PDPA เมื่อ',
    )
    pdpa_retained_for_tax = models.BooleanField(
        default=False,
        verbose_name='คงข้อมูลระบุตัวตนเพื่อเอกสารภาษี',
    )

    class Meta:
        ordering = ['name']
        unique_together = [['tenant', 'code']]


class EcommerceProductCategory(models.Model):
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='ecommerce_product_categories',
    )
    name = models.CharField(max_length=120, verbose_name='ชื่อหมวด (ไทย)')
    name_en = models.CharField(max_length=120, blank=True, default='', verbose_name='ชื่อหมวด (EN)')
    eyebrow = models.CharField(max_length=120, blank=True, default='', verbose_name='Eyebrow (ไทย)')
    eyebrow_en = models.CharField(max_length=120, blank=True, default='', verbose_name='Eyebrow (EN)')
    sort_order = models.PositiveIntegerField(default=1, verbose_name='ลำดับ')
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'หมวดสินค้า Ecommerce'
        verbose_name_plural = 'หมวดสินค้า Ecommerce'

    def __str__(self):
        return self.name or self.name_en or f'Category {self.pk}'

    def localized(self, field, lang='th'):
        if lang == 'en':
            en_val = (getattr(self, f'{field}_en', '') or '').strip()
            if en_val:
                return en_val
        return (getattr(self, field, '') or '').strip()

    @property
    def is_software(self):
        blob = f'{self.name or ""} {self.name_en or ""}'.strip().lower()
        return 'software' in blob


class Product(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='products', verbose_name='Tenant', null=True, blank=True)
    code = models.CharField(max_length=50)
    name = models.CharField(max_length=255)
    name_en = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อสินค้า (EN)')
    unit = models.CharField(max_length=50, default='ชิ้น')
    cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    promo_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    min_qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    description = models.TextField(blank=True, default='')
    description_en = models.TextField(blank=True, default='', verbose_name='รายละเอียด (EN)')
    specs = models.TextField(blank=True, default='')
    specs_en = models.TextField(blank=True, default='', verbose_name='สเป็ก (EN)')
    storage_location = models.CharField(max_length=100, blank=True, default='')
    barcode = models.CharField(max_length=100, blank=True, default='')
    image = models.ImageField(upload_to='products/', null=True, blank=True)
    product_type = models.CharField(max_length=10, choices=[('product', 'สินค้า'), ('service', 'บริการ')], default='product')
    online_visible = models.BooleanField(default=True)
    online_sort_order = models.PositiveIntegerField(default=0, verbose_name='ลำดับแสดง Ecommerce')
    image_sort_order = models.PositiveIntegerField(default=0, verbose_name='ลำดับรูปหลัก')
    ecommerce_category = models.ForeignKey(
        EcommerceProductCategory,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='products',
        verbose_name='หมวด Ecommerce',
    )
    online_link_url = models.CharField(
        max_length=500, blank=True, default='',
        verbose_name='ลิงก์ Ecommerce',
        help_text='เช่น ลิงก์ไปหน้ารายละเอียดโปรแกรม/สินค้า',
    )
    online_link_label = models.CharField(
        max_length=120, blank=True, default='',
        verbose_name='ข้อความลิงก์ (ไทย)',
    )
    online_link_label_en = models.CharField(
        max_length=120, blank=True, default='',
        verbose_name='ข้อความลิงก์ (EN)',
    )
    online_show_cart = models.BooleanField(
        default=True,
        verbose_name='แสดงจำนวนและปุ่มตะกร้า',
        help_text='ถ้าปิดและมีลิงก์ จะเปิดเฉพาะลิงก์รายละเอียดโดยไม่ใส่ตะกร้าได้',
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['code']
        unique_together = [['tenant', 'code']]

    def __str__(self):
        return f'{self.code} — {self.name}'

    def localized(self, field, lang='th'):
        if lang == 'en':
            en_val = (getattr(self, f'{field}_en', '') or '').strip()
            if en_val:
                return en_val
        return (getattr(self, field, '') or '').strip()

    def online_price(self):
        promo = Decimal(self.promo_price or Decimal('0.00'))
        if promo > 0 and promo < (self.price or Decimal('0.00')):
            return promo
        return self.price or Decimal('0.00')


class ProductImage(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='product_images', null=True, blank=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='gallery_images')
    image = models.ImageField(upload_to='products/gallery/')
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'id']


class OnlineOrder(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_PENDING_APPROVAL = 'pending_approval'
    STATUS_APPROVED = 'approved'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'รอชำระเงิน'),
        (STATUS_PENDING_APPROVAL, 'รออนุมัติ'),
        (STATUS_APPROVED, 'อนุมัติแล้ว'),
        (STATUS_CANCELLED, 'ยกเลิก'),
    ]
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='online_orders')
    order_no = models.CharField(max_length=30, db_index=True)
    customer_name = models.CharField(max_length=255, blank=True, default='')
    customer_email = models.EmailField(max_length=255, blank=True, default='')
    customer_tax_id = models.CharField(
        max_length=20, blank=True, default='',
        verbose_name='เลขประจำตัวนิติบุคคล',
    )
    customer_phone = models.CharField(max_length=50, blank=True, default='')
    customer_address = models.TextField(blank=True, default='')
    note = models.TextField(blank=True, default='')
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    payment_note = models.CharField(max_length=255, blank=True, default='')
    payment_slip = models.ImageField(upload_to='online_orders/slips/', null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='approved_online_orders',
    )
    approved_invoice = models.ForeignKey(
        'Invoice', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='source_online_orders',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        unique_together = [['tenant', 'order_no']]

    def __str__(self):
        return f'{self.order_no} ({self.get_status_display()})'


class OnlineOrderItem(models.Model):
    order = models.ForeignKey(OnlineOrder, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name='online_order_items')
    product_code = models.CharField(max_length=50, blank=True, default='')
    product_name = models.CharField(max_length=255, blank=True, default='')
    unit = models.CharField(max_length=50, blank=True, default='')
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    normal_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    promo_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))


class EcommerceSetting(models.Model):
    STOREFRONT_STYLE_CHOICES = [
        ('editorial', 'Editorial / Luxury (รูปแบบเดิม)'),
        ('fresh_market', 'Fresh Market (ตามแบบ 137.184.86.182:8001)'),
        ('software', 'Software Sales (ขายซอฟต์แวร์)'),
    ]
    HERO_FONT_CHOICES = [
        ('Cormorant Garamond', 'Cormorant Garamond'),
        ('Playfair Display', 'Playfair Display'),
        ('Inter', 'Inter'),
        ('Montserrat', 'Montserrat'),
        ('Lora', 'Lora'),
        ('Roboto Slab', 'Roboto Slab'),
        ('Prompt', 'Prompt (ไทย)'),
        ('Kanit', 'Kanit (ไทย)'),
        ('Sarabun', 'Sarabun (ไทย)'),
        ('Noto Sans Thai', 'Noto Sans Thai'),
    ]
    TEXT_ALIGN_CHOICES = [
        ('left', 'ซ้าย'),
        ('center', 'กลาง'),
        ('right', 'ขวา'),
    ]
    VERTICAL_ALIGN_CHOICES = [
        ('top', 'บน'),
        ('center', 'กลาง'),
        ('bottom', 'ล่าง'),
    ]
    VAT_MODE_CHOICES = [
        ('inclusive', 'VAT Inclusive (รวม VAT ในราคา)'),
        ('exclusive', 'VAT Exclusive (บวก VAT เพิ่ม)'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='ecommerce_settings')
    storefront_style = models.CharField(
        max_length=30,
        choices=STOREFRONT_STYLE_CHOICES,
        default='editorial',
        verbose_name='รูปแบบหน้าร้าน',
    )
    is_active_style = models.BooleanField(default=False, verbose_name='รูปแบบที่ใช้งานอยู่')
    store_name = models.CharField(max_length=255, blank=True, default='')
    store_name_en = models.CharField(max_length=255, blank=True, default='')
    logo = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    logo_height = models.PositiveSmallIntegerField(
        default=36,
        verbose_name='ความสูงโลโก้ (px)',
        help_text='ความสูงโลโก้บนแถบหัวหน้าร้าน (แนะนำ 24–96)',
    )
    brand_font = models.CharField(
        max_length=80, blank=True, default='Cormorant Garamond', choices=HERO_FONT_CHOICES,
    )
    brand_color = models.CharField(max_length=20, blank=True, default='#151515')
    brand_size = models.PositiveIntegerField(default=28, help_text='ขนาดตัวอักษรชื่อแบรนด์ (px)')
    announcement_text = models.CharField(max_length=255, blank=True, default='')
    announcement_text_en = models.CharField(max_length=255, blank=True, default='')
    ecommerce_vat_mode = models.CharField(
        max_length=10, blank=True, default='inclusive', choices=VAT_MODE_CHOICES,
    )
    ecommerce_vat_rate_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('7.00'))
    promptpay_mobile = models.CharField(max_length=20, blank=True, default='')
    promptpay_qr_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    nav_items = models.TextField(
        blank=True,
        default='หน้าแรก|#\nร้านค้า|#shop\nเกี่ยวกับเรา|#about',
        help_text='เมนูภาษาไทย หนึ่งบรรทัดต่อเมนู เช่น หน้าแรก|#',
    )
    nav_items_en = models.TextField(
        blank=True,
        default='Home|#\nShop|#shop\nAbout|#about',
        help_text='English nav, one line per item e.g. Home|#',
    )

    hero_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    hero_eyebrow = models.CharField(max_length=120, blank=True, default='E-Shop')
    hero_eyebrow_en = models.CharField(max_length=120, blank=True, default='E-Shop')
    hero_title = models.CharField(max_length=255, blank=True, default='')
    hero_title_en = models.CharField(max_length=255, blank=True, default='')
    hero_title_font = models.CharField(
        max_length=80, blank=True, default='Cormorant Garamond', choices=HERO_FONT_CHOICES,
    )
    hero_title_color = models.CharField(max_length=20, blank=True, default='#ffffff')
    hero_title_size = models.PositiveIntegerField(default=64, help_text='ขนาดตัวอักษร (px)')
    hero_subtitle = models.TextField(blank=True, default='')
    hero_subtitle_en = models.TextField(blank=True, default='')
    hero_subtitle_font = models.CharField(
        max_length=80, blank=True, default='Inter', choices=HERO_FONT_CHOICES,
    )
    hero_subtitle_color = models.CharField(max_length=20, blank=True, default='#efefef')
    hero_subtitle_size = models.PositiveIntegerField(default=15, help_text='ขนาดตัวอักษร (px)')
    hero_cta_label = models.CharField(max_length=120, blank=True, default='เลือกซื้อเลย')
    hero_cta_label_en = models.CharField(max_length=120, blank=True, default='Shop now')

    banner_1_order = models.PositiveIntegerField(default=1, verbose_name='ลำดับ Banner 1')
    banner_1_title = models.CharField(max_length=120, blank=True, default='Couture')
    banner_1_title_en = models.CharField(max_length=120, blank=True, default='Couture')
    banner_1_title_font = models.CharField(
        max_length=80, blank=True, default='Cormorant Garamond', choices=HERO_FONT_CHOICES,
    )
    banner_1_title_color = models.CharField(max_length=20, blank=True, default='#ffffff')
    banner_1_title_size = models.PositiveIntegerField(default=42)
    banner_1_title_align = models.CharField(
        max_length=10, blank=True, default='center', choices=TEXT_ALIGN_CHOICES,
    )
    banner_1_title_valign = models.CharField(
        max_length=10, blank=True, default='center', choices=VERTICAL_ALIGN_CHOICES,
    )
    banner_1_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    banner_2_order = models.PositiveIntegerField(default=2, verbose_name='ลำดับ Banner 2')
    banner_2_title = models.CharField(max_length=120, blank=True, default='Sunglasses')
    banner_2_title_en = models.CharField(max_length=120, blank=True, default='Sunglasses')
    banner_2_title_font = models.CharField(
        max_length=80, blank=True, default='Cormorant Garamond', choices=HERO_FONT_CHOICES,
    )
    banner_2_title_color = models.CharField(max_length=20, blank=True, default='#ffffff')
    banner_2_title_size = models.PositiveIntegerField(default=42)
    banner_2_title_align = models.CharField(
        max_length=10, blank=True, default='center', choices=TEXT_ALIGN_CHOICES,
    )
    banner_2_title_valign = models.CharField(
        max_length=10, blank=True, default='center', choices=VERTICAL_ALIGN_CHOICES,
    )
    banner_2_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    banner_3_order = models.PositiveIntegerField(default=3, verbose_name='ลำดับ Banner 3')
    banner_3_title = models.CharField(max_length=120, blank=True, default='Heritage')
    banner_3_title_en = models.CharField(max_length=120, blank=True, default='Heritage')
    banner_3_title_font = models.CharField(
        max_length=80, blank=True, default='Cormorant Garamond', choices=HERO_FONT_CHOICES,
    )
    banner_3_title_color = models.CharField(max_length=20, blank=True, default='#ffffff')
    banner_3_title_size = models.PositiveIntegerField(default=42)
    banner_3_title_align = models.CharField(
        max_length=10, blank=True, default='center', choices=TEXT_ALIGN_CHOICES,
    )
    banner_3_title_valign = models.CharField(
        max_length=10, blank=True, default='center', choices=VERTICAL_ALIGN_CHOICES,
    )
    banner_3_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    banner_4_order = models.PositiveIntegerField(default=4, verbose_name='ลำดับ Banner 4')
    banner_4_title = models.CharField(max_length=120, blank=True, default='Bags')
    banner_4_title_en = models.CharField(max_length=120, blank=True, default='Bags')
    banner_4_title_font = models.CharField(
        max_length=80, blank=True, default='Cormorant Garamond', choices=HERO_FONT_CHOICES,
    )
    banner_4_title_color = models.CharField(max_length=20, blank=True, default='#ffffff')
    banner_4_title_size = models.PositiveIntegerField(default=42)
    banner_4_title_align = models.CharField(
        max_length=10, blank=True, default='center', choices=TEXT_ALIGN_CHOICES,
    )
    banner_4_title_valign = models.CharField(
        max_length=10, blank=True, default='center', choices=VERTICAL_ALIGN_CHOICES,
    )
    banner_4_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)

    new_in_title = models.CharField(max_length=120, blank=True, default='New In')
    featured_title = models.CharField(max_length=120, blank=True, default='Featured')
    featured_title_en = models.CharField(max_length=120, blank=True, default='Featured')
    featured_eyebrow = models.CharField(max_length=120, blank=True, default='Les Archives')
    featured_eyebrow_en = models.CharField(max_length=120, blank=True, default='Les Archives')

    promo_1_eyebrow = models.CharField(max_length=120, blank=True, default='Collection')
    promo_1_title = models.CharField(max_length=255, blank=True, default='')
    promo_1_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)
    promo_2_eyebrow = models.CharField(max_length=120, blank=True, default='Limited')
    promo_2_title = models.CharField(max_length=255, blank=True, default='')
    promo_2_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)

    # Fresh Market carousel slides (Editorial style ignores these)
    carousel_1_order = models.PositiveIntegerField(default=1, verbose_name='ลำดับสไลด์ 1')
    carousel_1_image = models.ImageField(upload_to='ecommerce/carousel/', null=True, blank=True)
    carousel_1_title = models.CharField(max_length=160, blank=True, default='')
    carousel_1_title_en = models.CharField(max_length=160, blank=True, default='')
    carousel_1_subtitle = models.CharField(max_length=255, blank=True, default='')
    carousel_1_subtitle_en = models.CharField(max_length=255, blank=True, default='')
    carousel_2_order = models.PositiveIntegerField(default=2, verbose_name='ลำดับสไลด์ 2')
    carousel_2_image = models.ImageField(upload_to='ecommerce/carousel/', null=True, blank=True)
    carousel_2_title = models.CharField(max_length=160, blank=True, default='')
    carousel_2_title_en = models.CharField(max_length=160, blank=True, default='')
    carousel_2_subtitle = models.CharField(max_length=255, blank=True, default='')
    carousel_2_subtitle_en = models.CharField(max_length=255, blank=True, default='')
    carousel_3_order = models.PositiveIntegerField(default=3, verbose_name='ลำดับสไลด์ 3')
    carousel_3_image = models.ImageField(upload_to='ecommerce/carousel/', null=True, blank=True)
    carousel_3_title = models.CharField(max_length=160, blank=True, default='')
    carousel_3_title_en = models.CharField(max_length=160, blank=True, default='')
    carousel_3_subtitle = models.CharField(max_length=255, blank=True, default='')
    carousel_3_subtitle_en = models.CharField(max_length=255, blank=True, default='')
    carousel_interval_ms = models.PositiveIntegerField(
        default=3000,
        verbose_name='ความเร็วเลื่อนสไลด์ (ms)',
        help_text='เวลาแสดงต่อสไลด์ เช่น 3000 = 3 วินาที',
    )

    world_title = models.CharField(max_length=255, blank=True, default='โลกของเรา')
    world_title_en = models.CharField(max_length=255, blank=True, default='Our World')
    world_subtitle = models.TextField(blank=True, default='')
    world_subtitle_en = models.TextField(blank=True, default='')
    world_cta_label = models.CharField(max_length=120, blank=True, default='ร่วมกับเรา')
    world_cta_label_en = models.CharField(max_length=120, blank=True, default='Join us')
    world_image = models.ImageField(upload_to='ecommerce/', null=True, blank=True)

    service_1_order = models.PositiveIntegerField(default=1, verbose_name='ลำดับ Service 1')
    service_1_title = models.CharField(max_length=120, blank=True, default='ชำระเงินปลอดภัย')
    service_1_title_en = models.CharField(max_length=120, blank=True, default='Secure payment')
    service_1_text = models.CharField(max_length=255, blank=True, default='ระบบ 3D Secure')
    service_1_text_en = models.CharField(max_length=255, blank=True, default='3D secure')
    service_2_order = models.PositiveIntegerField(default=2, verbose_name='ลำดับ Service 2')
    service_2_title = models.CharField(max_length=120, blank=True, default='จัดส่งฟรี')
    service_2_title_en = models.CharField(max_length=120, blank=True, default='Free shipping')
    service_2_text = models.CharField(max_length=255, blank=True, default='จัดส่งทั่วประเทศ')
    service_2_text_en = models.CharField(max_length=255, blank=True, default='Nationwide delivery')
    service_3_order = models.PositiveIntegerField(default=3, verbose_name='ลำดับ Service 3')
    service_3_title = models.CharField(max_length=120, blank=True, default='คืนสินค้า')
    service_3_title_en = models.CharField(max_length=120, blank=True, default='Return')
    service_3_text = models.CharField(max_length=255, blank=True, default='คืนได้ภายใน 14 วัน')
    service_3_text_en = models.CharField(max_length=255, blank=True, default='14-day return policy')
    service_4_order = models.PositiveIntegerField(default=4, verbose_name='ลำดับ Service 4')
    service_4_title = models.CharField(max_length=120, blank=True, default='มีคำถาม?')
    service_4_title_en = models.CharField(max_length=120, blank=True, default='A question?')
    service_4_text = models.CharField(max_length=255, blank=True, default='ติดต่อเรา')
    service_4_text_en = models.CharField(max_length=255, blank=True, default='Contact us')

    about_title = models.CharField(max_length=255, blank=True, default='')
    about_title_en = models.CharField(max_length=255, blank=True, default='')
    about_title_size = models.PositiveIntegerField(
        default=34,
        verbose_name='ขนาดหัวข้อ About (px)',
        help_text='ขนาดตัวอักษรหัวข้อ About บนหน้าร้าน (แนะนำ 24–72)',
    )
    about_text = models.TextField(blank=True, default='')
    about_text_en = models.TextField(blank=True, default='')
    contact_text = models.TextField(blank=True, default='')
    contact_text_en = models.TextField(blank=True, default='')
    newsletter_title = models.CharField(max_length=120, blank=True, default='จดหมายข่าว')
    newsletter_title_en = models.CharField(max_length=120, blank=True, default='Newsletter')
    newsletter_text = models.CharField(max_length=255, blank=True, default='สมัครรับข่าวสารสินค้าใหม่')
    newsletter_text_en = models.CharField(max_length=255, blank=True, default='Subscribe for new arrivals')
    footer_note = models.CharField(max_length=255, blank=True, default='')
    footer_note_en = models.CharField(max_length=255, blank=True, default='')
    copyright_text = models.CharField(max_length=255, blank=True, default='')
    copyright_text_en = models.CharField(max_length=255, blank=True, default='')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'ตั้งค่า Ecommerce'
        verbose_name_plural = 'ตั้งค่า Ecommerce'
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'storefront_style'],
                name='uniq_ecommerce_setting_tenant_style',
            ),
        ]

    def __str__(self):
        return self.store_name or f'Ecommerce ({self.tenant.slug})'

    def localized(self, field, lang='th'):
        if lang == 'en':
            en_val = (getattr(self, f'{field}_en', '') or '').strip()
            if en_val:
                return en_val
        return (getattr(self, field, '') or '').strip()

    def get_nav_items(self, lang='th'):
        items = []
        raw_text = self.localized('nav_items', lang) or (self.nav_items or '')
        for raw in raw_text.splitlines():
            line = raw.strip()
            if not line:
                continue
            if '|' in line:
                label, href = line.split('|', 1)
                items.append({'label': label.strip(), 'href': (href.strip() or '#shop')})
            else:
                items.append({'label': line, 'href': '#shop'})
        return items

    def get_category_banners(self, lang='th'):
        banners = []
        for idx in range(1, 5):
            title = self.localized(f'banner_{idx}_title', lang)
            image = getattr(self, f'banner_{idx}_image', None)
            if not title and not image:
                continue
            order = getattr(self, f'banner_{idx}_order', idx) or idx
            banners.append({
                'order': int(order),
                'slot': idx,
                'title': title or f'Collection {idx}',
                'title_style': self.get_banner_title_style(idx),
                'tile_style': self.get_banner_tile_style(idx),
                'image': image,
                'href': '#shop',
            })
        banners.sort(key=lambda item: (item['order'], item['slot']))
        return banners

    def get_carousel_slides(self, lang='th'):
        """Fresh Market hero carousel slides, ordered; only configured slots appear."""
        slides = []
        for idx in range(1, 4):
            image = getattr(self, f'carousel_{idx}_image', None)
            title = self.localized(f'carousel_{idx}_title', lang)
            subtitle = self.localized(f'carousel_{idx}_subtitle', lang)
            if not image and not title:
                continue
            order = getattr(self, f'carousel_{idx}_order', idx) or idx
            image_url = ''
            try:
                if image:
                    image_url = image.url
            except Exception:
                image_url = ''
            slides.append({
                'order': int(order),
                'slot': idx,
                'image_url': image_url,
                'title': title,
                'subtitle': subtitle,
            })
        slides.sort(key=lambda item: (item['order'], item['slot']))
        return slides

    def get_services(self, lang='th'):
        services = []
        for idx in range(1, 5):
            title = self.localized(f'service_{idx}_title', lang)
            text = self.localized(f'service_{idx}_text', lang)
            if not title and not text:
                continue
            order = getattr(self, f'service_{idx}_order', idx) or idx
            services.append({
                'order': int(order),
                'slot': idx,
                'title': title,
                'text': text,
            })
        services.sort(key=lambda item: (item['order'], item['slot']))
        return services

    @staticmethod
    def _sanitize_css_color(value, fallback):
        import re
        color = (value or '').strip()
        if re.fullmatch(r'#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})', color):
            return color
        if re.fullmatch(r'rgba?\(\s*\d{1,3}\s*,\s*\d{1,3}\s*,\s*\d{1,3}(?:\s*,\s*(?:0|1|0?\.\d+))?\s*\)', color):
            return color
        return fallback

    @staticmethod
    def _sanitize_font_family(value, fallback):
        allowed = {choice[0] for choice in EcommerceSetting.HERO_FONT_CHOICES}
        font = (value or '').strip()
        return font if font in allowed else fallback

    @staticmethod
    def _sanitize_text_align(value, fallback):
        allowed = {choice[0] for choice in EcommerceSetting.TEXT_ALIGN_CHOICES}
        align = (value or '').strip()
        return align if align in allowed else fallback

    @staticmethod
    def _sanitize_vertical_align(value, fallback):
        allowed = {choice[0] for choice in EcommerceSetting.VERTICAL_ALIGN_CHOICES}
        align = (value or '').strip()
        return align if align in allowed else fallback

    def _get_text_style(self, font_value, color_value, size_value, *, default_font, default_color, default_size, min_size, max_size, serif=True, text_align=None):
        font = self._sanitize_font_family(font_value, default_font)
        color = self._sanitize_css_color(color_value, default_color)
        size = max(min_size, min(int(size_value or default_size), max_size))
        fallback = 'Georgia,serif' if serif else 'Helvetica,Arial,sans-serif'
        style = (
            f"font-family:'{font}',{fallback};"
            f"color:{color};"
            f"font-size:{size}px;"
        )
        if text_align:
            style += f"text-align:{text_align};"
        return style

    def get_brand_style(self):
        return self._get_text_style(
            self.brand_font, self.brand_color, self.brand_size,
            default_font='Cormorant Garamond', default_color='#151515', default_size=28,
            min_size=12, max_size=72,
        )

    def get_about_title_style(self):
        return self._get_text_style(
            'Cormorant Garamond', '#151515', getattr(self, 'about_title_size', None) or 34,
            default_font='Cormorant Garamond', default_color='#151515', default_size=34,
            min_size=16, max_size=96,
        )

    def get_hero_title_style(self):
        return self._get_text_style(
            self.hero_title_font, self.hero_title_color, self.hero_title_size,
            default_font='Cormorant Garamond', default_color='#ffffff', default_size=64,
            min_size=12, max_size=160,
        )

    def get_hero_subtitle_style(self):
        return self._get_text_style(
            self.hero_subtitle_font, self.hero_subtitle_color, self.hero_subtitle_size,
            default_font='Inter', default_color='#efefef', default_size=15,
            min_size=10, max_size=64, serif=False,
        )

    def get_banner_title_style(self, idx):
        text_align = self._sanitize_text_align(getattr(self, f'banner_{idx}_title_align', ''), 'center')
        return self._get_text_style(
            getattr(self, f'banner_{idx}_title_font', ''),
            getattr(self, f'banner_{idx}_title_color', ''),
            getattr(self, f'banner_{idx}_title_size', ''),
            default_font='Cormorant Garamond', default_color='#ffffff', default_size=42,
            min_size=12, max_size=96, text_align=text_align,
        )

    def get_banner_tile_style(self, idx):
        h = self._sanitize_text_align(getattr(self, f'banner_{idx}_title_align', ''), 'center')
        v = self._sanitize_vertical_align(getattr(self, f'banner_{idx}_title_valign', ''), 'center')
        h_map = {'left': 'flex-start', 'center': 'center', 'right': 'flex-end'}
        v_map = {'top': 'flex-start', 'center': 'center', 'bottom': 'flex-end'}
        return f"justify-content:{h_map[h]};align-items:{v_map[v]};"

    def get_google_fonts_url(self):
        families = []
        font_values = [
            self.brand_font,
            self.hero_title_font, self.hero_subtitle_font,
            self.banner_1_title_font, self.banner_2_title_font,
            self.banner_3_title_font, self.banner_4_title_font,
        ]
        for raw_font in font_values:
            font = self._sanitize_font_family(raw_font, '')
            if font and font not in families:
                families.append(font)
        for base_font in ('Inter', 'Cormorant Garamond'):
            if base_font not in families:
                families.append(base_font)
        query = '&'.join(
            f"family={font.replace(' ', '+')}:ital,wght@0,400;0,500;0,600;1,500"
            for font in families
        )
        return f'https://fonts.googleapis.com/css2?{query}&display=swap'

    def get_hero_google_fonts_url(self):
        return self.get_google_fonts_url()


class StorefrontBlock(models.Model):
    """Drag-and-drop layout blocks for Software (and future) storefronts."""

    BLOCK_HERO = 'hero'
    BLOCK_HEADING = 'heading'
    BLOCK_TEXT = 'text'
    BLOCK_IMAGE = 'image'
    BLOCK_FEATURES = 'features'
    BLOCK_PRODUCTS = 'products'
    BLOCK_CONTACT = 'contact'
    BLOCK_CTA = 'cta'
    BLOCK_SPACER = 'spacer'
    BLOCK_TYPE_CHOICES = [
        (BLOCK_HERO, 'Hero / หัวแบนเนอร์'),
        (BLOCK_HEADING, 'หัวข้อส่วน'),
        (BLOCK_TEXT, 'ข้อความ'),
        (BLOCK_IMAGE, 'รูปภาพ'),
        (BLOCK_FEATURES, 'คุณสมบัติ (การ์ด)'),
        (BLOCK_PRODUCTS, 'แพ็กเกจสินค้า'),
        (BLOCK_CONTACT, 'ติดต่อเรา'),
        (BLOCK_CTA, 'ปุ่มเรียกใช้'),
        (BLOCK_SPACER, 'ช่องว่าง'),
    ]

    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='storefront_blocks',
    )
    storefront_style = models.CharField(
        max_length=30, default='software', db_index=True,
        help_text='มักเป็น software — แยกบล็อกตามสไตล์หน้าร้าน',
    )
    page_key = models.CharField(max_length=40, default='home', db_index=True)
    block_type = models.CharField(max_length=30, choices=BLOCK_TYPE_CHOICES)
    sort_order = models.PositiveIntegerField(default=0)
    is_visible = models.BooleanField(default=True)
    title = models.CharField(max_length=255, blank=True, default='')
    title_en = models.CharField(max_length=255, blank=True, default='')
    subtitle = models.CharField(max_length=500, blank=True, default='')
    subtitle_en = models.CharField(max_length=500, blank=True, default='')
    body = models.TextField(blank=True, default='')
    body_en = models.TextField(blank=True, default='')
    image = models.ImageField(upload_to='ecommerce/blocks/', null=True, blank=True)
    image_2 = models.ImageField(upload_to='ecommerce/blocks/', null=True, blank=True, verbose_name='รูปภาพ 2')
    image_3 = models.ImageField(upload_to='ecommerce/blocks/', null=True, blank=True, verbose_name='รูปภาพ 3')
    link_url = models.CharField(max_length=500, blank=True, default='')
    link_label = models.CharField(max_length=120, blank=True, default='')
    link_label_en = models.CharField(max_length=120, blank=True, default='')
    settings = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'บล็อกเลย์เอาต์หน้าร้าน'
        verbose_name_plural = 'บล็อกเลย์เอาต์หน้าร้าน'
        indexes = [
            models.Index(fields=['tenant', 'storefront_style', 'page_key', 'sort_order']),
        ]

    def __str__(self):
        return f'{self.tenant_id}:{self.block_type}#{self.sort_order}'

    def localized(self, field, lang='th'):
        if lang == 'en':
            en_val = (getattr(self, f'{field}_en', '') or '').strip()
            if en_val:
                return en_val
        return (getattr(self, field, '') or '').strip()

    def feature_items(self, lang='th'):
        """Feature cards from settings.items (list of dicts)."""
        raw = (self.settings or {}).get('items') or []
        items = []
        for row in raw:
            if not isinstance(row, dict):
                continue
            title = (row.get('title_en') if lang == 'en' else None) or row.get('title') or ''
            text = (row.get('text_en') if lang == 'en' else None) or row.get('text') or ''
            title = (title or '').strip()
            text = (text or '').strip()
            if not title and not text:
                continue
            items.append({'title': title or 'Feature', 'text': text})
        return items


DEFAULT_PRODUCT_UNITS = [
    'ชิ้น', 'กล่อง', 'ตัว', 'ชุด', 'คู่', 'แพ็ค', 'อัน', 'แผ่น', 'ม้วน',
    'กิโลกรัม', 'กรัม', 'ลิตร', 'มิลลิลิตร', 'เมตร', 'เซนติเมตร',
    'งาน', 'ชั่วโมง', 'วัน', 'เดือน', 'ครั้ง',
]


class ProductUnit(models.Model):
    """Tenant-defined units for products/services (managed in company settings)."""
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='product_units', null=True, blank=True)
    name = models.CharField(max_length=50, verbose_name='หน่วย')
    sort_order = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['sort_order', 'name']
        unique_together = [['tenant', 'name']]
        verbose_name = 'หน่วยสินค้า/บริการ'
        verbose_name_plural = 'หน่วยสินค้า/บริการ'

    def __str__(self):
        return self.name


class Warehouse(models.Model):
    """Tenant warehouse / stock location (managed in company settings)."""
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='warehouses', verbose_name='Tenant')
    code = models.CharField(max_length=30, verbose_name='รหัสคลัง')
    name = models.CharField(max_length=255, verbose_name='ชื่อคลัง / Location')
    address = models.TextField(blank=True, default='', verbose_name='ที่อยู่ / รายละเอียด')
    is_default = models.BooleanField(default=False, verbose_name='คลังหลัก')
    is_active = models.BooleanField(default=True, verbose_name='ใช้งาน')
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'code']
        unique_together = [['tenant', 'code']]
        verbose_name = 'คลังสินค้า / Location'
        verbose_name_plural = 'คลังสินค้า / Location'

    def __str__(self):
        return f'{self.code} — {self.name}'


class StockBalance(models.Model):
    """On-hand quantity of a product in one warehouse."""
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='stock_balances')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='stock_balances')
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name='stock_balances')
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['warehouse__code', 'product__code']
        unique_together = [['tenant', 'product', 'warehouse']]
        verbose_name = 'ยอดคงเหลือตามคลัง'
        verbose_name_plural = 'ยอดคงเหลือตามคลัง'

    def __str__(self):
        return f'{self.product.code}@{self.warehouse.code}={self.qty}'


class StockMove(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='stock_moves', verbose_name='Tenant', null=True, blank=True)
    sdate = models.DateField()
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    warehouse = models.ForeignKey(
        Warehouse, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='stock_moves', verbose_name='คลังสินค้า',
    )
    transfer_warehouse = models.ForeignKey(
        Warehouse, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='transfer_stock_moves', verbose_name='คลังปลายทาง/ต้นทาง',
    )
    move_type = models.CharField(max_length=20, choices=MOVE_TYPES)
    qty = models.DecimalField(max_digits=14, decimal_places=2)
    cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    ref_type = models.CharField(max_length=50, blank=True)
    ref_id = models.CharField(max_length=50, blank=True)
    lot_number = models.CharField(
        max_length=100, blank=True, default='',
        verbose_name='Lot / Batch number',
    )
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-id']

    def __str__(self):
        wh = self.warehouse.code if self.warehouse_id else '-'
        return f'{self.sdate} {self.move_type} {self.product_id}@{wh} x {self.qty}'


class Tenant(models.Model):
    slug = models.CharField(max_length=50, unique=True, verbose_name='URL Slug')
    name = models.CharField(max_length=255, verbose_name='ชื่อบริษัท/องค์กร')
    is_active = models.BooleanField(default=True, verbose_name='ใช้งาน')
    package = models.ForeignKey(
        'Package',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tenants',
        verbose_name='แพ็กเกจ',
    )
    package_started_at = models.DateTimeField(null=True, blank=True, verbose_name='เริ่มแพ็กเกจ')
    trial_ends_at = models.DateTimeField(null=True, blank=True, verbose_name='สิ้นสุดทดลองใช้')
    expiry_warn_14d_sent_for = models.DateField(
        null=True, blank=True,
        verbose_name='ส่งแจ้งเตือน 14 วันแล้วสำหรับวันหมดอายุ',
    )
    expiry_warn_60d_sent_for = models.DateField(
        null=True, blank=True,
        verbose_name='ส่งแจ้งเตือน 60 วันแล้วสำหรับวันหมดอายุ',
    )
    lock_warn_sent_for = models.DateField(
        null=True, blank=True,
        verbose_name='ส่งแจ้งเตือนล็อกแล้วสำหรับวันหมดอายุ',
    )
    has_used_starter = models.BooleanField(
        default=False,
        verbose_name='เคยใช้ Starter แล้ว',
        help_text='Tenant ใช้แพ็กเกจ Starter ได้เพียงครั้งเดียว',
    )
    signup_note = models.TextField(
        blank=True,
        default='',
        verbose_name='หมายเหตุตอนสมัคร',
    )
    # Dedicated storage preference (configured by platform superuser on create)
    DB_BACKEND_SQLITE = 'sqlite'
    DB_BACKEND_POSTGRES = 'postgresql'
    DB_BACKEND_CHOICES = [
        (DB_BACKEND_SQLITE, 'SQLite3'),
        (DB_BACKEND_POSTGRES, 'PostgreSQL'),
    ]
    db_backend = models.CharField(
        max_length=20,
        choices=DB_BACKEND_CHOICES,
        default=DB_BACKEND_SQLITE,
        verbose_name='ที่เก็บข้อมูล (Storage)',
        help_text='เลือกตอนสร้าง Tenant — SQLite3 ไฟล์ หรือ PostgreSQL แยก',
    )
    db_url = models.CharField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='PostgreSQL URL',
        help_text='เช่น postgresql://host:5432/dbname (ไม่ต้องใส่ user/password ใน URL)',
    )
    db_user = models.CharField(max_length=150, blank=True, default='', verbose_name='PostgreSQL username')
    db_password = EncryptedCharField(
        max_length=512,
        blank=True,
        default='',
        verbose_name='PostgreSQL password',
    )
    db_host = models.CharField(max_length=255, blank=True, default='', verbose_name='PostgreSQL host')
    db_port = models.PositiveIntegerField(null=True, blank=True, verbose_name='PostgreSQL port')
    db_name = models.CharField(max_length=150, blank=True, default='', verbose_name='Database name')
    db_sqlite_path = models.CharField(
        max_length=500,
        blank=True,
        default='',
        verbose_name='พาธไฟล์ SQLite3',
    )
    db_status = models.CharField(
        max_length=20,
        blank=True,
        default='',
        verbose_name='สถานะที่เก็บข้อมูล',
        help_text='ready / pending / error',
    )
    db_last_error = models.TextField(blank=True, default='', verbose_name='ข้อผิดพลาดที่เก็บข้อมูลล่าสุด')
    created_at = models.DateTimeField(auto_now_add=True)

    PACKAGE_EXPIRY_WARN_DAYS = 60
    PACKAGE_LOCK_GRACE_DAYS = 2

    class Meta:
        ordering = ['slug']
        verbose_name = 'Tenant (ลูกค้า)'

    def __str__(self):
        return f'{self.slug} — {self.name}'

    @property
    def storage_label(self):
        from .tenant_storage import storage_summary
        return storage_summary(self)

    def apply_package(self, package, *, start_trial=True, trial_days=None):
        """Assign package and set trial window when the package has trial_days."""
        from django.utils import timezone

        self.package = package
        now = timezone.now()
        if self.package_started_at is None or start_trial:
            self.package_started_at = now
        days = trial_days
        if days is None and package:
            days = package.trial_days
        if package and days and start_trial:
            self.trial_ends_at = now + timedelta(days=days)
            self.expiry_warn_14d_sent_for = None
            self.expiry_warn_60d_sent_for = None
            self.lock_warn_sent_for = None
        elif package and not package.trial_days:
            self.trial_ends_at = None
            self.expiry_warn_14d_sent_for = None
            self.expiry_warn_60d_sent_for = None
            self.lock_warn_sent_for = None
        if package and getattr(package, 'is_free_tier', False):
            self.has_used_starter = True

    def package_expiry_local_date(self):
        """
        Last calendar day the package is valid (local TZ).

        trial_ends_at is stored as midnight (00:00) of the day AFTER the last
        valid day — i.e. expires at midnight ending that last day.
        """
        from django.utils import timezone
        if not self.trial_ends_at:
            return None
        end = timezone.localtime(self.trial_ends_at)
        if end.hour == 0 and end.minute == 0 and end.second == 0 and end.microsecond == 0:
            return (end - timedelta(days=1)).date()
        return end.date()

    def set_trial_expiry_local_date(self, expiry_date):
        """Set trial_ends_at from the last valid calendar day (local TZ). None clears trial."""
        from datetime import datetime, time
        from django.utils import timezone

        if expiry_date is None:
            self.trial_ends_at = None
        else:
            self.trial_ends_at = timezone.make_aware(
                datetime.combine(expiry_date + timedelta(days=1), time.min)
            )
        self.expiry_warn_14d_sent_for = None
        self.expiry_warn_60d_sent_for = None
        self.lock_warn_sent_for = None

    def package_lock_at(self):
        """Hard lock at 00:00 local time on (expiry date + 2 days)."""
        from datetime import datetime, time
        from django.utils import timezone

        exp = self.package_expiry_local_date()
        if not exp:
            return None
        lock_date = exp + timedelta(days=self.PACKAGE_LOCK_GRACE_DAYS)
        return timezone.make_aware(datetime.combine(lock_date, time.min))

    def days_until_package_expiry(self):
        """Days until expiry date (0 = expires today, negative = past). None if no expiry."""
        from django.utils import timezone
        exp = self.package_expiry_local_date()
        if not exp:
            return None
        return (exp - timezone.localdate()).days

    def is_in_package_grace_period(self):
        """True after expiry midnight but before hard lock."""
        from django.utils import timezone
        if not self.trial_ends_at:
            return False
        now = timezone.now()
        lock_at = self.package_lock_at()
        return now >= self.trial_ends_at and lock_at is not None and now < lock_at

    def is_package_locked(self):
        """True when past lock datetime (expiry date + 2 days at 00:00)."""
        from django.utils import timezone
        lock_at = self.package_lock_at()
        return bool(lock_at and timezone.now() >= lock_at)

    def needs_expiry_warning(self):
        """True when within 60 days of expiry (and not yet expired/locked)."""
        days = self.days_until_package_expiry()
        if days is None:
            return False
        return 0 <= days <= self.PACKAGE_EXPIRY_WARN_DAYS and not self.is_package_locked()

    @property
    def is_package_entitled(self):
        """False only after hard lock (grace of 2 days after expiry date)."""
        if not self.package_id:
            return True
        if not self.trial_ends_at:
            return True
        return not self.is_package_locked()

    def enabled_feature_keys(self):
        if not self.package_id:
            from .permissions import FEATURE_KEYS
            return set(FEATURE_KEYS)
        if not self.is_package_entitled:
            return {'dashboard'}
        return self.package.enabled_feature_keys()

    def user_count(self):
        """จำนวนผู้ใช้ที่ผูกกับ Tenant นี้ (นับทุกบัญชี รวมปิดใช้งาน)."""
        return self.user_profiles.count()

    def max_users_allowed(self):
        """โควต้าผู้ใช้ตามแพ็กเกจปัจจุบัน."""
        if self.package_id:
            return self.package.effective_max_users()
        return Package.DEFAULT_MAX_USERS.get(Package.CODE_STARTER, 3)

    def users_remaining(self):
        return max(0, self.max_users_allowed() - self.user_count())

    def can_add_user(self):
        return self.user_count() < self.max_users_allowed()


class Package(models.Model):
    CODE_STARTER = 'starter'
    CODE_BUSINESS = 'business'
    CODE_ENTERPRISE = 'enterprise'
    CODE_CHOICES = [
        (CODE_STARTER, 'Starter'),
        (CODE_BUSINESS, 'Business'),
        (CODE_ENTERPRISE, 'Enterprise'),
    ]
    DEFAULT_MAX_USERS = {
        CODE_STARTER: 3,
        CODE_BUSINESS: 10,
        CODE_ENTERPRISE: 20,
    }

    code = models.CharField(
        max_length=30, unique=True, verbose_name='รหัสแพ็กเกจ',
        help_text='เช่น starter, business, enterprise หรือรหัสใหม่ที่กำหนดเอง (a-z, 0-9, _, -)',
    )
    name = models.CharField(max_length=100, verbose_name='ชื่อแพ็กเกจ')
    tagline = models.CharField(max_length=255, blank=True, default='', verbose_name='คำโปรย')
    description = models.TextField(blank=True, default='', verbose_name='รายละเอียด')
    price_label = models.CharField(max_length=100, blank=True, default='', verbose_name='ป้ายราคา')
    price_note = models.CharField(max_length=255, blank=True, default='', verbose_name='หมายเหตุราคา')
    price_amount = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ราคาชำระ (บาท)',
        help_text='ยอดเงินสำหรับ PromptPay QR เมื่ออัปเกรด/ต่ออายุ',
    )
    max_users = models.PositiveIntegerField(
        default=3,
        verbose_name='จำนวนผู้ใช้สูงสุด',
        help_text='Starter 3 / Business 10 / Enterprise 20 (หรือกำหนดเอง)',
    )
    trial_days = models.PositiveIntegerField(default=30, verbose_name='ทดลองใช้ (วัน)')
    subscription_days = models.PositiveIntegerField(
        default=365, verbose_name='อายุสมาชิกหลังชำระ (วัน)',
        help_text='เมื่ออนุมัติการชำระ ระบบต่ออายุตามจำนวนวันนี้ (Starter ใช้ค่าทดลองใช้ถ้าไม่ระบุ)',
    )
    is_featured = models.BooleanField(default=False, verbose_name='แนะนำ')
    is_active = models.BooleanField(default=True, verbose_name='แสดงบนหน้าเว็บ')
    sort_order = models.PositiveIntegerField(default=0, verbose_name='ลำดับ')
    highlight_features = models.JSONField(default=list, blank=True, verbose_name='จุดเด่นหน้าเว็บ')
    overwrite_public_highlights = models.BooleanField(
        default=False,
        verbose_name='Overwrite รายการหน้าเว็บ',
        help_text='ถ้าเปิด ใช้ข้อความที่กรอกเองบนหน้าแรก/อัปเกรด แทนรายการจากช่องติ๊กฟีเจอร์',
    )
    feature_keys = models.JSONField(default=list, blank=True, verbose_name='ฟีเจอร์ในแพ็กเกจ')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'แพ็กเกจ'
        verbose_name_plural = 'แพ็กเกจ'

    def __str__(self):
        return self.name

    def enabled_feature_keys(self):
        from .permissions import FEATURE_KEYS
        keys = {key for key in (self.feature_keys or []) if key in FEATURE_KEYS}
        keys.add('dashboard')
        return keys

    def display_highlights(self):
        """Bullets for cards. Custom overwrite wins; otherwise from feature_keys."""
        from .permissions import public_feature_lines
        intro, items = public_feature_lines(self)
        if intro:
            return [intro] + list(items)
        return list(items)

    def feature_count(self):
        return len(self.enabled_feature_keys())

    def effective_max_users(self):
        """โควต้าผู้ใช้ — ใช้ค่าใน DB หรือค่ามาตรฐานตามรหัสแพ็กเกจ."""
        if self.max_users and self.max_users > 0:
            return int(self.max_users)
        return int(self.DEFAULT_MAX_USERS.get(self.code, 3))

    @property
    def is_free_tier(self):
        """Legacy compatibility: currently all packages are paid packages."""
        return False

    def display_price_label(self):
        """Consistent price text for cards / home / compare (e.g. '5,990 บาท/ปี')."""
        amount = self.price_amount
        if amount is not None and Decimal(str(amount)) > 0:
            amt = Decimal(str(amount))
            if amt == amt.to_integral_value():
                return f'{amt:,.0f} บาท/ปี'
            return f'{amt:,.2f} บาท/ปี'
        return (self.price_label or '').strip() or self.name

    def billing_period_days(self):
        return self.subscription_days or 365


class PackageApplicant(models.Model):
    """Subscriber / trial applicant tracking record (superuser CRM)."""
    STATUS_PENDING = 'pending_approval'
    STATUS_ACTIVE_TRIAL = 'active_trial'
    STATUS_ACTIVE_PAID = 'active_paid'
    STATUS_EXPIRING = 'expiring_soon'
    STATUS_EXPIRED = 'expired'
    STATUS_LOCKED = 'locked'
    STATUS_REJECTED = 'rejected'
    STATUS_INACTIVE = 'inactive'
    STATUS_CHOICES = [
        (STATUS_PENDING, 'รออนุมัติ'),
        (STATUS_ACTIVE_TRIAL, 'ทดลองใช้'),
        (STATUS_ACTIVE_PAID, 'ใช้งาน (ชำระแล้ว)'),
        (STATUS_EXPIRING, 'ใกล้หมดอายุ'),
        (STATUS_EXPIRED, 'หมดอายุ'),
        (STATUS_LOCKED, 'ถูกล็อก'),
        (STATUS_REJECTED, 'ปฏิเสธ'),
        (STATUS_INACTIVE, 'ปิดใช้งาน'),
    ]

    tenant = models.OneToOneField(
        'Tenant', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='package_applicant',
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='package_applicants',
    )
    package = models.ForeignKey(
        'Package', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='applicants',
    )
    status = models.CharField(
        max_length=30, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True,
    )
    company_name = models.CharField(max_length=255, blank=True, default='')
    address = models.TextField(blank=True, default='')
    tax_id = models.CharField(max_length=50, blank=True, default='')
    first_name = models.CharField(max_length=150, blank=True, default='')
    last_name = models.CharField(max_length=150, blank=True, default='')
    email = models.EmailField(blank=True, default='')
    phone = models.CharField(max_length=40, blank=True, default='')
    login_username = models.CharField(
        max_length=150, blank=True, default='',
        verbose_name='ชื่อผู้ใช้ (ล็อกอิน)',
    )
    login_password = models.CharField(
        max_length=128, blank=True, default='',
        verbose_name='รหัสผ่าน (สำเนาสำหรับ Superuser)',
    )
    note = models.TextField(blank=True, default='')
    package_name = models.CharField(max_length=100, blank=True, default='')
    package_code = models.CharField(max_length=30, blank=True, default='')
    trial_ends_at = models.DateTimeField(null=True, blank=True)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    last_renewed_at = models.DateTimeField(null=True, blank=True)
    expiry_warn_60d_sent_for = models.DateField(
        null=True, blank=True,
        verbose_name='ส่งแจ้งเตือน 60 วันแล้วสำหรับวันหมดอายุ',
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'ผู้สมัครใช้งาน'
        verbose_name_plural = 'ผู้สมัครใช้งาน'
        indexes = [
            models.Index(fields=['status', '-created_at']),
            models.Index(fields=['expiry_date', 'status']),
        ]

    def __str__(self):
        return f'{self.company_name or self.email} ({self.get_status_display()})'

    @property
    def applicant_full_name(self):
        return ' '.join(p for p in [self.first_name, self.last_name] if p).strip()

    def days_until_expiry(self):
        from django.utils import timezone
        if self.tenant_id:
            return self.tenant.days_until_package_expiry()
        if not self.expiry_date:
            return None
        return (self.expiry_date - timezone.localdate()).days


class PackageApplicantEvent(models.Model):
    """Timeline history for a package applicant."""
    EVENT_SUBMITTED = 'submitted'
    EVENT_APPROVED = 'approved'
    EVENT_REJECTED = 'rejected'
    EVENT_TRIAL_STARTED = 'trial_started'
    EVENT_RENEW_REQUESTED = 'renew_requested'
    EVENT_PAYMENT_SUBMITTED = 'payment_submitted'
    EVENT_PAYMENT_APPROVED = 'payment_approved'
    EVENT_PAYMENT_REJECTED = 'payment_rejected'
    EVENT_PACKAGE_CHANGED = 'package_changed'
    EVENT_EXPIRY_WARN_60D = 'expiry_warn_60d'
    EVENT_EXPIRED = 'expired'
    EVENT_LOCKED = 'locked'
    EVENT_NOTE = 'note'
    EVENT_CHOICES = [
        (EVENT_SUBMITTED, 'ส่งคำขอสมัคร'),
        (EVENT_APPROVED, 'อนุมัติใช้งาน'),
        (EVENT_REJECTED, 'ปฏิเสธ'),
        (EVENT_TRIAL_STARTED, 'เริ่มทดลองใช้'),
        (EVENT_RENEW_REQUESTED, 'ขอต่ออายุ/อัปเกรด'),
        (EVENT_PAYMENT_SUBMITTED, 'ส่งสลิปชำระเงิน'),
        (EVENT_PAYMENT_APPROVED, 'อนุมัติการชำระเงิน'),
        (EVENT_PAYMENT_REJECTED, 'ปฏิเสธการชำระเงิน'),
        (EVENT_PACKAGE_CHANGED, 'เปลี่ยนแพ็กเกจ'),
        (EVENT_EXPIRY_WARN_60D, 'แจ้งเตือนใกล้หมดอายุ (<60 วัน)'),
        (EVENT_EXPIRED, 'หมดอายุ'),
        (EVENT_LOCKED, 'ถูกล็อก'),
        (EVENT_NOTE, 'บันทึกภายใน'),
    ]

    applicant = models.ForeignKey(
        PackageApplicant, on_delete=models.CASCADE, related_name='events',
    )
    event_type = models.CharField(max_length=40, choices=EVENT_CHOICES, db_index=True)
    title = models.CharField(max_length=255)
    detail = models.TextField(blank=True, default='')
    package_name = models.CharField(max_length=100, blank=True, default='')
    amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='package_applicant_events',
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'ประวัติผู้สมัครใช้งาน'
        verbose_name_plural = 'ประวัติผู้สมัครใช้งาน'

    def __str__(self):
        return f'{self.applicant_id}: {self.title}'


class PackagePayment(models.Model):
    """Package upgrade/renewal payment with PromptPay slip for superuser approval."""
    STATUS_PENDING_PAYMENT = 'pending_payment'
    STATUS_PENDING_APPROVAL = 'pending_approval'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'
    STATUS_CHOICES = [
        (STATUS_PENDING_PAYMENT, 'รอชำระเงิน'),
        (STATUS_PENDING_APPROVAL, 'รออนุมัติ'),
        (STATUS_APPROVED, 'อนุมัติแล้ว'),
        (STATUS_REJECTED, 'ปฏิเสธ'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='package_payments')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='package_payments',
    )
    package = models.ForeignKey('Package', on_delete=models.PROTECT, related_name='payments')
    amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    list_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), verbose_name='ราคาเต็ม')
    credit_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'), verbose_name='ส่วนลด/เครดิต')
    billing_kind = models.CharField(
        max_length=20,
        default='full',
        choices=[
            ('full', 'ราคาเต็ม (ต่ออายุ/เปลี่ยนรอบ)'),
            ('upgrade_diff', 'ส่วนต่างอัปเกรด'),
        ],
        verbose_name='ประเภทการคิดเงิน',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING_PAYMENT)
    slip = models.FileField(upload_to='package_slips/%Y/%m/', null=True, blank=True, verbose_name='สลิปโอนเงิน')
    note = models.CharField(max_length=500, blank=True, default='')
    admin_note = models.CharField(max_length=500, blank=True, default='')
    payer_company_name = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อบริษัทผู้ชำระ')
    payer_address = models.TextField(blank=True, default='', verbose_name='ที่อยู่ผู้ชำระ')
    payer_tax_id = models.CharField(max_length=50, blank=True, default='', verbose_name='เลขนิติบุคคลผู้ชำระ')
    payer_contact_name = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อผู้ติดต่อ')
    payer_phone = models.CharField(max_length=50, blank=True, default='', verbose_name='เบอร์โทรผู้ติดต่อ')
    payer_email = models.EmailField(blank=True, default='', verbose_name='อีเมลผู้ติดต่อ')
    customer = models.ForeignKey(
        'Customer', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='package_payments', verbose_name='ลูกค้า (ระบบออกใบกำกับ)',
    )
    invoice = models.ForeignKey(
        'Invoice', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='package_payments', verbose_name='ใบกำกับภาษี',
    )
    quotation = models.ForeignKey(
        'Quotation', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='package_payments', verbose_name='ใบเสนอราคา',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='reviewed_package_payments',
    )

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'การชำระแพ็กเกจ'
        verbose_name_plural = 'การชำระแพ็กเกจ'

    def __str__(self):
        return f'{self.tenant.slug} → {self.package.code} ({self.status}) {self.amount}'

    def slip_file_exists(self):
        if not self.slip:
            return False
        try:
            return self.slip.storage.exists(self.slip.name)
        except Exception:
            return False


class ContactMessage(models.Model):
    """Public Contact Us form submissions (inbox for superuser)."""
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True, default='')
    subject = models.CharField(max_length=200, blank=True, default='')
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    email_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'ข้อความติดต่อเรา'
        verbose_name_plural = 'ข้อความติดต่อเรา'

    def __str__(self):
        return f'{self.name}: {self.subject or self.message[:40]}'


class EcommerceContactMessage(models.Model):
    """E-Shop visitor contact form submissions (per tenant)."""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='ecommerce_contact_messages',
    )
    name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=40, blank=True, default='')
    subject = models.CharField(max_length=200, blank=True, default='')
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    email_sent = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'ข้อความติดต่อ E-Shop'
        verbose_name_plural = 'ข้อความติดต่อ E-Shop'
        indexes = [
            models.Index(fields=['tenant', '-created_at']),
        ]

    def __str__(self):
        return f'{self.tenant.slug}: {self.name} — {self.subject or self.message[:40]}'


class TenantActivityLog(models.Model):
    """Tenant log book: users, chart of accounts, package renewals, important documents."""
    CATEGORY_USER = 'user'
    CATEGORY_ACCOUNT = 'account'
    CATEGORY_PACKAGE = 'package'
    CATEGORY_DOCUMENT = 'document'
    CATEGORY_BACKUP = 'backup'
    CATEGORY_CHOICES = [
        (CATEGORY_USER, 'ผู้ใช้'),
        (CATEGORY_ACCOUNT, 'ผังบัญชี'),
        (CATEGORY_PACKAGE, 'แพ็กเกจ'),
        (CATEGORY_DOCUMENT, 'เอกสาร'),
        (CATEGORY_BACKUP, 'สำรองข้อมูล'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='activity_logs')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='tenant_activity_logs',
    )
    username = models.CharField(max_length=150, blank=True, default='')
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, db_index=True)
    action = models.CharField(max_length=64, db_index=True)
    summary = models.CharField(max_length=500)
    object_type = models.CharField(max_length=80, blank=True, default='')
    object_id = models.CharField(max_length=80, blank=True, default='')
    object_label = models.CharField(max_length=255, blank=True, default='')
    detail = models.TextField(blank=True, default='')
    ip_address = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'บันทึกกิจกรรม Tenant'
        verbose_name_plural = 'บันทึกกิจกรรม Tenant'
        indexes = [
            models.Index(fields=['tenant', '-created_at']),
            models.Index(fields=['tenant', 'category', '-created_at']),
        ]

    def __str__(self):
        return f'{self.tenant.slug} [{self.category}] {self.summary}'


class TenantBackupSchedule(models.Model):
    """Customer-configured automatic Tenant backup pack export."""

    class Frequency(models.TextChoices):
        DAILY = 'daily', 'รายวัน'
        WEEKLY = 'weekly', 'รายสัปดาห์'
        MONTHLY = 'monthly', 'รายเดือน'

    tenant = models.OneToOneField(
        'Tenant',
        on_delete=models.CASCADE,
        related_name='backup_schedule',
        verbose_name='Tenant',
    )
    enabled = models.BooleanField(default=False, verbose_name='เปิด export อัตโนมัติ')
    frequency = models.CharField(
        max_length=20,
        choices=Frequency.choices,
        default=Frequency.WEEKLY,
        verbose_name='ความถี่',
    )
    weekday = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name='วันในสัปดาห์ (1=จันทร์ … 7=อาทิตย์)',
        help_text='ใช้เมื่อความถี่ = รายสัปดาห์',
    )
    day_of_month = models.PositiveSmallIntegerField(
        null=True,
        blank=True,
        verbose_name='วันที่ในเดือน (1–28)',
        help_text='ใช้เมื่อความถี่ = รายเดือน',
    )
    schedule_time = models.TimeField(
        default=time(2, 0),
        verbose_name='เวลา (โซนเวลาเซิร์ฟเวอร์)',
    )
    keep_copies = models.PositiveSmallIntegerField(
        default=7,
        verbose_name='จำนวนไฟล์ที่เก็บไว้สูงสุด',
        help_text='เมื่อเกินจะลบไฟล์เก่าที่สุดของ Tenant นี้',
    )
    include_media = models.BooleanField(
        default=True,
        verbose_name='รวมไฟล์แนบ / สื่อ',
    )
    last_run_at = models.DateTimeField(null=True, blank=True, verbose_name='รันล่าสุด')
    next_run_at = models.DateTimeField(null=True, blank=True, verbose_name='รันครั้งถัดไป')
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tenant_backup_schedules_updated',
    )
    updated_at = models.DateTimeField(auto_now=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'กำหนดเวลาสำรอง Tenant'
        verbose_name_plural = 'กำหนดเวลาสำรอง Tenant'

    def __str__(self):
        state = 'ON' if self.enabled else 'OFF'
        return f'{self.tenant.slug} backup schedule [{state}]'


class TenantBackupLog(models.Model):
    """Per-tenant backup pack history — auditor evidence + download index."""

    class Trigger(models.TextChoices):
        MANUAL = 'manual', 'ลูกค้าสำรองเอง'
        SCHEDULED = 'scheduled', 'ตามกำหนดเวลา'
        PLATFORM = 'platform', 'ระดับแพลตฟอร์ม'
        PRE_RESTORE = 'pre_restore', 'สำรองอัตโนมัติก่อนกู้คืน'

    class Status(models.TextChoices):
        QUEUED = 'queued', 'รอคิว'
        RUNNING = 'running', 'กำลังสำรอง'
        SUCCESS = 'success', 'สำเร็จ'
        FAILED = 'failed', 'ไม่สำเร็จ'

    tenant = models.ForeignKey(
        'Tenant',
        on_delete=models.CASCADE,
        related_name='backup_logs',
        verbose_name='Tenant',
    )
    trigger = models.CharField(max_length=20, choices=Trigger.choices, default=Trigger.MANUAL)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.QUEUED,
        db_index=True,
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tenant_backup_requests',
    )
    requested_by_username = models.CharField(max_length=150, blank=True, default='')
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    filename = models.CharField(max_length=255, blank=True, default='')
    relative_path = models.CharField(
        max_length=500,
        blank=True,
        default='',
        help_text='พาธสัมพัทธ์ภายใต้ MEDIA_ROOT',
    )
    size_bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default='')
    include_media = models.BooleanField(default=True)
    scope_summary = models.TextField(
        blank=True,
        default='',
        help_text='สรุปขอบเขตสำหรับผู้ตรวจประเมิน',
    )
    manifest = models.JSONField(default=dict, blank=True)
    error_message = models.TextField(blank=True, default='')
    download_count = models.PositiveIntegerField(default=0)
    batch = models.ForeignKey(
        'PlatformBackupBatch',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='logs',
        verbose_name='ชุดสำรองทุก Tenant',
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Backup log (Tenant)'
        verbose_name_plural = 'Backup log (Tenant)'
        indexes = [
            models.Index(fields=['tenant', '-created_at']),
            models.Index(fields=['tenant', 'status', '-created_at']),
        ]

    def __str__(self):
        return f'{self.tenant.slug} [{self.status}] {self.filename or self.pk}'


class PlatformBackupBatch(models.Model):
    """One superuser 'Backup all tenants' run (one TenantBackupLog per tenant)."""

    class Status(models.TextChoices):
        RUNNING = 'running', 'กำลังสำรอง'
        SUCCESS = 'success', 'สำเร็จทั้งหมด'
        PARTIAL = 'partial', 'สำเร็จบางส่วน'
        FAILED = 'failed', 'ไม่สำเร็จ'

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='platform_backup_batches',
    )
    created_by_username = models.CharField(max_length=150, blank=True, default='')
    class Delivery(models.TextChoices):
        SERVER = 'server', 'เก็บบน Server'
        DOWNLOAD = 'download', 'Download เป็น ZIP (ลบสำเนาบน Server หลังดาวน์โหลดสำเร็จ)'
        BOTH = 'both', 'เก็บบน Server และ Download ZIP'

    include_media = models.BooleanField(default=True)
    delivery = models.CharField(max_length=20, choices=Delivery.choices, default=Delivery.SERVER)
    downloaded_at = models.DateTimeField(null=True, blank=True)
    server_copies_removed = models.BooleanField(default=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.RUNNING, db_index=True)
    total_tenants = models.PositiveIntegerField(default=0)
    done_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Backup ทุก Tenant'
        verbose_name_plural = 'Backup ทุก Tenant'

    def __str__(self):
        return f'Platform backup #{self.pk} [{self.status}] {self.done_count}/{self.total_tenants}'


class TenantRestoreLog(models.Model):
    """Logbook of restoring one tenant's data from a backup pack (superuser)."""

    class Status(models.TextChoices):
        QUEUED = 'queued', 'รอคิว'
        RUNNING = 'running', 'กำลังกู้คืน'
        SUCCESS = 'success', 'สำเร็จ'
        FAILED = 'failed', 'ไม่สำเร็จ'

    class SourceKind(models.TextChoices):
        BACKUP_LOG = 'backup_log', 'ไฟล์สำรองบนเซิร์ฟเวอร์'
        UPLOAD = 'upload', 'อัปโหลดไฟล์'

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='restore_logs')
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='tenant_restore_requests',
    )
    requested_by_username = models.CharField(max_length=150, blank=True, default='')
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED, db_index=True)
    source_kind = models.CharField(max_length=20, choices=SourceKind.choices, default=SourceKind.BACKUP_LOG)
    source_backup_log = models.ForeignKey(
        'TenantBackupLog',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='restores_from',
    )
    source_filename = models.CharField(max_length=255, blank=True, default='')
    source_tenant_slug = models.CharField(max_length=100, blank=True, default='')
    upload_path = models.CharField(max_length=500, blank=True, default='')
    restore_media = models.BooleanField(default=True)
    pre_restore_backup = models.ForeignKey(
        'TenantBackupLog',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='restores_protected',
    )
    inserted_rows = models.PositiveIntegerField(default=0)
    media_restored = models.PositiveIntegerField(default=0)
    error_message = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Restore log (Tenant)'
        verbose_name_plural = 'Restore log (Tenant)'

    def __str__(self):
        return f'{self.tenant.slug} restore [{self.status}] {self.source_filename or self.pk}'


class GitHubPushLog(models.Model):
    """Logbook of code pushes from the superuser panel to the GitHub repository."""

    STATUS_SUCCESS = 'success'
    STATUS_FAILED = 'failed'
    STATUS_SKIPPED = 'skipped'
    STATUS_CHOICES = [
        (STATUS_SUCCESS, 'สำเร็จ'),
        (STATUS_FAILED, 'ล้มเหลว'),
        (STATUS_SKIPPED, 'ข้าม'),
    ]

    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='github_push_logs',
    )
    username = models.CharField(max_length=150, blank=True, default='')
    repo_url = models.URLField(max_length=500, blank=True, default='')
    branch = models.CharField(max_length=120, blank=True, default='')
    commit_sha = models.CharField(max_length=64, blank=True, default='')
    commit_message = models.CharField(max_length=500, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_FAILED, db_index=True)
    summary = models.CharField(max_length=500, blank=True, default='')
    detail = models.TextField(blank=True, default='')
    files_changed = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'GitHub Push Log'
        verbose_name_plural = 'GitHub Push Logs'

    def __str__(self):
        return f'[{self.status}] {self.commit_message or self.summary or self.pk}'


class CodeVersion(models.Model):
    """Logbook of code versions (Git tags) created from the superuser panel."""

    STATUS_SUCCESS = 'success'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [
        (STATUS_SUCCESS, 'สำเร็จ'),
        (STATUS_FAILED, 'ล้มเหลว'),
    ]

    version = models.CharField(max_length=60, db_index=True)
    notes = models.TextField(blank=True, default='')
    commit_sha = models.CharField(max_length=64, blank=True, default='')
    commit_subject = models.CharField(max_length=500, blank=True, default='')
    branch = models.CharField(max_length=120, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_FAILED, db_index=True)
    pushed_to_github = models.BooleanField(default=False)
    summary = models.CharField(max_length=500, blank=True, default='')
    detail = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='code_versions',
    )
    username = models.CharField(max_length=150, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Code Version'
        verbose_name_plural = 'Code Versions'

    def __str__(self):
        return f'{self.version} [{self.status}]'


class TaxAuditTrail(models.Model):
    """Immutable RD-compliant audit trail for tax / GL affecting documents.

    Rows are append-only: updates and deletes are blocked at the model layer.
    """

    ACTION_CREATE = 'create'
    ACTION_UPDATE = 'update'
    ACTION_ADJUST = 'adjust'
    ACTION_REVERSE = 'reverse'
    ACTION_DELETE_BLOCKED = 'delete_blocked'
    ACTION_CHOICES = [
        (ACTION_CREATE, 'สร้าง'),
        (ACTION_UPDATE, 'แก้ไข'),
        (ACTION_ADJUST, 'รายการปรับปรุง'),
        (ACTION_REVERSE, 'กลับรายการ'),
        (ACTION_DELETE_BLOCKED, 'พยายามลบ (ถูกปฏิเสธ)'),
    ]

    SCOPE_SALES_VAT = 'sales_vat'
    SCOPE_PURCHASE_VAT = 'purchase_vat'
    SCOPE_WHT = 'wht'
    SCOPE_GL = 'gl'
    SCOPE_CHOICES = [
        (SCOPE_SALES_VAT, 'ภาษีขาย'),
        (SCOPE_PURCHASE_VAT, 'ภาษีซื้อ'),
        (SCOPE_WHT, 'หัก ณ ที่จ่าย'),
        (SCOPE_GL, 'บัญชีแยกประเภท'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='tax_audit_trails')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='tax_audit_trails',
    )
    username = models.CharField(max_length=150, blank=True, default='')
    action = models.CharField(max_length=20, choices=ACTION_CHOICES, db_index=True)
    scopes = models.CharField(
        max_length=80, blank=True, default='',
        help_text='comma-separated: sales_vat,purchase_vat,wht,gl',
    )
    object_type = models.CharField(max_length=80, db_index=True)
    object_id = models.CharField(max_length=80, blank=True, default='', db_index=True)
    object_label = models.CharField(max_length=255, blank=True, default='')
    summary = models.CharField(max_length=500)
    reason = models.TextField(
        blank=True, default='',
        verbose_name='เหตุผลประกอบ',
        help_text='จำเป็นสำหรับรายการปรับปรุง / กลับรายการ ตามข้อกำหนดกรมสรรพากร',
    )
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(null=True, blank=True)
    ip_address = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'Audit Trail (ภาษี/บัญชี)'
        verbose_name_plural = 'Audit Trail (ภาษี/บัญชี)'
        indexes = [
            models.Index(fields=['tenant', '-created_at']),
            models.Index(fields=['tenant', 'object_type', 'object_id']),
            models.Index(fields=['tenant', 'action', '-created_at']),
        ]

    def __str__(self):
        return f'{self.tenant.slug} {self.action} {self.object_type} {self.object_label}'

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValueError('TaxAuditTrail is immutable — cannot update existing rows')
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError('TaxAuditTrail is immutable — cannot delete rows')


class TaxMonthClose(models.Model):
    """Monthly tax period close for VAT + WHT filing (กรมสรรพากร)."""

    STATUS_OPEN = 'open'
    STATUS_CLOSED = 'closed'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'ยังไม่ปิดงวด'),
        (STATUS_CLOSED, 'ปิดงวดแล้ว'),
    ]

    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='tax_month_closes')
    year = models.PositiveIntegerField(db_index=True)
    month = models.PositiveSmallIntegerField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_OPEN, db_index=True)

    sales_vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    purchase_vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    net_vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    # ภ.พ.30: ภาษีชำระเกินยกมา → หักจากภาษีต้องชำระ → ยอดชำระใหม่ / ยกไปเดือนถัดไป
    vat_excess_brought_forward = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ภาษีที่ชำระเกินยกมา',
    )
    vat_excess_bf_manual = models.BooleanField(
        default=False,
        verbose_name='ระบุภาษีชำระเกินยกมาเอง',
        help_text='True = ใช้ยอดที่ผู้ใช้กรอก, False = ดึงจากยอดยกไปของเดือนก่อน',
    )
    vat_excess_carry_forward = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ภาษีที่ชำระเกินยกไป',
    )
    vat_amount_to_pay = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ยอดภาษีที่ต้องชำระ (หลังหักยกมา)',
    )

    wht_pnd1 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    wht_pnd1k = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    wht_pnd2 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    wht_pnd3 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    wht_pnd53 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    wht_pnd54 = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    wht_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    vat_journal = models.ForeignKey(
        'Journal', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='tax_month_vat_closes', verbose_name='ใบสรุป VAT เข้าบัญชีแยกประเภท',
    )
    wht_journal = models.ForeignKey(
        'Journal', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='tax_month_wht_closes', verbose_name='ใบนำส่งภาษีหัก ณ ที่จ่าย',
    )
    note = models.TextField(blank=True, default='')
    closed_at = models.DateTimeField(null=True, blank=True)
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='tax_months_closed',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-year', '-month', '-id']
        verbose_name = 'ปิดงวดภาษีรายเดือน'
        verbose_name_plural = 'ปิดงวดภาษีรายเดือน'
        unique_together = [['tenant', 'year', 'month']]

    def __str__(self):
        return f'{self.tenant.slug} {self.year}-{self.month:02d} ({self.status})'

    @property
    def period_label(self):
        return f'{self.month:02d}/{self.year}'

    @property
    def month_value(self):
        return f'{self.year:04d}-{self.month:02d}'


class UserProfile(models.Model):
    ROLE_CHOICES = [
        ('user', 'ผู้ใช้งาน'),
        ('tenant_admin', 'Tenant Admin'),
    ]
    APPLICANT_ROLE_OWNER = 'owner'
    APPLICANT_ROLE_INHOUSE = 'inhouse_accountant'
    APPLICANT_ROLE_EMPLOYEE = 'employee'
    APPLICANT_ROLE_FIRM = 'accounting_firm'
    APPLICANT_ROLE_STUDENT = 'student'
    APPLICANT_ROLE_CHOICES = [
        (APPLICANT_ROLE_OWNER, 'เจ้าของธุรกิจ'),
        (APPLICANT_ROLE_INHOUSE, 'นักบัญชีในบริษัท'),
        (APPLICANT_ROLE_EMPLOYEE, 'พนักงาน'),
        (APPLICANT_ROLE_FIRM, 'สำนักงานบัญชี/นักบัญชีอิสระ'),
        (APPLICANT_ROLE_STUDENT, 'นักเรียน/นักศึกษา'),
    ]
    # One user may belong to many tenants (superuser linked as admin of every tenant).
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='tenant_profiles',
    )
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='user_profiles', null=True, blank=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='user', verbose_name='บทบาท')
    phone = models.CharField(max_length=30, blank=True, default='', verbose_name='เบอร์โทร')
    google_sub = models.CharField(max_length=64, blank=True, default='', db_index=True, verbose_name='Google Subject ID')
    applicant_role = models.CharField(
        max_length=40, blank=True, default='', choices=APPLICANT_ROLE_CHOICES,
        verbose_name='บทบาทในบริษัท (ผู้สมัคร)',
    )
    onboarding_completed = models.BooleanField(default=True, verbose_name='กรอกข้อมูลสมัครครบแล้ว')
    login_password = models.CharField(
        max_length=128,
        blank=True,
        default='',
        verbose_name='รหัสผ่าน (สำเนาสำหรับ Superuser)',
        help_text='เก็บเพื่อให้ Superuser ดู/ช่วยเหลือลูกค้าได้ — อัปเดตเมื่อสร้างหรือเปลี่ยนรหัสผ่าน',
    )
    editor_password = models.CharField(
        max_length=128,
        blank=True,
        default='',
        verbose_name='รหัสผ่านผู้แก้ไข (แฮช)',
        help_text='รหัสสำหรับบันทึก/แก้ไขรายการภาษีและบัญชี แยกจากรหัสเข้าสู่ระบบ ตามประกาศกรมสรรพากรฉบับที่ 89',
    )

    class Meta:
        verbose_name = 'โปรไฟล์ผู้ใช้ Tenant'
        verbose_name_plural = 'โปรไฟล์ผู้ใช้ Tenant'
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'tenant'],
                name='uniq_userprofile_user_tenant',
                condition=models.Q(tenant__isnull=False),
            ),
        ]

    def __str__(self):
        return f'{self.user.username} - {self.tenant.name if self.tenant else "No Tenant"}'

    @property
    def is_tenant_admin(self):
        return self.role == 'tenant_admin'


def store_readable_login_password(raw_password, *, user=None, applicant=None, profile=None):
    """Keep an admin-readable copy next to Django's hashed password."""
    text = (raw_password or '').strip()[:128]
    if not text:
        return ''
    if applicant is not None:
        applicant.login_password = text
    if profile is not None:
        profile.login_password = text
    user_id = getattr(user, 'pk', None)
    if user_id:
        UserProfile.objects.filter(user_id=user_id).update(login_password=text)
        PackageApplicant.objects.filter(user_id=user_id).update(login_password=text)
    return text


class UserTwoFactor(models.Model):
    """TOTP 2FA for staff/superuser accounts."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='two_factor',
    )
    secret = EncryptedCharField(max_length=255, blank=True, default='')
    is_enabled = models.BooleanField(default=False)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Two-Factor Auth'
        verbose_name_plural = 'Two-Factor Auth'

    def __str__(self):
        state = 'on' if self.is_enabled else 'off'
        return f'{self.user.username} 2FA ({state})'


class UserFeaturePermission(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='feature_permissions')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='feature_permissions')
    feature_key = models.CharField(max_length=50)
    can_view = models.BooleanField(default=False)
    can_create = models.BooleanField(default=False)
    can_update = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)

    class Meta:
        unique_together = [['tenant', 'user', 'feature_key']]
        ordering = ['user__username', 'feature_key']

    def __str__(self):
        return f'{self.user.username} / {self.feature_key}'


class FiscalYear(models.Model):
    YEAR_END_STATUS_CHOICES = [
        ('open', 'เปิดใช้งาน'),
        ('pending_approval', 'รออนุมัติปิดบัญชี'),
        ('posted', 'ปิดบัญชีแล้ว'),
    ]
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='fiscal_years', verbose_name='Tenant', null=True, blank=True)
    year_label = models.CharField(max_length=20, verbose_name='ชื่องวด')  # e.g. '2568', '2025'
    start_date = models.DateField(verbose_name='วันเริ่มต้น')
    end_date = models.DateField(verbose_name='วันสิ้นสุด')
    is_active = models.BooleanField(default=False, verbose_name='งวดปัจจุบัน')
    is_closed = models.BooleanField(default=False, verbose_name='ปิดงวดแล้ว')
    year_end_status = models.CharField(
        max_length=20, choices=YEAR_END_STATUS_CHOICES, default='open',
        verbose_name='สถานะปิดบัญชีสิ้นปี',
    )
    closing_journal = models.ForeignKey(
        'Journal', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='closed_fiscal_years', verbose_name='ใบปิดบัญชีสิ้นปี',
    )
    opening_journal = models.ForeignKey(
        'Journal', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='opened_from_fiscal_years', verbose_name='ใบยกยอดต้นปีถัดไป',
    )
    next_fiscal_year = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='previous_fiscal_years', verbose_name='ปีงบประมาณถัดไป',
    )
    closed_at = models.DateTimeField(null=True, blank=True, verbose_name='วันเวลาปิดบัญชี')
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='fiscal_years_closed', verbose_name='ผู้ปิดบัญชี',
    )
    approved_at = models.DateTimeField(null=True, blank=True, verbose_name='วันเวลาอนุมัติ')
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='fiscal_years_approved', verbose_name='ผู้อนุมัติปิดบัญชี',
    )
    net_profit_carried = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='กำไร(ขาดทุน)สุทธิที่ยกเข้ากำไรสะสม',
    )

    class Meta:
        ordering = ['-start_date']
        verbose_name = 'ปีงบประมาณ'
        unique_together = [['tenant', 'year_label']]

    def __str__(self):
        return f'{self.year_label}  ({self.start_date} — {self.end_date})'


class FiscalMonthClose(models.Model):
    """ปิดงบรายเดือนในปีงบประมาณ — ล็อกไม่ให้บันทึก/แก้รายการในเดือนนั้น"""

    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='fiscal_month_closes',
        verbose_name='Tenant',
    )
    fiscal_year = models.ForeignKey(
        FiscalYear, on_delete=models.CASCADE, related_name='month_closes',
        verbose_name='ปีงบประมาณ',
    )
    year = models.PositiveIntegerField(db_index=True, verbose_name='ปี (ค.ศ.)')
    month = models.PositiveSmallIntegerField(db_index=True, verbose_name='เดือน')
    note = models.CharField(max_length=255, blank=True, default='')
    closed_at = models.DateTimeField(auto_now_add=True, verbose_name='วันเวลาปิดงบ')
    closed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='fiscal_months_closed', verbose_name='ผู้ปิดงบ',
    )

    class Meta:
        ordering = ['-year', '-month', '-id']
        verbose_name = 'ปิดงบเดือน'
        verbose_name_plural = 'ปิดงบเดือน'
        unique_together = [['tenant', 'year', 'month']]

    def __str__(self):
        return f'{self.tenant_id} {self.year}-{self.month:02d}'

    @property
    def period_label(self):
        thai_months = (
            '', 'ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.',
            'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.',
        )
        return f'{thai_months[self.month]} {self.year + 543}'

    @property
    def month_value(self):
        return f'{self.year:04d}-{self.month:02d}'


class Currency(models.Model):
    """ISO currency codes (global)."""
    code = models.CharField(max_length=3, unique=True, verbose_name='รหัสสกุลเงิน')
    name = models.CharField(max_length=80, verbose_name='ชื่อ')
    symbol = models.CharField(max_length=8, blank=True, default='', verbose_name='สัญลักษณ์')
    is_active = models.BooleanField(default=True, verbose_name='ใช้งาน')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['code']
        verbose_name = 'สกุลเงิน'
        verbose_name_plural = 'สกุลเงิน'

    def __str__(self):
        return f'{self.code} — {self.name}'


class ExchangeRate(models.Model):
    """Tenant FX rates: 1 foreign = rate_to_base base currency units."""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='exchange_rates',
    )
    currency = models.ForeignKey(
        Currency, on_delete=models.PROTECT, related_name='exchange_rates',
    )
    rate_date = models.DateField(verbose_name='วันที่อัตรา')
    rate_to_base = models.DecimalField(
        max_digits=18, decimal_places=6,
        verbose_name='อัตรา → สกุลเงินหลัก',
        help_text='1 หน่วยสกุลเงินนี้ = กี่หน่วยสกุลเงินหลัก (เช่น 1 USD = 35.50 THB)',
    )
    note = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='exchange_rates_created',
    )

    class Meta:
        ordering = ['-rate_date', '-id']
        unique_together = [['tenant', 'currency', 'rate_date']]
        verbose_name = 'อัตราแลกเปลี่ยน'
        verbose_name_plural = 'อัตราแลกเปลี่ยน'
        indexes = [
            models.Index(fields=['tenant', 'currency', '-rate_date']),
        ]

    def __str__(self):
        return f'{self.currency_id} @ {self.rate_date} = {self.rate_to_base}'


class CompanySetting(models.Model):
    BUSINESS_TYPE_CHOICES = [
        ('retail', 'ค้าปลีก / ค้าส่ง'),
        ('service', 'บริการ'),
        ('manufacturing', 'ผลิต / โรงงาน'),
        ('construction', 'ก่อสร้าง'),
        ('restaurant', 'ร้านอาหาร / คาเฟ่'),
        ('ecommerce', 'อีคอมเมิร์ซ / ออนไลน์'),
        ('professional', 'วิชาชีพ (บัญชี กฎหมาย ที่ปรึกษา)'),
        ('tech', 'เทคโนโลยี / ซอฟต์แวร์'),
        ('agriculture', 'เกษตร / อาหาร'),
        ('other', 'อื่นๆ'),
    ]
    tenant = models.OneToOneField('Tenant', on_delete=models.CASCADE, related_name='company_setting', verbose_name='Tenant', null=True, blank=True)
    base_currency = models.ForeignKey(
        'Currency', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='company_settings_as_base',
        verbose_name='สกุลเงินหลัก (Base)',
        help_text='บัญชีแยกประเภทและงบการเงินใช้สกุลเงินนี้ — ค่าเริ่มต้น THB',
    )
    company_name = models.CharField(max_length=255, blank=True)
    company_name_en = models.CharField(max_length=255, blank=True, verbose_name='ชื่อบริษัท (English)')
    address = models.TextField(blank=True)
    address_en = models.TextField(blank=True, verbose_name='ที่อยู่ (English)')
    tax_id = models.CharField(max_length=50, blank=True, verbose_name='เลขประจำตัวผู้เสียภาษี')
    branch_code = models.CharField(
        max_length=5,
        blank=True,
        default='00000',
        verbose_name='รหัสสาขา (VAT)',
        help_text='ตามกรมสรรพากร: สำนักงานใหญ่ = 00000, สาขา = รหัส 5 หลัก',
    )
    is_vat_registered = models.BooleanField(
        default=True,
        verbose_name='จดทะเบียนภาษีมูลค่าเพิ่ม',
        help_text='เปิดเมื่อกิจการจดทะเบียน VAT — ใช้แสดงบนใบกำกับภาษีและรายงานภาษี',
    )
    phone = models.CharField(max_length=50, blank=True)
    email = models.EmailField(max_length=255, blank=True)
    smtp_host = models.CharField(
        max_length=255, blank=True, default='smtp.gmail.com',
        verbose_name='SMTP Host',
        help_text='เช่น smtp.gmail.com',
    )
    smtp_port = models.PositiveIntegerField(
        default=587, verbose_name='SMTP Port',
        help_text='Gmail TLS = 587, SSL = 465',
    )
    smtp_use_tls = models.BooleanField(default=True, verbose_name='ใช้ TLS')
    smtp_use_ssl = models.BooleanField(default=False, verbose_name='ใช้ SSL')
    smtp_username = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='SMTP Username / Email',
        help_text='ปกติเป็นอีเมล Gmail ที่ใช้ส่ง',
    )
    smtp_password = EncryptedCharField(
        max_length=512, blank=True, default='',
        verbose_name='SMTP App Password',
        help_text='App Password จาก Google Account (ไม่ใช่รหัสผ่านปกติ) — เก็บแบบเข้ารหัส',
    )
    smtp_from_email = models.EmailField(
        max_length=255, blank=True, default='',
        verbose_name='From Email',
        help_text='ถ้าว่าง จะใช้ SMTP Username หรือ Email บริษัท',
    )
    business_type = models.CharField(
        max_length=40, blank=True, default='', choices=BUSINESS_TYPE_CHOICES,
        verbose_name='ลักษณะธุรกิจ',
    )
    line_id = models.CharField(max_length=100, blank=True, verbose_name='Line ID')
    logo = models.ImageField(
        upload_to='company_logos/',
        null=True,
        blank=True,
        verbose_name='โลโก้บริษัท',
        help_text='แสดงมุมซ้ายบนของใบเสนอราคา ใบกำกับภาษี ใบเสร็จ และใบส่งของ',
    )
    logo_height = models.PositiveSmallIntegerField(
        default=72,
        verbose_name='ความสูงโลโก้ (px)',
        help_text='ความสูงสูงสุดของโลโก้บนเอกสารพิมพ์ (แนะนำ 40–120)',
    )
    signature_image = models.ImageField(
        upload_to='company_signatures/',
        null=True,
        blank=True,
        verbose_name='ลายเซ็นอิเล็กทรอนิกส์',
        help_text='แสดงในช่องลงนามฝั่งบริษัทบนเอกสารพิมพ์',
    )
    stamp_image = models.ImageField(
        upload_to='company_stamps/',
        null=True,
        blank=True,
        verbose_name='ตรายางบริษัท',
        help_text='แสดงข้างลายเซ็นฝั่งบริษัทบนเอกสารพิมพ์',
    )
    doc_font_size = models.PositiveSmallIntegerField(
        default=16,
        verbose_name='ขนาดตัวอักษรเอกสารพิมพ์ (px)',
        help_text='ขนาดตัวอักษรเนื้อหาในเอกสารพิมพ์/PDF (แนะนำ 10–16)',
    )
    show_signature_on_docs = models.BooleanField(
        default=True,
        verbose_name='แสดงลายเซ็นบนเอกสาร',
        help_text='เปิด/ปิดการแสดงลายเซ็นอิเล็กทรอนิกส์บนเอกสารพิมพ์ได้แยกจากตรายาง',
    )
    show_stamp_on_docs = models.BooleanField(
        default=True,
        verbose_name='แสดงตรายางบนเอกสาร',
        help_text='เปิด/ปิดการแสดงตรายางบนเอกสารพิมพ์ได้แยกจากลายเซ็น',
    )
    # e-Tax digital signature certificate (PKCS#12) — encrypted at rest
    etax_pkcs12_blob = models.TextField(
        blank=True, default='',
        verbose_name='ไฟล์ใบรับรอง e-Tax (PKCS#12 เข้ารหัส)',
        help_text='เก็บ .p12/.pfx แบบเข้ารหัส — ใช้ลงนาม PDF/A-3',
    )
    etax_pkcs12_password = EncryptedCharField(
        max_length=512, blank=True, default='',
        verbose_name='รหัสผ่านใบรับรอง e-Tax',
    )
    etax_cert_subject = models.CharField(
        max_length=255, blank=True, default='',
        verbose_name='Subject ใบรับรอง e-Tax',
    )
    etax_cert_not_after = models.DateTimeField(
        null=True, blank=True,
        verbose_name='วันหมดอายุใบรับรอง e-Tax',
    )
    etax_cert_fingerprint = models.CharField(
        max_length=64, blank=True, default='',
        verbose_name='ลายนิ้วมือใบรับรอง (SHA-256)',
    )
    budget_year = models.PositiveIntegerField(default=2026)
    vat_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('7.00'))
    social_security_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('5.00'))
    social_security_max = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('875.00'))
    delivery_note_color = models.CharField(max_length=7, default='#D2B48C')
    billing_note_color = models.CharField(max_length=7, default='#FFFACD')
    tax_invoice_color = models.CharField(max_length=7, default='#2495db')
    receipt_color = models.CharField(max_length=7, default='#FFC0CB')
    customer_deposit_color = models.CharField(max_length=7, default='#F59E0B')
    payment_voucher_color = models.CharField(
        max_length=7, default='#0d6efd',
        verbose_name='สีใบสำคัญจ่ายเงิน',
    )
    receipt_voucher_color = models.CharField(
        max_length=7, default='#059669',
        verbose_name='สีใบสำคัญรับเงิน',
    )
    vendor_deposit_color = models.CharField(
        max_length=7, default='#6366F1',
        verbose_name='สีใบจ่ายเงินมัดจำ',
    )
    pos_print_font_color = models.CharField(
        max_length=7,
        default='#000000',
        verbose_name='สีตัวอักษรพิมพ์ POS 80 มม.',
        help_text='เครื่องพิมพ์สลิปมักไม่พิมพ์สีและเทา — แนะนำสีดำ',
    )
    pos_print_font_size = models.PositiveSmallIntegerField(
        default=13,
        verbose_name='ขนาดตัวอักษรพิมพ์ POS 80 มม. (px)',
        help_text='ขนาดตัวอักษรหลักของใบกำกับภาษีอย่างย่อเมื่อพิมพ์ม้วน 80 มม. (แนะนำ 12–16)',
    )
    theme_preset = models.CharField(max_length=30, choices=WEB_THEME_PRESETS, default='classic')
    sidebar_color = models.CharField(max_length=7, default='#17385d')
    sidebar_text_color = models.CharField(max_length=7, default='#ffffff')
    screen_background_color = models.CharField(max_length=7, default='#f4f7fb')
    panel_background_color = models.CharField(max_length=7, default='#ffffff')
    primary_color = models.CharField(max_length=7, default='#17385d')
    table_header_color = models.CharField(max_length=7, default='#17385d')
    accent_color = models.CharField(max_length=7, default='#ffc107')
    accent_color = models.CharField(max_length=7, default='#ffc107')
    ai_advisor_icon = models.CharField(max_length=30, choices=AI_ADVISOR_ICON_CHOICES, default='ai')
    job_costing_link_gl = models.BooleanField(
        default=False,
        verbose_name='Job Costing เชื่อมโยงบัญชี',
        help_text='ถ้าเปิด ระบบจะบันทึกรายการบัญชีเมื่อเบิกวัตถุดิบ บันทึกค่าแรง และจัดสรรค่าโสหุ้ย',
    )
    virtual_journal_enabled = models.BooleanField(
        default=False,
        verbose_name='เปิดใช้สมุดรายวันเสมือน',
        help_text='ถ้าเปิด รายการบัญชีจะลงสมุดเสมือนก่อน แล้ว Post ลง GL จริงทีหลัง — ถ้าปิด จะลงสมุดรายวันทั่วไปทันที',
    )
    DATE_DISPLAY_FORMAT_CHOICES = [
        ('dmy_slash', 'dd/mm/yyyy'),
        ('mdy_slash', 'mm/dd/yyyy'),
        ('ymd_dash', 'yyyy-mm-dd'),
    ]
    sidebar_menu_customized = models.BooleanField(
        default=False,
        verbose_name='ใช้ Custom Menu',
        help_text='เมื่อเปิด จะซ่อนรายการเมนูที่ไม่ได้เลือกในแถบด้านซ้าย',
    )
    sidebar_hidden_nav_keys = models.JSONField(
        default=list,
        blank=True,
        verbose_name='รายการเมนูที่ซ่อน',
        help_text='รายการ nav key ที่ไม่แสดงใน sidebar',
    )
    date_display_format = models.CharField(
        max_length=20,
        choices=DATE_DISPLAY_FORMAT_CHOICES,
        default='dmy_slash',
        verbose_name='รูปแบบแสดงวันที่',
        help_text='ใช้แสดงวันที่ในรายการ ตาราง และรายงานของ Tenant นี้',
    )
    NUMBERING_MODE_CHOICES = [('auto', 'อัตโนมัติ (Auto)'), ('manual', 'กำหนดเอง (Manual)')]
    NUMBER_DIGITS_CHOICES = [(4, '4 หลัก'), (5, '5 หลัก')]
    quotation_numbering_mode = models.CharField(
        max_length=10, choices=NUMBERING_MODE_CHOICES, default='auto',
        verbose_name='เลขที่ใบเสนอราคา',
    )
    invoice_numbering_mode = models.CharField(
        max_length=10, choices=NUMBERING_MODE_CHOICES, default='auto',
        verbose_name='เลขที่ใบกำกับภาษี',
    )
    receipt_numbering_mode = models.CharField(
        max_length=10, choices=NUMBERING_MODE_CHOICES, default='auto',
        verbose_name='เลขที่ใบเสร็จรับเงิน',
    )
    delivery_note_numbering_mode = models.CharField(
        max_length=10, choices=NUMBERING_MODE_CHOICES, default='auto',
        verbose_name='เลขที่ใบส่งของ',
    )
    quotation_number_prefix = models.CharField(
        max_length=20, blank=True, default='QT', verbose_name='Prefix ใบเสนอราคา',
    )
    invoice_number_prefix = models.CharField(
        max_length=20, blank=True, default='INV', verbose_name='Prefix ใบกำกับภาษี',
    )
    receipt_number_prefix = models.CharField(
        max_length=20, blank=True, default='REC', verbose_name='Prefix ใบเสร็จรับเงิน',
    )
    delivery_note_number_prefix = models.CharField(
        max_length=20, blank=True, default='DN', verbose_name='Prefix ใบส่งของ',
    )
    quotation_number_format = models.CharField(
        max_length=60, blank=True, default='{PREFIX}{SEQ}',
        verbose_name='Format ใบเสนอราคา',
        help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
    )
    invoice_number_format = models.CharField(
        max_length=60, blank=True, default='{PREFIX}{SEQ}',
        verbose_name='Format ใบกำกับภาษี',
        help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
    )
    receipt_number_format = models.CharField(
        max_length=60, blank=True, default='{PREFIX}{SEQ}',
        verbose_name='Format ใบเสร็จรับเงิน',
        help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
    )
    delivery_note_number_format = models.CharField(
        max_length=60, blank=True, default='{PREFIX}{SEQ}',
        verbose_name='Format ใบส่งของ',
        help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
    )
    quotation_number_digits = models.PositiveSmallIntegerField(
        choices=NUMBER_DIGITS_CHOICES, default=5, verbose_name='หลัก Running ใบเสนอราคา',
    )
    invoice_number_digits = models.PositiveSmallIntegerField(
        choices=NUMBER_DIGITS_CHOICES, default=5, verbose_name='หลัก Running ใบกำกับภาษี',
    )
    receipt_number_digits = models.PositiveSmallIntegerField(
        choices=NUMBER_DIGITS_CHOICES, default=5, verbose_name='หลัก Running ใบเสร็จรับเงิน',
    )
    delivery_note_number_digits = models.PositiveSmallIntegerField(
        choices=NUMBER_DIGITS_CHOICES, default=5, verbose_name='หลัก Running ใบส่งของ',
    )

    class Meta:
        ordering = ['id']


class Invoice(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='invoices', verbose_name='Tenant', null=True, blank=True)
    inv_no = models.CharField(max_length=30)
    delivery_note_no = models.CharField(
        max_length=40, blank=True, default='',
        verbose_name='เลขที่ใบส่งของ',
    )
    idate = models.DateField()
    due_date = models.DateField()
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    job_order = models.ForeignKey(
        'JobOrder', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='invoices', verbose_name='ใบสั่งงาน',
    )
    warehouse = models.ForeignKey(
        'Warehouse', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='invoices', verbose_name='คลังตัดสต็อก / Location',
    )
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    DISCOUNT_TYPE_CHOICES = [('amount', 'จำนวนเงิน'), ('percent', 'เปอร์เซ็นต์')]
    discount_type = models.CharField(
        max_length=10, choices=DISCOUNT_TYPE_CHOICES, default='amount',
        verbose_name='ประเภทส่วนลด',
    )
    discount_percent = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ส่วนลด (%)',
    )
    vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=14, decimal_places=2)
    withholding_tax = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ภาษีหัก ณ ที่จ่าย',
    )
    other_fees = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ค่าดำเนินการ/ค่าธรรมเนียม',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='issued')
    payment_date = models.DateField(null=True, blank=True)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)
    project_name = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อโครงการ')
    reference_doc = models.CharField(max_length=255, blank=True, default='', verbose_name='หมายเลขอ้างอิง')
    salesperson = models.ForeignKey(
        'Employee', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='invoices', verbose_name='พนักงานขาย',
    )
    print_signature = models.BooleanField(
        default=True,
        verbose_name='พิมพ์ลายเซ็นบนเอกสาร',
        help_text='แสดงลายเซ็นบริษัทบนใบกำกับ ใบวางบิล ใบส่งของ และใบเสร็จ',
    )
    print_stamp = models.BooleanField(
        default=True,
        verbose_name='พิมพ์ตรายางบนเอกสาร',
        help_text='แสดงตรายางบริษัทบนใบกำกับ ใบวางบิล ใบส่งของ และใบเสร็จ',
    )
    note = models.TextField(blank=True)
    tax_invoice_print_count = models.PositiveIntegerField(
        default=0,
        verbose_name='จำนวนครั้งที่เปิดพิมพ์ใบกำกับภาษี',
    )
    tax_invoice_original_printed_at = models.DateTimeField(
        null=True, blank=True,
        verbose_name='เวลาที่พิมพ์ต้นฉบับใบกำกับภาษี',
    )
    currency = models.ForeignKey(
        'Currency', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='invoices', verbose_name='สกุลเงินเอกสาร',
    )
    exchange_rate = models.DecimalField(
        max_digits=18, decimal_places=6, default=Decimal('1.000000'),
        verbose_name='อัตราแลกเปลี่ยน (→ Base)',
        help_text='1 หน่วยสกุลเงินเอกสาร = กี่หน่วยสกุลเงินหลัก',
    )
    foreign_subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='มูลค่าก่อน VAT (สกุลเงินเอกสาร)',
    )
    foreign_vat = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='VAT (สกุลเงินเอกสาร)',
    )
    foreign_total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ยอดรวม (สกุลเงินเอกสาร)',
    )

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'inv_no']]

    @property
    def net_receivable(self):
        """ยอดรับสุทธิหลังหัก ณ ที่จ่าย และค่าธรรมเนียม"""
        return (
            Decimal(str(self.total or 0))
            - Decimal(str(self.withholding_tax or 0))
            - Decimal(str(self.other_fees or 0))
        ).quantize(Decimal('0.01'))


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    warehouse = models.ForeignKey(
        'Warehouse', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='invoice_items', verbose_name='คลังตัดสต็อก / Location',
    )
    line_no = models.CharField(max_length=30, blank=True, default='', verbose_name='หมายเลขหัวข้อ')
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=50, blank=True, default='', verbose_name='หน่วย')
    qty = models.DecimalField(max_digits=14, decimal_places=2)
    price = models.DecimalField(max_digits=14, decimal_places=2)
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ['id']


def purchase_attachment_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = instance.tenant.slug if instance.tenant else 'default'
    safe_name = get_valid_filename(Path(filename).name)
    pdate = _coerce_date_for_upload(instance.pdate)
    pur_no = instance.pur_no or 'PO'
    return f'purchases/{tenant_slug}/{pdate:%Y/%m}/{pur_no}_{safe_name}'


def purchase_payment_proof_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = instance.tenant.slug if instance.tenant else 'default'
    safe_name = get_valid_filename(Path(filename).name)
    pdate = _coerce_date_for_upload(instance.pdate)
    pur_no = instance.pur_no or 'PO'
    return f'purchases/{tenant_slug}/{pdate:%Y/%m}/{pur_no}_pay_{safe_name}'


class Purchase(models.Model):
    DOC_KIND_CHOICES = [
        ('purchase', 'ใบสั่งซื้อ'),
        ('hire', 'ใบสั่งจ้าง'),
        ('service', 'ใบสั่งค่าบริการ'),
    ]
    WHT_DOC_KINDS = frozenset({'hire', 'service'})
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='purchases', verbose_name='Tenant', null=True, blank=True)
    pur_no = models.CharField(max_length=30)
    pdate = models.DateField()
    due_date = models.DateField()
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT)
    job_order = models.ForeignKey(
        'JobOrder', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='purchases', verbose_name='ใบสั่งงาน',
    )
    warehouse = models.ForeignKey(
        'Warehouse', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='purchases', verbose_name='คลังรับสินค้า / Location',
    )
    stock_received = models.BooleanField(
        default=False, verbose_name='รับสินค้าเข้าคลังแล้ว',
    )
    received_at = models.DateTimeField(
        null=True, blank=True, verbose_name='วันเวลารับสินค้า',
    )
    doc_kind = models.CharField(
        max_length=20, choices=DOC_KIND_CHOICES, default='purchase',
        verbose_name='ประเภทเอกสาร',
    )
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=14, decimal_places=2)
    withholding_tax = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ภาษีหัก ณ ที่จ่าย',
    )
    vat_type = models.CharField(max_length=10, default='exclusive')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='issued')
    payment_date = models.DateField(null=True, blank=True)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)
    note = models.TextField(blank=True)
    supplier_tax_invoice_no = models.CharField(
        max_length=50, blank=True, default='',
        verbose_name='เลขที่ใบกำกับภาษีซื้อ',
        help_text='เลขที่ใบกำกับภาษีจากผู้ขาย (ใช้ในรายงานภาษีซื้อ / ภ.พ.30)',
    )
    supplier_tax_invoice_date = models.DateField(
        null=True, blank=True,
        verbose_name='วันที่ใบกำกับภาษีซื้อ',
    )
    currency = models.ForeignKey(
        'Currency', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='purchases', verbose_name='สกุลเงินเอกสาร',
    )
    exchange_rate = models.DecimalField(
        max_digits=18, decimal_places=6, default=Decimal('1.000000'),
        verbose_name='อัตราแลกเปลี่ยน (→ Base)',
    )
    foreign_subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='มูลค่าก่อน VAT (สกุลเงินเอกสาร)',
    )
    foreign_vat = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='VAT (สกุลเงินเอกสาร)',
    )
    foreign_total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ยอดรวม (สกุลเงินเอกสาร)',
    )
    attachment = models.FileField(
        upload_to=purchase_attachment_upload_to, blank=True, null=True,
        verbose_name='ไฟล์แนบใบสั่งซื้อ',
    )
    attachment_name = models.CharField(max_length=255, blank=True)
    attachment_content_type = models.CharField(max_length=100, blank=True)
    payment_proof = models.FileField(
        upload_to=purchase_payment_proof_upload_to, blank=True, null=True,
        verbose_name='หลักฐานการจ่ายเงิน',
    )
    payment_proof_name = models.CharField(max_length=255, blank=True)
    payment_proof_content_type = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'pur_no']]

    @classmethod
    def is_wht_doc_kind(cls, doc_kind):
        return (doc_kind or '') in cls.WHT_DOC_KINDS

    @classmethod
    def doc_kind_label_for(cls, doc_kind):
        return dict(cls.DOC_KIND_CHOICES).get(doc_kind or 'purchase', 'ใบสั่งซื้อ')

    @classmethod
    def doc_kind_verb_for(cls, doc_kind):
        return {
            'hire': 'สั่งจ้าง',
            'service': 'สั่งค่าบริการ',
        }.get(doc_kind or '', 'สั่งซื้อ')

    @property
    def uses_wht(self):
        return self.is_wht_doc_kind(self.doc_kind)

    @property
    def is_goods_order(self):
        return (self.doc_kind or 'purchase') == 'purchase'

    @property
    def doc_kind_label(self):
        return self.doc_kind_label_for(self.doc_kind)

    @property
    def doc_kind_verb(self):
        return self.doc_kind_verb_for(self.doc_kind)

    @property
    def net_payable(self):
        return (
            Decimal(str(self.total or 0))
            - Decimal(str(self.withholding_tax or 0))
        ).quantize(Decimal('0.01'))

    @property
    def attachment_is_image(self):
        ct = (self.attachment_content_type or '').lower()
        if ct.startswith('image/'):
            return True
        name = self.attachment_name or (self.attachment.name if self.attachment else '')
        return Path(name).suffix.lower() in {'.jpg', '.jpeg', '.png'}

    @property
    def attachment_is_pdf(self):
        ct = (self.attachment_content_type or '').lower()
        if ct == 'application/pdf':
            return True
        name = self.attachment_name or (self.attachment.name if self.attachment else '')
        return name.lower().endswith('.pdf')

    @property
    def payment_proof_is_image(self):
        ct = (self.payment_proof_content_type or '').lower()
        if ct.startswith('image/'):
            return True
        name = self.payment_proof_name or (self.payment_proof.name if self.payment_proof else '')
        return Path(name).suffix.lower() in {'.jpg', '.jpeg', '.png'}

    @property
    def payment_proof_is_pdf(self):
        ct = (self.payment_proof_content_type or '').lower()
        if ct == 'application/pdf':
            return True
        name = self.payment_proof_name or (self.payment_proof.name if self.payment_proof else '')
        return name.lower().endswith('.pdf')


class PurchaseItem(models.Model):
    purchase = models.ForeignKey(Purchase, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    description = models.CharField(max_length=255)
    unit = models.CharField(max_length=50, blank=True, default='', verbose_name='หน่วย')
    qty = models.DecimalField(max_digits=14, decimal_places=2)
    cost = models.DecimalField(max_digits=14, decimal_places=2)
    amount = models.DecimalField(max_digits=14, decimal_places=2)


class Budget(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='budgets', null=True, blank=True)
    fiscal_year = models.ForeignKey('FiscalYear', on_delete=models.CASCADE, related_name='budgets', null=True, blank=True)
    account = models.ForeignKey('Account', on_delete=models.CASCADE, related_name='budgets')
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='งบประมาณ (บาท)')

    class Meta:
        unique_together = [['tenant', 'fiscal_year', 'account']]
        ordering = ['account__code']

    def __str__(self):
        return f'{self.account.code} budget={self.amount}'


def electricity_bill_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = instance.tenant.slug if instance.tenant else 'default'
    safe_name = get_valid_filename(Path(filename).name)
    bill_date = _coerce_date_for_upload(instance.bill_date)
    return f'electricity_bills/{tenant_slug}/{bill_date:%Y/%m}/{instance.bill_no}_{safe_name}'


class ElectricityBill(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='electricity_bills', null=True, blank=True)
    bill_no = models.CharField(max_length=30)
    bill_date = models.DateField()
    billing_period = models.CharField(max_length=50, blank=True, verbose_name='งวดบิล')
    meter_start = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='เลขมิเตอร์เริ่มต้น')
    meter_end = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name='เลขมิเตอร์สิ้นสุด')
    kwh = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name='หน่วยไฟฟ้า (KWH)')
    peak_demand = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal('0.00'),
        verbose_name='Peak Demand (kW)',
    )
    energy_charge = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ค่าพลังงานไฟฟ้า')
    service_charge = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ค่าบริการ')
    ft_charge = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ค่า Ft')
    peak_demand_charge = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ค่า Peak Demand',
    )
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ยอดก่อน VAT')
    vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='VAT 7%')
    total = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='ยอดรวมสุทธิ')
    payment_account = models.CharField(max_length=20, default='2101', verbose_name='บัญชีเจ้าหนี้/จ่าย')
    note = models.TextField(blank=True)
    bill_file = models.FileField(upload_to=electricity_bill_upload_to, blank=True, null=True, verbose_name='ไฟล์บิลค่าไฟฟ้า')
    bill_file_name = models.CharField(max_length=255, blank=True)
    bill_file_content_type = models.CharField(max_length=100, blank=True)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-bill_date', '-id']
        unique_together = [['tenant', 'bill_no']]

    def __str__(self):
        return f'{self.bill_no} ({self.billing_period}) {self.kwh} kWh'

    def exclusive_charge_components(self):
        """คืน (energy, service, ft, peak) แบบไม่รวม VAT ให้ผลรวมเท่ากับยอดก่อน VAT.

        รายการเก่าที่บันทึกแบบรวม VAT แล้วอาจเก็บส่วนประกอบเป็นยอดรวม VAT
        ในขณะที่ subtotal เป็นยอดก่อน VAT — ปรับสัดส่วนตอนแสดงผล
        """
        energy = Decimal(str(self.energy_charge or 0))
        service = Decimal(str(self.service_charge or 0))
        ft = Decimal(str(self.ft_charge or 0))
        peak = Decimal(str(getattr(self, 'peak_demand_charge', None) or 0))
        charge_sum = energy + service + ft + peak
        subtotal = Decimal(str(self.subtotal or 0))
        total = Decimal(str(self.total or 0))
        vat = Decimal(str(self.vat or 0))
        if not charge_sum or not subtotal or charge_sum == subtotal:
            return energy, service, ft, peak
        looks_inclusive = (
            vat > 0
            and charge_sum == total
            and abs(charge_sum - subtotal) > Decimal('0.009')
        )
        if not looks_inclusive:
            return energy, service, ft, peak
        factor = subtotal / charge_sum
        energy = (energy * factor).quantize(Decimal('0.01'))
        service = (service * factor).quantize(Decimal('0.01'))
        ft = (ft * factor).quantize(Decimal('0.01'))
        peak = (peak * factor).quantize(Decimal('0.01'))
        energy += subtotal - (energy + service + ft + peak)
        return energy, service, ft, peak

    @property
    def display_energy_charge(self):
        return self.exclusive_charge_components()[0]

    @property
    def display_service_charge(self):
        return self.exclusive_charge_components()[1]

    @property
    def display_ft_charge(self):
        return self.exclusive_charge_components()[2]

    @property
    def display_peak_demand_charge(self):
        return self.exclusive_charge_components()[3]

    @property
    def bill_file_is_image(self):
        ct = (self.bill_file_content_type or '').lower()
        if ct.startswith('image/'):
            return True
        name = self.bill_file_name or (self.bill_file.name if self.bill_file else '')
        return Path(name).suffix.lower() in {'.jpg', '.jpeg', '.png'}

    @property
    def bill_file_is_pdf(self):
        ct = (self.bill_file_content_type or '').lower()
        if ct == 'application/pdf':
            return True
        name = self.bill_file_name or (self.bill_file.name if self.bill_file else '')
        return name.lower().endswith('.pdf')


class FixedAsset(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='fixed_assets', null=True, blank=True)
    asset_code = models.CharField(max_length=30, verbose_name='รหัสสินทรัพย์')
    name = models.CharField(max_length=255, verbose_name='ชื่อสินทรัพย์')
    category = models.CharField(max_length=30, choices=FIXED_ASSET_CATEGORIES, default='office_equipment', verbose_name='ประเภทสินทรัพย์')
    purchase_date = models.DateField(verbose_name='วันที่ซื้อ')
    purchase_price = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='ราคาซื้อ')
    salvage_value = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='มูลค่าซาก')
    useful_life_years = models.PositiveIntegerField(default=5, verbose_name='อายุใช้งาน (ปี)')
    depreciation_method = models.CharField(max_length=30, choices=FIXED_ASSET_METHODS, default='straight_line', verbose_name='วิธีคิดค่าเสื่อม')
    note = models.TextField(blank=True, verbose_name='หมายเหตุ')
    is_active = models.BooleanField(default=True, verbose_name='ใช้งาน')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-purchase_date', '-id']
        unique_together = [['tenant', 'asset_code']]

    def __str__(self):
        return f'{self.asset_code} - {self.name}'

    @property
    def depreciable_amount(self):
        return max(self.purchase_price - self.salvage_value, Decimal('0.00'))

    @property
    def annual_depreciation(self):
        if not self.useful_life_years:
            return Decimal('0.00')
        return (self.depreciable_amount / Decimal(self.useful_life_years)).quantize(Decimal('0.01'))

    @property
    def monthly_depreciation(self):
        return (self.annual_depreciation / Decimal('12')).quantize(Decimal('0.01'))

    @property
    def annual_depreciation_rate(self):
        if not self.useful_life_years:
            return Decimal('0.00')
        return (Decimal('100') / Decimal(self.useful_life_years)).quantize(Decimal('0.01'))

    @property
    def months_depreciated(self):
        today = date.today()
        months = (today.year - self.purchase_date.year) * 12 + (today.month - self.purchase_date.month)
        if today.day >= self.purchase_date.day:
            months += 1
        return min(max(months, 0), self.useful_life_years * 12)

    @property
    def posted_accumulated_depreciation(self):
        """ยอดค่าเสื่อมสะสมจาก Journal ที่บันทึกผ่าน DepreciationRun."""
        from django.db.models import Sum
        total = self.depreciation_lines.aggregate(s=Sum('amount'))['s']
        return (total or Decimal('0.00')).quantize(Decimal('0.01'))

    @property
    def scheduled_accumulated_depreciation(self):
        """ประมาณการตามปฏิทิน (ยังไม่ผูก GL)."""
        amount = self.monthly_depreciation * Decimal(self.months_depreciated)
        return min(amount, self.depreciable_amount).quantize(Decimal('0.01'))

    @property
    def accumulated_depreciation(self):
        posted = self.posted_accumulated_depreciation
        # ถ้าเคยลงบัญชีแล้ว ให้ยึดยอดจาก Journal (แม้เป็น 0 หลัง reverse ในอนาคต)
        cache = getattr(self, '_prefetched_objects_cache', {})
        if 'depreciation_lines' in cache:
            has_posts = any(
                getattr(line.run, 'status', 'posted') == 'posted'
                for line in self.depreciation_lines.all()
            )
        else:
            has_posts = posted > 0 or self.depreciation_lines.filter(run__status='posted').exists()
        if has_posts:
            return min(posted, self.depreciable_amount).quantize(Decimal('0.01'))
        return self.scheduled_accumulated_depreciation

    @property
    def book_value(self):
        return max(self.purchase_price - self.accumulated_depreciation, self.salvage_value).quantize(Decimal('0.01'))

    @property
    def remaining_depreciable(self):
        return max(self.depreciable_amount - self.accumulated_depreciation, Decimal('0.00')).quantize(Decimal('0.01'))


class DepreciationRun(models.Model):
    """รอบบันทึกค่าเสื่อมราคาประจำเดือน → Journal Dr ค่าเสื่อม / Cr ค่าเสื่อมสะสม."""
    STATUS_CHOICES = [
        ('posted', 'บันทึกแล้ว'),
        ('void', 'ยกเลิก'),
    ]
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='depreciation_runs',
        null=True, blank=True,
    )
    period_year = models.PositiveSmallIntegerField(verbose_name='ปี')
    period_month = models.PositiveSmallIntegerField(verbose_name='เดือน')
    jdate = models.DateField(verbose_name='วันที่ลงบัญชี')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='posted')
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    expense_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='depreciation_runs_expense',
        verbose_name='บัญชีค่าเสื่อมราคา',
    )
    accum_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='depreciation_runs_accum',
        verbose_name='บัญชีค่าเสื่อมราคาสะสม',
    )
    journal = models.ForeignKey(
        Journal, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='depreciation_runs',
    )
    note = models.TextField(blank=True, default='')
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='depreciation_runs_created',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-period_year', '-period_month', '-id']
        unique_together = [['tenant', 'period_year', 'period_month']]
        verbose_name = 'รอบตัดค่าเสื่อม'
        verbose_name_plural = 'รอบตัดค่าเสื่อม'

    def __str__(self):
        return f'Dep {self.period_month:02d}/{self.period_year} ({self.total_amount})'

    @property
    def period_label(self):
        return f'{self.period_month:02d}/{self.period_year}'


class DepreciationRunLine(models.Model):
    """รายการค่าเสื่อมต่อสินทรัพย์ในรอบ."""
    run = models.ForeignKey(DepreciationRun, on_delete=models.CASCADE, related_name='lines')
    asset = models.ForeignKey(FixedAsset, on_delete=models.PROTECT, related_name='depreciation_lines')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    book_value_after = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    class Meta:
        unique_together = [['run', 'asset']]
        verbose_name = 'รายการตัดค่าเสื่อม'
        verbose_name_plural = 'รายการตัดค่าเสื่อม'

    def __str__(self):
        return f'{self.asset.asset_code}: {self.amount}'


class Receipt(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='receipts', verbose_name='Tenant', null=True, blank=True)
    rec_no = models.CharField(max_length=30)
    rdate = models.DateField()
    invoice = models.ForeignKey(Invoice, null=True, blank=True, on_delete=models.SET_NULL)
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    withholding_tax = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    other_fees = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    method = models.CharField(max_length=50, choices=PAYMENT_METHODS)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)
    project_name = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อโครงการ')
    reference_doc = models.CharField(max_length=255, blank=True, default='', verbose_name='เอกสารอ้างอิง')
    note = models.TextField(blank=True)
    is_combined = models.BooleanField(default=False, verbose_name='ใบเสร็จรวมหลายใบกำกับ')

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'rec_no']]


class ReceiptAllocation(models.Model):
    """Allocate one receipt amount across one or more invoices (ใบเสร็จรับเงินรวม)."""
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, related_name='allocations')
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='receipt_allocations')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    line_no = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['line_no', 'id']
        unique_together = [['receipt', 'invoice']]

    def __str__(self):
        return f'{self.receipt.rec_no} → {self.invoice.inv_no}: {self.amount}'


ETAX_SOURCE_TYPES = [
    ('invoice', 'ใบกำกับภาษี (e-Tax Invoice)'),
    ('receipt', 'ใบเสร็จรับเงิน (e-Receipt)'),
]

ETAX_DOC_TYPE_CODES = [
    ('T01', 'T01 — ใบกำกับภาษี / Tax Invoice'),
    ('T03', 'T03 — ใบเสร็จรับเงิน / Receipt'),
]

ETAX_STATUS = [
    ('draft', 'ร่าง'),
    ('generated', 'สร้าง XML แล้ว'),
    ('signed', 'ลงนามดิจิทัลแล้ว'),
    ('ready', 'พร้อมส่ง (ออฟไลน์)'),
    ('submitted_stub', 'ทำเครื่องหมายส่งแล้ว (stub)'),
    ('failed', 'ผิดพลาด'),
]


class ETaxDocument(models.Model):
    """e-Tax Invoice / e-Receipt foundation — offline XML stub (not live RD/ETDA API)."""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='etax_documents',
        null=True, blank=True,
    )
    source_type = models.CharField(max_length=20, choices=ETAX_SOURCE_TYPES)
    invoice = models.ForeignKey(
        Invoice, null=True, blank=True, on_delete=models.CASCADE,
        related_name='etax_documents',
    )
    receipt = models.ForeignKey(
        Receipt, null=True, blank=True, on_delete=models.CASCADE,
        related_name='etax_documents',
    )
    doc_type_code = models.CharField(
        max_length=10, choices=ETAX_DOC_TYPE_CODES, default='T01',
        verbose_name='รหัสประเภทเอกสาร',
    )
    document_no = models.CharField(max_length=40, verbose_name='เลขที่เอกสาร')
    issue_date = models.DateField(verbose_name='วันที่ออกเอกสาร')
    status = models.CharField(max_length=20, choices=ETAX_STATUS, default='draft', db_index=True)
    payload_json = models.JSONField(default=dict, blank=True)
    xml_content = models.TextField(blank=True, default='')
    xml_sha256 = models.CharField(max_length=64, blank=True, default='')
    pdf_content = models.BinaryField(null=True, blank=True, verbose_name='ไฟล์ PDF/A-3')
    pdf_sha256 = models.CharField(max_length=64, blank=True, default='')
    pdf_signed = models.BooleanField(default=False, verbose_name='ลงนามดิจิทัลแล้ว')
    signed_at = models.DateTimeField(null=True, blank=True)
    signature_subject = models.CharField(max_length=255, blank=True, default='')
    error_message = models.TextField(blank=True, default='')
    generated_at = models.DateTimeField(null=True, blank=True)
    generated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='etax_documents_generated',
    )
    note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-issue_date', '-id']
        indexes = [
            models.Index(fields=['tenant', 'status']),
            models.Index(fields=['tenant', 'source_type', 'document_no']),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'invoice'],
                condition=models.Q(invoice__isnull=False),
                name='etax_unique_tenant_invoice',
            ),
            models.UniqueConstraint(
                fields=['tenant', 'receipt'],
                condition=models.Q(receipt__isnull=False),
                name='etax_unique_tenant_receipt',
            ),
        ]
        verbose_name = 'เอกสาร e-Tax / e-Receipt'
        verbose_name_plural = 'เอกสาร e-Tax / e-Receipt'

    def __str__(self):
        return f'{self.doc_type_code} {self.document_no} ({self.get_status_display()})'


class CombinedBillingNote(models.Model):
    """ใบวางบิลรวม — รวมหลายใบกำกับของลูกค้าเดียวกัน"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='combined_billing_notes',
        verbose_name='Tenant', null=True, blank=True,
    )
    bn_no = models.CharField(max_length=30, verbose_name='เลขที่ใบวางบิลรวม')
    bdate = models.DateField(verbose_name='วันที่')
    due_date = models.DateField(null=True, blank=True, verbose_name='กำหนดชำระ')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='combined_billing_notes')
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'bn_no']]
        verbose_name = 'ใบวางบิลรวม'
        verbose_name_plural = 'ใบวางบิลรวม'

    def __str__(self):
        return self.bn_no


class CombinedBillingNoteLine(models.Model):
    billing_note = models.ForeignKey(
        CombinedBillingNote, on_delete=models.CASCADE, related_name='lines',
    )
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='billing_note_lines')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    line_no = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ['line_no', 'id']
        unique_together = [['billing_note', 'invoice']]


class SalesContract(models.Model):
    """แผนเรียกเก็บเงินลูกค้าเป็นงวด ๆ"""
    STATUS_DRAFT = 'draft'
    STATUS_ACTIVE = 'active'
    STATUS_COMPLETED = 'completed'
    STATUS_CANCELLED = 'cancelled'
    STATUS_CHOICES = [
        (STATUS_DRAFT, 'แบบร่าง'),
        (STATUS_ACTIVE, 'ใช้งาน'),
        (STATUS_COMPLETED, 'ครบงวดแล้ว'),
        (STATUS_CANCELLED, 'ยกเลิก'),
    ]
    DOC_BILLING_NOTE = 'billing_note'
    DOC_TAX_INVOICE = 'tax_invoice'
    DOC_INVOICE_RECEIPT = 'invoice_receipt'
    DOC_MODE_CHOICES = [
        (DOC_BILLING_NOTE, 'แบ่งจ่ายใบวางบิล'),
        (DOC_TAX_INVOICE, 'แบ่งจ่ายใบส่งสินค้า / ใบแจ้งหนี้ / ใบกำกับภาษี'),
        (DOC_INVOICE_RECEIPT, 'แบ่งจ่ายใบกำกับภาษี / ใบเสร็จรับเงิน'),
    ]

    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='sales_contracts',
        null=True, blank=True,
    )
    contract_no = models.CharField(max_length=30, verbose_name='เลขที่แผน')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='sales_contracts')
    title = models.CharField(max_length=255, verbose_name='ชื่อแผน / โครงการ')
    contract_date = models.DateField(verbose_name='วันที่แผน')
    total = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='ยอดรวมทั้งสัญญา')
    use_vat = models.BooleanField(default=True, verbose_name='คิด VAT')
    doc_mode = models.CharField(
        max_length=30, choices=DOC_MODE_CHOICES, default=DOC_TAX_INVOICE,
        verbose_name='รูปแบบเอกสารต่องวด',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    project_name = models.CharField(max_length=255, blank=True, default='')
    reference_doc = models.CharField(max_length=255, blank=True, default='')
    note = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'contract_no']]
        verbose_name = 'แผนเรียกเก็บเป็นงวด'
        verbose_name_plural = 'แผนเรียกเก็บเป็นงวด'

    def __str__(self):
        return f'{self.contract_no} — {self.title}'

    @property
    def billed_total(self):
        return sum(
            (line.amount for line in self.installments.all() if line.status in ('billed', 'paid')),
            Decimal('0.00'),
        )

    @property
    def paid_total(self):
        return sum(
            (line.amount for line in self.installments.all() if line.status == 'paid'),
            Decimal('0.00'),
        )


class InstallmentLine(models.Model):
    """งวดเรียกเก็บภายใต้แผนขาย"""
    STATUS_PLANNED = 'planned'
    STATUS_BILLED = 'billed'
    STATUS_PAID = 'paid'
    STATUS_SKIPPED = 'skipped'
    STATUS_CHOICES = [
        (STATUS_PLANNED, 'รอออกเอกสาร'),
        (STATUS_BILLED, 'ออกเอกสารแล้ว'),
        (STATUS_PAID, 'รับชำระแล้ว'),
        (STATUS_SKIPPED, 'ข้าม'),
    ]

    contract = models.ForeignKey(SalesContract, on_delete=models.CASCADE, related_name='installments')
    seq = models.PositiveIntegerField(verbose_name='ลำดับงวด')
    label = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่องวด')
    due_date = models.DateField(verbose_name='กำหนดเรียกเก็บ')
    amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='ยอดงวด')
    doc_mode = models.CharField(
        max_length=30, choices=SalesContract.DOC_MODE_CHOICES, blank=True, default='',
        verbose_name='รูปแบบเอกสาร (ว่าง=ใช้ของแผน)',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PLANNED)
    invoice = models.ForeignKey(
        Invoice, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='installment_lines',
    )
    receipt = models.ForeignKey(
        Receipt, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='installment_lines',
    )
    issued_at = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True, default='')

    class Meta:
        ordering = ['seq', 'id']
        unique_together = [['contract', 'seq']]
        verbose_name = 'งวดเรียกเก็บ'
        verbose_name_plural = 'งวดเรียกเก็บ'

    def __str__(self):
        return f'{self.contract.contract_no} งวด {self.seq}'

    def effective_doc_mode(self):
        return self.doc_mode or self.contract.doc_mode

    def display_label(self):
        if self.label:
            return self.label
        total = self.contract.installments.count()
        return f'งวดที่ {self.seq}/{total}'


# แบบ 50 ทวิ / หนังสือรับรองหัก ณ ที่จ่าย — 6 ประเภทตามแบบฟอร์ม
INCOME_TYPE_CHOICES = [
    ('1', '(1) เงินเดือน ค่าจ้าง'),
    ('2', '(2) ค่าธรรมเนียม ค่านายหน้า'),
    ('3', '(3) ค่าแห่งลิขสิทธิ์'),
    ('4', '(4) (ก) ดอกเบี้ย (ข) เงินปันผล'),
    ('5', '(5) การจ่ายเงินมาตรา 3 เตรส รางวัล แข่งขัน ชิงโชค'),
    ('6', '(6) อื่น ๆ (ระบุ)'),
]
INCOME_TYPE_OTHER = '6'
INCOME_TYPE_LEGACY_MAP = {
    '40_1': '1',
    '40_2': '2',
    '40_3': '3',
    '40_4a': '4',
    '40_4b': '4',
    '40_4': '4',
    '40_5': '6',
    '40_6': '6',
    '40_7_8': '6',
    'other': '6',
}


def normalize_wht_income_type(value):
    raw = (str(value or '')).strip()
    if not raw:
        return '2'
    if raw in dict(INCOME_TYPE_CHOICES):
        return raw
    return INCOME_TYPE_LEGACY_MAP.get(raw, '6')


def is_wht_income_type_other(value):
    return normalize_wht_income_type(value) == INCOME_TYPE_OTHER


class WithholdingTaxCertificate(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='withholding_certificates', verbose_name='Tenant', null=True, blank=True)
    certificate_no = models.CharField(max_length=30)
    attachment_seq_no = models.CharField(
        max_length=30,
        blank=True,
        default='',
        verbose_name='ลำดับที่ในใบแนบ',
        help_text='เว้นว่างได้ — ใส่เมื่อต้องการระบุลำดับบนใบแนบ',
    )
    certificate_date = models.DateField()
    form_type = models.CharField(max_length=10, choices=WITHHOLDING_FORM_TYPES)
    income_type = models.CharField(max_length=20, choices=INCOME_TYPE_CHOICES, blank=True, default='2')
    income_description = models.CharField(max_length=255, blank=True)
    receipt = models.ForeignKey(Receipt, on_delete=models.CASCADE, null=True, blank=True)
    purchase = models.ForeignKey(Purchase, on_delete=models.CASCADE, null=True, blank=True)
    payment_voucher = models.ForeignKey(
        'PaymentVoucher', on_delete=models.CASCADE, null=True, blank=True,
        related_name='withholding_certificates',
        verbose_name='ใบสำคัญจ่าย',
    )
    gross_amount = models.DecimalField(max_digits=14, decimal_places=2)
    withheld_amount = models.DecimalField(max_digits=14, decimal_places=2)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2)
    payer_name = models.CharField(max_length=255)
    payer_tax_id = models.CharField(max_length=50)
    payer_branch_code = models.CharField(
        max_length=6, blank=True, default='00000',
        verbose_name='รหัสสาขาผู้จ่าย',
    )
    payer_address = models.TextField(blank=True)
    payee_name = models.CharField(max_length=255)
    payee_tax_id = models.CharField(max_length=50)
    payee_branch_code = models.CharField(
        max_length=6, blank=True, default='00000',
        verbose_name='รหัสสาขาผู้ถูกหัก',
    )
    payee_address = models.TextField(blank=True)
    PAYER_CONDITION_CHOICES = [
        ('withhold', 'หัก ณ ที่จ่าย'),
        ('ongoing',  'ออกให้ตลอดไป'),
        ('once',     'ออกให้ครั้งเดียว'),
    ]
    payer_condition = models.CharField(max_length=10, choices=PAYER_CONDITION_CHOICES, default='once')
    payment_date = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)
    show_signature = models.BooleanField(
        default=True,
        verbose_name='ลงลายเซ็นอิเล็กทรอนิกส์',
        help_text='แสดงลายเซ็นจากตั้งค่าบริษัทบนหนังสือรับรอง',
    )
    show_stamp = models.BooleanField(
        default=True,
        verbose_name='ประทับตรายาง',
        help_text='แสดงตรายางจากตั้งค่าบริษัทบนหนังสือรับรอง',
    )

    @property
    def income_type_form(self):
        return normalize_wht_income_type(self.income_type)

    @property
    def income_type_label(self):
        return dict(INCOME_TYPE_CHOICES).get(self.income_type_form, '')

    class Meta:
        ordering = ['-id']
        # certificate_no is mm-xxx and may repeat across different months/years;
        # uniqueness within a month is enforced in form/save validation.
        indexes = [
            models.Index(fields=['tenant', 'certificate_date', 'certificate_no']),
        ]


class CreditDebitNote(models.Model):
    NOTE_TYPE_CHOICES = [('credit', 'ใบลดหนี้'), ('debit', 'ใบเพิ่มหนี้')]
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='credit_debit_notes', verbose_name='Tenant', null=True, blank=True)
    note_no = models.CharField(max_length=30)
    note_type = models.CharField(max_length=10, choices=NOTE_TYPE_CHOICES, default='credit')
    ndate = models.DateField()
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    ref_invoice = models.ForeignKey('Invoice', null=True, blank=True, on_delete=models.SET_NULL, verbose_name='อ้างอิงใบกำกับ')
    reason = models.TextField(blank=True, verbose_name='เหตุผล')
    subtotal = models.DecimalField(max_digits=14, decimal_places=2)
    vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=14, decimal_places=2)
    ref_inv_no = models.CharField(max_length=30, blank=True, default='', verbose_name='เลขที่ใบกำกับเดิม')
    ref_inv_date = models.DateField(null=True, blank=True, verbose_name='วันที่ใบกำกับเดิม')
    ref_subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='มูลค่าตามใบกำกับเดิม')
    ref_vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ภาษีตามใบกำกับเดิม')
    ref_total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ยอดรวมตามใบกำกับเดิม')
    print_count = models.PositiveIntegerField(default=0, verbose_name='จำนวนครั้งที่เปิดพิมพ์')
    original_printed_at = models.DateTimeField(null=True, blank=True, verbose_name='เวลาที่พิมพ์ต้นฉบับ')
    journal = models.ForeignKey('Journal', null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'note_no']]

    def __str__(self):
        return f'{self.note_no} ({self.get_note_type_display()})'


class CreditDebitNoteItem(models.Model):
    note = models.ForeignKey(CreditDebitNote, related_name='items', on_delete=models.CASCADE)
    description = models.CharField(max_length=255)
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('1.00'))
    price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))


def payment_attachment_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = instance.tenant.slug if getattr(instance, 'tenant', None) else 'default'
    safe_name = get_valid_filename(Path(filename).name)
    pdate = _coerce_date_for_upload(instance.pdate)
    pay_no = instance.pay_no or 'PAY'
    return f'payments/{tenant_slug}/{pdate:%Y/%m}/{pay_no}_{safe_name}'


class Payment(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='payments', verbose_name='Tenant', null=True, blank=True)
    pay_no = models.CharField(max_length=30)
    pdate = models.DateField()
    purchase = models.ForeignKey(Purchase, null=True, blank=True, on_delete=models.SET_NULL)
    supplier = models.ForeignKey(Supplier, null=True, blank=True, on_delete=models.PROTECT)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=50, choices=PAYMENT_METHODS)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)
    note = models.TextField(blank=True)
    attachment = models.FileField(
        upload_to=payment_attachment_upload_to, blank=True, null=True,
        verbose_name='หลักฐานการจ่ายเงิน',
    )
    attachment_name = models.CharField(max_length=255, blank=True)
    attachment_content_type = models.CharField(max_length=100, blank=True)

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'pay_no']]

    @property
    def attachment_is_image(self):
        ct = (self.attachment_content_type or '').lower()
        if ct.startswith('image/'):
            return True
        name = self.attachment_name or (self.attachment.name if self.attachment else '')
        return Path(name).suffix.lower() in {'.jpg', '.jpeg', '.png'}

    @property
    def attachment_is_pdf(self):
        ct = (self.attachment_content_type or '').lower()
        if ct == 'application/pdf':
            return True
        name = self.attachment_name or (self.attachment.name if self.attachment else '')
        return name.lower().endswith('.pdf')


DEPOSIT_STATUS_CHOICES = [
    ('open', 'คงเหลือ'),
    ('partial', 'ใช้บางส่วน'),
    ('applied', 'ใช้ครบแล้ว'),
    ('refunded', 'คืนเงินแล้ว'),
    ('cancelled', 'ยกเลิก'),
]


class CustomerDeposit(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='customer_deposits', verbose_name='Tenant', null=True, blank=True)
    dep_no = models.CharField(max_length=30)
    ddate = models.DateField()
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='deposits')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    applied_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    refunded_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    method = models.CharField(max_length=50, choices=PAYMENT_METHODS)
    other_fees = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ค่าธรรมเนียมโอน/ธนาคาร',
    )
    other_fee_label = models.CharField(max_length=120, blank=True, default='', verbose_name='ประเภทค่าธรรมเนียม')
    fee_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='customer_deposits_fee', verbose_name='บัญชีค่าธรรมเนียม',
    )
    status = models.CharField(max_length=20, choices=DEPOSIT_STATUS_CHOICES, default='open')
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL, related_name='customer_deposits')
    # Also stores reverse journal when status=cancelled (cancel reverse entry)
    refund_journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL, related_name='customer_deposit_refunds')
    note = models.TextField(blank=True)
    document_title = models.CharField(
        max_length=120,
        blank=True,
        default='ใบรับเงินมัดจำ',
        verbose_name='ชื่อเอกสาร',
    )
    description = models.CharField(
        max_length=255,
        blank=True,
        default='',
        verbose_name='รายละเอียด',
    )

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'dep_no']]

    @property
    def balance(self):
        if self.status == 'cancelled':
            return Decimal('0.00')
        return (self.amount - self.applied_amount - self.refunded_amount).quantize(Decimal('0.01'))

    @property
    def can_cancel(self):
        """Cancel allowed only when unused (not applied / refunded / cancelled)."""
        return (
            self.status == 'open'
            and self.applied_amount == 0
            and self.refunded_amount == 0
        )

    def refresh_status(self):
        if self.status == 'cancelled':
            return self.status
        balance = self.balance
        if balance <= 0 and self.refunded_amount > 0 and self.applied_amount == 0:
            self.status = 'refunded'
        elif balance <= 0 and self.applied_amount >= self.amount:
            self.status = 'applied'
        elif self.applied_amount > 0:
            self.status = 'partial'
        else:
            self.status = 'open'
        return self.status


class CustomerDepositApplication(models.Model):
    deposit = models.ForeignKey(CustomerDeposit, related_name='applications', on_delete=models.CASCADE)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='deposit_applications')
    adate = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-id']


class VendorDeposit(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='vendor_deposits', verbose_name='Tenant', null=True, blank=True)
    dep_no = models.CharField(max_length=30)
    ddate = models.DateField()
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name='deposits')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    applied_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    refunded_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    method = models.CharField(max_length=50, choices=PAYMENT_METHODS)
    status = models.CharField(max_length=20, choices=DEPOSIT_STATUS_CHOICES, default='open')
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL, related_name='vendor_deposits')
    refund_journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL, related_name='vendor_deposit_refunds')
    note = models.TextField(blank=True)

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'dep_no']]

    @property
    def balance(self):
        if self.status == 'cancelled':
            return Decimal('0.00')
        return (self.amount - self.applied_amount - self.refunded_amount).quantize(Decimal('0.01'))

    @property
    def can_cancel(self):
        return (
            self.status == 'open'
            and self.applied_amount == 0
            and self.refunded_amount == 0
        )

    def refresh_status(self):
        if self.status == 'cancelled':
            return self.status
        balance = self.balance
        if balance <= 0 and self.refunded_amount > 0 and self.applied_amount == 0:
            self.status = 'refunded'
        elif balance <= 0 and self.applied_amount >= self.amount:
            self.status = 'applied'
        elif self.applied_amount > 0:
            self.status = 'partial'
        else:
            self.status = 'open'
        return self.status


class VendorDepositApplication(models.Model):
    deposit = models.ForeignKey(VendorDeposit, related_name='applications', on_delete=models.CASCADE)
    purchase = models.ForeignKey('Purchase', on_delete=models.PROTECT, related_name='deposit_applications')
    adate = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-id']


class Quotation(models.Model):
    STATUS_CHOICES = [
        ('draft', 'ร่าง'),
        ('sent', 'ส่งแล้ว'),
        ('accepted', 'ยอมรับ'),
        ('rejected', 'ปฏิเสธ'),
    ]
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='quotations', null=True, blank=True)
    quot_no = models.CharField(max_length=30)
    qdate = models.DateField()
    valid_until = models.DateField(null=True, blank=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    DISCOUNT_TYPE_CHOICES = [('amount', 'จำนวนเงิน'), ('percent', 'เปอร์เซ็นต์')]
    discount_type = models.CharField(
        max_length=10, choices=DISCOUNT_TYPE_CHOICES, default='amount',
        verbose_name='ประเภทส่วนลด',
    )
    discount_percent = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ส่วนลด (%)',
    )
    vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    VAT_TYPE_CHOICES = [('exclusive', 'Exclusive VAT'), ('inclusive', 'Inclusive VAT')]
    project_name = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อโครงการ')
    reference_doc = models.CharField(max_length=255, blank=True, default='', verbose_name='เอกสารอ้างอิง')
    payment_terms = models.TextField(blank=True, default='', verbose_name='เงื่อนไขชำระเงิน')
    salesperson = models.ForeignKey(
        'Employee', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='quotations', verbose_name='พนักงานขาย',
    )
    note = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default='draft')
    vat_type = models.CharField(max_length=10, choices=VAT_TYPE_CHOICES, default='exclusive')

    class Meta:
        ordering = ['-id']
        unique_together = [['tenant', 'quot_no']]

    def __str__(self):
        return f'{self.quot_no} — {self.customer.name}'

    @property
    def amount_ex_vat(self):
        """ยอดก่อน VAT. For inclusive VAT, `total` is the VAT-inclusive offered price."""
        return (self.total or Decimal('0.00')) - (self.vat or Decimal('0.00'))


class QuotationItem(models.Model):
    quotation = models.ForeignKey(Quotation, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    line_no = models.CharField(max_length=30, blank=True, default='', verbose_name='หมายเลขหัวข้อ')
    description = models.CharField(max_length=2000, blank=True)
    unit = models.CharField(max_length=50, blank=True, default='', verbose_name='หน่วย')
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('1.00'))
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    class Meta:
        ordering = ['id']


class SalesOrder(models.Model):
    """ใบสั่งขาย — ขั้นกลางระหว่างใบเสนอราคาและใบส่งของ/ใบกำกับ."""
    STATUS_CHOICES = [
        ('draft', 'ร่าง'),
        ('confirmed', 'ยืนยัน'),
        ('partial', 'ส่งบางส่วน'),
        ('delivered', 'ส่งครบ'),
        ('invoiced', 'ออกใบกำกับแล้ว'),
        ('cancelled', 'ยกเลิก'),
    ]
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='sales_orders', null=True, blank=True,
    )
    so_no = models.CharField(max_length=30, verbose_name='เลขที่ใบสั่งขาย')
    sodate = models.DateField(verbose_name='วันที่')
    expected_date = models.DateField(null=True, blank=True, verbose_name='กำหนดส่ง')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='sales_orders')
    quotation = models.ForeignKey(
        Quotation, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sales_orders', verbose_name='ใบเสนอราคา',
    )
    warehouse = models.ForeignKey(
        'Warehouse', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sales_orders', verbose_name='คลัง',
    )
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    DISCOUNT_TYPE_CHOICES = [('amount', 'จำนวนเงิน'), ('percent', 'เปอร์เซ็นต์')]
    discount_type = models.CharField(
        max_length=10, choices=DISCOUNT_TYPE_CHOICES, default='amount', verbose_name='ประเภทส่วนลด',
    )
    discount_percent = models.DecimalField(
        max_digits=7, decimal_places=2, default=Decimal('0.00'), verbose_name='ส่วนลด (%)',
    )
    vat = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    total = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    VAT_TYPE_CHOICES = [('exclusive', 'Exclusive VAT'), ('inclusive', 'Inclusive VAT')]
    vat_type = models.CharField(max_length=10, choices=VAT_TYPE_CHOICES, default='exclusive')
    project_name = models.CharField(max_length=255, blank=True, default='', verbose_name='ชื่อโครงการ')
    reference_doc = models.CharField(max_length=255, blank=True, default='', verbose_name='เอกสารอ้างอิง')
    payment_terms = models.TextField(blank=True, default='', verbose_name='เงื่อนไขชำระเงิน')
    salesperson = models.ForeignKey(
        'Employee', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='sales_orders', verbose_name='พนักงานขาย',
    )
    note = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', db_index=True)
    invoice = models.ForeignKey(
        'Invoice', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='source_sales_orders', verbose_name='ใบกำกับภาษี',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-sodate', '-id']
        unique_together = [['tenant', 'so_no']]
        verbose_name = 'ใบสั่งขาย'
        verbose_name_plural = 'ใบสั่งขาย'

    def __str__(self):
        return f'{self.so_no} — {self.customer.name}'


class SalesOrderItem(models.Model):
    sales_order = models.ForeignKey(SalesOrder, related_name='items', on_delete=models.CASCADE)
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    line_no = models.CharField(max_length=30, blank=True, default='', verbose_name='หมายเลขหัวข้อ')
    description = models.CharField(max_length=2000, blank=True)
    unit = models.CharField(max_length=50, blank=True, default='', verbose_name='หน่วย')
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('1.00'))
    qty_delivered = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='จำนวนที่ส่งแล้ว',
    )
    unit_price = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))

    class Meta:
        ordering = ['id']

    @property
    def qty_remaining(self):
        return max(Decimal(str(self.qty or 0)) - Decimal(str(self.qty_delivered or 0)), Decimal('0.00'))


class DeliveryNote(models.Model):
    """ใบส่งของแบบอิสระ — ตัดสต็อกเมื่อยืนยัน."""
    STATUS_CHOICES = [
        ('draft', 'ร่าง'),
        ('confirmed', 'ยืนยันส่งของ'),
        ('void', 'ยกเลิก'),
    ]
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='delivery_notes', null=True, blank=True,
    )
    dn_no = models.CharField(max_length=40, verbose_name='เลขที่ใบส่งของ')
    dndate = models.DateField(verbose_name='วันที่ส่ง')
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, related_name='delivery_notes')
    sales_order = models.ForeignKey(
        SalesOrder, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='delivery_notes', verbose_name='ใบสั่งขาย',
    )
    warehouse = models.ForeignKey(
        'Warehouse', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='delivery_notes', verbose_name='คลังตัดสต็อก',
    )
    invoice = models.ForeignKey(
        'Invoice', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='linked_delivery_notes', verbose_name='ใบกำกับภาษี',
    )
    project_name = models.CharField(max_length=255, blank=True, default='')
    reference_doc = models.CharField(max_length=255, blank=True, default='')
    note = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', db_index=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-dndate', '-id']
        unique_together = [['tenant', 'dn_no']]
        verbose_name = 'ใบส่งของ'
        verbose_name_plural = 'ใบส่งของ'

    def __str__(self):
        return f'{self.dn_no} — {self.customer.name}'


class DeliveryNoteItem(models.Model):
    delivery_note = models.ForeignKey(DeliveryNote, related_name='items', on_delete=models.CASCADE)
    sales_order_item = models.ForeignKey(
        SalesOrderItem, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='delivery_items',
    )
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    line_no = models.CharField(max_length=30, blank=True, default='')
    description = models.CharField(max_length=2000, blank=True)
    unit = models.CharField(max_length=50, blank=True, default='')
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('1.00'))
    qty_issued = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='จำนวนที่เบิกแล้ว (ตาม Lot)',
    )

    class Meta:
        ordering = ['id']


class GoodsReceiptNote(models.Model):
    """ใบรับสินค้า (GRN) — รับเข้าคลังเมื่อยืนยัน."""
    STATUS_CHOICES = [
        ('draft', 'ร่าง'),
        ('confirmed', 'ยืนยันรับสินค้า'),
        ('void', 'ยกเลิก'),
    ]
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='goods_receipts', null=True, blank=True,
    )
    grn_no = models.CharField(max_length=30, verbose_name='เลขที่ใบรับสินค้า')
    grndate = models.DateField(verbose_name='วันที่รับ')
    supplier = models.ForeignKey(
        Supplier, on_delete=models.PROTECT, related_name='goods_receipts', verbose_name='ผู้จำหน่าย',
    )
    purchase = models.ForeignKey(
        'Purchase', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='goods_receipts', verbose_name='ใบสั่งซื้อ',
    )
    warehouse = models.ForeignKey(
        'Warehouse', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='goods_receipts', verbose_name='คลังรับสินค้า',
    )
    supplier_tax_invoice_no = models.CharField(max_length=50, blank=True, default='', verbose_name='เลขที่ใบกำกับภาษีซื้อ')
    supplier_tax_invoice_date = models.DateField(null=True, blank=True, verbose_name='วันที่ใบกำกับภาษีซื้อ')
    note = models.TextField(blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='draft', db_index=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-grndate', '-id']
        unique_together = [['tenant', 'grn_no']]
        verbose_name = 'ใบรับสินค้า'
        verbose_name_plural = 'ใบรับสินค้า'

    def __str__(self):
        return f'{self.grn_no} — {self.supplier.name}'


class GoodsReceiptItem(models.Model):
    goods_receipt = models.ForeignKey(GoodsReceiptNote, related_name='items', on_delete=models.CASCADE)
    purchase_item = models.ForeignKey(
        'PurchaseItem', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='receipt_items',
    )
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL)
    description = models.CharField(max_length=2000, blank=True)
    unit = models.CharField(max_length=50, blank=True, default='')
    qty = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('1.00'))
    unit_cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    lot_number = models.CharField(max_length=80, blank=True, default='')

    class Meta:
        ordering = ['id']


# Payroll Models
class Employee(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='employees', verbose_name='Tenant', null=True, blank=True)
    emp_no = models.CharField(max_length=30)
    name = models.CharField(max_length=255)
    position = models.CharField(max_length=100)
    department = models.CharField(max_length=100, blank=True)
    employment_type = models.CharField(max_length=20, choices=[('monthly', 'รายเดือน'), ('daily', 'รายวัน')], default='monthly')
    salary = models.DecimalField(max_digits=14, decimal_places=2)
    tax_id = models.CharField(max_length=50, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = models.CharField(max_length=50, blank=True)
    start_date = models.DateField()
    is_active = models.BooleanField(default=True)
    address = models.TextField(blank=True)
    phone = models.CharField(max_length=50, blank=True)

    COMMUTE_CHOICES = [
        ('car', 'รถยนต์ส่วนตัว'),
        ('motorcycle', 'รถมอเตอร์ไซด์ส่วนตัว'),
        ('taxi', 'รถรับจ้างสาธารณะ (แท็กซี่)'),
        ('moto_taxi', 'วินมอเตอร์ไซด์'),
        ('bts_mrt', 'รถไฟฟ้า (BTS/MRT)'),
        ('bus', 'รถเมล์'),
        ('other', 'อื่น ๆ'),
    ]
    FUEL_CHOICES = [
        ('benzin', 'เบนซิน'),
        ('diesel', 'ดีเซล'),
        ('lpg', 'LPG'),
        ('ngv', 'NGV'),
        ('ev', 'EV (ไฟฟ้า)'),
    ]
    commute_type = models.CharField(max_length=20, choices=COMMUTE_CHOICES, blank=True, verbose_name='วิธีเดินทาง')
    vehicle_brand = models.CharField(max_length=100, blank=True, verbose_name='ยี่ห้อรถ')
    vehicle_age = models.PositiveSmallIntegerField(null=True, blank=True, verbose_name='อายุรถ (ปี)')
    fuel_type = models.CharField(max_length=10, choices=FUEL_CHOICES, blank=True, verbose_name='ประเภทเชื้อเพลิง')
    commute_distance_km = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True, verbose_name='ระยะทางบ้าน-ที่ทำงาน (KM)')
    annual_allowance = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('60000.00'), verbose_name='ค่าลดหย่อนส่วนตัว (บาท/ปี)', help_text='รวมค่าลดหย่อนส่วนตัว คู่สมรส บุตร ประกันชีวิต ฯลฯ (ค่าลดหย่อนส่วนตัว 60,000 บาท/ปี)')
    deduct_social_security = models.BooleanField(
        default=True,
        verbose_name='หักประกันสังคม',
        help_text='ยกเลิกเมื่อเป็นผู้บริหารหรือผู้ที่ไม่ต้องหักประกันสังคม',
    )
    pdpa_erased_at = models.DateTimeField(
        null=True, blank=True, verbose_name='ลบ/ปกปิดตาม PDPA เมื่อ',
    )
    pdpa_retained_for_tax = models.BooleanField(
        default=False,
        verbose_name='คงข้อมูลระบุตัวตนเพื่อเอกสารภาษี',
    )

    class Meta:
        ordering = ['emp_no']
        unique_together = [['tenant', 'emp_no']]

    def __str__(self):
        return f'{self.emp_no} — {self.name}'


class PayrollPeriod(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='payroll_periods', verbose_name='Tenant', null=True, blank=True)
    month = models.IntegerField()
    year = models.IntegerField()
    status = models.CharField(max_length=20, choices=[('draft', 'ร่าง'), ('calculated', 'คำนวณแล้ว'), ('paid', 'จ่ายแล้ว')], default='draft')
    note = models.TextField(blank=True)

    class Meta:
        ordering = ['-year', '-month']
        unique_together = [['tenant', 'month', 'year']]

    def __str__(self):
        return f'{self.month}/{self.year}'


class PayrollRecord(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='payroll_records', verbose_name='Tenant', null=True, blank=True)
    period = models.ForeignKey(PayrollPeriod, on_delete=models.CASCADE, related_name='records')
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    basic_salary = models.DecimalField(max_digits=14, decimal_places=2)
    overtime = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    bonus = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    allowance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    ssf_employee = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    ssf_employer = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    tax = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    other_deductions = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    net_salary = models.DecimalField(max_digits=14, decimal_places=2)
    pay_date = models.DateField(null=True, blank=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ['employee__emp_no']

    def __str__(self):
        return f'{self.employee.name} — {self.period}'


class PayrollPayment(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='payroll_payments', verbose_name='Tenant', null=True, blank=True)
    period = models.ForeignKey(PayrollPeriod, on_delete=models.CASCADE, related_name='payments')
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE)
    payment_type = models.CharField(max_length=20, choices=[('salary', 'เงินเดือน'), ('wage', 'ค่าแรง')], default='salary')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    days_worked = models.IntegerField(default=0, help_text='จำนวนวันทำงานสำหรับพนักงานรายวัน')
    calculation_date = models.DateField(auto_now_add=True)
    note = models.TextField(blank=True)
    withholding_tax = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ภาษีหัก ณ ที่จ่าย')
    social_security_deduction = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='หักประกันสังคม')
    wht_remitted = models.BooleanField(default=False, verbose_name='นำส่งภาษีแล้ว')
    is_paid = models.BooleanField(default=False)

    class Meta:
        ordering = ['-calculation_date']

    def __str__(self):
        return f'{self.employee.name} - {self.payment_type} - {self.amount}'


JOB_STATUS_CHOICES = [
    ('open', 'เปิด'),
    ('in_progress', 'กำลังผลิต'),
    ('completed', 'เสร็จสิ้น'),
    ('cancelled', 'ยกเลิก'),
]

JOB_COST_TYPES = [
    ('material', 'วัตถุดิบ'),
    ('labor', 'ค่าแรงงาน'),
    ('overhead', 'ค่าโสหุ้ย'),
    ('other', 'อื่น ๆ'),
]

OVERHEAD_ALLOCATION_BASES = [
    ('direct_labor', 'ตามสัดส่วนค่าแรงงานตรง'),
    ('direct_material', 'ตามสัดส่วนวัตถุดิบตรง'),
    ('equal', 'แบ่งเท่า ๆ กันทุกงาน'),
]


class JobOrder(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='job_orders', null=True, blank=True)
    job_no = models.CharField(max_length=30, verbose_name='เลขที่งาน')
    customer = models.ForeignKey(Customer, null=True, blank=True, on_delete=models.SET_NULL, related_name='job_orders')
    product = models.ForeignKey(Product, null=True, blank=True, on_delete=models.SET_NULL, related_name='job_orders', verbose_name='สินค้าที่ผลิต')
    description = models.CharField(max_length=500, blank=True, verbose_name='รายละเอียดงาน')
    qty_ordered = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('1.00'), verbose_name='จำนวนที่สั่งผลิต')
    start_date = models.DateField(verbose_name='วันเริ่มงาน')
    due_date = models.DateField(null=True, blank=True, verbose_name='กำหนดส่งมอบ')
    status = models.CharField(max_length=20, choices=JOB_STATUS_CHOICES, default='open')
    budget_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ประมาณการรายได้')
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start_date', '-id']
        unique_together = [['tenant', 'job_no']]

    def __str__(self):
        return f'{self.job_no} — {self.description or (self.product.name if self.product else "งานผลิต")}'

    @property
    def material_cost(self):
        return self.costs.filter(cost_type='material').aggregate(t=Sum('amount'))['t'] or Decimal('0.00')

    @property
    def labor_cost(self):
        return self.costs.filter(cost_type='labor').aggregate(t=Sum('amount'))['t'] or Decimal('0.00')

    @property
    def overhead_cost(self):
        return self.costs.filter(cost_type='overhead').aggregate(t=Sum('amount'))['t'] or Decimal('0.00')

    @property
    def other_cost(self):
        return self.costs.filter(cost_type='other').aggregate(t=Sum('amount'))['t'] or Decimal('0.00')

    @property
    def total_cost(self):
        return self.costs.aggregate(t=Sum('amount'))['t'] or Decimal('0.00')

    @property
    def has_linked_invoices(self):
        invoices = self.invoices.all()
        if hasattr(invoices, '_result_cache') and invoices._result_cache is not None:
            return len(invoices._result_cache) > 0
        return invoices.exists()

    @property
    def invoice_revenue(self):
        return self.invoices.aggregate(t=Sum('total'))['t'] or Decimal('0.00')

    @property
    def revenue_is_estimated(self):
        """True when no invoice is linked — revenue comes from budget_amount."""
        return not self.has_linked_invoices

    @property
    def revenue_label(self):
        return 'ประมาณการรายได้' if self.revenue_is_estimated else 'รายได้'

    @property
    def revenue(self):
        if self.has_linked_invoices:
            return self.invoice_revenue
        return self.budget_amount or Decimal('0.00')

    @property
    def gross_profit(self):
        return self.revenue - self.total_cost

    @property
    def planned_labor_cost(self):
        total = Decimal('0.00')
        for row in self.employee_assignments.all():
            total += (row.planned_hours * row.labor_rate).quantize(Decimal('0.01'))
        return total


class JobOrderEmployee(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='job_order_employees', null=True, blank=True)
    job_order = models.ForeignKey(JobOrder, on_delete=models.CASCADE, related_name='employee_assignments')
    employee = models.ForeignKey('Employee', on_delete=models.CASCADE, related_name='job_assignments')
    labor_rate = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='อัตราค่าแรง/ชม.')
    planned_hours = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name='ชั่วโมงแผน')
    actual_hours = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name='ชั่วโมงจริง')

    class Meta:
        unique_together = [['job_order', 'employee']]
        ordering = ['employee__emp_no']

    def __str__(self):
        return f'{self.job_order.job_no} — {self.employee.name}'

    @property
    def planned_labor_cost(self):
        return (self.planned_hours * self.labor_rate).quantize(Decimal('0.01'))

    @property
    def actual_labor_cost(self):
        return (self.actual_hours * self.labor_rate).quantize(Decimal('0.01'))


class JobCost(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='job_costs', null=True, blank=True)
    job_order = models.ForeignKey(JobOrder, on_delete=models.CASCADE, related_name='costs')
    employee = models.ForeignKey('Employee', null=True, blank=True, on_delete=models.SET_NULL, related_name='job_costs')
    cost_type = models.CharField(max_length=20, choices=JOB_COST_TYPES)
    cdate = models.DateField(verbose_name='วันที่')
    description = models.CharField(max_length=255, blank=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    ref_type = models.CharField(max_length=50, blank=True)
    ref_id = models.CharField(max_length=50, blank=True)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ['-cdate', '-id']

    def __str__(self):
        return f'{self.job_order.job_no} / {self.get_cost_type_display()} {self.amount}'


class OverheadPool(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='overhead_pools', null=True, blank=True)
    code = models.CharField(max_length=20, verbose_name='รหัส')
    name = models.CharField(max_length=255, verbose_name='ชื่อค่าโสหุ้ย')
    allocation_base = models.CharField(max_length=20, choices=OVERHEAD_ALLOCATION_BASES, default='direct_labor')
    is_active = models.BooleanField(default=True)
    note = models.TextField(blank=True)

    class Meta:
        ordering = ['code']
        unique_together = [['tenant', 'code']]

    def __str__(self):
        return f'{self.code} — {self.name}'


class OverheadPoolAccount(models.Model):
    pool = models.ForeignKey(OverheadPool, on_delete=models.CASCADE, related_name='accounts')
    account = models.ForeignKey(Account, on_delete=models.CASCADE)

    class Meta:
        unique_together = [['pool', 'account']]


class OverheadAllocationRun(models.Model):
    tenant = models.ForeignKey('Tenant', on_delete=models.CASCADE, related_name='overhead_allocations', null=True, blank=True)
    pool = models.ForeignKey(OverheadPool, on_delete=models.CASCADE, related_name='runs')
    period_month = models.PositiveSmallIntegerField()
    period_year = models.PositiveSmallIntegerField()
    allocation_date = models.DateField()
    total_amount = models.DecimalField(max_digits=14, decimal_places=2)
    note = models.TextField(blank=True)
    journal = models.ForeignKey(Journal, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-allocation_date', '-id']
        unique_together = [['tenant', 'pool', 'period_month', 'period_year']]


class OverheadAllocationLine(models.Model):
    run = models.ForeignKey(OverheadAllocationRun, on_delete=models.CASCADE, related_name='lines')
    job_order = models.ForeignKey(JobOrder, on_delete=models.CASCADE, related_name='overhead_allocations')
    base_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ฐานจัดสรร')
    allocation_rate = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal('0.0000'))
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    job_cost = models.ForeignKey(JobCost, null=True, blank=True, on_delete=models.SET_NULL)


# ─── เงินสดย่อย (Petty Cash / Imprest) ───────────────────────────────────────

PETTY_CASH_FUND_STATUS = [
    ('active', 'ใช้งาน'),
    ('closed', 'ปิดวงเงิน'),
]
PETTY_CASH_VOUCHER_STATUS = [
    ('open', 'รอเบิกชดเชย'),
    ('replenished', 'เบิกชดเชยแล้ว'),
    ('void', 'ยกเลิก'),
]


class PettyCashFund(models.Model):
    """วงเงินสดย่อยแบบ Imprest — ยอดบัญชีเงินสดย่อยคงที่จนกว่าจะปรับวงเงิน"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='petty_cash_funds',
        verbose_name='Tenant', null=True, blank=True,
    )
    name = models.CharField(max_length=120, default='เงินสดย่อยสำนักงาน', verbose_name='ชื่อวงเงิน')
    float_amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='วงเงินคงที่')
    max_per_voucher = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('3000.00'),
        verbose_name='วงเงินสูงสุดต่อใบสำคัญ',
        help_text='รายการที่สูงกว่านี้ควรจ่ายผ่านเช็ค/โอนแทน',
    )
    petty_cash_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='petty_cash_funds',
        verbose_name='บัญชีเงินสดย่อย',
    )
    source_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='petty_cash_source_funds',
        verbose_name='บัญชีเงินสด/ธนาคาร (ตั้งวงเงิน/เบิกชดเชย)',
    )
    custodian_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้ดูแลเงินสดย่อย')
    status = models.CharField(max_length=20, choices=PETTY_CASH_FUND_STATUS, default='active')
    setup_journal = models.ForeignKey(
        Journal, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='petty_cash_setups', verbose_name='รายการตั้งวงเงิน',
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_petty_cash_funds',
    )

    class Meta:
        ordering = ['-id']

    def __str__(self):
        return f'{self.name} ({self.float_amount})'

    def open_vouchers_total(self):
        total = (
            self.vouchers.filter(status='open')
            .aggregate(t=Sum('amount'))['t']
            or Decimal('0.00')
        )
        return Decimal(total).quantize(Decimal('0.01'))

    def estimated_cash_on_hand(self):
        return (self.float_amount - self.open_vouchers_total()).quantize(Decimal('0.01'))


def petty_cash_voucher_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = 'default'
    if instance.voucher and instance.voucher.tenant:
        tenant_slug = instance.voucher.tenant.slug
    safe_name = get_valid_filename(Path(filename).name)
    return f'petty_cash/{tenant_slug}/{safe_name}'


class PettyCashVoucher(models.Model):
    """ใบสำคัญจ่ายเงินสดย่อย — ไม่ลงบัญชีทันที รอรวมตอนเบิกชดเชย"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='petty_cash_vouchers',
        verbose_name='Tenant', null=True, blank=True,
    )
    fund = models.ForeignKey(PettyCashFund, on_delete=models.CASCADE, related_name='vouchers')
    voucher_no = models.CharField(max_length=30, verbose_name='เลขที่ใบสำคัญ')
    vdate = models.DateField(verbose_name='วันที่')
    requester_name = models.CharField(max_length=120, verbose_name='ผู้ขอเบิก')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    expense_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='petty_cash_vouchers',
        verbose_name='บัญชีค่าใช้จ่าย',
    )
    description = models.CharField(max_length=255, verbose_name='รายการ')
    has_receipt = models.BooleanField(default=True, verbose_name='มีใบเสร็จ/ใบกำกับ')
    has_tax_invoice = models.BooleanField(default=False, verbose_name='มีใบกำกับภาษี (VAT)')
    approved_by_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้อนุมัติ')
    status = models.CharField(max_length=20, choices=PETTY_CASH_VOUCHER_STATUS, default='open')
    replenishment = models.ForeignKey(
        'PettyCashReplenishment', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='vouchers',
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_petty_cash_vouchers',
    )

    class Meta:
        ordering = ['-vdate', '-id']
        unique_together = [['tenant', 'voucher_no']]

    def __str__(self):
        return self.voucher_no


class PettyCashVoucherAttachment(models.Model):
    voucher = models.ForeignKey(PettyCashVoucher, related_name='attachments', on_delete=models.CASCADE)
    file = models.FileField(upload_to=petty_cash_voucher_upload_to)
    original_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class PettyCashReplenishment(models.Model):
    """เบิกชดเชยคืนวงเงิน — Dr ค่าใช้จ่าย / Cr เงินสดหรือธนาคาร (บัญชีเงินสดย่อยไม่เปลี่ยน)"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='petty_cash_replenishments',
        verbose_name='Tenant', null=True, blank=True,
    )
    fund = models.ForeignKey(PettyCashFund, on_delete=models.CASCADE, related_name='replenishments')
    rep_no = models.CharField(max_length=30, verbose_name='เลขที่เบิกชดเชย')
    rdate = models.DateField(verbose_name='วันที่เบิกชดเชย')
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal('0.00'))
    source_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='petty_cash_replenishments',
        verbose_name='จ่ายจากบัญชี',
    )
    journal = models.ForeignKey(
        Journal, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='petty_cash_replenishments',
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_petty_cash_replenishments',
    )

    class Meta:
        ordering = ['-rdate', '-id']
        unique_together = [['tenant', 'rep_no']]

    def __str__(self):
        return self.rep_no


class PettyCashCount(models.Model):
    """นับเงินสดกระทบยอด — เงินสดในมือ + ใบสำคัญรอเคลียร์ ควรเท่ากับวงเงินคงที่"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='petty_cash_counts',
        verbose_name='Tenant', null=True, blank=True,
    )
    fund = models.ForeignKey(PettyCashFund, on_delete=models.CASCADE, related_name='counts')
    count_date = models.DateField(verbose_name='วันที่นับ')
    cash_on_hand = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='เงินสดในมือ')
    vouchers_open_total = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ใบสำคัญรอเคลียร์ (ณ วันนับ)',
    )
    float_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='วงเงินคงที่ (ณ วันนับ)',
    )
    difference = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ผลต่าง (เงินสด+ใบสำคัญ − วงเงิน)',
    )
    counted_by = models.CharField(max_length=120, blank=True, verbose_name='ผู้นับ/ผู้ตรวจ')
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_petty_cash_counts',
    )

    class Meta:
        ordering = ['-count_date', '-id']


PAYMENT_VOUCHER_KIND = [
    ('expense', 'จ่ายค่าใช้จ่าย'),
    ('ap', 'จ่ายเจ้าหนี้'),
]
PAYMENT_VOUCHER_STATUS = [
    ('open', 'รอจ่าย'),
    ('partial', 'จ่ายบางส่วน'),
    ('paid', 'จ่ายครบ'),
    ('void', 'ยกเลิก'),
]
PAYMENT_VOUCHER_METHODS = [
    ('เงินสด', 'เงินสด'),
    ('โอนเงิน', 'โอนเงิน'),
    ('เช็ค', 'เช็ค'),
]


def payment_voucher_attachment_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = 'default'
    if instance.voucher and instance.voucher.tenant:
        tenant_slug = instance.voucher.tenant.slug
    safe_name = get_valid_filename(Path(filename).name)
    return f'payment_vouchers/{tenant_slug}/{safe_name}'


def payment_voucher_settlement_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = instance.tenant.slug if getattr(instance, 'tenant', None) else 'default'
    safe_name = get_valid_filename(Path(filename).name)
    pdate = _coerce_date_for_upload(instance.pdate)
    pay_no = instance.pay_no or 'PVP'
    return f'payment_vouchers/{tenant_slug}/{pdate:%Y/%m}/{pay_no}_{safe_name}'


class PaymentVoucher(models.Model):
    """ใบสำคัญจ่าย — จ่ายจากบัญชีเงินสด/ธนาคารใดก็ได้ (ไม่ใช่เงินสดย่อย) พร้อมประวัติทยอยจ่าย"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='payment_vouchers',
        verbose_name='Tenant', null=True, blank=True,
    )
    voucher_no = models.CharField(max_length=30, verbose_name='เลขที่ใบสำคัญ')
    vdate = models.DateField(verbose_name='วันที่')
    kind = models.CharField(max_length=20, choices=PAYMENT_VOUCHER_KIND, default='expense')
    supplier = models.ForeignKey(
        'Supplier', null=True, blank=True, on_delete=models.PROTECT,
        related_name='payment_vouchers',
    )
    customer = models.ForeignKey(
        'Customer', null=True, blank=True, on_delete=models.PROTECT,
        related_name='payment_vouchers', verbose_name='ลูกค้าผู้รับเงิน',
    )
    purchase = models.ForeignKey(
        'Purchase', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='payment_vouchers',
    )
    job_order = models.ForeignKey(
        'JobOrder', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='payment_vouchers', verbose_name='ใบสั่งงาน',
    )
    payee_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้รับเงิน')
    requester_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้ขอเบิก')
    approved_by_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้อนุมัติ')
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='ยอดที่ต้องจ่าย')
    paid_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ยอดจ่ายแล้ว',
    )
    status = models.CharField(max_length=20, choices=PAYMENT_VOUCHER_STATUS, default='open')
    description = models.CharField(max_length=255, verbose_name='รายการ')
    expense_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='payment_vouchers', verbose_name='บัญชีค่าใช้จ่าย',
    )
    ap_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='ap_payment_vouchers', verbose_name='บัญชีเจ้าหนี้',
    )
    # ค่าใช้จ่ายอาจมี VAT + หัก ณ ที่จ่าย
    subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='มูลค่าก่อน VAT',
    )
    vat = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='VAT',
    )
    vat_type = models.CharField(
        max_length=10,
        choices=[('none', 'ไม่มี VAT'), ('exclusive', 'แยกนอก'), ('inclusive', 'รวมใน')],
        default='none',
        verbose_name='ประเภท VAT',
    )
    withholding_tax = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ภาษีหัก ณ ที่จ่าย',
    )
    wht_rate_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('0.00'),
        verbose_name='อัตราหัก ณ ที่จ่าย (%)',
    )
    tax_invoice_no = models.CharField(max_length=50, blank=True, default='', verbose_name='เลขที่ใบกำกับภาษี')
    tax_invoice_date = models.DateField(null=True, blank=True, verbose_name='วันที่ใบกำกับภาษี')
    has_receipt = models.BooleanField(default=True, verbose_name='มีใบเสร็จ/ใบกำกับ')
    claim_vat = models.BooleanField(
        default=True,
        verbose_name='นำไปคำนวณภาษีซื้อ',
        help_text='ปิดสำหรับค่าอาหาร/บันเทิงที่สรรพากรไม่อนุญาตให้หักภาษีซื้อ — VAT จะรวมในค่าใช้จ่าย',
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_payment_vouchers',
    )

    class Meta:
        ordering = ['-vdate', '-id']
        unique_together = [['tenant', 'voucher_no']]

    def __str__(self):
        return self.voucher_no

    @property
    def gross_amount(self):
        """ยอดรวมก่อนหัก ณ ที่จ่าย (subtotal + vat)"""
        sub = Decimal(str(self.subtotal or 0))
        vat = Decimal(str(self.vat or 0))
        if sub > 0 or vat > 0:
            return (sub + vat).quantize(Decimal('0.01'))
        return Decimal(str(self.total_amount or 0)).quantize(Decimal('0.01'))

    @property
    def balance(self):
        return (self.total_amount - self.paid_amount).quantize(Decimal('0.01'))

    def refresh_status(self, save=True):
        if self.status == 'void':
            return self.status
        paid = Decimal(str(self.paid_amount or 0)).quantize(Decimal('0.01'))
        total = Decimal(str(self.total_amount or 0)).quantize(Decimal('0.01'))
        if paid <= 0:
            self.status = 'open'
        elif paid < total:
            self.status = 'partial'
        else:
            self.status = 'paid'
        if save:
            self.save(update_fields=['status', 'paid_amount'])
        return self.status


class PaymentVoucherAttachment(models.Model):
    voucher = models.ForeignKey(PaymentVoucher, related_name='attachments', on_delete=models.CASCADE)
    file = models.FileField(upload_to=payment_voucher_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class PaymentVoucherPayment(models.Model):
    """ประวัติการจ่ายเงินของใบสำคัญจ่าย — ทยอยจ่ายเป็นเงินสด/โอน/เช็ค"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='payment_voucher_payments',
        verbose_name='Tenant', null=True, blank=True,
    )
    voucher = models.ForeignKey(PaymentVoucher, related_name='settlements', on_delete=models.CASCADE)
    pay_no = models.CharField(max_length=30, verbose_name='เลขที่การจ่าย')
    pdate = models.DateField(verbose_name='วันที่จ่าย')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=50, choices=PAYMENT_VOUCHER_METHODS, default='เงินสด')
    source_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='payment_voucher_payments',
        verbose_name='จ่ายจากบัญชี',
    )
    journal = models.ForeignKey(
        Journal, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='payment_voucher_payments',
    )
    note = models.TextField(blank=True)
    attachment = models.FileField(
        upload_to=payment_voucher_settlement_upload_to, blank=True, null=True,
        verbose_name='หลักฐานการจ่าย',
    )
    attachment_name = models.CharField(max_length=255, blank=True)
    is_void = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_payment_voucher_payments',
    )

    class Meta:
        ordering = ['-pdate', '-id']
        unique_together = [['tenant', 'pay_no']]

    def __str__(self):
        return self.pay_no


RECEIPT_VOUCHER_KIND = [
    ('income', 'รับรายได้อื่น'),
    ('ar', 'รับลูกหนี้'),
    ('capital', 'รับค่าหุ้น'),
    ('deposit', 'รับเงินค้ำประกัน'),
]
RECEIPT_VOUCHER_STATUS = [
    ('open', 'รอรับ'),
    ('partial', 'รับบางส่วน'),
    ('received', 'รับครบ'),
    ('void', 'ยกเลิก'),
]
RECEIPT_VOUCHER_METHODS = PAYMENT_VOUCHER_METHODS


def receipt_voucher_attachment_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = 'default'
    if instance.voucher and instance.voucher.tenant:
        tenant_slug = instance.voucher.tenant.slug
    safe_name = get_valid_filename(Path(filename).name)
    return f'receipt_vouchers/{tenant_slug}/{safe_name}'


def receipt_voucher_collection_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = instance.tenant.slug if getattr(instance, 'tenant', None) else 'default'
    safe_name = get_valid_filename(Path(filename).name)
    pdate = _coerce_date_for_upload(instance.pdate)
    rec_no = instance.rec_no or 'RVC'
    return f'receipt_vouchers/{tenant_slug}/{pdate:%Y/%m}/{rec_no}_{safe_name}'


class ReceiptVoucher(models.Model):
    """ใบสำคัญรับ — รับเงินเข้าบัญชีเงินสด/ธนาคาร พร้อมประวัติทยอยรับ"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='receipt_vouchers',
        verbose_name='Tenant', null=True, blank=True,
    )
    voucher_no = models.CharField(max_length=30, verbose_name='เลขที่ใบสำคัญ')
    vdate = models.DateField(verbose_name='วันที่')
    kind = models.CharField(max_length=20, choices=RECEIPT_VOUCHER_KIND, default='income')
    customer = models.ForeignKey(
        'Customer', null=True, blank=True, on_delete=models.PROTECT,
        related_name='receipt_vouchers',
    )
    supplier = models.ForeignKey(
        'Supplier', null=True, blank=True, on_delete=models.PROTECT,
        related_name='receipt_vouchers_as_payee',
        verbose_name='คู่ค้า (กรณีรับจากผู้จำหน่าย)',
    )
    invoice = models.ForeignKey(
        'Invoice', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='receipt_vouchers',
    )
    job_order = models.ForeignKey(
        'JobOrder', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='receipt_vouchers', verbose_name='ใบสั่งงาน',
    )
    payer_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้จ่ายเงิน')
    receiver_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้รับเงิน')
    approved_by_name = models.CharField(max_length=120, blank=True, verbose_name='ผู้อนุมัติ')
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, verbose_name='ยอดที่ต้องรับ')
    received_amount = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'), verbose_name='ยอดรับแล้ว',
    )
    status = models.CharField(max_length=20, choices=RECEIPT_VOUCHER_STATUS, default='open')
    description = models.CharField(max_length=255, verbose_name='รายการ')
    revenue_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='receipt_vouchers', verbose_name='บัญชีรายได้',
    )
    ar_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='ar_receipt_vouchers', verbose_name='บัญชีลูกหนี้',
    )
    equity_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='capital_receipt_vouchers', verbose_name='บัญชีทุน',
    )
    deposit_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='deposit_receipt_vouchers', verbose_name='บัญชีเงินมัดจำ',
    )
    subtotal = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='มูลค่าก่อน VAT',
    )
    vat = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='VAT',
    )
    vat_type = models.CharField(
        max_length=10,
        choices=[('none', 'ไม่มี VAT'), ('exclusive', 'แยกนอก'), ('inclusive', 'รวมใน')],
        default='none',
        verbose_name='ประเภท VAT',
    )
    withholding_tax = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ภาษีหัก ณ ที่จ่าย (ลูกค้าหัก)',
    )
    wht_rate_percent = models.DecimalField(
        max_digits=5, decimal_places=2, default=Decimal('0.00'),
        verbose_name='อัตราหัก ณ ที่จ่าย (%)',
    )
    tax_invoice_no = models.CharField(max_length=50, blank=True, default='', verbose_name='เลขที่ใบกำกับภาษี')
    tax_invoice_date = models.DateField(null=True, blank=True, verbose_name='วันที่ใบกำกับภาษี')
    has_receipt = models.BooleanField(default=True, verbose_name='มีใบเสร็จ/ใบกำกับ')
    claim_vat = models.BooleanField(
        default=True,
        verbose_name='แยกภาษีขาย',
        help_text='ปิดแล้ว VAT จะรวมในรายได้',
    )
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_receipt_vouchers',
    )

    class Meta:
        ordering = ['-vdate', '-id']
        unique_together = [['tenant', 'voucher_no']]

    def __str__(self):
        return self.voucher_no

    @property
    def gross_amount(self):
        sub = Decimal(str(self.subtotal or 0))
        vat = Decimal(str(self.vat or 0))
        if sub > 0 or vat > 0:
            return (sub + vat).quantize(Decimal('0.01'))
        return Decimal(str(self.total_amount or 0)).quantize(Decimal('0.01'))

    @property
    def balance(self):
        return (self.total_amount - self.received_amount).quantize(Decimal('0.01'))

    def refresh_status(self, save=True):
        if self.status == 'void':
            return self.status
        received = Decimal(str(self.received_amount or 0)).quantize(Decimal('0.01'))
        total = Decimal(str(self.total_amount or 0)).quantize(Decimal('0.01'))
        if received <= 0:
            self.status = 'open'
        elif received < total:
            self.status = 'partial'
        else:
            self.status = 'received'
        if save:
            self.save(update_fields=['status', 'received_amount'])
        return self.status


class ReceiptVoucherAttachment(models.Model):
    voucher = models.ForeignKey(ReceiptVoucher, related_name='attachments', on_delete=models.CASCADE)
    file = models.FileField(upload_to=receipt_voucher_attachment_upload_to)
    original_name = models.CharField(max_length=255)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']


class ReceiptVoucherCollection(models.Model):
    """ประวัติการรับเงินของใบสำคัญรับ — ทยอยรับเป็นเงินสด/โอน/เช็ค"""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='receipt_voucher_collections',
        verbose_name='Tenant', null=True, blank=True,
    )
    voucher = models.ForeignKey(ReceiptVoucher, related_name='settlements', on_delete=models.CASCADE)
    rec_no = models.CharField(max_length=30, verbose_name='เลขที่การรับ')
    pdate = models.DateField(verbose_name='วันที่รับ')
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=50, choices=RECEIPT_VOUCHER_METHODS, default='เงินสด')
    other_fees = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ค่าธรรมเนียมโอน/ธนาคาร',
    )
    other_fee_label = models.CharField(max_length=120, blank=True, default='', verbose_name='ประเภทค่าธรรมเนียม')
    fee_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT,
        related_name='receipt_voucher_collection_fees', verbose_name='บัญชีค่าธรรมเนียม',
    )
    dest_account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='receipt_voucher_collections',
        verbose_name='รับเข้าบัญชี',
    )
    journal = models.ForeignKey(
        Journal, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='receipt_voucher_collections',
    )
    note = models.TextField(blank=True)
    attachment = models.FileField(
        upload_to=receipt_voucher_collection_upload_to, blank=True, null=True,
        verbose_name='หลักฐานการรับ',
    )
    attachment_name = models.CharField(max_length=255, blank=True)
    is_void = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='created_receipt_voucher_collections',
    )

    class Meta:
        ordering = ['-pdate', '-id']
        unique_together = [['tenant', 'rec_no']]

    @property
    def net_deposited(self):
        return (
            Decimal(str(self.amount or 0)) - Decimal(str(self.other_fees or 0))
        ).quantize(Decimal('0.01'))

    def __str__(self):
        return self.rec_no


def ai_ocr_saved_upload_to(instance, filename):
    from django.utils.text import get_valid_filename
    tenant_slug = getattr(getattr(instance, 'tenant', None), 'slug', None) or 'default'
    today = date.today()
    safe_name = get_valid_filename(Path(filename).name) or 'document.bin'
    return f'ai_ocr/{tenant_slug}/{today:%Y/%m}/{uuid.uuid4().hex[:8]}_{safe_name}'


class AiOcrSavedDocument(models.Model):
    """Invoice image/PDF saved from mobile (or desktop) for later AI-OCR processing."""

    STATUS_SAVED = 'saved'
    STATUS_PROCESSED = 'processed'
    STATUS_CHOICES = [
        (STATUS_SAVED, 'รอทำรายการ'),
        (STATUS_PROCESSED, 'ทำรายการแล้ว'),
    ]

    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='ai_ocr_saved_documents',
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='ai_ocr_saved_documents',
    )
    file = models.FileField(upload_to=ai_ocr_saved_upload_to)
    original_name = models.CharField(max_length=255)
    content_type = models.CharField(max_length=100, blank=True)
    note = models.CharField(max_length=255, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SAVED, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'เอกสาร AI-OCR ที่บันทึกค้าง'
        verbose_name_plural = 'เอกสาร AI-OCR ที่บันทึกค้าง'

    def __str__(self):
        return self.original_name or f'OCR#{self.pk}'

    @property
    def is_image(self):
        ct = (self.content_type or '').lower()
        name = (self.original_name or '').lower()
        return ct.startswith('image/') or name.endswith(('.jpg', '.jpeg', '.png', '.webp', '.gif'))


class ConsentRecord(models.Model):
    """Immutable PDPA consent audit trail (signup / checkout / OCR / payments)."""
    PURPOSE_SIGNUP = 'signup'
    PURPOSE_CHECKOUT = 'checkout'
    PURPOSE_OCR = 'ocr'
    PURPOSE_PACKAGE_PAYMENT = 'package_payment'
    PURPOSE_DSAR_EXPORT = 'dsar_export'
    PURPOSE_DSAR_ERASE = 'dsar_erase'
    PURPOSE_CHOICES = [
        (PURPOSE_SIGNUP, 'สมัครใช้งาน'),
        (PURPOSE_CHECKOUT, 'Checkout ร้านค้าออนไลน์'),
        (PURPOSE_OCR, 'AI-OCR ประมวลผลเอกสาร'),
        (PURPOSE_PACKAGE_PAYMENT, 'ชำระ/ต่ออายุแพ็กเกจ'),
        (PURPOSE_DSAR_EXPORT, 'สิทธิเจ้าของข้อมูล — ส่งออก'),
        (PURPOSE_DSAR_ERASE, 'สิทธิเจ้าของข้อมูล — ลบ/ปกปิด'),
    ]

    purpose = models.CharField(max_length=40, choices=PURPOSE_CHOICES, db_index=True)
    granted = models.BooleanField(default=True)
    privacy_version = models.CharField(max_length=20, blank=True, default='')
    terms_version = models.CharField(max_length=20, blank=True, default='')
    subject_name = models.CharField(max_length=255, blank=True, default='')
    subject_email = models.EmailField(blank=True, default='')
    subject_phone = models.CharField(max_length=40, blank=True, default='')
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='consent_records',
    )
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='consent_records',
    )
    ip_address = models.CharField(max_length=64, blank=True, default='')
    user_agent = models.CharField(max_length=500, blank=True, default='')
    evidence = models.CharField(
        max_length=255, blank=True, default='',
        help_text='เช่น accepted_privacy+accepted_terms / checkbox_ocr',
    )
    source_path = models.CharField(max_length=255, blank=True, default='')
    related_object_type = models.CharField(max_length=60, blank=True, default='')
    related_object_id = models.CharField(max_length=60, blank=True, default='')
    meta = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at', '-id']
        verbose_name = 'บันทึกความยินยอม (PDPA)'
        verbose_name_plural = 'บันทึกความยินยอม (PDPA)'
        indexes = [
            models.Index(fields=['purpose', '-created_at']),
            models.Index(fields=['subject_email', 'purpose']),
        ]

    def __str__(self):
        flag = 'ยอมรับ' if self.granted else 'ปฏิเสธ'
        who = self.subject_email or self.subject_name or (self.user_id and f'user#{self.user_id}') or 'anon'
        return f'{self.get_purpose_display()} · {flag} · {who}'


class SecurityIncident(models.Model):
    """PDPA / security anomaly incident with explicit detected_at (72h clock start)."""

    CAT_BULK_EXPORT = 'bulk_export'
    CAT_UNUSUAL_LOGIN = 'unusual_login'
    CAT_PRIVILEGE = 'privilege_escalation'
    CAT_THRESHOLD = 'threshold_breach'
    CATEGORY_CHOICES = [
        (CAT_BULK_EXPORT, 'Export ข้อมูลจำนวนมาก'),
        (CAT_UNUSUAL_LOGIN, 'Login จาก IP แปลกปลอม'),
        (CAT_PRIVILEGE, 'ยกระดับสิทธิ์'),
        (CAT_THRESHOLD, 'เกิน Threshold'),
    ]

    SEV_LOW = 'low'
    SEV_MEDIUM = 'medium'
    SEV_HIGH = 'high'
    SEV_CRITICAL = 'critical'
    SEVERITY_CHOICES = [
        (SEV_LOW, 'ต่ำ'),
        (SEV_MEDIUM, 'ปานกลาง'),
        (SEV_HIGH, 'สูง'),
        (SEV_CRITICAL, 'วิกฤต'),
    ]

    STATUS_OPEN = 'open'
    STATUS_PENDING_REVIEW = 'pending_review'
    STATUS_ACK = 'acknowledged'
    STATUS_RESOLVED = 'resolved'
    STATUS_CHOICES = [
        (STATUS_OPEN, 'เปิด'),
        (STATUS_PENDING_REVIEW, 'Pending Review'),
        (STATUS_ACK, 'รับทราบแล้ว'),
        (STATUS_RESOLVED, 'ปิดแล้ว'),
    ]

    tenant = models.ForeignKey(
        'Tenant', on_delete=models.SET_NULL,
        null=True, blank=True, related_name='security_incidents',
    )
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, db_index=True)
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES, default=SEV_HIGH, db_index=True)
    title = models.CharField(max_length=255)
    summary = models.TextField(blank=True, default='')
    detail = models.JSONField(default=dict, blank=True)
    detected_at = models.DateTimeField(db_index=True)
    notified_at = models.DateTimeField(null=True, blank=True, db_index=True)
    notification_status = models.CharField(max_length=40, blank=True, default='')
    notification_results = models.JSONField(default=dict, blank=True)
    timeline = models.JSONField(default=list, blank=True)
    actor_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL,
        null=True, blank=True, related_name='security_incidents_caused',
    )
    actor_username = models.CharField(max_length=150, blank=True, default='')
    ip_address = models.CharField(max_length=64, blank=True, default='')
    record_count = models.PositiveIntegerField(default=0)
    threshold_key = models.CharField(max_length=80, blank=True, default='', db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING_REVIEW, db_index=True)
    last_escalation_at = models.DateTimeField(
        null=True, blank=True, db_index=True,
        verbose_name='Escalation ล่าสุด',
        help_text='ครั้งล่าสุดที่ส่ง escalation เมื่อใกล้ครบ 72 ชม.',
    )
    escalation_count = models.PositiveIntegerField(default=0, verbose_name='จำนวนครั้งที่ escalate')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-detected_at', '-id']
        verbose_name = 'เหตุการณ์ความปลอดภัย'
        verbose_name_plural = 'เหตุการณ์ความปลอดภัย'
        indexes = [
            models.Index(fields=['category', '-detected_at']),
            models.Index(fields=['status', '-detected_at']),
            models.Index(fields=['tenant', '-detected_at']),
            models.Index(fields=['status', 'detected_at']),
        ]

    def __str__(self):
        return f'[{self.severity}] {self.title} @ {self.detected_at}'

    def pdpa_deadline_at(self):
        return compute_pdpa_deadline(self.detected_at)

    def hours_until_pdpa_deadline(self, now=None):
        return hours_until_pdpa_deadline(self.detected_at, now=now)


def compute_pdpa_deadline(detected_at, *, hours: int = 72):
    """Function-node equivalent: deadline = detected_at + 72h (PDPA clock)."""
    from datetime import timedelta
    if not detected_at:
        return None
    return detected_at + timedelta(hours=int(hours or 72))


def hours_until_pdpa_deadline(detected_at, *, now=None, hours: int = 72):
    """Hours remaining until PDPA deadline (negative = overdue)."""
    from django.utils import timezone as dj_tz
    deadline = compute_pdpa_deadline(detected_at, hours=hours)
    if not deadline:
        return None
    now = now or dj_tz.now()
    return (deadline - now).total_seconds() / 3600.0


BANK_RECON_STATUS = [
    ('draft', 'ร่าง'),
    ('completed', 'กระทบยอดแล้ว'),
    ('void', 'ยกเลิก'),
]

BANK_RECON_ADJ_TYPES = [
    ('outstanding_deposit', 'เงินฝากระหว่างทาง (+)'),
    ('outstanding_check', 'เช็คค้างจ่าย (−)'),
    ('bank_charge', 'ค่าธรรมเนียมธนาคาร (−)'),
    ('bank_interest', 'ดอกเบี้ยรับ (+)'),
    ('other_add', 'รายการอื่นบวก (+)'),
    ('other_sub', 'รายการอื่นลบ (−)'),
]


class BankReconciliation(models.Model):
    """งบกระทบยอดธนาคาร — เทียบยอดตามบัญชีกับใบ Statement."""
    tenant = models.ForeignKey(
        'Tenant', on_delete=models.CASCADE, related_name='bank_reconciliations',
    )
    account = models.ForeignKey(
        Account, on_delete=models.PROTECT, related_name='bank_reconciliations',
        verbose_name='บัญชีเงินฝากธนาคาร',
    )
    statement_date = models.DateField(verbose_name='วันที่ Statement')
    statement_ending_balance = models.DecimalField(
        max_digits=14, decimal_places=2, verbose_name='ยอดตาม Statement',
    )
    book_balance = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal('0.00'),
        verbose_name='ยอดตามบัญชี (ณ วัน Statement)',
    )
    status = models.CharField(
        max_length=20, choices=BANK_RECON_STATUS, default='draft', db_index=True,
    )
    note = models.TextField(blank=True, default='', verbose_name='หมายเหตุ')
    statement_file = models.FileField(
        upload_to='bank_statements/%Y/%m/', blank=True, null=True,
        verbose_name='ไฟล์ Statement',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='bank_reconciliations_created',
    )
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='bank_reconciliations_completed',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-statement_date', '-id']
        indexes = [
            models.Index(fields=['tenant', 'account', '-statement_date']),
            models.Index(fields=['tenant', 'status']),
        ]
        verbose_name = 'งบกระทบยอดธนาคาร'
        verbose_name_plural = 'งบกระทบยอดธนาคาร'

    def __str__(self):
        return f'{self.account.code} @ {self.statement_date} ({self.get_status_display()})'

    @property
    def is_editable(self):
        return self.status == 'draft'


class BankClearedLine(models.Model):
    """รายการในบัญชีที่ติ๊กว่าขึ้นเงิน/ผ่านธนาคารแล้วในงบกระทบยอด."""
    reconciliation = models.ForeignKey(
        BankReconciliation, on_delete=models.CASCADE, related_name='cleared_lines',
    )
    journal_line = models.ForeignKey(
        JournalLine, on_delete=models.CASCADE, related_name='bank_clears',
    )
    cleared_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [['reconciliation', 'journal_line']]
        indexes = [
            models.Index(fields=['journal_line']),
        ]
        verbose_name = 'รายการกระทบยอดแล้ว'
        verbose_name_plural = 'รายการกระทบยอดแล้ว'

    def __str__(self):
        return f'clear JL#{self.journal_line_id} on recon#{self.reconciliation_id}'


class BankReconciliationAdjustment(models.Model):
    """รายการระหว่างทาง / รายการบน Statement ที่ยังไม่ลงบัญชี."""
    reconciliation = models.ForeignKey(
        BankReconciliation, on_delete=models.CASCADE, related_name='adjustments',
    )
    adj_type = models.CharField(
        max_length=30, choices=BANK_RECON_ADJ_TYPES, default='outstanding_deposit',
        verbose_name='ประเภท',
    )
    adj_date = models.DateField(null=True, blank=True, verbose_name='วันที่')
    description = models.CharField(max_length=255, verbose_name='รายละเอียด')
    amount = models.DecimalField(
        max_digits=14, decimal_places=2, verbose_name='จำนวนเงิน',
        help_text='ใส่จำนวนบวกเสมอ — ทิศทางบวก/ลบขึ้นกับประเภท',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['id']
        verbose_name = 'รายการปรับกระทบยอด'
        verbose_name_plural = 'รายการปรับกระทบยอด'

    def __str__(self):
        return f'{self.get_adj_type_display()}: {self.amount}'

    @property
    def signed_amount(self):
        amt = Decimal(str(self.amount or 0)).quantize(Decimal('0.01'))
        if self.adj_type in ('outstanding_check', 'bank_charge', 'other_sub'):
            return -amt
        return amt
