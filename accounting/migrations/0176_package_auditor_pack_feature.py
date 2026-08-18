# Add auditor_pack (สรุปรายงานผู้ตรวจสอบ) to Business+ packages

from django.db import migrations


FEATURE_KEY = 'auditor_pack'
HIGHLIGHT = 'สรุปรายงานผู้ตรวจสอบ (Auditor Pack)'


def add_auditor_pack_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for code in ('business', 'enterprise', 'corporation'):
        pkg = Package.objects.filter(code=code).first()
        if pkg is None:
            continue
        keys = list(pkg.feature_keys or [])
        if FEATURE_KEY not in keys:
            keys.append(FEATURE_KEY)
            pkg.feature_keys = keys
        highlights = list(pkg.highlight_features or [])
        if HIGHLIGHT not in highlights:
            highlights.append(HIGHLIGHT)
            pkg.highlight_features = highlights
        pkg.save(update_fields=['feature_keys', 'highlight_features', 'updated_at'])


def remove_auditor_pack_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for pkg in Package.objects.all():
        keys = [k for k in (pkg.feature_keys or []) if k != FEATURE_KEY]
        highlights = [h for h in (pkg.highlight_features or []) if h != HIGHLIGHT]
        changed = keys != list(pkg.feature_keys or []) or highlights != list(pkg.highlight_features or [])
        if changed:
            pkg.feature_keys = keys
            pkg.highlight_features = highlights
            pkg.save(update_fields=['feature_keys', 'highlight_features', 'updated_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0175_package_ai_ocr_highlight'),
    ]

    operations = [
        migrations.RunPython(add_auditor_pack_feature, remove_auditor_pack_feature),
    ]
