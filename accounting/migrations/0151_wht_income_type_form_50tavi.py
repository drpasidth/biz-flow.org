from django.db import migrations, models


LEGACY_TO_FORM = {
    '40_1': '1',
    '40_2': '2',
    '40_3': '3',
    '40_4a': '4',
    '40_4b': '4',
    '40_4': '4',
    'other': '6',
}
LEGACY_OTHER_LABELS = {
    '40_5': 'ค่าเช่า',
    '40_6': 'วิชาชีพอิสระ',
    '40_7_8': 'ค่ารับเหมา',
}


def forwards(apps, schema_editor):
    Cert = apps.get_model('accounting', 'WithholdingTaxCertificate')
    for old, label in LEGACY_OTHER_LABELS.items():
        Cert.objects.filter(income_type=old, income_description='').update(income_description=label)
        Cert.objects.filter(income_type=old).update(income_type='6')
    for old, new in LEGACY_TO_FORM.items():
        Cert.objects.filter(income_type=old).update(income_type=new)


def backwards(apps, schema_editor):
    Cert = apps.get_model('accounting', 'WithholdingTaxCertificate')
    back = {
        '1': '40_1',
        '2': '40_2',
        '3': '40_3',
        '4': '40_4a',
        '5': 'other',
        '6': 'other',
    }
    for new, old in back.items():
        Cert.objects.filter(income_type=new).update(income_type=old)


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0150_payment_proof_attachments'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name='withholdingtaxcertificate',
            name='income_type',
            field=models.CharField(
                blank=True,
                choices=[
                    ('1', '(1) เงินเดือน ค่าจ้าง'),
                    ('2', '(2) ค่าธรรมเนียม ค่านายหน้า'),
                    ('3', '(3) ค่าแห่งลิขสิทธิ์'),
                    ('4', '(4) (ก) ดอกเบี้ย (ข) เงินปันผล'),
                    ('5', '(5) การจ่ายเงินมาตรา 3 เตรส รางวัล แข่งขัน ชิงโชค'),
                    ('6', '(6) อื่น ๆ (ระบุ)'),
                ],
                default='2',
                max_length=20,
            ),
        ),
    ]
