import time

from django.core.management.base import BaseCommand

from accounts.notify import send_due


class Command(BaseCommand):
    help = (
        "Sends the texts held until people's silent hours end, and the daily summary emails, that are due. Render runs "
        'it every five minutes. Locally, --every 60 keeps it running, sending what is due each minute.'
    )

    def add_arguments(self, parser):
        parser.add_argument('--every', type=int, help='Keep running, checking every this many seconds.')

    def handle(self, *args, every=None, **options):
        while True:
            texts, emails = send_due()
            if texts or emails:
                self.stdout.write(f'Sent {texts} texts and {emails} daily summaries.')
            if not every:
                return
            time.sleep(every)
