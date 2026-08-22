from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0190_appsetting_trial_promo'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='ai_ocr_webhook_url',
            field=models.URLField(
                blank=True,
                default='',
                help_text='n8n webhook สำหรับอ่านใบเสร็จ/ใบกำกับ → แนะนำการลงบัญชี (HTTPS เท่านั้น)',
                max_length=500,
                verbose_name='AI-OCR Webhook URL',
            ),
        ),
    ]
