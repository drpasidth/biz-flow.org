from django.db import migrations


def add_virtual_journals_feature_to_packages(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    target_codes = {'business', 'enterprise'}
    for package in Package.objects.filter(code__in=target_codes):
        feature_keys = list(package.feature_keys or [])
        if 'virtual_journals' not in feature_keys:
            feature_keys.append('virtual_journals')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


def remove_virtual_journals_feature_from_packages(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [key for key in (package.feature_keys or []) if key != 'virtual_journals']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0146_companysetting_virtual_journal_enabled'),
    ]

    operations = [
        migrations.RunPython(
            add_virtual_journals_feature_to_packages,
            remove_virtual_journals_feature_from_packages,
        ),
    ]
