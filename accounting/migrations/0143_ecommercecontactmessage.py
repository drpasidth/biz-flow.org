from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0142_ecommercesetting_about_title_size'),
    ]

    operations = [
        migrations.CreateModel(
            name='EcommerceContactMessage',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=120)),
                ('email', models.EmailField(max_length=254)),
                ('phone', models.CharField(blank=True, default='', max_length=40)),
                ('subject', models.CharField(blank=True, default='', max_length=200)),
                ('message', models.TextField()),
                ('is_read', models.BooleanField(default=False)),
                ('email_sent', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('tenant', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='ecommerce_contact_messages',
                    to='accounting.tenant',
                )),
            ],
            options={
                'verbose_name': 'ข้อความติดต่อ E-Shop',
                'verbose_name_plural': 'ข้อความติดต่อ E-Shop',
                'ordering': ['-created_at'],
                'indexes': [
                    models.Index(fields=['tenant', '-created_at'], name='accounting__tenant__ecom_c_idx'),
                ],
            },
        ),
    ]
