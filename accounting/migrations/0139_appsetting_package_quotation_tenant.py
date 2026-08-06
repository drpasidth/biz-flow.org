from django.db import migrations, models
import django.db.models.deletion


def copy_billing_tenant_to_quotation(apps, schema_editor):
    AppSetting = apps.get_model('accounting', 'AppSetting')
    app = AppSetting.objects.filter(pk=1).first()
    if app and app.billing_tenant_id and not app.package_quotation_tenant_id:
        app.package_quotation_tenant_id = app.billing_tenant_id
        app.save(update_fields=['package_quotation_tenant_id'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0138_appsetting_package_payment_bank'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='package_quotation_tenant',
            field=models.ForeignKey(
                blank=True,
                help_text='ใบเสนอราคาจากหน้าต่ออายุ/ชำระแพ็กเกจจะถูกบันทึกใน Tenant นี้ — ว่าง = ใช้ Tenant ออกใบกำกับ',
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name='platform_quotation_settings',
                to='accounting.tenant',
                verbose_name='Tenant รับใบเสนอราคา (ขอจากแพ็กเกจ)',
            ),
        ),
        migrations.RunPython(copy_billing_tenant_to_quotation, migrations.RunPython.noop),
    ]
