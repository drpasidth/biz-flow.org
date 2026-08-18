# Rebuild Package.highlight_features from feature_keys (settings checkboxes).

from django.db import migrations


def sync_public_highlights(apps, schema_editor):
    from accounting.permissions import sync_all_package_public_highlights
    sync_all_package_public_highlights()


def noop(apps, schema_editor):
    return


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0178_sync_business_package_highlights'),
    ]

    operations = [
        migrations.RunPython(sync_public_highlights, noop),
    ]
