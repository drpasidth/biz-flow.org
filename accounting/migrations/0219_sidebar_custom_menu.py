from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0218_custom_menu_item'),
    ]

    operations = [
        migrations.AddField(
            model_name='companysetting',
            name='sidebar_hidden_nav_keys',
            field=models.JSONField(blank=True, default=list, help_text='รายการ nav key ที่ไม่แสดงใน sidebar', verbose_name='รายการเมนูที่ซ่อน'),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='sidebar_menu_customized',
            field=models.BooleanField(default=False, help_text='เมื่อเปิด จะซ่อนรายการเมนูที่ไม่ได้เลือกในแถบด้านซ้าย', verbose_name='ใช้ Custom Menu'),
        ),
        migrations.DeleteModel(
            name='CustomMenuItem',
        ),
    ]
