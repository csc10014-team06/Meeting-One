"""Call the shared Gemini JSON client to answer from a meeting transcript."""
from __future__ import annotations

from ai.llm.gemini import GeminiError

from .prompt import RESPONSE_SCHEMA, SYSTEM, build_user_prompt


def answer(question: str, transcript: str, api_key: str, model: str, *, timeout: int = 300,
           retries: int = 6, thinking: str | None = None) -> dict:
    from ai.llm.gemini import generate_json

    try:
        result, _raw = generate_json(
            SYSTEM, build_user_prompt(question, transcript), RESPONSE_SCHEMA, api_key, model=model,
            timeout=timeout, retries=retries, thinking=thinking,
        )
        return result
    except GeminiError:
        raise
    except Exception as exc:
        raise GeminiError(f"Gemini request failed: {exc}") from exc
