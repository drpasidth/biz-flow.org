# Generated manually for combined billing note + receipt allocations

from django.db import migrations, models
import django.db.models.deletion
from decimal import Decimal


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0159_userprofile_login_password'),
    ]

    operations = [
        migrations.AddField(
            model_name='receipt',
            name='is_combined',
            field=models.BooleanField(default=False, verbose_name='ใบเสร็จรวมหลายใบกำกับ'),
        ),
        migrations.CreateModel(
            name='ReceiptAllocation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                ('line_no', models.PositiveIntegerField(default=1)),
                ('invoice', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='receipt_allocations',
                    to='accounting.invoice',
                )),
                ('receipt', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='allocations',
                    to='accounting.receipt',
                )),
            ],
            options={
                'ordering': ['line_no', 'id'],
                'unique_together': {('receipt', 'invoice')},
            },
        ),
        migrations.CreateModel(
            name='CombinedBillingNote',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('bn_no', models.CharField(max_length=30, verbose_name='เลขที่ใบวางบิลรวม')),
                ('bdate', models.DateField(verbose_name='วันที่')),
                ('due_date', models.DateField(blank=True, null=True, verbose_name='กำหนดชำระ')),
                ('total', models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=14)),
                ('note', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('customer', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='combined_billing_notes',
                    to='accounting.customer',
                )),
                ('tenant', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='combined_billing_notes',
                    to='accounting.tenant',
                    verbose_name='Tenant',
                )),
            ],
            options={
                'verbose_name': 'ใบวางบิลรวม',
                'verbose_name_plural': 'ใบวางบิลรวม',
                'ordering': ['-id'],
                'unique_together': {('tenant', 'bn_no')},
            },
        ),
        migrations.CreateModel(
            name='CombinedBillingNoteLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                ('line_no', models.PositiveIntegerField(default=1)),
                ('billing_note', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='lines',
                    to='accounting.combinedbillingnote',
                )),
                ('invoice', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='billing_note_lines',
                    to='accounting.invoice',
                )),
            ],
            options={
                'ordering': ['line_no', 'id'],
                'unique_together': {('billing_note', 'invoice')},
            },
        ),
    ]
