from django.contrib import admin

from .models import PaymentEvent


@admin.register(PaymentEvent)
class PaymentEventAdmin(admin.ModelAdmin):
    list_display = ("event_id", "booking_ref", "amount_usd", "provider_status", "outcome", "occurred_at")
    list_filter = ("provider_status", "outcome")
    search_fields = ("event_id", "booking_ref")
