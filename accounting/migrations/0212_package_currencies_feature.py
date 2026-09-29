# Ensure package feature_keys include currencies (Business / Enterprise / Corporation)

from django.db import migrations


def add_currencies_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for pkg in Package.objects.all():
        keys = list(pkg.feature_keys or [])
        code = (pkg.code or '').lower()
        # enterprise / business / corporation get currencies; starter stays THB-only UI
        if code in ('starter',):
            continue
        if 'currencies' not in keys:
            keys.append('currencies')
            pkg.feature_keys = keys
            pkg.save(update_fields=['feature_keys'])


def remove_currencies_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for pkg in Package.objects.all():
        keys = list(pkg.feature_keys or [])
        if 'currencies' in keys:
            keys = [k for k in keys if k != 'currencies']
            pkg.feature_keys = keys
            pkg.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0211_seed_default_currencies_thb'),
    ]

    operations = [
        migrations.RunPython(add_currencies_feature, remove_currencies_feature),
    ]
