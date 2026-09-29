# Add etax_ereceipt to business / enterprise / corporation packages

from django.db import migrations


def add_etax_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        code = (package.code or '').lower()
        if code == 'starter':
            continue
        keys = list(package.feature_keys or [])
        if 'etax_ereceipt' not in keys:
            keys.append('etax_ereceipt')
            package.feature_keys = keys
            package.save(update_fields=['feature_keys'])


def remove_etax_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        keys = [k for k in (package.feature_keys or []) if k != 'etax_ereceipt']
        if keys != list(package.feature_keys or []):
            package.feature_keys = keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0213_etax_ereceipt_foundation'),
    ]

    operations = [
        migrations.RunPython(add_etax_feature, remove_etax_feature),
    ]
