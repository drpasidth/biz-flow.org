from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0185_encrypt_secrets_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='privacy_document',
            field=models.FileField(
                blank=True,
                help_text='PDF / Word / ข้อความ — ผู้ใช้ดาวน์โหลดได้จากหน้า Privacy',
                null=True,
                upload_to='legal/privacy/',
                verbose_name='ไฟล์ประกาศความเป็นส่วนตัว',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='privacy_document_version',
            field=models.CharField(
                blank=True,
                default='',
                help_text='ว่าง = ใช้เวอร์ชันเริ่มต้นของระบบ',
                max_length=20,
                verbose_name='เวอร์ชันประกาศความเป็นส่วนตัว (ไฟล์)',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='terms_document',
            field=models.FileField(
                blank=True,
                help_text='PDF / Word / ข้อความ — ผู้ใช้ดาวน์โหลดได้จากหน้า Terms',
                null=True,
                upload_to='legal/terms/',
                verbose_name='ไฟล์เงื่อนไขการใช้บริการ',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='terms_document_version',
            field=models.CharField(
                blank=True,
                default='',
                help_text='ว่าง = ใช้เวอร์ชันเริ่มต้นของระบบ',
                max_length=20,
                verbose_name='เวอร์ชันเงื่อนไขการใช้บริการ (ไฟล์)',
            ),
        ),
    ]
