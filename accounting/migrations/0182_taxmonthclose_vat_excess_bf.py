# Generated manually for VAT excess brought-forward on TaxMonthClose

from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0181_user_two_factor'),
    ]

    operations = [
        migrations.AddField(
            model_name='taxmonthclose',
            name='vat_excess_brought_forward',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('0.00'),
                max_digits=14,
                verbose_name='ภาษีที่ชำระเกินยกมา',
            ),
        ),
        migrations.AddField(
            model_name='taxmonthclose',
            name='vat_excess_bf_manual',
            field=models.BooleanField(
                default=False,
                help_text='True = ใช้ยอดที่ผู้ใช้กรอก, False = ดึงจากยอดยกไปของเดือนก่อน',
                verbose_name='ระบุภาษีชำระเกินยกมาเอง',
            ),
        ),
        migrations.AddField(
            model_name='taxmonthclose',
            name='vat_excess_carry_forward',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('0.00'),
                max_digits=14,
                verbose_name='ภาษีที่ชำระเกินยกไป',
            ),
        ),
        migrations.AddField(
            model_name='taxmonthclose',
            name='vat_amount_to_pay',
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal('0.00'),
                max_digits=14,
                verbose_name='ยอดภาษีที่ต้องชำระ (หลังหักยกมา)',
            ),
        ),
    ]
