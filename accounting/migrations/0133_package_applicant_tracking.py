# Generated manually for package applicant CRM

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('accounting', '0132_tenant_signup_note'),
    ]

    operations = [
        migrations.AddField(
            model_name='tenant',
            name='expiry_warn_60d_sent_for',
            field=models.DateField(
                blank=True,
                null=True,
                verbose_name='ส่งแจ้งเตือน 60 วันแล้วสำหรับวันหมดอายุ',
            ),
        ),
        migrations.CreateModel(
            name='PackageApplicant',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('status', models.CharField(choices=[('pending_approval', 'รออนุมัติ'), ('active_trial', 'ทดลองใช้'), ('active_paid', 'ใช้งาน (ชำระแล้ว)'), ('expiring_soon', 'ใกล้หมดอายุ'), ('expired', 'หมดอายุ'), ('locked', 'ถูกล็อก'), ('rejected', 'ปฏิเสธ'), ('inactive', 'ปิดใช้งาน')], db_index=True, default='pending_approval', max_length=30)),
                ('company_name', models.CharField(blank=True, default='', max_length=255)),
                ('address', models.TextField(blank=True, default='')),
                ('tax_id', models.CharField(blank=True, default='', max_length=50)),
                ('first_name', models.CharField(blank=True, default='', max_length=150)),
                ('last_name', models.CharField(blank=True, default='', max_length=150)),
                ('email', models.EmailField(blank=True, default='', max_length=254)),
                ('phone', models.CharField(blank=True, default='', max_length=40)),
                ('note', models.TextField(blank=True, default='')),
                ('package_name', models.CharField(blank=True, default='', max_length=100)),
                ('package_code', models.CharField(blank=True, default='', max_length=30)),
                ('trial_ends_at', models.DateTimeField(blank=True, null=True)),
                ('expiry_date', models.DateField(blank=True, db_index=True, null=True)),
                ('approved_at', models.DateTimeField(blank=True, null=True)),
                ('last_renewed_at', models.DateTimeField(blank=True, null=True)),
                ('expiry_warn_60d_sent_for', models.DateField(blank=True, null=True, verbose_name='ส่งแจ้งเตือน 60 วันแล้วสำหรับวันหมดอายุ')),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('package', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='applicants', to='accounting.package')),
                ('tenant', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='package_applicant', to='accounting.tenant')),
                ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='package_applicants', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'ผู้สมัครใช้งาน',
                'verbose_name_plural': 'ผู้สมัครใช้งาน',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.CreateModel(
            name='PackageApplicantEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('event_type', models.CharField(choices=[('submitted', 'ส่งคำขอสมัคร'), ('approved', 'อนุมัติใช้งาน'), ('rejected', 'ปฏิเสธ'), ('trial_started', 'เริ่มทดลองใช้'), ('renew_requested', 'ขอต่ออายุ/อัปเกรด'), ('payment_submitted', 'ส่งสลิปชำระเงิน'), ('payment_approved', 'อนุมัติการชำระเงิน'), ('payment_rejected', 'ปฏิเสธการชำระเงิน'), ('package_changed', 'เปลี่ยนแพ็กเกจ'), ('expiry_warn_60d', 'แจ้งเตือนใกล้หมดอายุ (<60 วัน)'), ('expired', 'หมดอายุ'), ('locked', 'ถูกล็อก'), ('note', 'บันทึกภายใน')], db_index=True, max_length=40)),
                ('title', models.CharField(max_length=255)),
                ('detail', models.TextField(blank=True, default='')),
                ('package_name', models.CharField(blank=True, default='', max_length=100)),
                ('amount', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('applicant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='events', to='accounting.packageapplicant')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='package_applicant_events', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'verbose_name': 'ประวัติผู้สมัครใช้งาน',
                'verbose_name_plural': 'ประวัติผู้สมัครใช้งาน',
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.AddIndex(
            model_name='packageapplicant',
            index=models.Index(fields=['status', '-created_at'], name='accounting__status_8f7b0c_idx'),
        ),
        migrations.AddIndex(
            model_name='packageapplicant',
            index=models.Index(fields=['expiry_date', 'status'], name='accounting__expiry__a1b2c3_idx'),
        ),
    ]
