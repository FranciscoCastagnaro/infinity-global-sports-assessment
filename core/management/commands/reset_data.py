from django.core.management.base import BaseCommand
from django.db import transaction

from bookings.models import Booking
from core.models import ReviewItem
from crm.models import Customer
from payments.models import PaymentEvent
from support.models import CustomerMessage

# Children before parents: bookings and customers are PROTECTed by their FKs.
DELETION_ORDER = (ReviewItem, CustomerMessage, PaymentEvent, Booking, Customer)


class Command(BaseCommand):
    help = "Delete all business data so the pipeline can be run from scratch. Admin users are kept."

    def add_arguments(self, parser):
        parser.add_argument("--yes", action="store_true", help="Skip the confirmation prompt.")

    def handle(self, *args, **options):
        if not options["yes"]:
            answer = input("This deletes customers, bookings, payment events, messages and review items. Continue? [y/N] ")
            if answer.strip().lower() != "y":
                self.stdout.write("Aborted.")
                return

        with transaction.atomic():
            for model in DELETION_ORDER:
                deleted, _ = model.objects.all().delete()
                self.stdout.write(f"{model.__name__}: {deleted} deleted")

        self.stdout.write(self.style.SUCCESS("Done. Run `python manage.py process` to load everything again."))
