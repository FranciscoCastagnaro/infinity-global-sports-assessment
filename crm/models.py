from django.db import models


class Customer(models.Model):
    email = models.EmailField(
        unique=True,
        null=True,
        blank=True,
        help_text="Dedup key. Stored trimmed and lowercased. Null when the source has no valid email.",
    )
    phone = models.CharField(
        max_length=30, blank=True, help_text="Digits only. Fallback match when email is missing."
    )
    full_name = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.full_name} <{self.email or 'no email'}>"
