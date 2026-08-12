from decimal import Decimal

from django.db import migrations, models


def update_package_defaults(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')

    # Ensure every package has trial by default (can be changed later in admin/packages page).
    Package.objects.filter(trial_days=0).update(trial_days=30)

    # Make Starter paid if it is still free in old data.
    starter = Package.objects.filter(code='starter').first()
    if starter and (starter.price_amount is None or Decimal(str(starter.price_amount)) <= Decimal('0.00')):
        starter.price_amount = Decimal('990.00')
        if not (starter.price_label or '').strip() or 'ฟรี' in (starter.price_label or ''):
            starter.price_label = '990 บาท/ปี'
        starter.save(update_fields=['price_amount', 'price_label'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0154_customerdeposit_description'),
    ]

    operations = [
        migrations.AlterField(
            model_name='package',
            name='trial_days',
            field=models.PositiveIntegerField(default=30, verbose_name='ทดลองใช้ (วัน)'),
        ),
        migrations.RunPython(update_package_defaults, migrations.RunPython.noop),
    ]

