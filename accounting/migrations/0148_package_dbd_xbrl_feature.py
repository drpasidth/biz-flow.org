from django.db import migrations


def add_dbd_xbrl_feature_to_packages(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.filter(code__in={'business', 'enterprise'}):
        feature_keys = list(package.feature_keys or [])
        if 'dbd_xbrl' not in feature_keys:
            feature_keys.append('dbd_xbrl')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


def remove_dbd_xbrl_feature_from_packages(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [key for key in (package.feature_keys or []) if key != 'dbd_xbrl']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0147_package_virtual_journals_feature'),
    ]

    operations = [
        migrations.RunPython(
            add_dbd_xbrl_feature_to_packages,
            remove_dbd_xbrl_feature_from_packages,
        ),
    ]
