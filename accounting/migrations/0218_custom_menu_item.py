from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0217_storefront_block_hero_images'),
    ]

    operations = [
        migrations.CreateModel(
            name='CustomMenuItem',
            fields=[
                ('id', models.AutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('label', models.CharField(max_length=120, verbose_name='ชื่อเมนู')),
                ('url', models.CharField(blank=True, default='', help_text='https://... หรือ /journals/ (ระบบจะเติม slug tenant ให้)', max_length=500, verbose_name='ลิงก์')),
                ('nav_key', models.CharField(blank=True, default='', help_text='ถ้าเลือก จะใช้แทนลิงก์ด้านบน', max_length=80, verbose_name='ลิงก์ในระบบ')),
                ('icon', models.CharField(blank=True, default='bookmark', help_text='เช่น bookmark, graph-up, link-45deg', max_length=40, verbose_name='ไอคอน (Bootstrap Icons)')),
                ('sort_order', models.PositiveIntegerField(default=0)),
                ('open_new_tab', models.BooleanField(default=False, verbose_name='เปิดแท็บใหม่')),
                ('is_active', models.BooleanField(default=True, verbose_name='แสดงในเมนู')),
                ('tenant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='custom_menu_items', to='accounting.tenant')),
            ],
            options={
                'verbose_name': 'เมนูกำหนดเอง',
                'verbose_name_plural': 'เมนูกำหนดเอง',
                'ordering': ['sort_order', 'id'],
            },
        ),
    ]
