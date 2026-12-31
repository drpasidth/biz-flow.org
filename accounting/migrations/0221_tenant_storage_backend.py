import accounting.secret_crypto
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0220_tenant_backup_pack'),
    ]

    operations = [
        migrations.AddField(
            model_name='tenant',
            name='db_backend',
            field=models.CharField(
                choices=[('sqlite', 'SQLite3'), ('postgresql', 'PostgreSQL')],
                default='sqlite',
                help_text='เลือกตอนสร้าง Tenant — SQLite3 ไฟล์ หรือ PostgreSQL แยก',
                max_length=20,
                verbose_name='ที่เก็บข้อมูล (Storage)',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_url',
            field=models.CharField(
                blank=True,
                default='',
                help_text='เช่น postgresql://host:5432/dbname (ไม่ต้องใส่ user/password ใน URL)',
                max_length=500,
                verbose_name='PostgreSQL URL',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_user',
            field=models.CharField(
                blank=True, default='', max_length=150, verbose_name='PostgreSQL username',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_password',
            field=accounting.secret_crypto.EncryptedCharField(
                blank=True, default='', max_length=512, verbose_name='PostgreSQL password',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_host',
            field=models.CharField(
                blank=True, default='', max_length=255, verbose_name='PostgreSQL host',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_port',
            field=models.PositiveIntegerField(
                blank=True, null=True, verbose_name='PostgreSQL port',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_name',
            field=models.CharField(
                blank=True, default='', max_length=150, verbose_name='Database name',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_sqlite_path',
            field=models.CharField(
                blank=True, default='', max_length=500, verbose_name='พาธไฟล์ SQLite3',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_status',
            field=models.CharField(
                blank=True,
                default='',
                help_text='ready / pending / error',
                max_length=20,
                verbose_name='สถานะที่เก็บข้อมูล',
            ),
        ),
        migrations.AddField(
            model_name='tenant',
            name='db_last_error',
            field=models.TextField(
                blank=True, default='', verbose_name='ข้อผิดพลาดที่เก็บข้อมูลล่าสุด',
            ),
        ),
    ]
