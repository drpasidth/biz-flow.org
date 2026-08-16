# Payment voucher expense: VAT + withholding tax fields

from decimal import Decimal
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0165_package_payment_vouchers_feature'),
    ]

    operations = [
        migrations.AddField(
            model_name='paymentvoucher',
            name='subtotal',
            field=models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=14, verbose_name='มูลค่าก่อน VAT'),
        ),
        migrations.AddField(
            model_name='paymentvoucher',
            name='vat',
            field=models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=14, verbose_name='VAT'),
        ),
        migrations.AddField(
            model_name='paymentvoucher',
            name='vat_type',
            field=models.CharField(choices=[('none', 'ไม่มี VAT'), ('exclusive', 'แยกนอก'), ('inclusive', 'รวมใน')], default='none', max_length=10, verbose_name='ประเภท VAT'),
        ),
        migrations.AddField(
            model_name='paymentvoucher',
            name='withholding_tax',
            field=models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=14, verbose_name='ภาษีหัก ณ ที่จ่าย'),
        ),
        migrations.AddField(
            model_name='paymentvoucher',
            name='wht_rate_percent',
            field=models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=5, verbose_name='อัตราหัก ณ ที่จ่าย (%)'),
        ),
        migrations.AddField(
            model_name='paymentvoucher',
            name='tax_invoice_no',
            field=models.CharField(blank=True, default='', max_length=50, verbose_name='เลขที่ใบกำกับภาษี'),
        ),
        migrations.AddField(
            model_name='paymentvoucher',
            name='tax_invoice_date',
            field=models.DateField(blank=True, null=True, verbose_name='วันที่ใบกำกับภาษี'),
        ),
    ]
