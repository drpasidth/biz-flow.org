from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0203_ai_chat_qa_library'),
    ]

    operations = [
        migrations.AddField(
            model_name='companysetting',
            name='pos_print_font_color',
            field=models.CharField(
                default='#000000',
                help_text='เครื่องพิมพ์สลิปมักไม่พิมพ์สีและเทา — แนะนำสีดำ',
                max_length=7,
                verbose_name='สีตัวอักษรพิมพ์ POS 80 มม.',
            ),
        ),
        migrations.AddField(
            model_name='companysetting',
            name='pos_print_font_size',
            field=models.PositiveSmallIntegerField(
                default=13,
                help_text='ขนาดตัวอักษรหลักของใบกำกับภาษีอย่างย่อเมื่อพิมพ์ม้วน 80 มม. (แนะนำ 12–16)',
                verbose_name='ขนาดตัวอักษรพิมพ์ POS 80 มม. (px)',
            ),
        ),
    ]
