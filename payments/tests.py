from decimal import Decimal
from unittest import mock

from django.test import TestCase

from bookings.models import Booking
from core.models import ReviewItem

from .models import PaymentEvent
from .services import DUPLICATE, process_notification


def event(event_id="evt_1", ref="R-1", amount=1000, status="aprobado", when="2026-12-10T14:00:00Z"):
    return {"evento_id": event_id, "reserva_id": ref, "monto_usd": amount, "estado": status, "fecha": when}


class PaymentIdempotencyTests(TestCase):
    def setUp(self):
        self.booking = Booking.objects.create(
            booking_ref="R-1", trip="Trip", amount_usd=Decimal("1000"), status=Booking.Status.PENDING_PAYMENT
        )

    def test_same_event_twice_is_stored_once(self):
        self.assertEqual(process_notification(event()), PaymentEvent.Outcome.APPLIED)
        self.assertEqual(process_notification(event()), DUPLICATE)
        self.assertEqual(PaymentEvent.objects.count(), 1)

    def test_concurrent_delivery_is_caught_by_unique_constraint(self):
        process_notification(event())
        self.booking.status = Booking.Status.PENDING_PAYMENT
        self.booking.save()

        # Simulate a second delivery that passed the "already seen?" check
        # before the first one was committed.
        with mock.patch("payments.services.PaymentEvent.objects.filter") as filter_:
            filter_.return_value.exists.return_value = False
            self.assertEqual(process_notification(event()), DUPLICATE)

        self.assertEqual(PaymentEvent.objects.count(), 1)
        self.booking.refresh_from_db()
        self.assertEqual(self.booking.status, Booking.Status.PENDING_PAYMENT)  # rolled back

    def test_same_amount_new_event_id_is_flagged_as_double_charge(self):
        process_notification(event("evt_1"))
        result = process_notification(event("evt_2", when="2026-12-10T14:01:10Z"))

        self.assertEqual(result, PaymentEvent.Outcome.NEEDS_REVIEW)
        self.assertTrue(ReviewItem.objects.filter(object_ref="evt_2", reason="possible_double_charge").exists())
