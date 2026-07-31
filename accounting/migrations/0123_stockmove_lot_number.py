from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0122_purchase_stock_received'),
    ]

    operations = [
        migrations.AddField(
            model_name='stockmove',
            name='lot_number',
            field=models.CharField(
                blank=True,
                default='',
                max_length=100,
                verbose_name='Lot / Batch number',
            ),
        ),
    ]
