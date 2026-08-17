from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0169_payment_voucher_job_order'),
    ]

    operations = [
        migrations.AddField(
            model_name='companysetting',
            name='delivery_note_numbering_mode',
            field=models.CharField(
                choices=[('auto', 'อัตโนมัติ (Auto)'), ('manual', 'กำหนดเอง (Manual)')],
                default='auto',
                max_length=10,
                verbose_name='เลขที่ใบส่งของ',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='quotation_number_prefix',
            field=models.CharField(blank=True, default='QT', max_length=20, verbose_name='Prefix ใบเสนอราคา'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='invoice_number_prefix',
            field=models.CharField(blank=True, default='INV', max_length=20, verbose_name='Prefix ใบกำกับภาษี'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='receipt_number_prefix',
            field=models.CharField(blank=True, default='REC', max_length=20, verbose_name='Prefix ใบเสร็จรับเงิน'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='delivery_note_number_prefix',
            field=models.CharField(blank=True, default='DN', max_length=20, verbose_name='Prefix ใบส่งของ'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='quotation_number_format',
            field=models.CharField(
                blank=True,
                default='{PREFIX}{SEQ}',
                help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
                max_length=60,
                verbose_name='Format ใบเสนอราคา',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='invoice_number_format',
            field=models.CharField(
                blank=True,
                default='{PREFIX}{SEQ}',
                help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
                max_length=60,
                verbose_name='Format ใบกำกับภาษี',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='receipt_number_format',
            field=models.CharField(
                blank=True,
                default='{PREFIX}{SEQ}',
                help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
                max_length=60,
                verbose_name='Format ใบเสร็จรับเงิน',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='delivery_note_number_format',
            field=models.CharField(
                blank=True,
                default='{PREFIX}{SEQ}',
                help_text='ใช้ {PREFIX} {YYYY} {YY} {MM} {DD} {SEQ}',
                max_length=60,
                verbose_name='Format ใบส่งของ',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='quotation_number_digits',
            field=models.PositiveSmallIntegerField(
                choices=[(4, '4 หลัก'), (5, '5 หลัก')],
                default=5,
                verbose_name='หลัก Running ใบเสนอราคา',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='invoice_number_digits',
            field=models.PositiveSmallIntegerField(
                choices=[(4, '4 หลัก'), (5, '5 หลัก')],
                default=5,
                verbose_name='หลัก Running ใบกำกับภาษี',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='receipt_number_digits',
            field=models.PositiveSmallIntegerField(
                choices=[(4, '4 หลัก'), (5, '5 หลัก')],
                default=5,
                verbose_name='หลัก Running ใบเสร็จรับเงิน',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='delivery_note_number_digits',
            field=models.PositiveSmallIntegerField(
                choices=[(4, '4 หลัก'), (5, '5 หลัก')],
                default=5,
                verbose_name='หลัก Running ใบส่งของ',
            ),
        ),
        migrations.AlterField(
            model_name='companysetting',
            name='invoice_numbering_mode',
            field=models.CharField(
                choices=[('auto', 'อัตโนมัติ (Auto)'), ('manual', 'กำหนดเอง (Manual)')],
                default='auto',
                max_length=10,
                verbose_name='เลขที่ใบกำกับภาษี',
            ),
        ),
        migrations.AddField(
            model_name='invoice',
            name='delivery_note_no',
            field=models.CharField(blank=True, default='', max_length=40, verbose_name='เลขที่ใบส่งของ'),
        ),
    ]
