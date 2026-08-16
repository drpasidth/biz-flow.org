# Allow linking payment voucher payee to Customer

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0166_payment_voucher_vat_wht'),
    ]

    operations = [
        migrations.AddField(
            model_name='paymentvoucher',
            name='customer',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name='payment_vouchers',
                to='accounting.customer',
                verbose_name='ลูกค้าผู้รับเงิน',
            ),
        ),
    ]
