# Seed default currencies (THB first) and set tenant base_currency to THB

from django.db import migrations


def seed_currencies_and_base(apps, schema_editor):
    Currency = apps.get_model('accounting', 'Currency')
    CompanySetting = apps.get_model('accounting', 'CompanySetting')
    defaults = [
        ('THB', 'Thai Baht', '฿', True),
        ('USD', 'US Dollar', '$', True),
        ('EUR', 'Euro', '€', True),
        ('CNY', 'Chinese Yuan', '¥', True),
        ('JPY', 'Japanese Yen', '¥', True),
        ('GBP', 'British Pound', '£', True),
        ('SGD', 'Singapore Dollar', 'S$', True),
        ('MYR', 'Malaysian Ringgit', 'RM', True),
    ]
    for code, name, symbol, active in defaults:
        Currency.objects.get_or_create(
            code=code,
            defaults={'name': name, 'symbol': symbol, 'is_active': active},
        )
    thb = Currency.objects.filter(code='THB').first()
    if not thb:
        return
    for cs in CompanySetting.objects.filter(base_currency__isnull=True):
        cs.base_currency = thb
        cs.save(update_fields=['base_currency'])


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0210_depreciation_run'),
    ]

    operations = [
        migrations.RunPython(seed_currencies_and_base, noop_reverse),
    ]
