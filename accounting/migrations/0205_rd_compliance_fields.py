from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0204_companysetting_pos_print_font'),
    ]

    operations = [
        migrations.AddField(
            model_name='userprofile',
            name='editor_password',
            field=models.CharField(
                blank=True,
                default='',
                help_text='รหัสสำหรับบันทึก/แก้ไขรายการภาษีและบัญชี แยกจากรหัสเข้าสู่ระบบ ตามประกาศกรมสรรพากรฉบับที่ 89',
                max_length=128,
                verbose_name='รหัสผ่านผู้แก้ไข (แฮช)',
            ),
        ),
        migrations.AddField(
            model_name='invoice',
            name='tax_invoice_print_count',
            field=models.PositiveIntegerField(default=0, verbose_name='จำนวนครั้งที่เปิดพิมพ์ใบกำกับภาษี'),
        ),
        migrations.AddField(
            model_name='invoice',
            name='tax_invoice_original_printed_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='เวลาที่พิมพ์ต้นฉบับใบกำกับภาษี'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='ref_inv_no',
            field=models.CharField(blank=True, default='', max_length=30, verbose_name='เลขที่ใบกำกับเดิม'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='ref_inv_date',
            field=models.DateField(blank=True, null=True, verbose_name='วันที่ใบกำกับเดิม'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='ref_subtotal',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14, verbose_name='มูลค่าตามใบกำกับเดิม'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='ref_vat',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14, verbose_name='ภาษีตามใบกำกับเดิม'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='ref_total',
            field=models.DecimalField(decimal_places=2, default=0, max_digits=14, verbose_name='ยอดรวมตามใบกำกับเดิม'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='print_count',
            field=models.PositiveIntegerField(default=0, verbose_name='จำนวนครั้งที่เปิดพิมพ์'),
        ),
        migrations.AddField(
            model_name='creditdebitnote',
            name='original_printed_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='เวลาที่พิมพ์ต้นฉบับ'),
        ),
    ]
