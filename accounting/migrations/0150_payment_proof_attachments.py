from django.db import migrations, models
import accounting.models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0149_purchase_doc_kind_service'),
    ]

    operations = [
        migrations.AddField(
            model_name='purchase',
            name='payment_proof',
            field=models.FileField(
                blank=True,
                null=True,
                upload_to=accounting.models.purchase_payment_proof_upload_to,
                verbose_name='หลักฐานการจ่ายเงิน',
            ),
        ),
        migrations.AddField(
            model_name='purchase',
            name='payment_proof_name',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name='purchase',
            name='payment_proof_content_type',
            field=models.CharField(blank=True, max_length=100),
        ),
        migrations.AddField(
            model_name='payment',
            name='attachment',
            field=models.FileField(
                blank=True,
                null=True,
                upload_to=accounting.models.payment_attachment_upload_to,
                verbose_name='หลักฐานการจ่ายเงิน',
            ),
        ),
        migrations.AddField(
            model_name='payment',
            name='attachment_name',
            field=models.CharField(blank=True, max_length=255),
        ),
        migrations.AddField(
            model_name='payment',
            name='attachment_content_type',
            field=models.CharField(blank=True, max_length=100),
        ),
    ]
