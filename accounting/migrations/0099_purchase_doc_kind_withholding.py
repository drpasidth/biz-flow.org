from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0098_invoiceitem_line_no_unit'),
    ]

    operations = [
        migrations.AddField(
            model_name='purchase',
            name='doc_kind',
            field=models.CharField(
                choices=[('purchase', 'ใบสั่งซื้อ'), ('hire', 'ใบสั่งจ้าง')],
                default='purchase',
                max_length=20,
                verbose_name='ประเภทเอกสาร',
            ),
        ),
        migrations.AddField(
            model_name='purchase',
            name='withholding_tax',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('0.00'),
                max_digits=14,
                verbose_name='ภาษีหัก ณ ที่จ่าย',
            ),
        ),
    ]
