from django.db import models


class CustomerMessage(models.Model):
    class Category(models.TextChoices):
        DATE_CHANGE = "date_change"
        PAYMENT_ISSUE = "payment_issue"
        CANCELLATION = "cancellation"
        BOOKING_CHANGE = "booking_change"
        INQUIRY = "inquiry"
        OTHER = "other"

    message_id = models.CharField(max_length=20, unique=True)
    booking = models.ForeignKey(
        "bookings.Booking", on_delete=models.PROTECT, related_name="messages", null=True
    )
    booking_ref = models.CharField(max_length=20)
    body = models.TextField()

    category = models.CharField(
        max_length=20,
        choices=Category.choices,
        blank=True,
        help_text="Empty until classified. Classified messages are not sent to the model again.",
    )
    confidence = models.FloatField(null=True, blank=True, help_text="0 to 1, as reported by the classifier.")
    rationale = models.TextField(blank=True)
    classifier = models.CharField(max_length=20, blank=True, help_text="claude | fallback")
    needs_review = models.BooleanField(default=False)
    classified_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.message_id} ({self.category or 'unclassified'})"
