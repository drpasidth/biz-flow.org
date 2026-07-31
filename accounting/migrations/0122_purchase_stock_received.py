from django.db import migrations, models
import django.db.models.deletion


def backfill_stock_received(apps, schema_editor):
    Purchase = apps.get_model('accounting', 'Purchase')
    StockMove = apps.get_model('accounting', 'StockMove')
    for purchase in Purchase.objects.all().iterator():
        exists = StockMove.objects.filter(
            tenant_id=purchase.tenant_id,
            ref_type='purchase',
            ref_id=str(purchase.pur_no),
        ).exists()
        if exists and not purchase.stock_received:
            Purchase.objects.filter(pk=purchase.pk).update(stock_received=True)


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0121_purchase_receive_warehouse'),
    ]

    operations = [
        migrations.AddField(
            model_name='purchase',
            name='received_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='วันเวลารับสินค้า'),
        ),
        migrations.AddField(
            model_name='purchase',
            name='stock_received',
            field=models.BooleanField(default=False, verbose_name='รับสินค้าเข้าคลังแล้ว'),
        ),
        migrations.RunPython(backfill_stock_received, noop_reverse),
    ]
