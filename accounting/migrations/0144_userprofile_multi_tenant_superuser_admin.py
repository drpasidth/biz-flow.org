# Generated manually for multi-tenant UserProfile + superuser admin links

from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


def ensure_superuser_admins(apps, schema_editor):
    User = apps.get_model(settings.AUTH_USER_MODEL)
    Tenant = apps.get_model('accounting', 'Tenant')
    UserProfile = apps.get_model('accounting', 'UserProfile')
    superusers = list(User.objects.filter(is_superuser=True, is_active=True))
    for tenant in Tenant.objects.filter(is_active=True):
        for user in superusers:
            UserProfile.objects.get_or_create(
                user=user,
                tenant=tenant,
                defaults={
                    'role': 'tenant_admin',
                    'onboarding_completed': True,
                    'phone': '',
                    'google_sub': '',
                    'applicant_role': '',
                },
            )


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ('accounting', '0143_ecommercecontactmessage'),
    ]

    operations = [
        migrations.AlterField(
            model_name='userprofile',
            name='user',
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name='tenant_profiles',
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddConstraint(
            model_name='userprofile',
            constraint=models.UniqueConstraint(
                condition=models.Q(tenant__isnull=False),
                fields=('user', 'tenant'),
                name='uniq_userprofile_user_tenant',
            ),
        ),
        migrations.RunPython(ensure_superuser_admins, migrations.RunPython.noop),
    ]
