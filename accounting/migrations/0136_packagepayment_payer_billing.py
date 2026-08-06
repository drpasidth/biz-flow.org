# Generated for package payment billing / tax invoice

import django.db.models.deletion
from django.db import migrations, models


def seed_billing_tenant(apps, schema_editor):
    AppSetting = apps.get_model('accounting', 'AppSetting')
    Tenant = apps.get_model('accounting', 'Tenant')
    app, _ = AppSetting.objects.get_or_create(pk=1)
    if app.billing_tenant_id:
        return
    tenant = (
        Tenant.objects.filter(slug='psevolution').first()
        or Tenant.objects.filter(is_active=True).order_by('id').first()
    )
    if tenant:
        app.billing_tenant = tenant
        app.save(update_fields=['billing_tenant'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0135_appsetting_platform_smtp'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='billing_tenant',
            field=models.ForeignKey(
                blank=True,
                help_text='Tenant ของบริษัทผู้ให้บริการ — ใช้บันทึกลูกค้าและออกใบกำกับภาษีจากการชำระแพ็กเกจ',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='platform_billing_settings',
                to='accounting.tenant',
                verbose_name='Tenant ออกใบกำกับแพ็กเกจ',
            ),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='payer_company_name',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='ชื่อบริษัทผู้ชำระ'),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='payer_address',
            field=models.TextField(blank=True, default='', verbose_name='ที่อยู่ผู้ชำระ'),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='payer_tax_id',
            field=models.CharField(blank=True, default='', max_length=50, verbose_name='เลขนิติบุคคลผู้ชำระ'),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='payer_contact_name',
            field=models.CharField(blank=True, default='', max_length=255, verbose_name='ชื่อผู้ติดต่อ'),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='payer_phone',
            field=models.CharField(blank=True, default='', max_length=50, verbose_name='เบอร์โทรผู้ติดต่อ'),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='payer_email',
            field=models.EmailField(blank=True, default='', max_length=254, verbose_name='อีเมลผู้ติดต่อ'),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='customer',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='package_payments',
                to='accounting.customer',
                verbose_name='ลูกค้า (ระบบออกใบกำกับ)',
            ),
        ),
        migrations.AddField(
            model_name='packagepayment',
            name='invoice',
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='package_payments',
                to='accounting.invoice',
                verbose_name='ใบกำกับภาษี',
            ),
        ),
        migrations.RunPython(seed_billing_tenant, migrations.RunPython.noop),
    ]
