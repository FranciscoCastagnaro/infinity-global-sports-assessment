from django.db import models


class ReviewItem(models.Model):
    class Kind(models.TextChoices):
        CUSTOMER = "customer"
        BOOKING = "booking"
        PAYMENT_EVENT = "payment_event"
        MESSAGE = "message"

    kind = models.CharField(max_length=20, choices=Kind.choices)
    object_ref = models.CharField(max_length=50, help_text="e.g. R-1005, evt_008, M-04")
    reason = models.CharField(
        max_length=50,
        help_text="Short code, e.g. amount_mismatch. The same reason is flagged only once per object.",
    )
    detail = models.TextField(blank=True)
    resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "object_ref", "reason"],
                name="unique_review_item_per_object_and_reason",
            )
        ]
        ordering = ["created_at"]

    def __str__(self):
        return f"[{self.kind}] {self.object_ref}: {self.reason}"
