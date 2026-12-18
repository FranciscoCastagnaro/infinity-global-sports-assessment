import json

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .services import InvalidNotification, process_notification


@csrf_exempt
@require_POST
def payment_webhook(request):
    # TODO: verify the provider's signature header (out of scope for the exercise)
    try:
        payload = json.loads(request.body)
        result = process_notification(payload)
    except (json.JSONDecodeError, InvalidNotification) as exc:
        return JsonResponse({"result": "invalid", "error": str(exc)}, status=400)

    # Duplicates also get a 200: the event was already handled, and an error
    # would make the provider keep retrying it.
    return JsonResponse({"event_id": payload["evento_id"], "result": result})
