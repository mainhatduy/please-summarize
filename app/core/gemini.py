"""Shared Gemini client and a small base class for services that call it."""

import logging
from functools import cache

from google import genai
from google.genai import types
from pydantic import BaseModel

from app.core.config import Config


@cache
def get_client() -> genai.Client:
    """Return the process-wide Gemini client, created on first use."""
    return genai.Client(api_key=Config.GEMINI_API_KEY)


class GeminiService:
    """Base class giving services a lazily created client and text-generation helpers."""

    log = logging.getLogger("bot.gemini")

    def __init__(self, client: genai.Client | None = None) -> None:
        self._client = client
        self.model = Config.MODEL_NAME

    @property
    def client(self) -> genai.Client:
        client = getattr(self, "_client", None)
        if client is None:
            client = self._client = get_client()
        return client

    @client.setter
    def client(self, value: genai.Client) -> None:
        self._client = value

    def _generate(self, prompt: str, schema: type[BaseModel] | None = None) -> str:
        """Call Gemini and return the stripped text. Errors propagate to the caller."""
        kwargs = {}
        if schema is not None:
            kwargs["config"] = types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
            )
        response = self.client.models.generate_content(model=self.model, contents=prompt, **kwargs)
        return (response.text or "").strip()

    def _generate_or(self, prompt: str, fallback: str, error_fallback: str | None = None) -> str:
        """Return Gemini's text, ``fallback`` when it is empty, or ``error_fallback`` on errors."""
        try:
            return self._generate(prompt) or fallback
        except Exception as error:
            self.log.error("Lỗi khi gọi Gemini: %s", error, exc_info=True)
            return fallback if error_fallback is None else error_fallback
