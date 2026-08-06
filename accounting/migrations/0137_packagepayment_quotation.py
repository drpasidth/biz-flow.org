from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0136_packagepayment_payer_billing'),
    ]

    operations = [
        migrations.AddField(
            model_name='packagepayment',
            name='quotation',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='package_payments',
                to='accounting.quotation',
                verbose_name='ใบเสนอราคา',
            ),
        ),
    ]
