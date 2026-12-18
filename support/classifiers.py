"""Message classifiers.

Two interchangeable implementations so the program runs with or without an
API key. Both return the same Classification shape.
"""

from dataclasses import dataclass, field


@dataclass
class Classification:
    category: str
    confidence: float  # 0..1
    rationale: str
    secondary_categories: list[str] = field(default_factory=list)


class BaseClassifier:
    name = "base"

    def classify(self, text: str) -> Classification:
        raise NotImplementedError


class ClaudeClassifier(BaseClassifier):
    """Uses the Anthropic API with structured output."""

    name = "claude"

    def __init__(self, api_key: str, model: str):
        self.api_key = api_key
        self.model = model

    def classify(self, text: str) -> Classification:
        # TODO: call the API with a tool / JSON schema, parse the result.
        # On API error -> return category "other", confidence 0 (goes to review).
        raise NotImplementedError


class FallbackClassifier(BaseClassifier):
    """Keyword rules. Low confidence by design: used only without an API key."""

    name = "fallback"

    def classify(self, text: str) -> Classification:
        # TODO: simple keyword matching
        raise NotImplementedError


def get_classifier() -> BaseClassifier:
    from django.conf import settings

    if settings.ANTHROPIC_API_KEY:
        return ClaudeClassifier(settings.ANTHROPIC_API_KEY, settings.ANTHROPIC_MODEL)
    return FallbackClassifier()
