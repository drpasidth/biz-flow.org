# Generated manually — Hero block supports up to 3 images

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0216_storefront_block'),
    ]

    operations = [
        migrations.AddField(
            model_name='storefrontblock',
            name='image_2',
            field=models.ImageField(blank=True, null=True, upload_to='ecommerce/blocks/', verbose_name='รูปภาพ 2'),
        ),
        migrations.AddField(
            model_name='storefrontblock',
            name='image_3',
            field=models.ImageField(blank=True, null=True, upload_to='ecommerce/blocks/', verbose_name='รูปภาพ 3'),
        ),
    ]
