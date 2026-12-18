from django.contrib import admin
from django.urls import path

from payments.views import payment_webhook

urlpatterns = [
    path("admin/", admin.site.urls),
    path("webhooks/payments/", payment_webhook, name="payment-webhook"),
]
