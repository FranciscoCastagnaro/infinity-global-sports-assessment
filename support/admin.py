from django.contrib import admin

from .models import CustomerMessage


@admin.register(CustomerMessage)
class CustomerMessageAdmin(admin.ModelAdmin):
    list_display = ("message_id", "booking_ref", "category", "confidence", "classifier", "needs_review")
    list_filter = ("category", "needs_review", "classifier")
