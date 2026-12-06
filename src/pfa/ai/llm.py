"""Thin wrapper over the Gemini API (free tier key from Google AI Studio).

Every call asks for JSON that matches a Pydantic model, so the rest of the code
never parses free text. If no key is configured, callers get ``LLMUnavailable`` and
fall back to their offline path - nothing in this project *requires* the LLM.

Free-tier note: Google may use free-tier prompts to improve its models. Only ever
send synthetic data through it, never a real bank statement.
"""

from __future__ import annotations

import time
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from ..config import get_settings

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(RuntimeError):
    """No API key, or the API could not be reached."""


class QuotaExhausted(LLMUnavailable):
    """The free tier's daily request limit for this model is used up."""


DAILY_LIMIT_MESSAGE = (
    "Gemini's free-tier daily request limit for this model is used up. It resets at "
    "midnight Pacific time (8am UK); until then the app uses its template wording.")


def _short(exc: Exception) -> str:
    message = getattr(exc, "message", None) or str(exc)
    return " ".join(str(message).split())[:300]


def _is_daily_limit(exc: Exception) -> bool:
    text = str(exc)
    return "PerDay" in text or "per day" in text.lower()


def llm_available() -> bool:
    return bool(get_settings().gemini_api_key)


def generate_json(prompt: str, schema: type[T], system: str, temperature: float = 0.1,
                  retries: int = 2) -> T:
    settings = get_settings()
    if not settings.gemini_api_key:
        raise LLMUnavailable("Set GEMINI_API_KEY in .env (free key from Google AI Studio).")

    from google import genai
    from google.genai import errors, types

    client = genai.Client(api_key=settings.gemini_api_key)
    config = types.GenerateContentConfig(
        system_instruction=system,
        temperature=temperature,
        response_mime_type="application/json",
        response_schema=schema,
    )
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = client.models.generate_content(
                model=settings.gemini_model, contents=prompt, config=config)
            return schema.model_validate_json(response.text or "")
        except errors.ClientError as exc:  # 4xx: bad key, quota (429), bad model name
            if getattr(exc, "code", None) == 429:
                if _is_daily_limit(exc):  # waiting seconds won't help - fail fast
                    raise QuotaExhausted(DAILY_LIMIT_MESSAGE) from exc
                if attempt < retries:  # per-minute limit: a short wait does help
                    time.sleep(20 * (attempt + 1))
                    last_error = exc
                    continue
            raise LLMUnavailable(f"Gemini request failed: {_short(exc)}") from exc
        except (errors.ServerError, ValidationError) as exc:
            last_error = exc
            time.sleep(2 * (attempt + 1))
    raise LLMUnavailable(f"Gemini request failed after retries: {_short(last_error)}")
