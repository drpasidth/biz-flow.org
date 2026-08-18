# Force-add auditor_pack to Business+ feature_keys (highlight was saved, keys were not)

from django.db import migrations

FEATURE_KEYS_TO_ADD = ('ai_ocr_journal', 'auditor_pack')
HIGHLIGHT = 'สรุปรายงานผู้ตรวจสอบ (Auditor Pack)'
PACKAGE_CODES = ('business', 'enterprise', 'corporation')


def force_add_auditor_pack(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for pkg in Package.objects.filter(code__in=PACKAGE_CODES):
        keys = list(pkg.feature_keys or [])
        changed = False
        for key in FEATURE_KEYS_TO_ADD:
            if key not in keys:
                keys.append(key)
                changed = True
        highlights = list(pkg.highlight_features or [])
        if HIGHLIGHT not in highlights:
            highlights.append(HIGHLIGHT)
            changed = True
        if changed:
            Package.objects.filter(pk=pkg.pk).update(
                feature_keys=keys,
                highlight_features=highlights,
            )


def noop_reverse(apps, schema_editor):
    return


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0176_package_auditor_pack_feature'),
    ]

    operations = [
        migrations.RunPython(force_add_auditor_pack, noop_reverse),
    ]
