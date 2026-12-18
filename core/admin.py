from django.contrib import admin

from .models import ReviewItem


@admin.register(ReviewItem)
class ReviewItemAdmin(admin.ModelAdmin):
    list_display = ("kind", "object_ref", "reason", "resolved", "created_at")
    list_filter = ("kind", "reason", "resolved")
    list_editable = ("resolved",)
