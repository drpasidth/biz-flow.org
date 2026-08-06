from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0141_ecommercesetting_logo_height'),
    ]

    operations = [
        migrations.AddField(
            model_name='ecommercesetting',
            name='about_title_size',
            field=models.PositiveIntegerField(
                default=34,
                help_text='ขนาดตัวอักษรหัวข้อ About บนหน้าร้าน (แนะนำ 24–72)',
                verbose_name='ขนาดหัวข้อ About (px)',
            ),
        ),
    ]
