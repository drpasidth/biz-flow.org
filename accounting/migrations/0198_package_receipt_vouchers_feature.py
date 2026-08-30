# Add receipt_vouchers feature to business/enterprise/corporation packages

from django.db import migrations


def add_receipt_vouchers_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.filter(code__in={'business', 'enterprise', 'corporation'}):
        feature_keys = list(package.feature_keys or [])
        if 'receipt_vouchers' not in feature_keys:
            feature_keys.append('receipt_vouchers')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


def remove_receipt_vouchers_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [k for k in (package.feature_keys or []) if k != 'receipt_vouchers']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0197_receipt_vouchers'),
    ]

    operations = [
        migrations.RunPython(add_receipt_vouchers_feature, remove_receipt_vouchers_feature),
    ]
