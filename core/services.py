from .models import ReviewItem


def flag_for_review(kind: str, object_ref: str, reason: str, detail: str = "") -> bool:
    """Create a review item if it doesn't exist yet. Returns True if created."""
    _, created = ReviewItem.objects.get_or_create(
        kind=kind,
        object_ref=object_ref,
        reason=reason,
        defaults={"detail": detail},
    )
    return created
