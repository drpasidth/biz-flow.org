from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0125_invoiceitem_warehouse'),
    ]

    operations = [
        migrations.AddField(
            model_name='customer',
            name='email',
            field=models.EmailField(blank=True, default='', max_length=255, verbose_name='Email'),
        ),
        migrations.AddField(
            model_name='customer',
            name='line_id',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='Line ID'),
        ),
        migrations.AddField(
            model_name='customer',
            name='bank_name',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='Bank'),
        ),
        migrations.AddField(
            model_name='customer',
            name='bank_account_name',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='Account Name'),
        ),
        migrations.AddField(
            model_name='customer',
            name='bank_account_number',
            field=models.CharField(blank=True, default='', max_length=50, verbose_name='Account Number'),
        ),
        migrations.AddField(
            model_name='customer',
            name='bank_account_type',
            field=models.CharField(
                blank=True,
                choices=[('', '—'), ('saving', 'Saving'), ('current', 'Current')],
                default='',
                max_length=20,
                verbose_name='Account Type',
            ),
        ),
        migrations.AddField(
            model_name='supplier',
            name='email',
            field=models.EmailField(blank=True, default='', max_length=255, verbose_name='Email'),
        ),
        migrations.AddField(
            model_name='supplier',
            name='line_id',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='Line ID'),
        ),
        migrations.AddField(
            model_name='supplier',
            name='bank_name',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='Bank'),
        ),
        migrations.AddField(
            model_name='supplier',
            name='bank_account_name',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='Account Name'),
        ),
        migrations.AddField(
            model_name='supplier',
            name='bank_account_number',
            field=models.CharField(blank=True, default='', max_length=50, verbose_name='Account Number'),
        ),
        migrations.AddField(
            model_name='supplier',
            name='bank_account_type',
            field=models.CharField(
                blank=True,
                choices=[('', '—'), ('saving', 'Saving'), ('current', 'Current')],
                default='',
                max_length=20,
                verbose_name='Account Type',
            ),
        ),
    ]
