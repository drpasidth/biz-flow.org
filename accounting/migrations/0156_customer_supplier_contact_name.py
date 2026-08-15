from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0155_package_paid_starter_trial_30'),
    ]

    operations = [
        migrations.AddField(
            model_name='customer',
            name='contact_name',
            field=models.CharField(
                blank=True,
                default='',
                max_length=255,
                verbose_name='ชื่อผู้ติดต่อ',
            ),
        ),
        migrations.AddField(
            model_name='supplier',
            name='contact_name',
            field=models.CharField(
                blank=True,
                default='',
                max_length=255,
                verbose_name='ชื่อผู้ติดต่อ',
            ),
        ),
    ]
