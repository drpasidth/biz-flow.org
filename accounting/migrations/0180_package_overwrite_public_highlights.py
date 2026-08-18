from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0179_sync_package_public_highlights'),
    ]

    operations = [
        migrations.AddField(
            model_name='package',
            name='overwrite_public_highlights',
            field=models.BooleanField(
                default=False,
                help_text='ถ้าเปิด ใช้ข้อความที่กรอกเองบนหน้าแรก/อัปเกรด แทนรายการจากช่องติ๊กฟีเจอร์',
                verbose_name='Overwrite รายการหน้าเว็บ',
            ),
        ),
    ]
