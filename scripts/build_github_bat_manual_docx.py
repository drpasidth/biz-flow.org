#!/usr/bin/env python3
"""Build MS Word manual for update-github.bat and check-github-version.bat."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "BizFlow_GitHub_Version_BAT_Manual.docx"


def set_run_font(run, *, name="TH Sarabun New", size=16, bold=False, color=None):
    run.font.name = name
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)
    run.font.size = Pt(size)
    run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def add_heading(doc, text, level=1):
    p = doc.add_heading(text, level=level)
    for run in p.runs:
        set_run_font(run, size=20 if level == 1 else 18, bold=True, color=RGBColor(0x11, 0x5E, 0x59))
    return p


def add_para(doc, text, *, bold=False, size=16):
    p = doc.add_paragraph()
    run = p.add_run(text)
    set_run_font(run, size=size, bold=bold)
    p.paragraph_format.space_after = Pt(6)
    return p


def add_bullets(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Bullet")
        run = p.add_run(item)
        set_run_font(run, size=16)


def add_numbered(doc, items):
    for item in items:
        p = doc.add_paragraph(style="List Number")
        run = p.add_run(item)
        set_run_font(run, size=16)


def add_code(doc, text):
    p = doc.add_paragraph()
    run = p.add_run(text)
    set_run_font(run, name="Consolas", size=12)
    p.paragraph_format.left_indent = Cm(0.5)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(8)
    # light background via shading
    pPr = p._p.get_or_add_pPr()
    shd = pPr.makeelement(qn("w:shd"), {
        qn("w:val"): "clear",
        qn("w:color"): "auto",
        qn("w:fill"): "F3F4F6",
    })
    pPr.append(shd)
    return p


def add_table(doc, headers, rows):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.style = "Table Grid"
    for i, h in enumerate(headers):
        cell = table.rows[0].cells[i]
        cell.text = ""
        run = cell.paragraphs[0].add_run(h)
        set_run_font(run, size=14, bold=True)
    for r, row in enumerate(rows, start=1):
        for c, val in enumerate(row):
            cell = table.rows[r].cells[c]
            cell.text = ""
            run = cell.paragraphs[0].add_run(val)
            set_run_font(run, size=14)
    doc.add_paragraph()


def build():
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc = Document()

    section = doc.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = title.add_run("คู่มือการรันไฟล์ BAT")
    set_run_font(r, size=28, bold=True, color=RGBColor(0x11, 0x5E, 0x59))

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = sub.add_run("อัปเดตและตรวจสอบเวอร์ชันบน GitHub — Biz-Flow")
    set_run_font(r, size=18, bold=True)

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = meta.add_run(
        f"โปรเจกต์: E:\\biz-flow  ·  Repo: github.com/drpasidth/biz-flow.org\n"
        f"เวอร์ชันเอกสาร: 1.0  ·  วันที่: {date.today().isoformat()}\n"
        f"รูปแบบเวอร์ชันซอฟต์แวร์: x.y.z (ISO/IEC 29110)"
    )
    set_run_font(r, size=14)

    add_heading(doc, "1. ภาพรวม", 1)
    add_para(
        doc,
        "เอกสารนี้อธิบายวิธีใช้ไฟล์แบตช์ (BAT) สองไฟล์ในโฟลเดอร์โปรเจกต์ Biz-Flow "
        "เพื่อจัดการเลขเวอร์ชันแบบ x.y.z และซิงก์กับ GitHub",
    )
    add_table(
        doc,
        ["ไฟล์", "หน้าที่"],
        [
            ["update-github.bat", "อัปเดต VERSION + CHANGELOG, commit, สร้าง tag, push ไป GitHub"],
            ["check-github-version.bat", "ตรวจสอบเลขเวอร์ชันท้องถิ่นและ tag บน GitHub"],
        ],
    )

    add_heading(doc, "2. ข้อกำหนดเบื้องต้น", 1)
    add_bullets(
        doc,
        [
            "ติดตั้ง Git for Windows และอยู่ใน PATH",
            "ติดตั้ง Python 3 (แนะนำใช้ venv ที่ E:\\biz-flow\\venv)",
            "มีสิทธิ์ push ไปที่ GitHub repo: drpasidth/biz-flow.org",
            "เปิดเทอร์มินัลที่โฟลเดอร์โปรเจกต์: E:\\biz-flow",
            "ใน PowerShell ต้องใส่ .\\ นำหน้าชื่อไฟล์ BAT เสมอ",
        ],
    )

    add_heading(doc, "3. กลยุทธ์เลขเวอร์ชัน x.y.z (ISO 29110)", 1)
    add_para(
        doc,
        "เลขเวอร์ชันสะท้อนความคืบหน้าของการพัฒนา ไม่ใช้วันที่เป็นส่วนของเลขเวอร์ชัน "
        "(วันที่ปล่อยเก็บเป็น metadata ใน CHANGELOG เท่านั้น)",
    )
    add_table(
        doc,
        ["ส่วน", "ชื่อ", "เมื่อไหร่เพิ่ม"],
        [
            ["x", "MAJOR", "เปลี่ยนฐานสำคัญ / ไม่เข้ากันกับเวอร์ชันก่อน (breaking)"],
            ["y", "MINOR", "เพิ่มฟีเจอร์ใหม่ที่เข้ากันได้ย้อนหลัง"],
            ["z", "PATCH", "แก้บั๊ก / ปรับเล็กน้อย"],
        ],
    )
    add_para(doc, "ตัวอย่าง: 1.5.1 (patch), 1.6.0 (feature), 2.0.0 (major)")

    add_heading(doc, "4. การรันใน PowerShell (สำคัญ)", 1)
    add_para(
        doc,
        "PowerShell จะไม่รันไฟล์ในโฟลเดอร์ปัจจุบันถ้าพิมพ์แค่ชื่อไฟล์ "
        "ต้องมี .\\ นำหน้า มิฉะนั้นจะขึ้นข้อความว่า 'is not recognized'",
    )
    add_code(
        doc,
        "cd E:\\biz-flow\n"
        ".\\update-github.bat 1.5.1 \"Fix something\"\n"
        ".\\check-github-version.bat",
    )
    add_para(
        doc,
        "ถ้าใช้ Command Prompt (cmd.exe) สามารถพิมพ์ชื่อไฟล์โดยไม่ต้องมี .\\ ได้ "
        "แต่แนะนำให้ใช้รูปแบบเดียวกันเพื่อความสม่ำเสมอ",
    )

    add_heading(doc, "5. คู่มือ update-github.bat", 1)
    add_heading(doc, "5.1 จุดประสงค์", 2)
    add_para(
        doc,
        "ใช้เมื่อต้องการปล่อยเวอร์ชันใหม่ขึ้น GitHub พร้อมระบุเลข x.y.z ที่กำหนดเอง",
    )
    add_heading(doc, "5.2 สิ่งที่สคริปต์ทำให้อัตโนมัติ", 2)
    add_numbered(
        doc,
        [
            "เขียนไฟล์ VERSION เป็นเลขที่ระบุ",
            "เพิ่มหัวข้อเวอร์ชันใหม่ใน CHANGELOG.md",
            "commit ไฟล์ที่ถูก track ใน git (ค่าเริ่มต้น) พร้อม VERSION/CHANGELOG",
            "สร้าง annotated git tag ชื่อ x.y.z",
            "push สาขา main และ tags ไปยัง origin (GitHub)",
        ],
    )

    add_heading(doc, "5.3 รูปแบบคำสั่ง", 2)
    add_code(
        doc,
        ".\\update-github.bat x.y.z\n"
        ".\\update-github.bat x.y.z \"ข้อความสรุปการเปลี่ยนแปลง\"\n"
        ".\\update-github.bat x.y.z \"ข้อความ\" /DRY\n"
        ".\\update-github.bat x.y.z \"ข้อความ\" /NOALL",
    )

    add_heading(doc, "5.4 ตัวอย่างการใช้งาน", 2)
    add_table(
        doc,
        ["สถานการณ์", "คำสั่ง"],
        [
            ["แก้บั๊ก (patch)", '.\\update-github.bat 1.5.1 "Fix WHT export"'],
            ["เพิ่มฟีเจอร์ (minor)", '.\\update-github.bat 1.6.0 "Add custom menu"'],
            ["Breaking change (major)", '.\\update-github.bat 2.0.0 "Breaking API change"'],
            ["ทดลองก่อน (ไม่ push)", '.\\update-github.bat 1.5.2 "preview" /DRY'],
            ["commit เฉพาะ VERSION/CHANGELOG", '.\\update-github.bat 1.5.2 "notes" /NOALL'],
        ],
    )

    add_heading(doc, "5.5 ขั้นตอนบนหน้าจอ", 2)
    add_numbered(
        doc,
        [
            "เปิด PowerShell แล้ว cd ไปที่ E:\\biz-flow",
            "พิมพ์คำสั่งตามตัวอย่าง แล้วกด Enter",
            "อ่านสรุปการทำงาน แล้วพิมพ์ Y เพื่อยืนยัน (หรือ N เพื่อยกเลิก)",
            "รอจนจบ — ถ้าสำเร็จจะแสดง [OK] และลิงก์ tag บน GitHub",
            "เปิด GitHub Tags หรือรัน check-github-version.bat เพื่อยืนยัน",
        ],
    )

    add_heading(doc, "5.6 ธงคำสั่ง (Flags)", 2)
    add_table(
        doc,
        ["ธง", "ความหมาย"],
        [
            ["/DRY", "ทดลองเท่านั้น ไม่เขียนไฟล์ / ไม่ commit / ไม่ tag / ไม่ push"],
            ["/NOALL", "commit เฉพาะ VERSION และ CHANGELOG.md ไม่รวมไฟล์ tracked อื่น"],
            ["/?", "แสดงวิธีใช้"],
        ],
    )

    add_heading(doc, "5.7 ข้อควรระวัง", 2)
    add_bullets(
        doc,
        [
            "อย่าใช้เลขเวอร์ชันซ้ำกับ tag ที่มีอยู่แล้ว (เช่น 2.0.0 ซ้ำ)",
            "อย่าใช้รูปแบบวันที่ เช่น v2026.10.16 — ระบบบังคับ x.y.z",
            "ไฟล์ temp / สคริปต์ debug ที่ยังไม่ถูก track จะไม่ถูก commit อัตโนมัติ",
            "ต้องมีเครือข่ายและสิทธิ์ GitHub ก่อน push",
        ],
    )

    add_heading(doc, "6. คู่มือ check-github-version.bat", 1)
    add_heading(doc, "6.1 จุดประสงค์", 2)
    add_para(
        doc,
        "ใช้ตรวจสอบว่าเลขเวอร์ชันท้องถิ่นและ tag บน GitHub ตรงกันหรือไม่ "
        "โดยไม่แก้ไขไฟล์ใด ๆ",
    )

    add_heading(doc, "6.2 รูปแบบคำสั่ง", 2)
    add_code(
        doc,
        ".\\check-github-version.bat\n"
        ".\\check-github-version.bat /BROWSER",
    )

    add_heading(doc, "6.3 สิ่งที่หน้าจอจะแสดง", 2)
    add_numbered(
        doc,
        [
            "ค่าในไฟล์ VERSION ท้องถิ่น",
            "ผลการ fetch tags จาก origin",
            "รายการ tag แบบ x.y.z (และแท็กเก่าแบบวันที่ถ้ามี)",
            "รายการ remote tag บน GitHub",
            "สาขาปัจจุบันและ commit HEAD",
            "สรุปลิงก์ไปหน้า Tags / VERSION / CHANGELOG บน GitHub",
        ],
    )

    add_heading(doc, "6.4 ตัวอย่างผลลัพธ์ที่คาดหวัง", 2)
    add_code(
        doc,
        "[1] Local VERSION file\n"
        "    VERSION = 2.0.0\n"
        "[3] Tags (x.y.z preferred, then others)\n"
        "    2.0.0\n"
        "    1.5.0\n"
        "    v2026.10.16  (legacy)\n"
        "[6] Summary\n"
        "    Latest tag         : 2.0.0\n"
        "    GitHub Tags        : https://github.com/drpasidth/biz-flow.org/tags",
    )

    add_heading(doc, "6.5 ธงคำสั่ง", 2)
    add_table(
        doc,
        ["ธง", "ความหมาย"],
        [
            ["/BROWSER หรือ /WEB", "เปิดหน้า GitHub Tags (และ tag ล่าสุด) ในเบราว์เซอร์"],
            ["/?", "แสดงวิธีใช้"],
        ],
    )

    add_heading(doc, "7. เวิร์กโฟลว์แนะนำ (อัปเดตแล้วตรวจ)", 1)
    add_numbered(
        doc,
        [
            "พัฒนาและทดสอบโค้ดให้เรียบร้อย",
            "ตัดสินใจเลขเวอร์ชัน: patch / minor / major",
            "ทดลอง: .\\update-github.bat x.y.z \"สรุป\" /DRY",
            "ปล่อยจริง: .\\update-github.bat x.y.z \"สรุป\"  แล้วพิมพ์ Y",
            "ตรวจสอบ: .\\check-github-version.bat หรือ .\\check-github-version.bat /BROWSER",
            "ยืนยันบนเว็บ GitHub ว่ามี tag x.y.z และไฟล์ VERSION ตรงกัน",
        ],
    )

    add_heading(doc, "8. การแก้ปัญหาเบื้องต้น", 1)
    add_table(
        doc,
        ["อาการ", "วิธีแก้"],
        [
            [
                "The term 'update-github.bat' is not recognized",
                "ใช้ .\\update-github.bat และตรวจว่าอยู่ที่ E:\\biz-flow",
            ],
            [
                "git not found",
                "ติดตั้ง Git for Windows แล้วเปิดเทอร์มินัลใหม่",
            ],
            [
                "Python not found",
                "ตรวจว่ามี E:\\biz-flow\\venv\\Scripts\\python.exe",
            ],
            [
                "Tag already exists",
                "เลือกเลข x.y.z ใหม่ที่ยังไม่มีบน GitHub",
            ],
            [
                "Permission denied / auth failed",
                "ล็อกอิน GitHub (credential / PAT) แล้วลอง push ใหม่",
            ],
            [
                "Latest tag โชว์ v2026.10.16",
                "เป็นแท็กเก่า — สคริปต์ตรวจจะเน้น x.y.z ก่อน; ใช้ 2.0.0 เป็นหลัก",
            ],
        ],
    )

    add_heading(doc, "9. ลิงก์อ้างอิง", 1)
    add_bullets(
        doc,
        [
            "Tags: https://github.com/drpasidth/biz-flow.org/tags",
            "VERSION: https://github.com/drpasidth/biz-flow.org/blob/main/VERSION",
            "CHANGELOG: https://github.com/drpasidth/biz-flow.org/blob/main/CHANGELOG.md",
            "ในแอป (Superuser): เมนู App Version — อ่าน CHANGELOG.md / VERSION",
        ],
    )

    add_heading(doc, "10. สรุปคำสั่งลัด", 1)
    add_code(
        doc,
        "cd E:\\biz-flow\n"
        "\n"
        ":: ตรวจสอบเวอร์ชัน\n"
        ".\\check-github-version.bat\n"
        ".\\check-github-version.bat /BROWSER\n"
        "\n"
        ":: ปล่อยเวอร์ชันใหม่\n"
        ".\\update-github.bat 1.5.1 \"Fix description\"\n"
        ".\\update-github.bat 1.6.0 \"New feature\"\n"
        ".\\update-github.bat 2.0.0 \"Breaking change\"\n"
        "\n"
        ":: ทดลองก่อนปล่อย\n"
        ".\\update-github.bat 1.5.2 \"preview\" /DRY",
    )

    note = doc.add_paragraph()
    r = note.add_run(
        "หมายเหตุ: เอกสารนี้เป็นคู่มือปฏิบัติการสำหรับผู้ดูแลระบบ/นักพัฒนา "
        "ไม่แทนที่เอกสาร ISO ของโครงการ แต่สอดคล้องแนวทางระบุเวอร์ชันแบบ x.y.z"
    )
    set_run_font(r, size=14)

    doc.save(OUT)
    print(f"Wrote {OUT}")
    return OUT


if __name__ == "__main__":
    build()
