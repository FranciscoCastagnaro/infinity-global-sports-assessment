from django.contrib import admin

from .models import Booking


@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = ("booking_ref", "customer", "trip", "trip_date", "amount_usd", "status")
    list_filter = ("status", "trip")
    search_fields = ("booking_ref", "customer__full_name", "customer__email")
