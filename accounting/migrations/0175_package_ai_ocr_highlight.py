# Add AI-OCR to package highlight_features (pricing page bullets)

from django.db import migrations


HIGHLIGHT = 'AI-OCR อ่านใบเสร็จ/ใบกำกับ'


def add_ai_ocr_highlight(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for code in ('business', 'enterprise', 'corporation'):
        pkg = Package.objects.filter(code=code).first()
        if pkg is None:
            continue
        keys = list(pkg.feature_keys or [])
        if 'ai_ocr_journal' not in keys:
            keys.append('ai_ocr_journal')
            pkg.feature_keys = keys
        highlights = list(pkg.highlight_features or [])
        if HIGHLIGHT not in highlights:
            highlights.append(HIGHLIGHT)
            pkg.highlight_features = highlights
        pkg.save(update_fields=['feature_keys', 'highlight_features', 'updated_at'])


def remove_ai_ocr_highlight(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for pkg in Package.objects.all():
        keys = [k for k in (pkg.feature_keys or []) if k != 'ai_ocr_journal']
        highlights = [h for h in (pkg.highlight_features or []) if h != HIGHLIGHT]
        changed = keys != list(pkg.feature_keys or []) or highlights != list(pkg.highlight_features or [])
        if changed:
            pkg.feature_keys = keys
            pkg.highlight_features = highlights
            pkg.save(update_fields=['feature_keys', 'highlight_features', 'updated_at'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0174_appsetting_contact_facebook'),
    ]

    operations = [
        migrations.RunPython(add_ai_ocr_highlight, remove_ai_ocr_highlight),
    ]
