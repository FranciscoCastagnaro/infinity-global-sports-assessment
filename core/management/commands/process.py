import json

from django.conf import settings
from django.core.management.base import BaseCommand
from django.test import Client

from bookings.services import import_bookings
from support.services import classify_pending_messages, cross_check_payment_messages, import_messages


class Command(BaseCommand):
    help = "Run the full pipeline: bookings/customers -> payments (via webhook) -> messages."

    def handle(self, *args, **options):
        data = settings.DATA_DIR

        self.stdout.write(self.style.MIGRATE_HEADING("1. Bookings & customers"))
        self.stdout.write(str(import_bookings(data / "bookings.csv")))

        self.stdout.write(self.style.MIGRATE_HEADING("2. Payment notifications (webhook)"))
        self.stdout.write(str(self._replay_payments(data / "payment_notifications.json")))

        self.stdout.write(self.style.MIGRATE_HEADING("3. Customer messages"))
        self.stdout.write(str(import_messages(data / "customer_messages.csv")))
        self.stdout.write(str(classify_pending_messages()))

        self.stdout.write(self.style.MIGRATE_HEADING("4. Payment messages vs payment records"))
        self.stdout.write(str(cross_check_payment_messages()))

    def _replay_payments(self, path) -> dict:
        """Act as the payment provider: POST each event to our own webhook, in process."""
        client = Client(raise_request_exception=False)
        counts: dict[str, int] = {}
        for event in json.loads(path.read_text()):
            resp = client.post(
                "/webhooks/payments/", data=json.dumps(event), content_type="application/json"
            )
            if resp.headers.get("Content-Type", "").startswith("application/json"):
                result = resp.json().get("result", f"http_{resp.status_code}")
            else:
                result = f"http_{resp.status_code}"
            counts[result] = counts.get(result, 0) + 1
        return counts
