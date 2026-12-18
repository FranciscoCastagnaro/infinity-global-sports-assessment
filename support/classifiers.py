import unicodedata
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import anthropic
from django.conf import settings

from .models import CustomerMessage

Category = CustomerMessage.Category

# Single source of truth for what each category means. The prompt and the
# tool schema are built from this, so adding a category means adding it here
# and to CustomerMessage.Category.
CATEGORY_DESCRIPTIONS = {
    Category.DATE_CHANGE: "Wants to move the trip or a booking to a different date.",
    Category.PAYMENT_ISSUE: "Problem with a payment: rejected card, double charge, paid but still shows pending, payment methods.",
    Category.CANCELLATION: "Wants to cancel a booking.",
    Category.BOOKING_CHANGE: "Wants to modify a booking other than the date: passenger names, adding people, upgrades.",
    Category.INQUIRY: "Question about the trip, the package or the event, with no change requested.",
    Category.OTHER: "Anything that doesn't clearly fit the categories above, including small talk or unclear intent.",
}


@dataclass
class Classification:
    category: str
    confidence: float  # 0..1
    rationale: str
    secondary_categories: list[str] = field(default_factory=list)
    failed: bool = False  # True when the classifier couldn't produce an answer (API error, bad response)


class BaseClassifier(ABC):
    name: str

    @abstractmethod
    def classify(self, text: str) -> Classification: ...


class ClaudeClassifier(BaseClassifier):
    name = "claude"
    TOOL_NAME = "record_classification"

    def __init__(self, api_key: str, model: str):
        self.client = anthropic.Anthropic(api_key=api_key, max_retries=2, timeout=30)
        self.model = model

    def classify(self, text: str) -> Classification:
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=400,
                system=self._system_prompt(),
                tools=[self._tool()],
                tool_choice={"type": "tool", "name": self.TOOL_NAME},
                messages=[{"role": "user", "content": text}],
            )
            data = next(block.input for block in response.content if block.type == "tool_use")
            return Classification(
                category=data["category"],
                confidence=max(0.0, min(1.0, float(data["confidence"]))),
                rationale=data["rationale"],
                secondary_categories=[c for c in data.get("secondary_categories", []) if c != data["category"]],
            )
        except (anthropic.APIError, StopIteration, KeyError, TypeError, ValueError) as exc:
            # Never guess on failure: the caller leaves the message unclassified so the next run retries it.
            return Classification(Category.OTHER, 0.0, f"Classifier error: {exc!r}", failed=True)

    def _system_prompt(self) -> str:
        categories = "\n".join(f"- {key}: {desc}" for key, desc in CATEGORY_DESCRIPTIONS.items())
        return (
            "You classify messages that customers of a sports travel agency leave about their bookings. "
            "Messages are in Spanish (Argentina).\n\n"
            f"Categories:\n{categories}\n\n"
            "Rules:\n"
            "- Pick the single main category.\n"
            "- List any other intents in secondary_categories (empty if there is only one).\n"
            "- confidence is how sure you are of the main category, from 0 to 1. Use below 0.7 when the "
            "message is vague, too short to be sure, or could reasonably fit more than one category.\n"
            "- rationale: one short sentence in English."
        )

    def _tool(self) -> dict:
        categories = [str(c) for c in CATEGORY_DESCRIPTIONS]
        return {
            "name": self.TOOL_NAME,
            "description": "Record the classification of the customer message.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": categories},
                    "secondary_categories": {"type": "array", "items": {"type": "string", "enum": categories}},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                    "rationale": {"type": "string"},
                },
                "required": ["category", "secondary_categories", "confidence", "rationale"],
            },
        }


# Lowercase, without accents. Matched as substrings of the normalized message.
FALLBACK_KEYWORDS = {
    Category.DATE_CHANGE: ["cambiar la fecha", "cambio de fecha", "otra fecha", "un dia antes", "un dia despues",
                           "pasar mi viaje", "adelantar", "postergar", "reprogramar"],
    Category.PAYMENT_ISSUE: ["pago", "pague", "pagar", "cobro", "cobraron", "tarjeta", "rechaz", "cuotas"],
    Category.CANCELLATION: ["cancelar", "cancelacion", "dar de baja", "no voy a poder ir"],
    Category.BOOKING_CHANGE: ["cambiar el nombre", "acompanante", "agregar", "sumar", "un amigo mas",
                              "una persona mas", "lugar para"],
    Category.INQUIRY: ["incluye", "a que hora", "conviene", "horario", "traslado"],
}


class FallbackClassifier(BaseClassifier):
    name = "fallback"
    SINGLE_MATCH_CONFIDENCE = 0.8
    QUESTION_ONLY_CONFIDENCE = 0.5
    NO_MATCH_CONFIDENCE = 0.3

    def classify(self, text: str) -> Classification:
        normalized = _normalize(text)
        first_position = {}
        matched_keywords = []
        for category, keywords in FALLBACK_KEYWORDS.items():
            positions = [normalized.find(k) for k in keywords if k in normalized]
            if positions:
                first_position[category] = min(positions)
                matched_keywords += [k for k in keywords if k in normalized]

        if not first_position:
            if "?" in text:
                return Classification(Category.INQUIRY, self.QUESTION_ONLY_CONFIDENCE, "Question with no known keywords")
            return Classification(Category.OTHER, self.NO_MATCH_CONFIDENCE, "No known keywords")

        ordered = sorted(first_position, key=first_position.get)
        return Classification(
            category=ordered[0],
            confidence=self.SINGLE_MATCH_CONFIDENCE,
            rationale=f"Keywords: {', '.join(matched_keywords)}",
            secondary_categories=ordered[1:],
        )


def _normalize(text: str) -> str:
    without_accents = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return " ".join(without_accents.lower().split())


def get_classifier() -> BaseClassifier:
    if settings.ANTHROPIC_API_KEY:
        return ClaudeClassifier(settings.ANTHROPIC_API_KEY, settings.ANTHROPIC_MODEL)
    return FallbackClassifier()
