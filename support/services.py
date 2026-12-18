"""Message import and classification (step 3)."""


def import_messages(csv_path) -> dict:
    """Upsert messages by message_id. Returns counters for the summary."""
    # TODO: implement
    raise NotImplementedError


def classify_pending_messages() -> dict:
    """Classify only messages without a category.

    Flags for review when: confidence < threshold, more than one intent,
    category == "other", or the booking reference doesn't exist.
    """
    # TODO: implement
    raise NotImplementedError
