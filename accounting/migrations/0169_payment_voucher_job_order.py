# Generated manually — link PaymentVoucher to JobOrder for job costing

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0168_wht_certificate_payment_voucher'),
    ]

    operations = [
        migrations.AddField(
            model_name='paymentvoucher',
            name='job_order',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='payment_vouchers',
                to='accounting.joborder',
                verbose_name='ใบสั่งงาน',
            ),
        ),
    ]
