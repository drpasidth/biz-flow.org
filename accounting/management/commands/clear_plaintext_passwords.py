"""Clear plaintext password copies stored on UserProfile / PackageApplicant."""

from django.core.management.base import BaseCommand
from django.db.models import Q

from accounting.models import PackageApplicant, UserProfile


class Command(BaseCommand):
    help = 'Clear plaintext login_password fields (UserProfile + PackageApplicant). Does not change Django auth passwords.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run',
            action='store_true',
            help='Show how many rows would be cleared without writing.',
        )

    def handle(self, *args, **options):
        dry = options['dry_run']
        profiles = UserProfile.objects.exclude(Q(login_password='') | Q(login_password__isnull=True))
        applicants = PackageApplicant.objects.exclude(Q(login_password='') | Q(login_password__isnull=True))
        p_count = profiles.count()
        a_count = applicants.count()
        self.stdout.write(f'UserProfile with plaintext password: {p_count}')
        self.stdout.write(f'PackageApplicant with plaintext password: {a_count}')
        if dry:
            self.stdout.write(self.style.WARNING('Dry run — no changes written.'))
            return
        updated_p = profiles.update(login_password='')
        updated_a = applicants.update(login_password='')
        self.stdout.write(self.style.SUCCESS(
            f'Cleared {updated_p} UserProfile and {updated_a} PackageApplicant password copies.'
        ))
