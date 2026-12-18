import re
import unicodedata

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from core.models import ReviewItem
from core.services import flag_for_review

from .models import Customer


def normalize_email(raw: str | None) -> str | None:
    email = (raw or "").strip().lower()
    if not email:
        return None
    try:
        validate_email(email)
    except ValidationError:
        return None
    return email


def normalize_phone(raw: str | None) -> str:
    return re.sub(r"\D", "", raw or "")


def comparable_name(name: str) -> str:
    without_accents = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return " ".join(without_accents.lower().split())


def upsert_customer(*, full_name: str, raw_email: str | None, raw_phone: str | None, source_ref: str):
    """Return (customer, created). `source_ref` is the booking the row came from, used in review items."""
    email = normalize_email(raw_email)
    phone = normalize_phone(raw_phone)
    full_name = full_name.strip()

    if email is None:
        reason = "missing_email" if not (raw_email or "").strip() else "invalid_email"
        flag_for_review(ReviewItem.Kind.CUSTOMER, source_ref, reason, f"Email in source: {raw_email!r}")

    customer = None
    if email:
        customer = Customer.objects.filter(email=email).first()
    elif phone:
        customer = Customer.objects.filter(phone=phone).first()

    if customer is None:
        customer = Customer.objects.create(email=email, phone=phone, full_name=full_name)
        return customer, True

    if comparable_name(customer.full_name) != comparable_name(full_name):
        flag_for_review(
            ReviewItem.Kind.CUSTOMER,
            source_ref,
            "name_mismatch",
            f"Matched {customer} but source name is {full_name!r}",
        )
    if phone and not customer.phone:
        customer.phone = phone
        customer.save(update_fields=["phone", "updated_at"])
    return customer, False
