from django.db import migrations, models
import django.db.models.deletion


def mark_existing_settings_active(apps, schema_editor):
    EcommerceSetting = apps.get_model('accounting', 'EcommerceSetting')
    EcommerceSetting.objects.all().update(is_active_style=True)


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0191_appsetting_ai_ocr_webhook'),
    ]

    operations = [
        migrations.AddField(
            model_name='ecommercesetting',
            name='storefront_style',
            field=models.CharField(
                choices=[
                    ('editorial', 'Editorial / Luxury (รูปแบบเดิม)'),
                    ('fresh_market', 'Fresh Market (ตามแบบ 137.184.86.182:8001)'),
                ],
                default='editorial',
                max_length=30,
                verbose_name='รูปแบบหน้าร้าน',
            ),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='is_active_style',
            field=models.BooleanField(default=False, verbose_name='รูปแบบที่ใช้งานอยู่'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_1_image',
            field=models.ImageField(blank=True, null=True, upload_to='ecommerce/carousel/'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_1_order',
            field=models.PositiveIntegerField(default=1, verbose_name='ลำดับสไลด์ 1'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_1_subtitle',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_1_subtitle_en',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_1_title',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_1_title_en',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_2_image',
            field=models.ImageField(blank=True, null=True, upload_to='ecommerce/carousel/'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_2_order',
            field=models.PositiveIntegerField(default=2, verbose_name='ลำดับสไลด์ 2'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_2_subtitle',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_2_subtitle_en',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_2_title',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_2_title_en',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_3_image',
            field=models.ImageField(blank=True, null=True, upload_to='ecommerce/carousel/'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_3_order',
            field=models.PositiveIntegerField(default=3, verbose_name='ลำดับสไลด์ 3'),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_3_subtitle',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_3_subtitle_en',
            field=models.CharField(blank=True, default='', max_length=255),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_3_title',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_3_title_en',
            field=models.CharField(blank=True, default='', max_length=160),
        ),
        migrations.AddField(
            model_name='ecommercesetting',
            name='carousel_interval_ms',
            field=models.PositiveIntegerField(
                default=3000,
                help_text='เวลาแสดงต่อสไลด์ เช่น 3000 = 3 วินาที',
                verbose_name='ความเร็วเลื่อนสไลด์ (ms)',
            ),
        ),
        migrations.AlterField(
            model_name='ecommercesetting',
            name='tenant',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='ecommerce_settings',
                to='accounting.tenant',
            ),
        ),
        migrations.RunPython(mark_existing_settings_active, migrations.RunPython.noop),
        migrations.AddConstraint(
            model_name='ecommercesetting',
            constraint=models.UniqueConstraint(
                fields=('tenant', 'storefront_style'),
                name='uniq_ecommerce_setting_tenant_style',
            ),
        ),
    ]
