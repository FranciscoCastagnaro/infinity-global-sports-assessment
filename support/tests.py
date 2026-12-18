from django.test import TestCase

from core.models import ReviewItem

from .classifiers import BaseClassifier, Classification
from .models import CustomerMessage
from .services import classify_pending_messages


class FakeClassifier(BaseClassifier):
    name = "fake"

    def __init__(self, result: Classification):
        self.result = result
        self.calls = 0

    def classify(self, text):
        self.calls += 1
        return self.result


class ClassifyPendingMessagesTests(TestCase):
    def setUp(self):
        self.message = CustomerMessage.objects.create(message_id="M-1", booking_ref="R-1", body="Quiero cancelar.")

    def test_confident_single_intent_is_not_flagged(self):
        classify_pending_messages(FakeClassifier(Classification("cancellation", 0.9, "clear")))
        self.message.refresh_from_db()
        self.assertEqual(self.message.category, "cancellation")
        self.assertFalse(self.message.needs_review)
        self.assertFalse(ReviewItem.objects.exists())

    def test_low_confidence_and_multiple_intents_are_flagged(self):
        classify_pending_messages(FakeClassifier(Classification("inquiry", 0.6, "vague", ["payment_issue"])))
        reasons = set(ReviewItem.objects.values_list("reason", flat=True))
        self.assertEqual(reasons, {"low_confidence", "multiple_intents"})

    def test_classified_messages_are_not_sent_to_the_model_again(self):
        classify_pending_messages(FakeClassifier(Classification("cancellation", 0.9, "clear")))
        second = FakeClassifier(Classification("other", 0.1, "should not be used"))
        classify_pending_messages(second)
        self.assertEqual(second.calls, 0)

    def test_failure_leaves_message_pending_and_is_retried(self):
        classify_pending_messages(FakeClassifier(Classification("other", 0.0, "API down", failed=True)))
        self.message.refresh_from_db()
        self.assertEqual(self.message.category, "")

        classify_pending_messages(FakeClassifier(Classification("cancellation", 0.9, "clear")))
        self.message.refresh_from_db()
        self.assertEqual(self.message.category, "cancellation")
        self.assertTrue(ReviewItem.objects.get(reason="classification_failed").resolved)


class CrossCheckPaymentMessagesTests(TestCase):
    def setUp(self):
        from bookings.models import Booking

        self.booking = Booking.objects.create(
            booking_ref="R-1", trip="Trip", amount_usd=1000, status=Booking.Status.CONFIRMED
        )
        self.message = CustomerMessage.objects.create(
            message_id="M-1", booking=self.booking, booking_ref="R-1", body="...",
            category=CustomerMessage.Category.PAYMENT_ISSUE, confidence=0.95,
        )

    def add_event(self, event_id, status, outcome):
        from payments.models import PaymentEvent

        PaymentEvent.objects.create(
            event_id=event_id, booking=self.booking, booking_ref="R-1", amount_usd=1000,
            provider_status=status, occurred_at="2026-12-10T14:00:00Z", outcome=outcome, raw_payload={},
        )

    def reasons(self):
        from .services import cross_check_payment_messages

        cross_check_payment_messages()
        return set(ReviewItem.objects.filter(object_ref="M-1").values_list("reason", flat=True))

    def test_claim_without_any_payment_event(self):
        self.assertEqual(self.reasons(), {"no_payment_on_record"})

    def test_claim_on_booking_that_looks_settled(self):
        self.add_event("evt_1", "approved", "applied")
        self.assertEqual(self.reasons(), {"claim_contradicts_records"})

    def test_rejected_payment_matches_the_complaint(self):
        self.booking.status = "pending_payment"
        self.booking.save()
        self.add_event("evt_1", "rejected", "no_action")
        self.assertEqual(self.reasons(), set())

    def test_running_twice_creates_nothing_new(self):
        from .services import cross_check_payment_messages

        self.assertEqual(cross_check_payment_messages()["review_items_created"], 1)
        self.assertEqual(cross_check_payment_messages()["review_items_created"], 0)


class FallbackClassifierTests(TestCase):
    def test_sample_messages(self):
        from .classifiers import FallbackClassifier

        cases = {
            "Hola! ¿Se puede pasar mi viaje a Madrid un día antes?": ("date_change", []),
            "Intenté pagar con la tarjeta y me la rechazó": ("payment_issue", []),
            "Quiero cancelar.": ("cancellation", []),
            "Necesito cambiar el nombre del acompañante y además saber si puedo pagar el saldo en cuotas.":
                ("booking_change", ["payment_issue"]),
            "¿A qué hora conviene llegar al estadio el día del partido?": ("inquiry", []),
            "Buenas, ¿qué onda Berlín en septiembre? jaja": ("inquiry", []),
            "Hola": ("other", []),
        }
        classifier = FallbackClassifier()
        for text, (category, secondary) in cases.items():
            with self.subTest(text=text):
                result = classifier.classify(text)
                self.assertEqual((result.category, result.secondary_categories), (category, secondary))
