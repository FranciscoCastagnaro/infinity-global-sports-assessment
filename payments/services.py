from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils.dateparse import parse_datetime

from bookings.models import Booking
from core.models import ReviewItem
from core.services import flag_for_review

from .models import PaymentEvent

DUPLICATE = "duplicate"


class InvalidNotification(ValueError):
    pass


@dataclass
class Notification:
    event_id: str
    booking_ref: str
    amount_usd: Decimal
    provider_status: str
    occurred_at: datetime
    raw: dict


def parse_notification(payload: dict) -> Notification:
    try:
        event_id = str(payload["evento_id"]).strip()
        booking_ref = str(payload["reserva_id"]).strip()
        amount = Decimal(str(payload["monto_usd"]))
        occurred_at = parse_datetime(str(payload["fecha"]))
        status = PaymentEvent.PROVIDER_STATUS_MAP[payload["estado"]]
    except (KeyError, InvalidOperation, TypeError) as exc:
        raise InvalidNotification(f"Malformed payload: {exc!r}") from exc
    if not event_id or occurred_at is None or amount <= 0:
        raise InvalidNotification("Missing event id, invalid date or non-positive amount")
    return Notification(event_id, booking_ref, amount, status, occurred_at, payload)


def process_notification(payload: dict) -> str:
    notification = parse_notification(payload)

    # Fast path for provider retries. Not the guarantee: two concurrent
    # deliveries can both pass this check; the unique constraint catches that.
    if PaymentEvent.objects.filter(event_id=notification.event_id).exists():
        return DUPLICATE

    try:
        with transaction.atomic():
            booking = (
                Booking.objects.select_for_update().filter(booking_ref=notification.booking_ref).first()
            )
            outcome, review_reason, detail = _decide(notification, booking)

            PaymentEvent.objects.create(
                event_id=notification.event_id,
                booking=booking,
                booking_ref=notification.booking_ref,
                amount_usd=notification.amount_usd,
                provider_status=notification.provider_status,
                occurred_at=notification.occurred_at,
                outcome=outcome,
                raw_payload=notification.raw,
            )
            if review_reason:
                flag_for_review(ReviewItem.Kind.PAYMENT_EVENT, notification.event_id, review_reason, detail)
    except IntegrityError:
        # Another delivery of the same event_id won the race. Everything in
        # this transaction (booking update included) was rolled back.
        return DUPLICATE

    return outcome


def _decide(n: Notification, booking: Booking | None) -> tuple[str, str | None, str]:
    """Return (outcome, review_reason, detail) and update the booking when the payment applies."""
    Outcome = PaymentEvent.Outcome

    if booking is None:
        return Outcome.NEEDS_REVIEW, "unknown_booking", f"No booking {n.booking_ref}"

    if n.provider_status != PaymentEvent.ProviderStatus.APPROVED:
        return Outcome.NO_ACTION, None, ""

    if booking.status == Booking.Status.CANCELLED:
        return Outcome.NEEDS_REVIEW, "payment_on_cancelled_booking", "Approved payment on a cancelled booking. Refund?"

    if booking.amount_usd is None:
        return Outcome.NEEDS_REVIEW, "booking_amount_unknown", "Booking has no valid amount to compare against"

    applied = booking.payment_events.filter(outcome=Outcome.APPLIED)
    paid_so_far = applied.aggregate(total=Sum("amount_usd"))["total"] or Decimal("0")

    if booking.status == Booking.Status.CONFIRMED and paid_so_far == 0:
        return Outcome.NEEDS_REVIEW, "booking_already_confirmed", "Booking was confirmed with no recorded payment"

    if paid_so_far >= booking.amount_usd:
        window = timedelta(seconds=settings.DUPLICATE_CHARGE_WINDOW_SECONDS)
        twin = applied.filter(
            amount_usd=n.amount_usd,
            occurred_at__gte=n.occurred_at - window,
            occurred_at__lte=n.occurred_at + window,
        ).first()
        if twin:
            return Outcome.NEEDS_REVIEW, "possible_double_charge", f"Same amount as {twin.event_id}, different event id"
        return Outcome.NEEDS_REVIEW, "booking_already_paid", f"Already paid {paid_so_far} of {booking.amount_usd}"

    new_total = paid_so_far + n.amount_usd
    if new_total > booking.amount_usd:
        return Outcome.NEEDS_REVIEW, "overpayment", f"Would total {new_total} of {booking.amount_usd}"

    if new_total < booking.amount_usd:
        booking.status = Booking.Status.PARTIALLY_PAID
        booking.save(update_fields=["status", "updated_at"])
        return Outcome.APPLIED, "partial_payment", f"Paid {new_total} of {booking.amount_usd}"

    booking.status = Booking.Status.CONFIRMED
    booking.save(update_fields=["status", "updated_at"])
    return Outcome.APPLIED, None, ""
