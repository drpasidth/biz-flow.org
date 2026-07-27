from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0099_purchase_doc_kind_withholding'),
    ]

    operations = [
        migrations.AddField(
            model_name='withholdingtaxcertificate',
            name='show_signature',
            field=models.BooleanField(
                default=True,
                help_text='แสดงลายเซ็นจากตั้งค่าบริษัทบนหนังสือรับรอง',
                verbose_name='ลงลายเซ็นอิเล็กทรอนิกส์',
            ),
        ),
        migrations.AddField(
            model_name='withholdingtaxcertificate',
            name='show_stamp',
            field=models.BooleanField(
                default=True,
                help_text='แสดงตรายางจากตั้งค่าบริษัทบนหนังสือรับรอง',
                verbose_name='ประทับตรายาง',
            ),
        ),
    ]
