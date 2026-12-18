from django.db import models


class PaymentEvent(models.Model):
    class ProviderStatus(models.TextChoices):
        APPROVED = "approved"
        REJECTED = "rejected"
        PENDING = "pending"

    PROVIDER_STATUS_MAP = {
        "aprobado": ProviderStatus.APPROVED,
        "rechazado": ProviderStatus.REJECTED,
        "pendiente": ProviderStatus.PENDING,
    }

    class Outcome(models.TextChoices):
        APPLIED = "applied", "Applied to booking"
        NO_ACTION = "no_action", "Recorded, no booking change"
        NEEDS_REVIEW = "needs_review", "Needs human review"

    event_id = models.CharField(
        max_length=50,
        unique=True,
        help_text="Provider's event id. Unique in the DB, so the same event can never be stored or applied twice.",
    )
    booking = models.ForeignKey(
        "bookings.Booking",
        on_delete=models.PROTECT,
        related_name="payment_events",
        null=True,
        help_text="Null when booking_ref doesn't match any booking.",
    )
    booking_ref = models.CharField(max_length=20, help_text="Reference exactly as sent by the provider.")
    amount_usd = models.DecimalField(max_digits=10, decimal_places=2)
    provider_status = models.CharField(max_length=20, choices=ProviderStatus.choices)
    occurred_at = models.DateTimeField()
    outcome = models.CharField(max_length=20, choices=Outcome.choices)
    raw_payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["occurred_at"]

    def __str__(self):
        return f"{self.event_id} {self.booking_ref} {self.amount_usd} ({self.provider_status})"
