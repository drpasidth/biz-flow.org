# Enable bank_reconciliation on corporation and other finance packages

from django.db import migrations


def add_bank_recon_to_finance_packages(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    finance_like = {'petty_cash', 'finance_hub', 'payments', 'payment_vouchers'}
    for package in Package.objects.all():
        keys = list(package.feature_keys or [])
        if 'bank_reconciliation' in keys:
            continue
        if finance_like.intersection(keys) or package.code in {
            'business', 'enterprise', 'corporation',
        }:
            keys.append('bank_reconciliation')
            package.feature_keys = keys
            package.save(update_fields=['feature_keys'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0208_sales_order_delivery_grn'),
    ]

    operations = [
        migrations.RunPython(add_bank_recon_to_finance_packages, noop_reverse),
    ]
