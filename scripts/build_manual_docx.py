#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
สร้างคู่มือการใช้งานฉบับ Word (.docx) แบบละเอียดทุกขั้นตอน พร้อมรูปประกอบ

รัน:  python scripts/build_manual_docx.py

ผลลัพธ์:
  assets/manual_images/*.png
  assets/BizFlow_คู่มือการใช้งาน_ละเอียด.docx
  BizFlow_คู่มือการใช้งาน_ละเอียด.docx  (ที่ root สำหรับ deploy/ดาวน์โหลด)
"""
from __future__ import annotations

import re
from html import unescape
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
HTML_PATH = BASE_DIR / 'manual_accounting.html'
IMG_DIR = BASE_DIR / 'assets' / 'manual_images'
OUTPUT_ASSETS = BASE_DIR / 'assets' / 'BizFlow_คู่มือการใช้งาน_ละเอียด.docx'
OUTPUT_ROOT = BASE_DIR / 'BizFlow_คู่มือการใช้งาน_ละเอียด.docx'
OUTPUT_ASCII = BASE_DIR / 'BizFlow_User_Manual_Detailed.docx'

PRIMARY = (23, 56, 93)
ACCENT = (245, 184, 46)
LIGHT = (244, 247, 251)
CARD = (255, 255, 255)
MUTED = (100, 116, 139)
GREEN = (22, 163, 74)
RED = (220, 38, 38)


# ---------------------------------------------------------------------------
# Fonts / drawing helpers
# ---------------------------------------------------------------------------

def _font(size: int, bold: bool = False):
    candidates = []
    if bold:
        candidates += [
            r'C:\Windows\Fonts\tahomabd.ttf',
            r'C:\Windows\Fonts\cordiaub.ttf',
            r'C:\Windows\Fonts\angularb.ttf',
            r'C:\Windows\Fonts\arialbd.ttf',
        ]
    candidates += [
        r'C:\Windows\Fonts\tahoma.ttf',
        r'C:\Windows\Fonts\cordiau.ttf',
        r'C:\Windows\Fonts\angular.ttf',
        r'C:\Windows\Fonts\arial.ttf',
        r'C:\Windows\Fonts\THSarabunNew.ttf',
    ]
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _rounded_rect(draw, xy, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(xy, radius=radius, fill=fill, outline=outline, width=width)


def _text(draw, xy, text, font, fill=PRIMARY):
    draw.text(xy, text, font=font, fill=fill)


def _label_box(draw, x, y, w, h, title, lines, accent=False):
    bg = (255, 248, 230) if accent else CARD
    border = ACCENT if accent else (219, 228, 239)
    _rounded_rect(draw, (x, y, x + w, y + h), 12, bg, border, 2)
    _text(draw, (x + 14, y + 10), title, _font(18, True), PRIMARY)
    yy = y + 40
    for line in lines:
        _text(draw, (x + 14, yy), line, _font(14), MUTED)
        yy += 22


def _browser_chrome(draw, w, title='Biz-Flow'):
    _rounded_rect(draw, (20, 20, w - 20, 70), 10, PRIMARY)
    _text(draw, (40, 34), '● ● ●', _font(14), (180, 200, 220))
    _text(draw, (120, 34), title, _font(18, True), CARD)


def _sidebar(draw, h, active='Dashboard'):
    _rounded_rect(draw, (30, 80, 230, h - 30), 0, PRIMARY)
    items = [
        'Dashboard', 'ตั้งค่าบริษัท', 'ผังบัญชี', 'สต็อคสินค้า',
        'ลูกค้า/คู่ค้า', 'ใบเสนอราคา', 'ประวัติการขาย', 'เจ้าหนี้/ซื้อ',
        'รับ-จ่ายชำระ', 'ค่าจ้าง', 'งบการเงิน', 'Ecommerce', 'คู่มือ',
    ]
    y = 100
    _text(draw, (48, y), '📒 Biz-Flow', _font(16, True), CARD)
    y += 36
    _text(draw, (48, y), 'ค้นหาเมนู...', _font(12), (180, 200, 220))
    y += 30
    for item in items:
        fill = (255, 255, 255, 40)
        if item == active:
            _rounded_rect(draw, (42, y - 4, 218, y + 24), 8, (255, 255, 255, 45))
            _text(draw, (52, y), f'▶ {item}', _font(13, True), ACCENT)
        else:
            _text(draw, (52, y), item, _font(13), (220, 230, 240))
        y += 28


def _save(img: Image.Image, name: str) -> Path:
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    path = IMG_DIR / name
    img.save(path, 'PNG', optimize=True)
    return path


# ---------------------------------------------------------------------------
# Illustration set
# ---------------------------------------------------------------------------

def generate_images() -> dict[str, Path]:
    """สร้างรูปประกอบแบบ mock UI + แผนภาพขั้นตอน"""
    out: dict[str, Path] = {}
    W, H = 1100, 640

    # 1 Login / Tenant
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'เข้าสู่ระบบ — Biz-Flow')
    _rounded_rect(d, (340, 140, 760, 520), 16, CARD, (219, 228, 239), 2)
    _text(d, (380, 170), 'เข้าสู่ระบบ', _font(28, True), PRIMARY)
    _text(d, (380, 220), 'Username', _font(14), MUTED)
    _rounded_rect(d, (380, 245, 720, 285), 8, LIGHT, (200, 210, 220), 1)
    _text(d, (380, 305), 'Password', _font(14), MUTED)
    _rounded_rect(d, (380, 330, 720, 370), 8, LIGHT, (200, 210, 220), 1)
    _rounded_rect(d, (380, 410, 720, 460), 10, PRIMARY)
    _text(d, (510, 422), 'เข้าสู่ระบบ', _font(18, True), CARD)
    _text(d, (380, 480), 'หลังเข้าสู่ระบบ ข้อมูลจะกรองตาม Tenant ของคุณ', _font(13), MUTED)
    out['login'] = _save(img, '01_login.png')

    # 2 Sidebar scroll
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'เมนูด้านซ้ายเลื่อนได้อิสระ')
    _sidebar(d, H, 'ใบเสนอราคา')
    _rounded_rect(d, (250, 90, W - 40, H - 40), 12, CARD, (219, 228, 239), 1)
    _text(d, (280, 120), 'เนื้อหาหลักของหน้า', _font(22, True), PRIMARY)
    _text(d, (280, 170), 'เมนูซ้าย: sticky + scroll แยกจากหน้าหลัก', _font(16), MUTED)
    _text(d, (280, 210), '• เลื่อนเมนูขึ้นลงได้แม้หน้ายาว', _font(15), MUTED)
    _text(d, (280, 245), '• ค้นหาเมนู / ขยาย-ย่อกลุ่มเมนู', _font(15), MUTED)
    _text(d, (280, 280), '• เลือกปีงบประมาณและดูแพ็กเกจได้จากแถบซ้าย', _font(15), MUTED)
    _rounded_rect(d, (205, 200, 245, 360), 8, ACCENT)
    _text(d, (212, 250), '↕', _font(22, True), PRIMARY)
    out['sidebar'] = _save(img, '02_sidebar.png')

    # 3 Dashboard
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'Dashboard')
    _sidebar(d, H, 'Dashboard')
    cards = [
        (260, 100, 'เงินสด', '125,000'),
        (470, 100, 'รายได้', '890,000'),
        (680, 100, 'ลูกหนี้', '210,000'),
        (890, 100, 'เจ้าหนี้', '95,000'),
    ]
    for x, y, t, v in cards:
        _rounded_rect(d, (x, y, x + 180, y + 100), 12, CARD, (219, 228, 239), 1)
        _text(d, (x + 16, y + 18), t, _font(14), MUTED)
        _text(d, (x + 16, y + 48), v, _font(22, True), PRIMARY)
    _rounded_rect(d, (260, 230, 1040, 580), 12, CARD, (219, 228, 239), 1)
    _text(d, (280, 250), 'กราฟยอดขาย / กระแสเงินสด — เลือกช่วง YTD ได้', _font(16, True), PRIMARY)
    for i, lab in enumerate(['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.']):
        x0 = 300 + i * 110
        hbar = 80 + (i % 3) * 40
        _rounded_rect(d, (x0, 520 - hbar, x0 + 60, 520), 6, PRIMARY)
        _text(d, (x0 + 8, 530), lab, _font(12), MUTED)
    out['dashboard'] = _save(img, '03_dashboard.png')

    # 4 First setup checklist
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'ตั้งค่าก่อนใช้งาน')
    steps = [
        '1) ตั้งค่าบริษัท — ชื่อ เลขผู้เสียภาษี VAT SMTP',
        '2) สร้างปีงบประมาณ และเลือกเป็นงวดปัจจุบัน',
        '3) ตรวจ/นำเข้าผังบัญชีมาตรฐาน',
        '4) เพิ่มลูกค้า / คู่ค้า (บัญชีธนาคารครบ)',
        '5) เพิ่มสินค้า/บริการ และหน่วย',
        '6) (ถ้าใช้) Job Costing / Ecommerce',
    ]
    y = 110
    for s in steps:
        _rounded_rect(d, (80, y, W - 80, y + 60), 12, CARD, (219, 228, 239), 1)
        _text(d, (110, y + 16), s, _font(18), PRIMARY)
        _rounded_rect(d, (W - 150, y + 14, W - 110, y + 46), 8, GREEN)
        _text(d, (W - 140, y + 18), '✓', _font(18, True), CARD)
        y += 75
    out['setup'] = _save(img, '04_setup.png')

    # 5 Contacts
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'รายชื่อลูกค้า / คู่ค้า')
    _label_box(d, 60, 100, 480, 480, 'ฟอร์มลูกค้า/คู่ค้า', [
        'รหัส · ชื่อ · เลขผู้เสียภาษี',
        'ที่อยู่ · โทร · เครดิต (วัน)',
        'รหัสสาขา 00000 = สำนักงานใหญ่',
        'Email · Line ID',
        'ธนาคาร · ชื่อบัญชี · เลขบัญชี',
        'ประเภทบัญชี (ออมทรัพย์/กระแสรายวัน)',
    ], accent=True)
    _label_box(d, 560, 100, 480, 480, 'ใช้ที่ไหน', [
        'ใบเสนอราคา / ใบแจ้งหนี้',
        'ใบสั่งซื้อ / จ่ายชำระ',
        'ใบสำคัญจ่าย — แสดงบัญชีโอน',
        'หัก ณ ที่จ่าย / RD Prep',
        'Ecommerce checkout (ลูกค้า)',
    ])
    out['contacts'] = _save(img, '05_contacts.png')

    # 6 Quotation
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'ใบเสนอราคา')
    _sidebar(d, H, 'ใบเสนอราคา')
    _text(d, (260, 100), '📄 รายการใบเสนอราคา', _font(22, True), PRIMARY)
    _rounded_rect(d, (260, 145, 1040, 200), 8, PRIMARY)
    headers = ['เลขที่', 'วันที่', 'ลูกค้า', 'ยอดรวม', 'สถานะ', 'จัดการ']
    xs = [275, 380, 500, 720, 860, 980]
    for x, h in zip(xs, headers):
        _text(d, (x, 160), h, _font(14, True), CARD)
    rows = [
        ('QT-2608-001', '01/08/69', 'บ.เอ จำกัด', '10,700', 'ส่งแล้ว'),
        ('QT-2608-002', '03/08/69', 'คุณบี', '5,350', 'ร่าง'),
    ]
    y = 215
    for r in rows:
        _rounded_rect(d, (260, y, 1040, y + 55), 6, CARD, (230, 236, 242), 1)
        for x, val in zip(xs, r):
            _text(d, (x, y + 16), val, _font(14), PRIMARY)
        _rounded_rect(d, (980, y + 12, 1025, y + 42), 6, (230, 236, 242), 1)
        _text(d, (990, y + 16), '⋯', _font(16, True), PRIMARY)
        y += 65
    out['quotation_list'] = _save(img, '06_quotation_list.png')

    # 7 Quotation dropdown + duplicate
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'เมนู ⋯ ใบเสนอราคา — สร้างใหม่จากใบนี้')
    _rounded_rect(d, (120, 110, 520, 560), 12, CARD, (219, 228, 239), 2)
    _text(d, (150, 130), 'เมนูจัดการ (⋯)', _font(20, True), PRIMARY)
    menu = [
        '✏️ แก้ไข',
        '────────────',
        '🔍 Print Preview',
        '⬇️ Download PDF',
        '────────────',
        '📋 สร้างใหม่จากใบนี้',
        '💰 Convert to Invoice',
        '────────────',
        '📨 ส่งแล้ว / ✅ ยอมรับ',
        '🗑️ ลบ',
    ]
    y = 180
    for m in menu:
        color = GREEN if 'สร้างใหม่' in m else PRIMARY
        _text(d, (160, y), m, _font(16, 'สร้างใหม่' in m), color)
        y += 32
    _label_box(d, 560, 110, 480, 420, 'ขั้นตอนสร้างใหม่จากใบนี้', [
        '1. กด ⋯ ที่แถวใบเสนอราคา',
        '2. เลือก “สร้างใหม่จากใบนี้”',
        '3. ฟอร์มเปิดพร้อมดึงข้อมูลเดิม',
        '4. ยังไม่บันทึกในฐานข้อมูล',
        '5. ตรวจ/แก้รายการตามต้องการ',
        '6. กดบันทึก → ได้เลข QT ใหม่',
        '',
        'เหมาะกับงานซ้ำรูปแบบเดิม',
        'โดยไม่ต้องคีย์ใหม่ทั้งใบ',
    ], accent=True)
    out['quot_duplicate'] = _save(img, '07_quot_duplicate.png')

    # 8 Sales invoice
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'ใบขาย / ใบแจ้งหนี้')
    fields = [
        (60, 100, 'ลูกค้า', 'บ.เอ จำกัด'),
        (400, 100, 'ชื่องาน/โครงการ', 'ติดตั้งระบบบัญชี'),
        (740, 100, 'พนักงานขาย', 'สมชาย'),
        (60, 200, 'เอกสารอ้างอิง', 'QT-2608-001'),
        (400, 200, 'VAT', 'Exclusive 7%'),
        (740, 200, 'พิมพ์ลายเซ็น/ตรา', '✓ / ✓'),
    ]
    for x, y, lab, val in fields:
        _text(d, (x, y), lab, _font(13), MUTED)
        _rounded_rect(d, (x, y + 24, x + 300, y + 64), 8, CARD, (219, 228, 239), 1)
        _text(d, (x + 12, y + 34), val, _font(15), PRIMARY)
    _rounded_rect(d, (60, 300, W - 60, 560), 12, CARD, (219, 228, 239), 1)
    _text(d, (80, 320), 'รายการ: เลือกสินค้า หรือ -- ไม่ผูกสินค้า -- แล้วพิมพ์รายละเอียด', _font(15, True), PRIMARY)
    _text(d, (80, 370), 'รายละเอียดงานติดตั้ง · จำนวน 1 · หน่วย งาน · ราคา 10,000', _font(14), MUTED)
    _text(d, (80, 410), 'ก่อน VAT 10,000 · VAT 700 · รวม 10,700', _font(16, True), PRIMARY)
    _text(d, (80, 470), 'แปลงจากใบเสนอราคาได้ หรือสร้างใหม่จากประวัติการขาย', _font(14), MUTED)
    out['sales'] = _save(img, '08_sales.png')

    # 9 Purchase list
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'เจ้าหนี้ / ซื้อสินค้า')
    _text(d, (60, 100), '🏪 เจ้าหนี้ / ซื้อสินค้า', _font(22, True), PRIMARY)
    _rounded_rect(d, (60, 150, W - 60, 210), 8, PRIMARY)
    for i, h in enumerate(['เลขที่', 'ประเภท', 'ผู้จำหน่าย', 'รวม', 'สถานะ', 'เอกสาร', 'จัดการ']):
        _text(d, (80 + i * 145, 168), h, _font(13, True), CARD)
    _rounded_rect(d, (60, 230, W - 60, 300), 6, CARD, (230, 236, 242), 1)
    vals = ['PO-2608-015', 'ใบสั่งซื้อ', 'บ.ซัพพลาย', '21,400', 'ค้างชำระ', 'ใบหัก..', '⋯']
    for i, v in enumerate(vals):
        _text(d, (80 + i * 145, 252), v, _font(13), PRIMARY)
    _label_box(d, 60, 340, W - 120, 240, 'เมนู ⋯ ในรายการซื้อ', [
        'แก้ไข · พิมพ์ · พิมพ์ใบสำคัญจ่าย · สร้างใหม่จากใบนี้',
        'ชำระเงิน · รับสินค้า/ใบกำกับ · ลงบัญชี',
        'ยกเลิกเอกสาร (เก็บประวัติ + reverse) · ลบ',
    ], accent=True)
    out['purchase_list'] = _save(img, '09_purchase_list.png')

    # 10 Purchase flows
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'งานซื้อ — เงินสด vs เครดิต')
    _label_box(d, 50, 100, 480, 480, 'เงินสด / โอน', [
        '1. สร้างใบสั่งซื้อ',
        '2. เลือกชำระเงินสดหรือโอน',
        '3. บันทึก → สถานะชำระแล้ว',
        '4. ลงบัญชีทันที (ถ้าบัญชีครบ)',
        '5. รับสินค้าเข้าคลังอัตโนมัติ',
        '   (กรณีสินค้าคงคลัง)',
        '',
        'มี VAT: อาจต้องเลือกบัญชี',
        'ใน modal ก่อนลง Journal',
    ], accent=True)
    _label_box(d, 560, 100, 480, 480, 'เครดิต (เจ้าหนี้)', [
        '1. สร้างใบสั่งซื้อแบบเครดิต',
        '2. สถานะ = ค้างชำระ',
        '3. ยังไม่มี Journal ตอนสร้าง',
        '4. รับสินค้า + ใบกำกับผู้ขาย',
        '5. ลงบัญชีเจ้าหนี้ตอนรับของ',
        '6. กด ⋯ → ชำระเงินเมื่อจ่ายจริง',
        '7. พิมพ์ใบสำคัญจ่ายได้',
    ])
    out['purchase_flow'] = _save(img, '10_purchase_flow.png')

    # 11 Receive stock
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'รับสินค้า / ใบกำกับ')
    _text(d, (80, 110), '📦 รับสินค้าเข้าคลัง', _font(24, True), PRIMARY)
    _text(d, (80, 160), 'เลขที่ PO-2608-015 · คลัง: MAIN', _font(16), MUTED)
    _rounded_rect(d, (80, 210, W - 80, 320), 10, CARD, (219, 228, 239), 1)
    _text(d, (100, 230), 'เลขที่ใบกำกับผู้ขาย', _font(14), MUTED)
    _rounded_rect(d, (100, 255, 420, 295), 8, LIGHT, (200, 210, 220), 1)
    _text(d, (450, 230), 'วันที่ใบกำกับ', _font(14), MUTED)
    _rounded_rect(d, (450, 255, 700, 295), 8, LIGHT, (200, 210, 220), 1)
    _rounded_rect(d, (80, 350, W - 80, 520), 10, CARD, (219, 228, 239), 1)
    _text(d, (100, 370), 'รายการรับเข้า: สินค้า A x 10 · Lot (ถ้ามี) · คลังรับ', _font(15), PRIMARY)
    _text(d, (100, 420), 'หลังรับสำเร็จ: สต็อกเพิ่ม · สามารถลงบัญชีเครดิตได้', _font(15), MUTED)
    _rounded_rect(d, (100, 470, 320, 510), 8, GREEN)
    _text(d, (140, 480), 'ยืนยันรับสินค้า', _font(15, True), CARD)
    out['receive'] = _save(img, '11_receive.png')

    # 12 Payment voucher
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'ชำระเงิน & ใบสำคัญจ่าย')
    _label_box(d, 50, 100, 500, 480, 'ชำระจากรายการซื้อ', [
        '1. ⋯ → ชำระเงิน',
        '2. ตรวจยอดสุทธิ / หัก ณ ที่จ่าย',
        '3. เลือกบัญชีเงินสดหรือธนาคาร',
        '4. Preview เดบิต–เครดิต',
        '5. บันทึก → สถานะชำระแล้ว',
        '6. พิมพ์ใบสำคัญจ่าย (ครึ่ง A4)',
    ], accent=True)
    _rounded_rect(d, (580, 120, 1040, 560), 12, CARD, PRIMARY, 3)
    _text(d, (620, 150), 'ใบสำคัญจ่ายเงิน', _font(20, True), PRIMARY)
    _text(d, (620, 200), 'จ่ายให้: บ.ซัพพลาย จำกัด', _font(14), MUTED)
    _text(d, (620, 240), 'จำนวน: 21,400.00 บาท', _font(16, True), PRIMARY)
    _text(d, (620, 290), 'วิธีชำระ: เงินโอน', _font(14), MUTED)
    _text(d, (620, 330), 'ธนาคารกสิกร · xxx-x-xxxxx-x', _font(14), MUTED)
    _text(d, (620, 390), 'ลายเซ็นผู้จ่าย / ผู้รับ', _font(13), MUTED)
    _text(d, (620, 450), '(รูปแบบครึ่ง A4)', _font(13), ACCENT)
    out['payment'] = _save(img, '12_payment.png')

    # 13 Inventory
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'สต็อคสินค้า')
    _text(d, (60, 100), 'สต็อคสินค้า', _font(22, True), PRIMARY)
    _rounded_rect(d, (60, 150, 200, 200), 8, PRIMARY)
    _text(d, (85, 162), '☐ เลือก', _font(14, True), CARD)
    _rounded_rect(d, (220, 150, 500, 200), 8, ACCENT)
    _text(d, (250, 162), 'ดูความเคลื่อนไหวที่เลือก', _font(14, True), PRIMARY)
    _rounded_rect(d, (60, 230, W - 60, 560), 12, CARD, (219, 228, 239), 1)
    _text(d, (90, 260), 'Modal ความเคลื่อนไหว', _font(18, True), PRIMARY)
    _text(d, (90, 310), 'กรอง: รายเดือน  หรือ  ช่วงวันที่ จาก–ถึง', _font(15), MUTED)
    _text(d, (90, 360), 'แสดงรับเข้า / จ่ายออก / ปรับปรุง', _font(15), MUTED)
    _text(d, (90, 410), 'ส่งออก Excel ตามเงื่อนไขที่กรอง', _font(15), MUTED)
    _text(d, (90, 470), 'สินค้าต่ำกว่า minimum จะเตือนบนรายการ', _font(15), RED)
    out['stock'] = _save(img, '13_stock.png')

    # 14 Payroll
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'ค่าจ้าง / เงินเดือน')
    steps = [
        ('พนักงาน', 'ข้อมูลส่วนตัว เงินเดือน ธนาคาร ค่าลดหย่อน'),
        ('ประกันสังคม', 'ติ๊กหัก / ยกเลิกติ๊กสำหรับผู้บริหาร'),
        ('งวด Payroll', 'สร้างงวดตามเดือน–ปี'),
        ('คำนวณ', 'เงินเดือน · ภาษีหัก ณ ที่จ่าย · สปส.'),
        ('จ่าย & สลิป', 'บันทึกจ่าย · พิมพ์สลิป · นำส่งภาษี'),
    ]
    y = 110
    for title, desc in steps:
        _rounded_rect(d, (80, y, W - 80, y + 80), 12, CARD, (219, 228, 239), 1)
        _text(d, (110, y + 18), title, _font(18, True), PRIMARY)
        _text(d, (110, y + 48), desc, _font(14), MUTED)
        y += 95
    out['payroll'] = _save(img, '14_payroll.png')

    # 15 Ecommerce
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'Ecommerce / E-Shop')
    flow = ['ตั้งค่า', 'สินค้า', 'ตะกร้า', 'PromptPay', 'สลิป', 'อนุมัติ', 'ใบขาย']
    x = 60
    for i, name in enumerate(flow):
        _rounded_rect(d, (x, 160, x + 120, 240), 12, PRIMARY if i % 2 == 0 else ACCENT)
        color = CARD if i % 2 == 0 else PRIMARY
        _text(d, (x + 20, 188), name, _font(14, True), color)
        if i < len(flow) - 1:
            _text(d, (x + 125, 185), '→', _font(22, True), PRIMARY)
        x += 145
    _label_box(d, 60, 300, W - 120, 280, 'ขั้นตอนลูกค้า → Admin', [
        'ลูกค้า: เปิด Ecommerce Home → เลือกสินค้า → Checkout กรอกที่อยู่',
        'สแกน PromptPay → อัปโหลดสลิป → รออนุมัติ (มีอีเมลยืนยัน)',
        'Admin: รายงานขาย Ecommerce / ลิงก์ในอีเมล → ตรวจสลิป → อนุมัติเป็นใบขาย',
        'ต้องเปิดฟีเจอร์ ecommerce ในแพ็กเกจ + ตั้ง SMTP ของบริษัท',
    ], accent=True)
    out['ecommerce'] = _save(img, '15_ecommerce.png')

    # 16 Reports / RD Prep
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'รายงาน · ภาษี · RD Prep')
    boxes = [
        (60, 110, 'ภาพรวมวิเคราะห์', 'KPI · ลิงก์รายงาน'),
        (400, 110, 'อายุลูกหนี้/เจ้าหนี้', 'Aging buckets'),
        (740, 110, 'งบการเงิน', 'Trial · P&L · BS · CF'),
        (60, 300, 'ภ.พ.30 / VAT', 'ดาวน์โหลด RD Prep'),
        (400, 300, 'ภ.ง.ด. 1–54', 'WHT ตามแบบ'),
        (740, 300, 'Audit / Log', 'ตรวจสอบย้อนหลัง'),
    ]
    for x, y, t, s in boxes:
        _rounded_rect(d, (x, y, x + 290, y + 140), 12, CARD, (219, 228, 239), 2)
        _text(d, (x + 20, y + 30), t, _font(16, True), PRIMARY)
        _text(d, (x + 20, y + 70), s, _font(14), MUTED)
    out['reports'] = _save(img, '16_reports.png')

    # 17 Job costing
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'Job Costing — ต้นทุนการผลิต')
    _label_box(d, 50, 100, 480, 480, 'ขั้นตอน', [
        '1. สร้างใบสั่งงาน (Job)',
        '2. บันทึกวัตถุดิบ / ค่าแรง',
        '3. ตั้งค่าโสหุ้ย และจัดสรร',
        '4. ปิดงาน · ดูรายงานต้นทุน',
        '',
        'ค่าเริ่มต้น: ไม่ post เข้า GL',
        'เปิดเชื่อมโยงบัญชีเมื่อพร้อม',
    ], accent=True)
    _label_box(d, 560, 100, 480, 480, 'ประเภทต้นทุน', [
        'วัตถุดิบทางตรง (DM)',
        'ค่าแรงทางตรง (DL)',
        'ค่าโสหุ้ยการผลิต (OH)',
        '',
        'รายงาน: ต้นทุนต่องาน',
        'เปรียบเทียบงบ vs จริง',
    ])
    out['job'] = _save(img, '17_job_costing.png')

    # 18 Manual TOC scroll
    img = Image.new('RGB', (W, H), LIGHT)
    d = ImageDraw.Draw(img)
    _browser_chrome(d, W, 'คู่มือ HTML — สารบัญเลื่อนอิสระ')
    _rounded_rect(d, (60, 100, 320, 560), 12, CARD, PRIMARY, 2)
    _text(d, (90, 120), 'สารบัญ ↕', _font(18, True), PRIMARY)
    for i, t in enumerate(['1 ภาพรวม', '2 ติดตั้ง', '6 งานประจำ', 'งานขาย', 'งานซื้อ',
                          'Ecommerce', 'Job Costing', 'รายงาน', 'ผังบัญชี']):
        _text(d, (90, 170 + i * 35), t, _font(14), MUTED if i else PRIMARY)
    _rounded_rect(d, (360, 100, W - 60, 560), 12, CARD, (219, 228, 239), 1)
    _text(d, (400, 140), 'เนื้อหาคู่มือ', _font(22, True), PRIMARY)
    _text(d, (400, 200), 'สารบัญด้านซ้ายเลื่อนแยกจากเนื้อหา', _font(16), MUTED)
    _text(d, (400, 250), 'มีทั้งฉบับ HTML และฉบับ Word ละเอียด', _font(16), MUTED)
    out['manual_nav'] = _save(img, '18_manual_nav.png')

    # Cover banner
    img = Image.new('RGB', (1200, 420), PRIMARY)
    d = ImageDraw.Draw(img)
    _text(d, (60, 80), 'Biz-Flow', _font(48, True), ACCENT)
    _text(d, (60, 160), 'คู่มือการใช้งานฉบับละเอียด', _font(36, True), CARD)
    _text(d, (60, 230), 'ทุกขั้นตอน · ไม่จำกัดหน้า · มีรูปประกอบ', _font(22), (200, 220, 240))
    _text(d, (60, 300), 'อัปเดต 6 สิงหาคม 2026 · Django Multi-Tenant · ภาษีไทย', _font(16), (180, 200, 220))
    out['cover'] = _save(img, '00_cover.png')

    return out


# ---------------------------------------------------------------------------
# HTML → text helpers
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    text = unescape(text or '')
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _cell_text(cell: Tag) -> str:
    return _clean(cell.get_text(' ', strip=True))


# ---------------------------------------------------------------------------
# Word helpers
# ---------------------------------------------------------------------------

def _set_run_font(run, size=11, bold=False, color=None, name='Tahoma', italic=False):
    run.font.name = name
    run._element.rPr.rFonts.set(qn('w:eastAsia'), name)
    run.font.size = Pt(size)
    run.bold = bold
    run.italic = italic
    if color:
        run.font.color.rgb = RGBColor(*color)


def _add_heading(doc: Document, text: str, level: int = 1):
    p = doc.add_heading(text, level=level)
    for run in p.runs:
        _set_run_font(run, size={1: 18, 2: 14, 3: 12}.get(level, 11), bold=True, color=PRIMARY)
    return p


def _add_para(doc: Document, text: str, *, bold=False, size=11, space_after=6, italic=False):
    p = doc.add_paragraph()
    run = p.add_run(text)
    _set_run_font(run, size=size, bold=bold, color=PRIMARY if bold else None, italic=italic)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.space_before = Pt(0)
    return p


def _add_bullet(doc: Document, text: str, level: int = 0):
    style = 'List Bullet' if level == 0 else 'List Bullet 2'
    try:
        p = doc.add_paragraph(style=style)
    except KeyError:
        p = doc.add_paragraph()
        p.add_run('• ')
    run = p.add_run(text)
    _set_run_font(run, size=11)
    return p


def _add_number(doc: Document, text: str):
    try:
        p = doc.add_paragraph(style='List Number')
    except KeyError:
        p = doc.add_paragraph()
    run = p.add_run(text)
    _set_run_font(run, size=11)
    return p


def _add_notice(doc: Document, text: str):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.3)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run('💡 ' + text)
    _set_run_font(run, size=10, color=(146, 64, 14))
    # light background via shading
    shd = OxmlElement('w:shd')
    shd.set(qn('w:fill'), 'FFF8E6')
    shd.set(qn('w:val'), 'clear')
    p.paragraph_format.element.get_or_add_pPr().append(shd)
    return p


def _add_image(doc: Document, path: Path | None, caption: str, width_inches: float = 6.2):
    if not path or not Path(path).exists():
        return
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run()
    run.add_picture(str(path), width=Inches(width_inches))
    cap = doc.add_paragraph()
    cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = cap.add_run(caption)
    _set_run_font(r, size=9, italic=True, color=MUTED)
    cap.paragraph_format.space_after = Pt(12)


def _add_toc(doc: Document):
    _add_heading(doc, 'สารบัญ (อัปเดตใน Word: คลิกขวา → Update Field)', 1)
    _add_para(
        doc,
        'เอกสารนี้ไม่มีจำกัดจำนวนหน้า — เปิด Outline / Navigation Pane เพื่อกระโดดไปยังหัวข้อ',
        italic=True,
        size=10,
    )
    paragraph = doc.add_paragraph()
    run = paragraph.add_run()
    fld_char_begin = OxmlElement('w:fldChar')
    fld_char_begin.set(qn('w:fldCharType'), 'begin')
    instr = OxmlElement('w:instrText')
    instr.set(qn('xml:space'), 'preserve')
    instr.text = r'TOC \o "1-3" \h \z \u'
    fld_char_separate = OxmlElement('w:fldChar')
    fld_char_separate.set(qn('w:fldCharType'), 'separate')
    fld_char_end = OxmlElement('w:fldChar')
    fld_char_end.set(qn('w:fldCharType'), 'end')
    run._r.append(fld_char_begin)
    run._r.append(instr)
    run._r.append(fld_char_separate)
    run2 = paragraph.add_run('← คลิกขวาที่นี่แล้วเลือก Update Field เพื่อสร้างสารบัญ')
    _set_run_font(run2, size=10, color=MUTED)
    run._r.append(fld_char_end)
    doc.add_page_break()


def _add_table_from_html(doc: Document, table: Tag):
    rows = table.find_all('tr')
    if not rows:
        return
    cols = max(len(r.find_all(['th', 'td'])) for r in rows)
    if cols == 0:
        return
    wt = doc.add_table(rows=len(rows), cols=cols)
    wt.style = 'Table Grid'
    for i, tr in enumerate(rows):
        cells = tr.find_all(['th', 'td'])
        for j in range(cols):
            text = _cell_text(cells[j]) if j < len(cells) else ''
            cell = wt.rows[i].cells[j]
            cell.text = ''
            p = cell.paragraphs[0]
            run = p.add_run(text)
            is_header = i == 0 or cells[j].name == 'th' if j < len(cells) else False
            _set_run_font(run, size=9, bold=is_header, color=(255, 255, 255) if is_header and i == 0 else None)
            if i == 0:
                shading = OxmlElement('w:shd')
                shading.set(qn('w:fill'), '17385D')
                shading.set(qn('w:val'), 'clear')
                cell._tc.get_or_add_tcPr().append(shading)
                for r in p.runs:
                    r.font.color.rgb = RGBColor(255, 255, 255)
    doc.add_paragraph()


# ---------------------------------------------------------------------------
# Extra detailed step packs (beyond HTML)
# ---------------------------------------------------------------------------

EXTRA_DETAILS: list[tuple[str, list[tuple[str, list[str]]]]] = [
    ('ภาคผนวก A — เช็คลิสต์เริ่มต้นวันแรก (ละเอียด)', [
        ('A.1 เตรียมข้อมูลบริษัท', [
            'รวบรวมชื่อจดทะเบียน ที่อยู่ เลขผู้เสียภาษี เบอร์โทร อีเมล',
            'เตรียมอัตรา VAT ที่ใช้จริง และอัตราประกันสังคมของกิจการ',
            'เตรียมโลโก้ / ลายเซ็น / ตราประทับ (ไฟล์รูป) หากจะพิมพ์บนเอกสาร',
            'ถ้าใช้ E-Shop: เตรียมเบอร์ PromptPay และ SMTP (Gmail App Password ฯลฯ)',
        ]),
        ('A.2 สร้างผู้ใช้และสิทธิ์', [
            'สร้างผู้ใช้ในระบบและผูก Tenant',
            'กำหนดสิทธิ์เมนูตามบทบาท (บัญชี / ขาย / ซื้อ / ดูอย่างเดียว)',
            'ทดสอบเข้าสู่ระบบด้วยผู้ใช้จริงก่อนอบรมทีม',
        ]),
        ('A.3 ปีงบประมาณและผังบัญชี', [
            'สร้างปีงบประมาณให้ตรงรอบบัญชีบริษัท',
            'นำเข้าผังบัญชีมาตรฐานหรือปรับรหัสให้ตรงนโยบายบัญชี',
            'ตรวจบัญชีคุม vs บัญชีลงรายการได้',
        ]),
    ]),
    ('ภาคผนวก B — งานขายทีละคลิก', [
        ('B.1 สร้างลูกค้า', [
            'เมนูรายชื่อลูกค้า/คู่ค้า → เพิ่มลูกค้า',
            'กรอกรหัส ชื่อ เลขผู้เสียภาษี ที่อยู่',
            'กรอกรหัสสาขา (00000 = สำนักงานใหญ่)',
            'บันทึกแล้วตรวจว่ารายชื่อขึ้นใน dropdown ของใบเสนอราคา',
        ]),
        ('B.2 สร้างใบเสนอราคา', [
            'เมนูใบเสนอราคา → สร้างใบเสนอราคา',
            'เลือกลูกค้า วันที่ วันใช้ได้ถึง',
            'เพิ่มบรรทัด: เลือกสินค้า หรือ -- ไม่ผูกสต็อค -- แล้วพิมพ์รายละเอียด',
            'ตั้งส่วนลด / VAT inclusive หรือ exclusive',
            'บันทึก → กด ⋯ → Print Preview หรือ Download PDF',
            'เมื่อลูกค้าตอบรับ: ⋯ → ยอมรับ → Convert to Invoice',
        ]),
        ('B.3 สร้างใบใหม่จากใบเดิม', [
            'ที่รายการใบเสนอราคา กด ⋯ → สร้างใหม่จากใบนี้',
            'ตรวจแถบแจ้งว่ากำลังสร้างจากเลขที่ต้นทาง',
            'แก้ราคา/รายการถ้าต้องการ แล้วบันทึกเพื่อได้เลขใหม่',
        ]),
        ('B.4 ออกใบขายและรับชำระ', [
            'ตรวจชื่องาน/โครงการ พนักงานขาย เอกสารอ้างอิง',
            'ติ๊กพิมพ์ลายเซ็น/ตราประทับตามต้องการ',
            'พิมพ์ใบกำกับ / ใบส่งของ / ใบวางบิล',
            'รับชำระที่เมนูรับ-จ่ายชำระ แล้วพิมพ์ใบเสร็จ',
            'แก้ใบกำกับหรือใบเสร็จแยกกันได้จากประวัติการขาย → แก้ไข',
        ]),
    ]),
    ('ภาคผนวก C — งานซื้อทีละคลิก', [
        ('C.1 สร้างผู้จำหน่าย', [
            'เพิ่มคู่ค้าประเภทผู้จำหน่าย พร้อมบัญชีธนาคารผู้รับเงินให้ครบ',
            'ข้อมูลธนาคารจะไปแสดงบนใบสำคัญจ่ายเมื่อโอน',
        ]),
        ('C.2 สร้างใบสั่งซื้อ', [
            'เมนูรายการสั่งซื้อ หรือเจ้าหนี้/ซื้อ → สั่งซื้อ',
            'เลือกประเภทเอกสาร: ใบสั่งซื้อ หรือใบสั่งจ้าง',
            'เลือกผู้จำหน่าย คลัง รายการสินค้า/บริการ',
            'เลือกว่าเงินสด/โอน หรือเครดิต',
            'บันทึกแล้วติดตามที่รายการซื้อ',
        ]),
        ('C.3 ใช้เมนู ⋯', [
            'แก้ไข: แก้หัวเอกสาร/รายการ (ถ้าสถานะยังอนุญาต)',
            'พิมพ์: เลือกแนบไฟล์ / ใบหัก ณ ที่จ่าย',
            'สร้างใหม่จากใบนี้: เปิดฟอร์มเติมข้อมูล ยังไม่บันทึก',
            'รับสินค้า/ใบกำกับ: กรอกเลขกำกับผู้ขายแล้วรับเข้าคลัง',
            'ชำระเงิน: เมื่อค้างชำระและถึงกำหนดจ่าย',
            'ยกเลิก: เก็บประวัติ + reverse — ลบ: ลบถาวร',
        ]),
    ]),
]


SECTION_IMAGES = {
    'overview': [('cover', 'รูปปกคู่มือ Biz-Flow'), ('dashboard', 'ภาพที่ 1: Dashboard และ KPI')],
    'setup': [('setup', 'ภาพที่ 2: ลำดับตั้งค่าก่อนใช้งาน')],
    'login-tenant': [('login', 'ภาพที่ 3: หน้าเข้าสู่ระบบ / Tenant')],
    'first-setup': [('setup', 'ภาพที่ 4: เช็คลิสต์ตั้งค่า'), ('contacts', 'ภาพที่ 5: ข้อมูลลูกค้า/คู่ค้า')],
    'main-modules': [('sidebar', 'ภาพที่ 6: เมนูด้านซ้ายของระบบ')],
    'workflows': [('quotation_list', 'ภาพที่ 7: รายการใบเสนอราคา')],
    'workflow-sales': [('quot_duplicate', 'ภาพที่ 8: สร้างใหม่จากใบเสนอราคา'), ('sales', 'ภาพที่ 9: ใบขาย')],
    'workflow-purchase': [('purchase_flow', 'ภาพที่ 10: เงินสด vs เครดิต'), ('purchase_list', 'ภาพที่ 11: รายการซื้อ')],
    'purchase-flow-credit': [('receive', 'ภาพที่ 12: รับสินค้า / ใบกำกับ')],
    'purchase-flow-compare': [('purchase_list', 'ภาพที่ 13: เมนูจัดการรายการซื้อ')],
    'workflow-stock': [('stock', 'ภาพที่ 14: สต็อคและความเคลื่อนไหว')],
    'workflow-payroll': [('payroll', 'ภาพที่ 15: ขั้นตอนเงินเดือน')],
    'new-features-pay-wht': [('payment', 'ภาพที่ 16: ชำระเงินและใบสำคัญจ่าย')],
    'new-features-doc-actions': [('quot_duplicate', 'ภาพที่ 17: สร้างใหม่จากใบเดิม'), ('purchase_list', 'ภาพที่ 18: Dropdown จัดการ')],
    'ecommerce': [('ecommerce', 'ภาพที่ 19: ขั้นตอน Ecommerce')],
    'job-costing': [('job', 'ภาพที่ 20: Job Costing')],
    'reports': [('reports', 'ภาพที่ 21: รายงานและ RD Prep')],
    'rd-prep': [('reports', 'ภาพที่ 22: ส่งออกภาษี RD Prep')],
}


# ---------------------------------------------------------------------------
# Convert one HTML section node tree into Word
# ---------------------------------------------------------------------------

def _render_element(doc: Document, el: Tag, images: dict[str, Path], section_id: str | None = None):
    if not isinstance(el, Tag):
        return

    name = el.name.lower()
    if name in ('script', 'style', 'nav'):
        return

    if name in ('h2', 'h3', 'h4'):
        level = {'h2': 1, 'h3': 2, 'h4': 3}[name]
        text = _clean(el.get_text(' ', strip=True))
        if text:
            _add_heading(doc, text, level)
            # insert images keyed by element id or section
            eid = el.get('id') or section_id
            if eid and eid in SECTION_IMAGES:
                for key, caption in SECTION_IMAGES[eid]:
                    _add_image(doc, images.get(key), caption)
        return

    if name == 'p':
        text = _clean(el.get_text(' ', strip=True))
        if text:
            _add_para(doc, text)
        return

    if name == 'div' and 'notice' in (el.get('class') or []):
        text = _clean(el.get_text(' ', strip=True))
        if text:
            _add_notice(doc, text)
        return

    if name in ('ul', 'ol'):
        ordered = name == 'ol'
        for li in el.find_all('li', recursive=False):
            # nested lists handled lightly
            parts = []
            for child in li.children:
                if isinstance(child, NavigableString):
                    t = _clean(str(child))
                    if t:
                        parts.append(t)
                elif isinstance(child, Tag) and child.name in ('ul', 'ol'):
                    continue
                elif isinstance(child, Tag):
                    t = _clean(child.get_text(' ', strip=True))
                    if t:
                        parts.append(t)
            text = _clean(' '.join(parts))
            if text:
                if ordered:
                    _add_number(doc, text)
                else:
                    _add_bullet(doc, text)
            for nested in li.find_all(['ul', 'ol'], recursive=False):
                for nli in nested.find_all('li', recursive=False):
                    nt = _clean(nli.get_text(' ', strip=True))
                    if nt:
                        _add_bullet(doc, nt, level=1)
        return

    if name == 'table':
        _add_table_from_html(doc, el)
        return

    if name == 'pre':
        text = el.get_text('\n', strip=False).strip('\n')
        if text:
            p = doc.add_paragraph()
            run = p.add_run(text)
            _set_run_font(run, size=9, name='Consolas')
            shd = OxmlElement('w:shd')
            shd.set(qn('w:fill'), '0F172A')
            shd.set(qn('w:val'), 'clear')
            p.paragraph_format.element.get_or_add_pPr().append(shd)
            for r in p.runs:
                r.font.color.rgb = RGBColor(226, 232, 240)
        return

    if name in ('section', 'div', 'main', 'article'):
        sid = el.get('id') or section_id
        # Insert section illustrations once (before children). Heading-id images still apply.
        if name == 'section' and sid and sid in SECTION_IMAGES:
            for key, caption in SECTION_IMAGES[sid]:
                _add_image(doc, images.get(key), caption)
        for child in el.children:
            if isinstance(child, Tag):
                _render_element(doc, child, images, sid)
        return

    # fallback: descend
    for child in el.children:
        if isinstance(child, Tag):
            _render_element(doc, child, images, section_id)


def _add_extras(doc: Document, images: dict[str, Path]):
    doc.add_page_break()
    _add_heading(doc, 'ภาคผนวก — ขั้นตอนละเอียดเพิ่มเติม', 1)
    _add_para(
        doc,
        'ส่วนนี้ขยายจากคู่มือหลักเป็นเช็คลิสต์ทีละคลิก สำหรับอบรมพนักงานหรือทำงานจริงวันต่อวัน',
    )
    _add_image(doc, images.get('manual_nav'), 'ภาพ: คู่มือ HTML มีสารบัญเลื่อนอิสระ และมีฉบับ Word นี้คู่กัน')

    for title, blocks in EXTRA_DETAILS:
        _add_heading(doc, title, 1)
        for subtitle, steps in blocks:
            _add_heading(doc, subtitle, 2)
            for i, step in enumerate(steps, 1):
                _add_number(doc, step)
            _add_para(doc, f'ผลลัพธ์ที่คาดหวัง: ทำครบ {len(steps)} ขั้นตอนของ “{subtitle}” แล้วตรวจบนหน้าจอว่าข้อมูลถูกต้องก่อนไปขั้นถัดไป', italic=True, size=10)

    _add_heading(doc, 'ภาคผนวก D — จุดตรวจสอบก่อนปิดเดือน', 1)
    checks = [
        'งบทดลองเดบิต = เครดิต',
        'อายุลูกหนี้ / เจ้าหนี้ ไม่มีรายการผิดปกติ',
        'สต็อคตรงกับการรับ–จ่าย',
        'VAT / หัก ณ ที่จ่าย พร้อมไฟล์ RD Prep',
        'Audit Trail ไม่มีช่องว่างของเอกสารสำคัญ',
        'Dashboard YTD สอดคล้องงบการเงิน',
    ]
    for c in checks:
        _add_bullet(doc, c)


def build_docx(images: dict[str, Path]) -> Path:
    soup = BeautifulSoup(HTML_PATH.read_text(encoding='utf-8'), 'lxml')
    main = soup.find('main')
    if main is None:
        raise SystemExit('ไม่พบ <main> ใน manual_accounting.html')

    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.left_margin = Cm(2.0)
    section.right_margin = Cm(2.0)
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.8)

    # Cover
    _add_image(doc, images.get('cover'), '', width_inches=6.5)
    _add_heading(doc, 'คู่มือการใช้งาน Biz-Flow (ฉบับละเอียด)', 1)
    _add_para(doc, 'ครอบคลุมทุกขั้นตอนการเริ่มต้น งานขาย งานซื้อ สต็อค เงินเดือน Ecommerce Job Costing รายงานภาษี RD Prep และผังบัญชีมาตรฐาน — มีรูปประกอบในแต่ละหมวด')
    _add_para(doc, 'อัปเดต: 6 สิงหาคม 2026 · ภาษาไทย · ไม่จำกัดจำนวนหน้า', bold=True)
    _add_para(doc, 'แหล่งอ้างอิงหลัก: manual_accounting.html (คู่มือออนไลน์ในระบบ) + ภาคผนวกขั้นตอนทีละคลิกในเอกสารนี้')
    _add_notice(doc, 'แนะนำ: เปิด Navigation Pane ใน Microsoft Word เพื่อเลื่อนหัวข้อ และคลิก Update Field ที่สารบัญหลังเปิดไฟล์ครั้งแรก')
    doc.add_page_break()

    _add_toc(doc)

    # How to use this document
    _add_heading(doc, 'วิธีใช้คู่มือฉบับนี้', 1)
    for s in [
        'อ่านหมวด 1–5 เพื่อเข้าใจภาพรวมและตั้งค่าระบบ',
        'ใช้หมวด 6 เป็นคู่มืองานประจำวัน (ขาย ซื้อ สต็อค เงินเดือน ปิดงวด ภาษี)',
        'ดูหมวดฟีเจอร์ใหม่เมื่อต้องการรายละเอียดปุ่ม ⋯ / สร้างใหม่จากใบนี้ / ใบสำคัญจ่าย',
        'ใช้ภาคผนวก A–D เป็นเช็คลิสต์อบรมหรือทำงานจริงทีละคลิก',
        'รูปประกอบเป็นภาพจำลองหน้าจอเพื่ออธิบายตำแหน่งปุ่มและลำดับงาน — UI จริงอาจต่างเล็กน้อยตามธีม/สิทธิ์',
    ]:
        _add_bullet(doc, s)
    _add_image(doc, images.get('sidebar'), 'ภาพรวม: เมนูด้านซ้ายของระบบเลื่อนขึ้นลงได้อิสระ')
    doc.add_page_break()

    for child in main.children:
        if isinstance(child, Tag):
            _render_element(doc, child, images, child.get('id'))

    _add_extras(doc, images)

    # Footer note
    _add_heading(doc, 'ข้อมูลเอกสาร', 1)
    _add_para(doc, f'สร้างอัตโนมัติโดย scripts/build_manual_docx.py จาก {HTML_PATH.name}')
    _add_para(doc, 'รูปประกอบอยู่ในโฟลเดอร์ assets/manual_images/')

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_ASSETS.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT_ASSETS)
    doc.save(OUTPUT_ROOT)
    doc.save(OUTPUT_ASCII)
    return OUTPUT_ASCII


def main():
    print('Generating illustrations...')
    images = generate_images()
    print(f'  {len(images)} images -> {IMG_DIR}')
    print('Building Word document...')
    path = build_docx(images)
    size_mb = path.stat().st_size / (1024 * 1024)
    print(f'DONE: {path} ({size_mb:.2f} MB)')
    print(f'Also: {OUTPUT_ASSETS}')
    print(f'Thai name: {OUTPUT_ROOT}')


if __name__ == '__main__':
    main()
