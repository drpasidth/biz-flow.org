from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0148_package_dbd_xbrl_feature'),
    ]

    operations = [
        migrations.AlterField(
            model_name='purchase',
            name='doc_kind',
            field=models.CharField(
                choices=[
                    ('purchase', 'ใบสั่งซื้อ'),
                    ('hire', 'ใบสั่งจ้าง'),
                    ('service', 'ใบสั่งค่าบริการ'),
                ],
                default='purchase',
                max_length=20,
                verbose_name='ประเภทเอกสาร',
            ),
        ),
    ]
