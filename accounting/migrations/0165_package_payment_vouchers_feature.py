# Add payment_vouchers feature to business/enterprise/corporation packages

from django.db import migrations


def add_payment_vouchers_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.filter(code__in={'business', 'enterprise', 'corporation'}):
        feature_keys = list(package.feature_keys or [])
        if 'payment_vouchers' not in feature_keys:
            feature_keys.append('payment_vouchers')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])
        # corporation may still miss petty_cash from earlier migration
        if package.code == 'corporation' and 'petty_cash' not in feature_keys:
            feature_keys = list(package.feature_keys or [])
            if 'petty_cash' not in feature_keys:
                feature_keys.append('petty_cash')
                package.feature_keys = feature_keys
                package.save(update_fields=['feature_keys'])


def remove_payment_vouchers_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [k for k in (package.feature_keys or []) if k != 'payment_vouchers']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0164_payment_vouchers'),
    ]

    operations = [
        migrations.RunPython(add_payment_vouchers_feature, remove_payment_vouchers_feature),
    ]
