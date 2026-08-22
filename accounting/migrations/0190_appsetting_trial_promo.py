from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0189_security_pending_review_escalation'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='trial_promo_enabled',
            field=models.BooleanField(
                default=False,
                help_text='เมื่อเปิด ผู้สมัครกรอกรหัสที่ตรงจะได้ระยะทดลองตามจำนวนเดือนที่กำหนด',
                verbose_name='เปิดใช้รหัสโปรโมชันทดลองใช้ฟรี',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='trial_promo_code',
            field=models.CharField(
                blank=True,
                default='',
                help_text='ไม่สนใจตัวพิมพ์เล็ก-ใหญ่ · ว่าง = ยังไม่พร้อมใช้งานแม้เปิดสวิตช์',
                max_length=50,
                verbose_name='รหัสโปรโมชัน',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='trial_promo_months',
            field=models.PositiveIntegerField(
                default=6,
                help_text='1 เดือน ≈ 30 วัน · ค่าเริ่มต้น 6 เดือน',
                verbose_name='จำนวนเดือนทดลอง (เมื่อใช้รหัส)',
            ),
        ),
    ]
