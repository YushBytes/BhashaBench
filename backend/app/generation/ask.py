"""One question to a language model, answered in JSON that passes a check."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.caller.llm.errors import LlmError
from app.caller.llm.models import LlmMessage, LlmRequest, LlmRole
from app.caller.llm.protocol import LlmClient


class UnusableAnswerError(ValueError):
    """The model answered, and the answer failed its check every time."""


async def ask[T](
    client: LlmClient,
    system: str,
    user: str,
    *,
    schema: dict[str, Any],
    check: Callable[[Any], T],
    max_output_tokens: int,
    attempts: int = 2,
    temperature: float = 0.0,
) -> T:
    """The checked answer. A new seed each time, or the same mistake comes back.

    Raises:
        LlmError: the model could not be reached.
        UnusableAnswerError: no attempt passed `check`, which raises `ValueError`.
    """
    problem = "it was never asked"
    for attempt in range(attempts):
        response = await client.complete(
            LlmRequest(
                messages=(LlmMessage(LlmRole.SYSTEM, system), LlmMessage(LlmRole.USER, user)),
                max_output_tokens=max_output_tokens,
                temperature=temperature if attempt == 0 else max(temperature, 0.3),
                seed=7 + attempt,
                response_schema=schema,
            )
        )
        try:
            return check(json.loads(response.text))
        except (ValueError, KeyError, TypeError) as exc:
            problem = str(exc)[:200]
    raise UnusableAnswerError(problem)


FAILURES = {
    "provider_unavailable": "The AI on this computer is not running. Start Ollama and try again.",
    "timeout": "The AI took too long. Try again when the computer is less busy.",
    "bad_request": "The AI refused the request. Check that the model is installed.",
}


def problem_text(exc: Exception) -> str:
    """What to tell a person. Never the model's own words."""
    code = exc.code if isinstance(exc, LlmError) else ""
    return FAILURES.get(code, "The AI did not give an answer we could use. Try again.")


def words_schema(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


__all__ = ["FAILURES", "UnusableAnswerError", "ask", "problem_text", "words_schema"]
