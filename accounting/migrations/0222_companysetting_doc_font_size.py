from django.db import migrations, models


def _add_column_if_missing(apps, schema_editor):
    """Idempotent: another deployment sharing this database may already have added the column."""
    CompanySetting = apps.get_model('accounting', 'CompanySetting')
    table = CompanySetting._meta.db_table
    connection = schema_editor.connection
    with connection.cursor() as cursor:
        existing = {
            col.name for col in connection.introspection.get_table_description(cursor, table)
        }
    if 'doc_font_size' in existing:
        return
    field = models.PositiveSmallIntegerField(default=16)
    field.set_attributes_from_name('doc_font_size')
    schema_editor.add_field(CompanySetting, field)


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0221_tenant_storage_backend'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            database_operations=[
                migrations.RunPython(_add_column_if_missing, migrations.RunPython.noop),
            ],
            state_operations=[
                migrations.AddField(
                    model_name='companysetting',
                    name='doc_font_size',
                    field=models.PositiveSmallIntegerField(
                        default=16,
                        help_text='ขนาดตัวอักษรเนื้อหาในเอกสารพิมพ์/PDF (แนะนำ 10–16)',
                        verbose_name='ขนาดตัวอักษรเอกสารพิมพ์ (px)',
                    ),
                ),
            ],
        ),
    ]
