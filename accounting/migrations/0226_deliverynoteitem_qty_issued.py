from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0225_platform_backup_delivery'),
    ]

    operations = [
        migrations.AddField(
            model_name='deliverynoteitem',
            name='qty_issued',
            field=models.DecimalField(
                decimal_places=2, default=Decimal('0.00'), max_digits=14,
                verbose_name='จำนวนที่เบิกแล้ว (ตาม Lot)',
            ),
        ),
    ]
