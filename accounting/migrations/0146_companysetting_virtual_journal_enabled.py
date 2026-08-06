from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0145_journal_virtual_staging'),
    ]

    operations = [
        migrations.AddField(
            model_name='companysetting',
            name='virtual_journal_enabled',
            field=models.BooleanField(
                default=False,
                help_text='ถ้าเปิด รายการบัญชีจะลงสมุดเสมือนก่อน แล้ว Post ลง GL จริงทีหลัง — ถ้าปิด จะลงสมุดรายวันทั่วไปทันที',
                verbose_name='เปิดใช้สมุดรายวันเสมือน',
            ),
        ),
    ]
