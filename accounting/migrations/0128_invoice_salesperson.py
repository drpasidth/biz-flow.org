from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0127_wht_certificate_no_monthly_running'),
    ]

    operations = [
        migrations.AlterField(
            model_name='invoice',
            name='reference_doc',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='หมายเลขอ้างอิง'),
        ),
        migrations.AddField(
            model_name='invoice',
            name='salesperson',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='invoices',
                to='accounting.employee',
                verbose_name='พนักงานขาย',
            ),
        ),
    ]
