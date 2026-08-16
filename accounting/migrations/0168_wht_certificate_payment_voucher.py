# Generated manually for PaymentVoucher ↔ WithholdingTaxCertificate

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0167_payment_voucher_customer'),
    ]

    operations = [
        migrations.AddField(
            model_name='withholdingtaxcertificate',
            name='payment_voucher',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name='withholding_certificates',
                to='accounting.paymentvoucher',
                verbose_name='ใบสำคัญจ่าย',
            ),
        ),
    ]
