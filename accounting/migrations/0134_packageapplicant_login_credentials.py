from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0133_package_applicant_tracking'),
    ]

    operations = [
        migrations.AddField(
            model_name='packageapplicant',
            name='login_username',
            field=models.CharField(
                blank=True,
                default='',
                max_length=150,
                verbose_name='ชื่อผู้ใช้ (ล็อกอิน)',
            ),
        ),
        migrations.AddField(
            model_name='packageapplicant',
            name='login_password',
            field=models.CharField(
                blank=True,
                default='',
                max_length=128,
                verbose_name='รหัสผ่านตอนสมัคร (สำหรับติดตามโดยแอดมิน)',
            ),
        ),
    ]
