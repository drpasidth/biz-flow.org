from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0139_appsetting_package_quotation_tenant'),
    ]

    operations = [
        migrations.AddField(
            model_name='product',
            name='online_show_cart',
            field=models.BooleanField(
                default=True,
                help_text='ถ้าปิดและมีลิงก์ จะเปิดเฉพาะลิงก์รายละเอียดโดยไม่ใส่ตะกร้าได้',
                verbose_name='แสดงจำนวนและปุ่มตะกร้า',
            ),
        ),
    ]
