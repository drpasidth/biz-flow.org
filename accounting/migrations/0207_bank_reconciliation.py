# Generated manually for bank reconciliation feature

import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


def add_bank_recon_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.filter(code__in={'business', 'enterprise'}):
        feature_keys = list(package.feature_keys or [])
        if 'bank_reconciliation' not in feature_keys:
            feature_keys.append('bank_reconciliation')
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


def remove_bank_recon_feature(apps, schema_editor):
    Package = apps.get_model('accounting', 'Package')
    for package in Package.objects.all():
        feature_keys = [k for k in (package.feature_keys or []) if k != 'bank_reconciliation']
        if feature_keys != list(package.feature_keys or []):
            package.feature_keys = feature_keys
            package.save(update_fields=['feature_keys'])


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('accounting', '0206_appsetting_show_rd_software_notice'),
    ]

    operations = [
        migrations.CreateModel(
            name='BankReconciliation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('statement_date', models.DateField(verbose_name='วันที่ Statement')),
                ('statement_ending_balance', models.DecimalField(decimal_places=2, max_digits=14, verbose_name='ยอดตาม Statement')),
                ('book_balance', models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=14, verbose_name='ยอดตามบัญชี (ณ วัน Statement)')),
                ('status', models.CharField(choices=[('draft', 'ร่าง'), ('completed', 'กระทบยอดแล้ว'), ('void', 'ยกเลิก')], db_index=True, default='draft', max_length=20)),
                ('note', models.TextField(blank=True, default='', verbose_name='หมายเหตุ')),
                ('statement_file', models.FileField(blank=True, null=True, upload_to='bank_statements/%Y/%m/', verbose_name='ไฟล์ Statement')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('completed_at', models.DateTimeField(blank=True, null=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('account', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='bank_reconciliations', to='accounting.account', verbose_name='บัญชีเงินฝากธนาคาร')),
                ('completed_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='bank_reconciliations_completed', to=settings.AUTH_USER_MODEL)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='bank_reconciliations_created', to=settings.AUTH_USER_MODEL)),
                ('tenant', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='bank_reconciliations', to='accounting.tenant')),
            ],
            options={
                'verbose_name': 'งบกระทบยอดธนาคาร',
                'verbose_name_plural': 'งบกระทบยอดธนาคาร',
                'ordering': ['-statement_date', '-id'],
            },
        ),
        migrations.CreateModel(
            name='BankReconciliationAdjustment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('adj_type', models.CharField(choices=[('outstanding_deposit', 'เงินฝากระหว่างทาง (+)'), ('outstanding_check', 'เช็คค้างจ่าย (−)'), ('bank_charge', 'ค่าธรรมเนียมธนาคาร (−)'), ('bank_interest', 'ดอกเบี้ยรับ (+)'), ('other_add', 'รายการอื่นบวก (+)'), ('other_sub', 'รายการอื่นลบ (−)')], default='outstanding_deposit', max_length=30, verbose_name='ประเภท')),
                ('adj_date', models.DateField(blank=True, null=True, verbose_name='วันที่')),
                ('description', models.CharField(max_length=255, verbose_name='รายละเอียด')),
                ('amount', models.DecimalField(decimal_places=2, help_text='ใส่จำนวนบวกเสมอ — ทิศทางบวก/ลบขึ้นกับประเภท', max_digits=14, verbose_name='จำนวนเงิน')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('reconciliation', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='adjustments', to='accounting.bankreconciliation')),
            ],
            options={
                'verbose_name': 'รายการปรับกระทบยอด',
                'verbose_name_plural': 'รายการปรับกระทบยอด',
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='BankClearedLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('cleared_at', models.DateTimeField(auto_now_add=True)),
                ('journal_line', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='bank_clears', to='accounting.journalline')),
                ('reconciliation', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='cleared_lines', to='accounting.bankreconciliation')),
            ],
            options={
                'verbose_name': 'รายการกระทบยอดแล้ว',
                'verbose_name_plural': 'รายการกระทบยอดแล้ว',
            },
        ),
        migrations.AddIndex(
            model_name='bankreconciliation',
            index=models.Index(fields=['tenant', 'account', '-statement_date'], name='accounting__tenant__5b2c01_idx'),
        ),
        migrations.AddIndex(
            model_name='bankreconciliation',
            index=models.Index(fields=['tenant', 'status'], name='accounting__tenant__8e4a12_idx'),
        ),
        migrations.AddIndex(
            model_name='bankclearedline',
            index=models.Index(fields=['journal_line'], name='accounting__journal_9f3b21_idx'),
        ),
        migrations.AlterUniqueTogether(
            name='bankclearedline',
            unique_together={('reconciliation', 'journal_line')},
        ),
        migrations.RunPython(add_bank_recon_feature, remove_bank_recon_feature),
    ]
