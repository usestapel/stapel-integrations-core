"""Re-encrypt every stored secret with the newest key."""
from django.core.management.base import BaseCommand, CommandError

from stapel_integrations_core import stpl_integrations_crypto as crypto
from stapel_integrations_core.models import IntegrationConnection


class Command(BaseCommand):
    help = "Re-encrypt stored integration secrets with the first encryption key."

    def handle(self, *args, **options):
        rotated, unreadable = 0, []
        for row in IntegrationConnection.objects.all().iterator():
            try:
                fresh = crypto.rotate(row.secrets_encrypted)
            except crypto.SecretUnreadable:
                unreadable.append(str(row.id))
                continue
            # Compare-and-set: secrets replaced meanwhile are left alone.
            rotated += IntegrationConnection.objects.filter(
                pk=row.pk, secrets_encrypted=row.secrets_encrypted
            ).update(secrets_encrypted=fresh)
        self.stdout.write(f"rotated {rotated}")
        if unreadable:
            raise CommandError(f"unreadable with the listed keys: {', '.join(unreadable)}")
