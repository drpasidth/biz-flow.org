from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0153_customerdeposit_document_title'),
    ]

    operations = [
        migrations.AddField(
            model_name='customerdeposit',
            name='description',
            field=models.CharField(
                blank=True,
                default='',
                max_length=255,
                verbose_name='รายละเอียด',
            ),
        ),
    ]

