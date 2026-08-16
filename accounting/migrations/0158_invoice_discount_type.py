from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0157_wht_attachment_seq_no'),
    ]

    operations = [
        migrations.AddField(
            model_name='invoice',
            name='discount_percent',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('0.00'),
                max_digits=7,
                verbose_name='ส่วนลด (%)',
            ),
        ),
        migrations.AddField(
            model_name='invoice',
            name='discount_type',
            field=models.CharField(
                choices=[('amount', 'จำนวนเงิน'), ('percent', 'เปอร์เซ็นต์')],
                default='amount',
                max_length=10,
                verbose_name='ประเภทส่วนลด',
            ),
        ),
    ]
