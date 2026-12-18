from django.db import models


class Booking(models.Model):
    class Status(models.TextChoices):
        PENDING_PAYMENT = "pending_payment"
        PARTIALLY_PAID = "partially_paid"
        CONFIRMED = "confirmed"
        CANCELLED = "cancelled"

    SPREADSHEET_STATUS_MAP = {
        "pendiente_pago": Status.PENDING_PAYMENT,
        "confirmada": Status.CONFIRMED,
        "cancelada": Status.CANCELLED,
    }

    booking_ref = models.CharField(max_length=20, unique=True, help_text="e.g. R-1001")
    customer = models.ForeignKey(
        "crm.Customer", on_delete=models.PROTECT, related_name="bookings", null=True
    )
    trip = models.CharField(max_length=200)
    trip_date = models.DateField(null=True, blank=True, help_text="Null when the source date can't be parsed.")
    amount_usd = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        null=True,
        blank=True,
        help_text="Null when the source amount is missing or invalid (e.g. negative).",
    )
    status = models.CharField(max_length=20, choices=Status.choices)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.booking_ref} - {self.trip} ({self.status})"
