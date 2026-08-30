from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0199_receipt_voucher_capital'),
    ]

    operations = [
        migrations.AddField(
            model_name='companysetting',
            name='date_display_format',
            field=models.CharField(
                choices=[
                    ('dmy_slash', 'dd/mm/yyyy'),
                    ('mdy_slash', 'mm/dd/yyyy'),
                    ('ymd_dash', 'yyyy-mm-dd'),
                ],
                default='dmy_slash',
                help_text='ใช้แสดงวันที่ในรายการ ตาราง และรายงานของ Tenant นี้',
                max_length=20,
                verbose_name='รูปแบบแสดงวันที่',
            ),
        ),
    ]
