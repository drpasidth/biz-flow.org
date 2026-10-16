from datetime import time

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('accounting', '0219_sidebar_custom_menu'),
    ]

    operations = [
        migrations.AlterField(
            model_name='tenantactivitylog',
            name='category',
            field=models.CharField(
                choices=[
                    ('user', 'ผู้ใช้'),
                    ('account', 'ผังบัญชี'),
                    ('package', 'แพ็กเกจ'),
                    ('document', 'เอกสาร'),
                    ('backup', 'สำรองข้อมูล'),
                ],
                db_index=True,
                max_length=20,
            ),
        ),
        migrations.CreateModel(
            name='TenantBackupSchedule',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('enabled', models.BooleanField(default=False, verbose_name='เปิด export อัตโนมัติ')),
                ('frequency', models.CharField(
                    choices=[('daily', 'รายวัน'), ('weekly', 'รายสัปดาห์'), ('monthly', 'รายเดือน')],
                    default='weekly',
                    max_length=20,
                    verbose_name='ความถี่',
                )),
                ('weekday', models.PositiveSmallIntegerField(
                    blank=True,
                    help_text='ใช้เมื่อความถี่ = รายสัปดาห์',
                    null=True,
                    verbose_name='วันในสัปดาห์ (1=จันทร์ … 7=อาทิตย์)',
                )),
                ('day_of_month', models.PositiveSmallIntegerField(
                    blank=True,
                    help_text='ใช้เมื่อความถี่ = รายเดือน',
                    null=True,
                    verbose_name='วันที่ในเดือน (1–28)',
                )),
                ('schedule_time', models.TimeField(
                    default=time(2, 0),
                    verbose_name='เวลา (โซนเวลาเซิร์ฟเวอร์)',
                )),
                ('keep_copies', models.PositiveSmallIntegerField(
                    default=7,
                    help_text='เมื่อเกินจะลบไฟล์เก่าที่สุดของ Tenant นี้',
                    verbose_name='จำนวนไฟล์ที่เก็บไว้สูงสุด',
                )),
                ('include_media', models.BooleanField(default=True, verbose_name='รวมไฟล์แนบ / สื่อ')),
                ('last_run_at', models.DateTimeField(blank=True, null=True, verbose_name='รันล่าสุด')),
                ('next_run_at', models.DateTimeField(blank=True, null=True, verbose_name='รันครั้งถัดไป')),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('tenant', models.OneToOneField(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='backup_schedule',
                    to='accounting.tenant',
                    verbose_name='Tenant',
                )),
                ('updated_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='tenant_backup_schedules_updated',
                    to=settings.AUTH_USER_MODEL,
                )),
            ],
            options={
                'verbose_name': 'กำหนดเวลาสำรอง Tenant',
                'verbose_name_plural': 'กำหนดเวลาสำรอง Tenant',
            },
        ),
        migrations.CreateModel(
            name='TenantBackupLog',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('trigger', models.CharField(
                    choices=[
                        ('manual', 'ลูกค้าสำรองเอง'),
                        ('scheduled', 'ตามกำหนดเวลา'),
                        ('platform', 'ระดับแพลตฟอร์ม'),
                    ],
                    default='manual',
                    max_length=20,
                )),
                ('status', models.CharField(
                    choices=[
                        ('queued', 'รอคิว'),
                        ('running', 'กำลังสำรอง'),
                        ('success', 'สำเร็จ'),
                        ('failed', 'ไม่สำเร็จ'),
                    ],
                    db_index=True,
                    default='queued',
                    max_length=20,
                )),
                ('requested_by_username', models.CharField(blank=True, default='', max_length=150)),
                ('started_at', models.DateTimeField(blank=True, null=True)),
                ('finished_at', models.DateTimeField(blank=True, null=True)),
                ('filename', models.CharField(blank=True, default='', max_length=255)),
                ('relative_path', models.CharField(
                    blank=True,
                    default='',
                    help_text='พาธสัมพัทธ์ภายใต้ MEDIA_ROOT',
                    max_length=500,
                )),
                ('size_bytes', models.BigIntegerField(default=0)),
                ('sha256', models.CharField(blank=True, default='', max_length=64)),
                ('include_media', models.BooleanField(default=True)),
                ('scope_summary', models.TextField(
                    blank=True,
                    default='',
                    help_text='สรุปขอบเขตสำหรับผู้ตรวจประเมิน',
                )),
                ('manifest', models.JSONField(blank=True, default=dict)),
                ('error_message', models.TextField(blank=True, default='')),
                ('download_count', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('requested_by', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='tenant_backup_requests',
                    to=settings.AUTH_USER_MODEL,
                )),
                ('tenant', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='backup_logs',
                    to='accounting.tenant',
                    verbose_name='Tenant',
                )),
            ],
            options={
                'verbose_name': 'Backup log (Tenant)',
                'verbose_name_plural': 'Backup log (Tenant)',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='tenantbackuplog',
            index=models.Index(fields=['tenant', '-created_at'], name='accounting__tenant__b1c8a0_idx'),
        ),
        migrations.AddIndex(
            model_name='tenantbackuplog',
            index=models.Index(fields=['tenant', 'status', '-created_at'], name='accounting__tenant__7f2e1d_idx'),
        ),
    ]
