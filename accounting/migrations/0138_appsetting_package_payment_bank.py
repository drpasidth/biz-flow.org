from django.db import migrations, models

DEFAULT_PROMPTPAY = '0922648640'
DEFAULT_COMPANY = 'ห้างหุ้นส่วนจำกัด พีเอสอีโวลูชั่น'


def seed_ps_evolution_billing(apps, schema_editor):
    AppSetting = apps.get_model('accounting', 'AppSetting')
    app, _ = AppSetting.objects.get_or_create(pk=1)
    changed = []
    if not (app.promptpay_id or '').strip():
        app.promptpay_id = DEFAULT_PROMPTPAY
        changed.append('promptpay_id')
    if not (app.billing_company_name or '').strip():
        app.billing_company_name = DEFAULT_COMPANY
        changed.append('billing_company_name')
    if not (app.promptpay_account_name or '').strip():
        app.promptpay_account_name = DEFAULT_COMPANY
        changed.append('promptpay_account_name')
    if not (app.billing_bank_account_name or '').strip():
        app.billing_bank_account_name = DEFAULT_COMPANY
        changed.append('billing_bank_account_name')
    if not (app.package_payment_qr_mode or '').strip():
        app.package_payment_qr_mode = 'promptpay'
        changed.append('package_payment_qr_mode')
    if changed:
        app.save(update_fields=changed)


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0137_packagepayment_quotation'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='package_payment_qr_mode',
            field=models.CharField(
                choices=[('promptpay', 'PromptPay (สแกน QR)'), ('bank_transfer', 'โอนเข้าบัญชีธนาคาร')],
                default='promptpay',
                help_text='PromptPay และโอนเข้าบัญชีธนาคาร ใช้ QR PromptPay จากเบอร์โทรที่ตั้งค่า',
                max_length=20,
                verbose_name='รูปแบบ QR ชำระค่าแพ็กเกจ',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='billing_bank_name',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='ธนาคาร (รับชำระแพ็กเกจ)'),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='billing_bank_branch',
            field=models.CharField(blank=True, default='', max_length=100, verbose_name='สาขาธนาคาร'),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='billing_bank_account_no',
            field=models.CharField(blank=True, default='', max_length=30, verbose_name='เลขที่บัญชีธนาคาร'),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='billing_bank_account_name',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='ชื่อบัญชีธนาคาร'),
        ),
        migrations.RunPython(seed_ps_evolution_billing, migrations.RunPython.noop),
    ]
