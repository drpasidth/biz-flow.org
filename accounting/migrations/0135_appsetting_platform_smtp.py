from django.db import migrations, models


def seed_platform_smtp_from_company(apps, schema_editor):
    AppSetting = apps.get_model('accounting', 'AppSetting')
    CompanySetting = apps.get_model('accounting', 'CompanySetting')
    app, _ = AppSetting.objects.get_or_create(pk=1)
    if (app.smtp_username or '').strip() and (app.smtp_password or '').strip():
        return
    cs = (
        CompanySetting.objects.exclude(smtp_username='')
        .exclude(smtp_password='')
        .order_by('id')
        .first()
    )
    if cs is None:
        return
    app.smtp_host = cs.smtp_host or 'smtp.gmail.com'
    app.smtp_port = cs.smtp_port or 587
    app.smtp_use_tls = bool(getattr(cs, 'smtp_use_tls', True))
    app.smtp_use_ssl = bool(getattr(cs, 'smtp_use_ssl', False))
    app.smtp_username = cs.smtp_username or ''
    app.smtp_password = cs.smtp_password or ''
    app.smtp_from_email = cs.smtp_from_email or cs.smtp_username or ''
    if not (app.notify_email or '').strip():
        app.notify_email = cs.smtp_username or cs.email or ''
    app.save()


class Migration(migrations.Migration):

    dependencies = [
        ('accounting', '0134_packageapplicant_login_credentials'),
    ]

    operations = [
        migrations.AddField(
            model_name='appsetting',
            name='smtp_host',
            field=models.CharField(
                blank=True,
                default='smtp.gmail.com',
                help_text='ใช้ส่งอีเมลแจ้งแอดมินเมื่อมีผู้สมัคร / ติดต่อเรา',
                max_length=255,
                verbose_name='SMTP Host (ระบบ)',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='smtp_port',
            field=models.PositiveIntegerField(default=587, verbose_name='SMTP Port (ระบบ)'),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='smtp_use_tls',
            field=models.BooleanField(default=True, verbose_name='ใช้ TLS'),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='smtp_use_ssl',
            field=models.BooleanField(default=False, verbose_name='ใช้ SSL'),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='smtp_username',
            field=models.CharField(
                blank=True,
                default='',
                max_length=255,
                verbose_name='SMTP Username / Email (ระบบ)',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='smtp_password',
            field=models.CharField(
                blank=True,
                default='',
                max_length=255,
                verbose_name='SMTP App Password (ระบบ)',
            ),
        ),
        migrations.AddField(
            model_name='appsetting',
            name='smtp_from_email',
            field=models.EmailField(
                blank=True,
                default='',
                help_text='ถ้าว่าง จะใช้ SMTP Username',
                max_length=254,
                verbose_name='From Email (ระบบ)',
            ),
        ),
        migrations.RunPython(seed_platform_smtp_from_company, migrations.RunPython.noop),
    ]
