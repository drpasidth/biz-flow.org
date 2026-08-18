import accounting.models
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0172_package_ai_ocr_journal_feature'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='AiOcrSavedDocument',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('file', models.FileField(upload_to=accounting.models.ai_ocr_saved_upload_to)),
                ('original_name', models.CharField(max_length=255)),
                ('content_type', models.CharField(blank=True, max_length=100)),
                ('note', models.CharField(blank=True, default='', max_length=255)),
                ('status', models.CharField(
                    choices=[('saved', 'รอทำรายการ'), ('processed', 'ทำรายการแล้ว')],
                    db_index=True,
                    default='saved',
                    max_length=20,
                )),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('processed_at', models.DateTimeField(blank=True, null=True)),
                ('tenant', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='ai_ocr_saved_documents',
                    to='accounting.tenant',
                )),
                ('uploaded_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='ai_ocr_saved_documents',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                'verbose_name': 'เอกสาร AI-OCR ที่บันทึกค้าง',
                'verbose_name_plural': 'เอกสาร AI-OCR ที่บันทึกค้าง',
                'ordering': ['-created_at', '-id'],
            },
        ),
    ]
