# Keep Business package page in sync: AI-OCR + Auditor Pack are not in Business.

from django.db import migrations

REMOVE_FROM_BUSINESS = ('ai_ocr_journal', 'auditor_pack')
HIGHLIGHT_NEEDLES = ('AI-OCR', 'อ่านใบเสร็จ', 'Auditor Pack', 'รายงานผู้ตรวจสอบ')


def _is_gated_highlight(line):
    text = str(line or '')
    return any(needle in text for needle in HIGHLIGHT_NEEDLES)


def sync_business_highlights(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')

    business = Package.objects.filter(code='business').first()
    if business:
        keys = [k for k in (business.feature_keys or []) if k not in REMOVE_FROM_BUSINESS]
        highlights = [h for h in (business.highlight_features or []) if not _is_gated_highlight(h)]
        Package.objects.filter(pk=business.pk).update(
            feature_keys=keys,
            highlight_features=highlights,
        )

    # Enterprise / Corporation keep (or regain) the real features so their cards can list them
    for code in ('enterprise', 'corporation'):
        pkg = Package.objects.filter(code=code).first()
        if pkg is None:
            continue
        keys = list(pkg.feature_keys or [])
        for key in REMOVE_FROM_BUSINESS:
            if key not in keys:
                keys.append(key)
        highlights = list(pkg.highlight_features or [])
        wanted = [
            'AI-OCR อ่านใบเสร็จ/ใบกำกับ',
            'สรุปรายงานผู้ตรวจสอบ (Auditor Pack)',
        ]
        for line in wanted:
            if line not in highlights:
                highlights.append(line)
        Package.objects.filter(pk=pkg.pk).update(
            feature_keys=keys,
            highlight_features=highlights,
        )


def noop(apps, schema_editor):
    return


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0177_force_auditor_pack_on_business'),
    ]

    operations = [
        migrations.RunPython(sync_business_highlights, noop),
    ]
