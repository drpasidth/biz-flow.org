# Add petty_cash feature to business/enterprise packages

from django.db import migrations


def add_petty_cash_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.filter(code__in={'business', 'enterprise'}):
        feature_keys = list(package.feature_keys or [])
        if 'petty_cash' not in feature_keys:
            feature_keys.append('petty_cash')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


def remove_petty_cash_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [k for k in (package.feature_keys or []) if k != 'petty_cash']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0162_petty_cash_imprest'),
    ]

    operations = [
        migrations.RunPython(add_petty_cash_feature, remove_petty_cash_feature),
    ]
