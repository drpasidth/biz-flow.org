from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0129_invoice_print_signature_stamp'),
    ]

    operations = [
        migrations.AddField(
            model_name='employee',
            name='deduct_social_security',
            field=models.BooleanField(
                default=True,
                help_text='ยกเลิกเมื่อเป็นผู้บริหารหรือผู้ที่ไม่ต้องหักประกันสังคม',
                verbose_name='หักประกันสังคม',
            ),
        ),
    ]
