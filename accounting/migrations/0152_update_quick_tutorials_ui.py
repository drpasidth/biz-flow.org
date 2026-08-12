from django.db import migrations


NEW_TUTORIALS = [
    {
        'title': 'ใช้เมนูไอคอนด้านซ้าย',
        'sort_order': 1,
        'content': '''แถบซ้ายเป็นเมนูแคบ แสดงเฉพาะไอคอนของแต่ละกลุ่มงาน

1) เลื่อนเมาส์ไปที่ไอคอน → หัวข้อย่อยเด้งทางขวา คลิกเข้าหน้าได้ทันที
2) คลิกไอคอน → เปิดหัวข้อย่อยค้างไว้ ให้เลือกเมนูได้
3) เลื่อนแถบซ้ายขึ้น–ลงได้ถ้าไอคอนไม่พอในจอ
4) ไอคอนที่มีกรอบคือหน้าปัจจุบัน

ไอคอนหลัก:
🏠 หน้าหลัก (Dashboard)
⚙️ ตั้งค่า (ผู้ใช้ บริษัท ผังบัญชี สินทรัพย์)
📝 บันทึกบัญชี (รายการ / สมุดเสมือน / บันทึกอัตโนมัติ)
👥 ลูกค้า & สินค้า
🛒 การขาย
🛍️ Ecommerce
🏪 การซื้อ
🏭 ต้นทุนการผลิต
💳 การเงินและภาษี
📊 รายงาน
📁 เอกสารระบบ''',
    },
    {
        'title': 'ชื่อบริษัทและผู้ใช้ด้านบนหน้า',
        'sort_order': 2,
        'content': '''ด้านบนของทุกหน้า (ถัดจากเมนูซ้าย) แสดง:

• บริษัท: ชื่อบริษัทของ Tenant ที่กำลังใช้งาน
• ผู้ใช้: ชื่อผู้ใช้ที่เข้าสู่ระบบอยู่

ใช้ดูให้แน่ใจว่าทำงานในบริษัทและบัญชีผู้ใช้ที่ถูกต้อง
ถ้าชื่อบริษัทยังไม่ตรง ให้ไปที่ ⚙️ ตั้งค่าบริษัท แล้วบันทึกชื่อบริษัท''',
    },
    {
        'title': 'ค้นหาเมนู · ปีงบประมาณ · สอบถาม/แจ้งปัญหา',
        'sort_order': 3,
        'content': '''ไอคอนเครื่องมือด้านบนของแถบซ้าย:

📘 Quick Tutorial — คู่มือสั้นนี้
📅 ปีงบประมาณ — เลื่อนเมาส์/คลิกเพื่อเลือกงวดบัญชี หรือจัดการปีงบประมาณ
⬆️ อัปเกรดแพ็กเกจ — ต่ออายุหรือเปลี่ยนแพ็กเกจ
🔍 ค้นหาเมนู — พิมพ์คำค้น แล้วกด Enter หรือคลิกรายการที่ตรง

ไอคอนล่างสุด:
💬 สอบถาม / แจ้งปัญหา — กรอกชื่อ เบอร์โทร และปัญหา/ข้อเสนอแนะ ส่งถึงผู้พัฒนา
🚪 ออกจากระบบ

คู่มือฉบับเต็ม: ไอคอน 📊 รายงาน → 📘 คู่มือการใช้งาน หรือดาวน์โหลด Word''',
    },
    {
        'title': 'สมุดรายวันเสมือน',
        'sort_order': 4,
        'content': '''แพ็กเกจ Business / Enterprise มีสมุดรายวันเสมือน

1) เปิดสวิตช์ที่ ⚙️ ตั้งค่าบริษัท → “เปิดใช้สมุดรายวันเสมือน”
2) เมื่อเปิดแล้ว รายการบัญชีจะลงสมุดเสมือนก่อน (เลข VJ) ยังไม่กระทบยอดบัญชีจริง
3) เปิดเมนู 📝 → 📒 สมุดรายวันเสมือน เพื่อตรวจรายการ
4) Tenant Admin / Superuser กด Post จึงจะลงสมุดรายวันทั่วไป (GL จริง)
5) รายการที่ Post แล้วจะหายจากสมุดเสมือน และไปอยู่ในสมุดรายวันทั่วไป

ถ้าปิดสวิตช์ รายการจะลง GL จริงทันทีเหมือนเดิม''',
    },
]


def apply_tutorials(apps, schema_editor):
    QuickTutorial = apps.get_model('accounting', 'QuickTutorial')
    for item in NEW_TUTORIALS:
        obj, created = QuickTutorial.objects.get_or_create(
            title=item['title'],
            defaults={
                'content': item['content'],
                'sort_order': item['sort_order'],
                'is_active': True,
            },
        )
        if not created:
            obj.content = item['content']
            obj.sort_order = item['sort_order']
            obj.is_active = True
            obj.save(update_fields=['content', 'sort_order', 'is_active', 'updated_at'])

    # Keep accounting-rules after the new UI topics
    QuickTutorial.objects.filter(title='กฎการลงบัญชี').update(sort_order=5)


def noop(apps, schema_editor):
    return None


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0151_wht_income_type_form_50tavi'),
    ]

    operations = [
        migrations.RunPython(apply_tutorials, noop),
    ]
