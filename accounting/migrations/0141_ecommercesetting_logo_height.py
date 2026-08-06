from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0140_product_online_show_cart'),
    ]

    operations = [
        migrations.AddField(
            model_name='ecommercesetting',
            name='logo_height',
            field=models.PositiveSmallIntegerField(
                default=36,
                help_text='ความสูงโลโก้บนแถบหัวหน้าร้าน (แนะนำ 24–96)',
                verbose_name='ความสูงโลโก้ (px)',
            ),
        ),
    ]
