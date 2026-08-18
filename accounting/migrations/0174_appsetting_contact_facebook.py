# Add Facebook contact URL for public homepage

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0173_ai_ocr_saved_document'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='contact_facebook',
            field=models.URLField(
                blank=True,
                default='',
                help_text='ลิงก์เพจ Facebook สำหรับแสดงบนหน้า Home',
                max_length=255,
                verbose_name='Facebook Page URL',
            ),
        ),
    ]
