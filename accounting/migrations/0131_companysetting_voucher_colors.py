from django.db import migrations, models


VOUCHER_COLORS = (
    ('payment_voucher_color', '#0d6efd'),
    ('receipt_voucher_color', '#059669'),
    ('vendor_deposit_color', '#6366F1'),
)


def ensure_voucher_color_columns(apps, schema_editor):
    """Add missing color columns or backfill NOT NULL columns that lack defaults."""
    connection = schema_editor.connection
    qn = connection.ops.quote_name
    table = qn('accounting_companysetting')
    with connection.cursor() as cursor:
        for col, default in VOUCHER_COLORS:
            cursor.execute(
                """
                SELECT 1
                FROM information_schema.columns
                WHERE table_name = 'accounting_companysetting'
                  AND column_name = %s
                """,
                [col],
            )
            exists = cursor.fetchone() is not None
            col_q = qn(col)
            if exists:
                cursor.execute(
                    f'UPDATE {table} SET {col_q} = %s WHERE {col_q} IS NULL',
                    [default],
                )
                cursor.execute(
                    f'ALTER TABLE {table} ALTER COLUMN {col_q} SET DEFAULT %s',
                    [default],
                )
                cursor.execute(
                    f'ALTER TABLE {table} ALTER COLUMN {col_q} SET NOT NULL',
                )
            else:
                cursor.execute(
                    f'ALTER TABLE {table} ADD COLUMN {col_q} varchar(7) DEFAULT %s NOT NULL',
                    [default],
                )


def noop_reverse(apps, schema_editor):
    pass


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0130_employee_deduct_social_security'),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name='companysetting',
                    name='payment_voucher_color',
                    field=models.CharField(
                        default='#0d6efd',
                        max_length=7,
                        verbose_name='สีใบสำคัญจ่ายเงิน',
                    ),
                ),
                migrations.AddField(
                    model_name='companysetting',
                    name='receipt_voucher_color',
                    field=models.CharField(
                        default='#059669',
                        max_length=7,
                        verbose_name='สีใบสำคัญรับเงิน',
                    ),
                ),
                migrations.AddField(
                    model_name='companysetting',
                    name='vendor_deposit_color',
                    field=models.CharField(
                        default='#6366F1',
                        max_length=7,
                        verbose_name='สีใบจ่ายเงินมัดจำ',
                    ),
                ),
            ],
            database_operations=[
                migrations.RunPython(ensure_voucher_color_columns, noop_reverse),
            ],
        ),
    ]
