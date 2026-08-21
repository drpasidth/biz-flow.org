from django.core.management.base import BaseCommand
from django.db import connection

from accounting.secret_crypto import encrypt_secret, looks_encrypted


TABLES = (
    ('accounting_appsetting', 'smtp_password'),
    ('accounting_companysetting', 'smtp_password'),
    ('accounting_usertwofactor', 'secret'),
)


class Command(BaseCommand):
    help = 'Encrypt plaintext SMTP / 2FA secrets at rest (skips already-encrypted / bad-key rows).'

    def handle(self, *args, **options):
        updated = 0
        skipped_enc = 0
        skipped_empty = 0
        with connection.cursor() as cursor:
            for table, field in TABLES:
                cursor.execute(f'SELECT id, {field} FROM {table}')
                rows = cursor.fetchall()
                for pk, raw in rows:
                    value = raw or ''
                    if not value:
                        skipped_empty += 1
                        continue
                    if looks_encrypted(value):
                        skipped_enc += 1
                        continue
                    cipher = encrypt_secret(value)
                    cursor.execute(
                        f'UPDATE {table} SET {field} = %s WHERE id = %s',
                        [cipher, pk],
                    )
                    updated += 1
                    self.stdout.write(f'encrypted {table}#{pk}.{field}')
        self.stdout.write(
            self.style.SUCCESS(
                f'Done. updated={updated} already_encrypted={skipped_enc} empty={skipped_empty}'
            )
        )
