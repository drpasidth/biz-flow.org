# Generated manually for optional WHT attachment sequence number

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0156_customer_supplier_contact_name'),
    ]

    operations = [
        migrations.AddField(
            model_name='withholdingtaxcertificate',
            name='attachment_seq_no',
            field=models.CharField(
                blank=True,
                default='',
                help_text='เว้นว่างได้ — ใส่เมื่อต้องการระบุลำดับบนใบแนบ',
                max_length=30,
                verbose_name='ลำดับที่ในใบแนบ',
            ),
        ),
    ]
