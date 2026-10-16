# Generated manually for StorefrontBlock drag-drop layout

from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0215_etax_pdfa3_digital_signature'),
    ]

    operations = [
        migrations.CreateModel(
            name='StorefrontBlock',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('storefront_style', models.CharField(db_index=True, default='software', help_text='มักเป็น software — แยกบล็อกตามสไตล์หน้าร้าน', max_length=30)),
                ('page_key', models.CharField(db_index=True, default='home', max_length=40)),
                ('block_type', models.CharField(choices=[('hero', 'Hero / หัวแบนเนอร์'), ('heading', 'หัวข้อส่วน'), ('text', 'ข้อความ'), ('image', 'รูปภาพ'), ('features', 'คุณสมบัติ (การ์ด)'), ('products', 'แพ็กเกจสินค้า'), ('contact', 'ติดต่อเรา'), ('cta', 'ปุ่มเรียกใช้'), ('spacer', 'ช่องว่าง')], max_length=30)),
                ('sort_order', models.PositiveIntegerField(default=0)),
                ('is_visible', models.BooleanField(default=True)),
                ('title', models.CharField(blank=True, default='', max_length=255)),
                ('title_en', models.CharField(blank=True, default='', max_length=255)),
                ('subtitle', models.CharField(blank=True, default='', max_length=500)),
                ('subtitle_en', models.CharField(blank=True, default='', max_length=500)),
                ('body', models.TextField(blank=True, default='')),
                ('body_en', models.TextField(blank=True, default='')),
                ('image', models.ImageField(blank=True, null=True, upload_to='ecommerce/blocks/')),
                ('link_url', models.CharField(blank=True, default='', max_length=500)),
                ('link_label', models.CharField(blank=True, default='', max_length=120)),
                ('link_label_en', models.CharField(blank=True, default='', max_length=120)),
                ('settings', models.JSONField(blank=True, default=dict)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('tenant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='storefront_blocks', to='accounting.tenant')),
            ],
            options={
                'verbose_name': 'บล็อกเลย์เอาต์หน้าร้าน',
                'verbose_name_plural': 'บล็อกเลย์เอาต์หน้าร้าน',
                'ordering': ['sort_order', 'id'],
            },
        ),
        migrations.AddIndex(
            model_name='storefrontblock',
            index=models.Index(fields=['tenant', 'storefront_style', 'page_key', 'sort_order'], name='accounting__tenant__7f2b1a_idx'),
        ),
    ]
