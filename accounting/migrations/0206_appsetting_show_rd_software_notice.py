from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0205_rd_compliance_fields'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='show_rd_software_notice',
            field=models.BooleanField(
                default=True,
                help_text='Show = แสดงข้อความรับรองบนหน้าจอ, No Show = ไม่แสดง',
                verbose_name='แสดงเลขประจำตัวซอฟต์แวร์เฮ้าส์',
            ),
        ),
    ]
