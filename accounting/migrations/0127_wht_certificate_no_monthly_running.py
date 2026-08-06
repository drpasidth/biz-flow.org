from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0126_customer_supplier_contact_bank_fields'),
    ]

    operations = [
        migrations.AlterUniqueTogether(
            name='withholdingtaxcertificate',
            unique_together=set(),
        ),
        migrations.AddIndex(
            model_name='withholdingtaxcertificate',
            index=models.Index(
                fields=['tenant', 'certificate_date', 'certificate_no'],
                name='accounting__tenant__wht_no_idx',
            ),
        ),
    ]
