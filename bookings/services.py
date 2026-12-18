import csv
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.db import transaction

from core.models import ReviewItem
from core.services import flag_for_review
from crm.services import upsert_customer

from .models import Booking

ACCEPTED_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y")
# Fields the spreadsheet keeps owning after the booking exists. `status` is not
# here on purpose: once imported, it is driven by payment events.
SPREADSHEET_OWNED_FIELDS = ("customer", "trip", "trip_date", "amount_usd")


def parse_trip_date(raw: str) -> date | None:
    for fmt in ACCEPTED_DATE_FORMATS:
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_amount(raw: str) -> Decimal | None:
    try:
        amount = Decimal(raw.strip())
    except InvalidOperation:
        return None
    return amount if amount > 0 else None


@transaction.atomic
def import_bookings(csv_path) -> dict:
    counts = dict.fromkeys(
        [
            "customers_created",
            "customers_matched",
            "bookings_created",
            "bookings_updated",
            "bookings_unchanged",
            "duplicate_rows",
            "review_items_created",
        ],
        0,
    )
    seen_rows: dict[str, dict] = {}
    review_items_before = ReviewItem.objects.count()

    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ref = row["reserva_id"].strip()

            if ref in seen_rows:
                if seen_rows[ref] == row:
                    counts["duplicate_rows"] += 1
                else:
                    flag_for_review(
                        ReviewItem.Kind.BOOKING, ref, "conflicting_duplicate_row",
                        f"First: {seen_rows[ref]} / Later (ignored): {row}",
                    )
                continue
            seen_rows[ref] = row

            customer, created = upsert_customer(
                full_name=row["nombre"], raw_email=row["email"], raw_phone=row["telefono"], source_ref=ref
            )
            counts["customers_created" if created else "customers_matched"] += 1

            trip_date = parse_trip_date(row["fecha_viaje"])
            if trip_date is None:
                flag_for_review(ReviewItem.Kind.BOOKING, ref, "invalid_date", f"Source: {row['fecha_viaje']!r}")

            amount = parse_amount(row["monto_usd"])
            if amount is None:
                flag_for_review(ReviewItem.Kind.BOOKING, ref, "invalid_amount", f"Source: {row['monto_usd']!r}")

            status = Booking.SPREADSHEET_STATUS_MAP.get(row["estado"].strip())
            if status is None:
                status = Booking.Status.PENDING_PAYMENT
                flag_for_review(ReviewItem.Kind.BOOKING, ref, "unknown_status", f"Source: {row['estado']!r}")

            values = {"customer": customer, "trip": row["viaje"].strip(), "trip_date": trip_date, "amount_usd": amount}
            booking = Booking.objects.filter(booking_ref=ref).first()
            if booking is None:
                Booking.objects.create(booking_ref=ref, status=status, **values)
                counts["bookings_created"] += 1
            else:
                changed = [f for f in SPREADSHEET_OWNED_FIELDS if getattr(booking, f) != values[f]]
                if changed:
                    for f in changed:
                        setattr(booking, f, values[f])
                    booking.save(update_fields=[*changed, "updated_at"])
                    counts["bookings_updated"] += 1
                else:
                    counts["bookings_unchanged"] += 1

    counts["review_items_created"] = ReviewItem.objects.count() - review_items_before
    return counts
