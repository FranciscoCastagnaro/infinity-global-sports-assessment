import csv

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from bookings.models import Booking
from payments.models import PaymentEvent
from core.models import ReviewItem
from core.services import flag_for_review

from .classifiers import BaseClassifier, get_classifier
from .models import CustomerMessage


@transaction.atomic
def import_messages(csv_path) -> dict:
    counts = dict.fromkeys(["created", "updated", "unchanged", "review_items_created"], 0)
    review_items_before = ReviewItem.objects.count()

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            message_id = row["mensaje_id"].strip()
            booking_ref = row["reserva_id"].strip()
            body = row["mensaje"].strip()

            booking = Booking.objects.filter(booking_ref=booking_ref).first()
            if booking is None:
                flag_for_review(ReviewItem.Kind.MESSAGE, message_id, "unknown_booking", f"No booking {booking_ref}")

            message = CustomerMessage.objects.filter(message_id=message_id).first()
            if message is None:
                CustomerMessage.objects.create(
                    message_id=message_id, booking=booking, booking_ref=booking_ref, body=body
                )
                counts["created"] += 1
            elif message.body != body:
                # New text means the old classification no longer applies.
                message.body = body
                message.booking = booking
                message.booking_ref = booking_ref
                message.category = ""
                message.confidence = None
                message.rationale = ""
                message.classifier = ""
                message.needs_review = False
                message.classified_at = None
                message.save()
                counts["updated"] += 1
            else:
                counts["unchanged"] += 1

    counts["review_items_created"] = ReviewItem.objects.count() - review_items_before
    return counts


def classify_pending_messages(classifier: BaseClassifier | None = None) -> dict:
    classifier = classifier or get_classifier()
    threshold = settings.CLASSIFICATION_CONFIDENCE_THRESHOLD
    counts = dict.fromkeys(["classified", "needs_review", "failed", "already_classified", "review_items_created"], 0)
    review_items_before = ReviewItem.objects.count()

    counts["already_classified"] = CustomerMessage.objects.exclude(category="").count()

    # One message at a time, outside a big transaction: each API call is slow
    # and a failure must not undo the messages already classified.
    for message in CustomerMessage.objects.filter(category="").order_by("message_id"):
        result = classifier.classify(message.body)

        if result.failed:
            flag_for_review(ReviewItem.Kind.MESSAGE, message.message_id, "classification_failed", result.rationale)
            counts["failed"] += 1
            continue

        reasons = []
        if result.confidence < threshold:
            reasons.append("low_confidence")
        if result.secondary_categories:
            reasons.append("multiple_intents")
        if result.category == CustomerMessage.Category.OTHER:
            reasons.append("uncategorized")

        message.category = result.category
        message.confidence = result.confidence
        message.rationale = result.rationale
        message.classifier = classifier.name
        message.needs_review = bool(reasons)
        message.classified_at = timezone.now()
        message.save()

        summary = f"{result.category} ({result.confidence:.2f}), also {result.secondary_categories or 'nothing'}: {result.rationale}"
        for reason in reasons:
            flag_for_review(ReviewItem.Kind.MESSAGE, message.message_id, reason, summary)
        ReviewItem.objects.filter(
            kind=ReviewItem.Kind.MESSAGE, object_ref=message.message_id, reason="classification_failed"
        ).update(resolved=True)

        counts["classified"] += 1
        counts["needs_review"] += bool(reasons)

    counts["review_items_created"] = ReviewItem.objects.count() - review_items_before
    return counts


def cross_check_payment_messages() -> dict:
    """Compare what customers say about payments with the payment events we recorded."""
    counts = dict.fromkeys(["checked", "consistent", "flagged", "review_items_created"], 0)
    review_items_before = ReviewItem.objects.count()

    messages = CustomerMessage.objects.filter(
        category=CustomerMessage.Category.PAYMENT_ISSUE, booking__isnull=False
    ).select_related("booking")

    for message in messages:
        counts["checked"] += 1
        reason, facts = _payment_mismatch(message.booking)
        if reason is None:
            counts["consistent"] += 1
            continue

        flag_for_review(
            ReviewItem.Kind.MESSAGE, message.message_id, reason,
            f"Customer reports a payment problem. Records: {facts}",
        )
        if not message.needs_review:
            message.needs_review = True
            message.save(update_fields=["needs_review"])
        counts["flagged"] += 1

    counts["review_items_created"] = ReviewItem.objects.count() - review_items_before
    return counts


def _payment_mismatch(booking: Booking) -> tuple[str | None, str]:
    events = list(booking.payment_events.order_by("occurred_at"))
    listed = "; ".join(
        f"{e.event_id} {e.amount_usd} USD {e.provider_status} -> {e.outcome}" for e in events
    ) or "no payment events"
    facts = f"booking {booking.booking_ref} is {booking.status}, {booking.amount_usd} USD. Payment events: {listed}."

    Outcome = PaymentEvent.Outcome
    if not events:
        return "no_payment_on_record", facts
    if any(e.outcome == Outcome.NEEDS_REVIEW for e in events):
        return "related_payment_under_review", facts
    if booking.status == Booking.Status.CONFIRMED and any(e.outcome == Outcome.APPLIED for e in events):
        return "claim_contradicts_records", facts
    return None, facts
