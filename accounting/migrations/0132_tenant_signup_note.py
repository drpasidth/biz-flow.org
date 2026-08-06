from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0131_companysetting_voucher_colors'),
    ]

    operations = [
        migrations.AddField(
            model_name='tenant',
            name='signup_note',
            field=models.TextField(blank=True, default='', verbose_name='หมายเหตุตอนสมัคร'),
        ),
    ]
