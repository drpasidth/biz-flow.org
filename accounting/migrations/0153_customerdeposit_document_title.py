from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0152_update_quick_tutorials_ui'),
    ]

    operations = [
        migrations.AddField(
            model_name='customerdeposit',
            name='document_title',
            field=models.CharField(
                blank=True,
                default='ใบรับเงินมัดจำ',
                max_length=120,
                verbose_name='ชื่อเอกสาร',
            ),
        ),
    ]
