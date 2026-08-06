# Generated manually for virtual journal staging (is_posted)

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('accounting', '0144_userprofile_multi_tenant_superuser_admin'),
    ]

    operations = [
        migrations.AddField(
            model_name='journal',
            name='is_posted',
            field=models.BooleanField(db_index=True, default=True, verbose_name='ลงสมุดจริงแล้ว'),
        ),
        migrations.AddField(
            model_name='journal',
            name='posted_at',
            field=models.DateTimeField(blank=True, null=True, verbose_name='เวลา Post'),
        ),
        migrations.AddField(
            model_name='journal',
            name='posted_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='posted_journals',
                to=settings.AUTH_USER_MODEL,
                verbose_name='ผู้ Post',
            ),
        ),
        migrations.AddField(
            model_name='journal',
            name='created_by',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='created_journals',
                to=settings.AUTH_USER_MODEL,
                verbose_name='ผู้สร้าง',
            ),
        ),
    ]
