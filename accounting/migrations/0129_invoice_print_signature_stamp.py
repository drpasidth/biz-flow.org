from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0128_invoice_salesperson'),
    ]

    operations = [
        migrations.AddField(
            model_name='invoice',
            name='print_signature',
            field=models.BooleanField(
                default=True,
                help_text='แสดงลายเซ็นบริษัทบนใบกำกับ ใบวางบิล ใบส่งของ และใบเสร็จ',
                verbose_name='พิมพ์ลายเซ็นบนเอกสาร',
            ),
        ),
        migrations.AddField(
            model_name='invoice',
            name='print_stamp',
            field=models.BooleanField(
                default=True,
                help_text='แสดงตรายางบริษัทบนใบกำกับ ใบวางบิล ใบส่งของ และใบเสร็จ',
                verbose_name='พิมพ์ตรายางบนเอกสาร',
            ),
        ),
    ]
