# Payment vouchers — pay from any cash/bank account with installment history

import accounting.models
import django.db.models.deletion
from decimal import Decimal
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0163_package_petty_cash_feature'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='PaymentVoucher',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('voucher_no', models.CharField(max_length=30, verbose_name='เลขที่ใบสำคัญ')),
                ('vdate', models.DateField(verbose_name='วันที่')),
                ('kind', models.CharField(choices=[('expense', 'จ่ายค่าใช้จ่าย'), ('ap', 'จ่ายเจ้าหนี้')], default='expense', max_length=20)),
                ('payee_name', models.CharField(blank=True, max_length=120, verbose_name='ผู้รับเงิน')),
                ('requester_name', models.CharField(blank=True, max_length=120, verbose_name='ผู้ขอเบิก')),
                ('approved_by_name', models.CharField(blank=True, max_length=120, verbose_name='ผู้อนุมัติ')),
                ('total_amount', models.DecimalField(decimal_places=2, max_digits=14, verbose_name='ยอดที่ต้องจ่าย')),
                ('paid_amount', models.DecimalField(decimal_places=2, default=Decimal('0.00'), max_digits=14, verbose_name='ยอดจ่ายแล้ว')),
                ('status', models.CharField(choices=[('open', 'รอจ่าย'), ('partial', 'จ่ายบางส่วน'), ('paid', 'จ่ายครบ'), ('void', 'ยกเลิก')], default='open', max_length=20)),
                ('description', models.CharField(max_length=255, verbose_name='รายการ')),
                ('has_receipt', models.BooleanField(default=True, verbose_name='มีใบเสร็จ/ใบกำกับ')),
                ('note', models.TextField(blank=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('ap_account', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='ap_payment_vouchers', to='accounting.account', verbose_name='บัญชีเจ้าหนี้')),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_payment_vouchers', to=settings.AUTH_USER_MODEL)),
                ('expense_account', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='payment_vouchers', to='accounting.account', verbose_name='บัญชีค่าใช้จ่าย')),
                ('purchase', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='payment_vouchers', to='accounting.purchase')),
                ('supplier', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='payment_vouchers', to='accounting.supplier')),
                ('tenant', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='payment_vouchers', to='accounting.tenant', verbose_name='Tenant')),
            ],
            options={
                'ordering': ['-vdate', '-id'],
                'unique_together': {('tenant', 'voucher_no')},
            },
        ),
        migrations.CreateModel(
            name='PaymentVoucherAttachment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('file', models.FileField(upload_to=accounting.models.payment_voucher_attachment_upload_to)),
                ('original_name', models.CharField(max_length=255)),
                ('uploaded_at', models.DateTimeField(auto_now_add=True)),
                ('voucher', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='attachments', to='accounting.paymentvoucher')),
            ],
            options={
                'ordering': ['id'],
            },
        ),
        migrations.CreateModel(
            name='PaymentVoucherPayment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('pay_no', models.CharField(max_length=30, verbose_name='เลขที่การจ่าย')),
                ('pdate', models.DateField(verbose_name='วันที่จ่าย')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                ('method', models.CharField(choices=[('โอนเงิน', 'โอนเงิน'), ('เงินสด', 'เงินสด'), ('เช็ค', 'เช็ค')], default='โอนเงิน', max_length=50)),
                ('note', models.TextField(blank=True)),
                ('attachment', models.FileField(blank=True, null=True, upload_to=accounting.models.payment_voucher_settlement_upload_to, verbose_name='หลักฐานการจ่าย')),
                ('attachment_name', models.CharField(blank=True, max_length=255)),
                ('is_void', models.BooleanField(default=False)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='created_payment_voucher_payments', to=settings.AUTH_USER_MODEL)),
                ('journal', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='payment_voucher_payments', to='accounting.journal')),
                ('source_account', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='payment_voucher_payments', to='accounting.account', verbose_name='จ่ายจากบัญชี')),
                ('tenant', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='payment_voucher_payments', to='accounting.tenant', verbose_name='Tenant')),
                ('voucher', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='settlements', to='accounting.paymentvoucher')),
            ],
            options={
                'ordering': ['-pdate', '-id'],
                'unique_together': {('tenant', 'pay_no')},
            },
        ),
    ]
