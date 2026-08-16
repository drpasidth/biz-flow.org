# Generated manually for UserProfile.login_password

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0158_invoice_discount_type'),
    ]

    operations = [
        migrations.AddField(
            model_name='userprofile',
            name='login_password',
            field=models.CharField(
                blank=True,
                default='',
                help_text='เก็บเพื่อให้ Tenant Admin ดู/แจกจ่ายได้ — อัปเดตเมื่อสร้างหรือเปลี่ยนรหัสผ่าน',
                max_length=128,
                verbose_name='รหัสผ่าน (สำเนาสำหรับ Tenant Admin)',
            ),
        ),
    ]
