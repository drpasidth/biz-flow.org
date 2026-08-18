# Add ai_ocr_journal feature to business/enterprise packages

from django.db import migrations


def add_ai_ocr_journal_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.filter(code__in={'business', 'enterprise', 'corporation'}):
        feature_keys = list(package.feature_keys or [])
        if 'ai_ocr_journal' not in feature_keys:
            feature_keys.append('ai_ocr_journal')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


def remove_ai_ocr_journal_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [k for k in (package.feature_keys or []) if k != 'ai_ocr_journal']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0171_merge_20260817_1005'),
    ]

    operations = [
        migrations.RunPython(add_ai_ocr_journal_feature, remove_ai_ocr_journal_feature),
    ]
