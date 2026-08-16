# Generated manually for installment billing plans

from django.db import migrations, models
import django.db.models.deletion
from decimal import Decimal


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0160_combined_billing_receipt'),
    ]

    operations = [
        migrations.CreateModel(
            name='SalesContract',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('contract_no', models.CharField(max_length=30, verbose_name='เลขที่แผน')),
                ('title', models.CharField(max_length=255, verbose_name='ชื่อแผน / โครงการ')),
                ('contract_date', models.DateField(verbose_name='วันที่แผน')),
                ('total', models.DecimalField(decimal_places=2, max_digits=14, verbose_name='ยอดรวมทั้งสัญญา')),
                ('use_vat', models.BooleanField(default=True, verbose_name='คิด VAT')),
                ('doc_mode', models.CharField(
                    choices=[
                        ('billing_note', 'แบ่งจ่ายใบวางบิล'),
                        ('tax_invoice', 'แบ่งจ่ายใบส่งสินค้า / ใบแจ้งหนี้ / ใบกำกับภาษี'),
                        ('invoice_receipt', 'แบ่งจ่ายใบกำกับภาษี / ใบเสร็จรับเงิน'),
                    ],
                    default='tax_invoice',
                    max_length=30,
                    verbose_name='รูปแบบเอกสารต่องวด',
                )),
                ('status', models.CharField(
                    choices=[
                        ('draft', 'แบบร่าง'),
                        ('active', 'ใช้งาน'),
                        ('completed', 'ครบงวดแล้ว'),
                        ('cancelled', 'ยกเลิก'),
                    ],
                    default='active',
                    max_length=20,
                )),
                ('project_name', models.CharField(blank=True, default='', max_length=255)),
                ('reference_doc', models.CharField(blank=True, default='', max_length=255)),
                ('note', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('customer', models.ForeignKey(
                    on_delete=django.db.models.deletion.PROTECT,
                    related_name='sales_contracts',
                    to='accounting.customer',
                )),
                ('tenant', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='sales_contracts',
                    to='accounting.tenant',
                )),
            ],
            options={
                'verbose_name': 'แผนเรียกเก็บเป็นงวด',
                'verbose_name_plural': 'แผนเรียกเก็บเป็นงวด',
                'ordering': ['-id'],
                'unique_together': {('tenant', 'contract_no')},
            },
        ),
        migrations.CreateModel(
            name='InstallmentLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('seq', models.PositiveIntegerField(verbose_name='ลำดับงวด')),
                ('label', models.CharField(blank=True, default='', max_length=255, verbose_name='ชื่องวด')),
                ('due_date', models.DateField(verbose_name='กำหนดเรียกเก็บ')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=14, verbose_name='ยอดงวด')),
                ('doc_mode', models.CharField(
                    blank=True,
                    choices=[
                        ('billing_note', 'แบ่งจ่ายใบวางบิล'),
                        ('tax_invoice', 'แบ่งจ่ายใบส่งสินค้า / ใบแจ้งหนี้ / ใบกำกับภาษี'),
                        ('invoice_receipt', 'แบ่งจ่ายใบกำกับภาษี / ใบเสร็จรับเงิน'),
                    ],
                    default='',
                    max_length=30,
                    verbose_name='รูปแบบเอกสาร (ว่าง=ใช้ของแผน)',
                )),
                ('status', models.CharField(
                    choices=[
                        ('planned', 'รอออกเอกสาร'),
                        ('billed', 'ออกเอกสารแล้ว'),
                        ('paid', 'รับชำระแล้ว'),
                        ('skipped', 'ข้าม'),
                    ],
                    default='planned',
                    max_length=20,
                )),
                ('issued_at', models.DateField(blank=True, null=True)),
                ('note', models.TextField(blank=True, default='')),
                ('contract', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='installments',
                    to='accounting.salescontract',
                )),
                ('invoice', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='installment_lines',
                    to='accounting.invoice',
                )),
                ('receipt', models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name='installment_lines',
                    to='accounting.receipt',
                )),
            ],
            options={
                'verbose_name': 'งวดเรียกเก็บ',
                'verbose_name_plural': 'งวดเรียกเก็บ',
                'ordering': ['seq', 'id'],
                'unique_together': {('contract', 'seq')},
            },
        ),
    ]
