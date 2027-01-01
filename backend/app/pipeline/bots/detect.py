"""Work out how a chatbot takes messages, by sending it a few.

For the common shape only: one JSON `POST` per message, one JSON answer. The
bot is asked through the same adapter a run uses, so the outbound guard, the
pinned address and every limit hold, and only the address given is contacted.

An empty message goes first. A bot that checks its input refuses it and often
names the field it wanted, which is tried next. A bot that *answers* an empty
message would answer anything, so nothing it says later shows which field it
read: that is reported as unknown, and the owner is asked for one example.

This finds an example message and the bot's answer to it, no more. Which part
of each is which is decided where a pasted example is read, by the same code
(`frontend/lib/bot-format.ts`).
"""

from __future__ import annotations

import asyncio
import re
import uuid
from dataclasses import dataclass, replace
from typing import Any, Literal

from app.pipeline.bots.http_custom import CustomTextBotAdapter
from app.pipeline.bots.http_text import HttpBotConfig
from app.pipeline.bots.message_format import MessageFormat
from app.pipeline.bots.probe import ProbeOutcome, classify_failure
from app.pipeline.errors import BotAdapterError
from app.transcription.redaction import redact

MAX_MESSAGES = 10
DEADLINE_SECONDS = 50.0
HELLO = "Hello"

MESSAGE_FIELDS = ("message", "messages", "text", "query", "question", "prompt", "input", "content")
"""In the order they are tried when the bot does not say which it wants."""
SESSION_FIELD = re.compile(
    r"\b((?:session|conversation|thread|chat|dialog|dialogue|user|sender)_?id)\b", re.IGNORECASE
)
KEY_HEADERS = ("X-API-Key", "api-key")
"""Tried in this order when the bot refuses `Authorization: Bearer`."""

Problem = Literal["unknown_format"]


@dataclass(frozen=True, slots=True)
class Detection:
    """`example` and `reply` are both set when it worked, and only then."""

    outcome: ProbeOutcome | Problem
    message: str
    example: dict[str, Any] | None = None
    reply: Any = None
    key_in: Literal["bearer", "header", "none"] = "none"
    key_header: str | None = None


def _texts(value: Any) -> list[str]:
    """Every string in `value`, not its field names."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        value = list(value.values())
    return [t for item in value for t in _texts(item)] if isinstance(value, list) else []


def _said_something(payload: Any) -> bool:
    if isinstance(payload, dict) and payload.get("error"):
        return False  # some bots refuse with a 200
    return any(t.strip() for t in _texts(payload))


def _wanted(payload: Any) -> list[str]:
    """Known field names the bot's refusal mentions, in the order it does."""
    words = re.findall(r"\w+", " ".join(_texts(payload)).lower())
    return [name for name in dict.fromkeys(words) if name in MESSAGE_FIELDS]


def _body(field: str) -> dict[str, Any]:
    return {field: [{"role": "user", "content": HELLO}] if field == "messages" else HELLO}


def _adapter(config: HttpBotConfig, key_in: Any, header: str | None, rest: Any) -> Any:
    shape = MessageFormat(
        example=_body("message"), message_path=["message"], reply_path=[],
        key_in=key_in, key_header=header,
    )  # fmt: skip
    return CustomTextBotAdapter(config, shape, **rest)


async def detect(config: HttpBotConfig, **rest: Any) -> Detection:
    """Never raises for anything the bot or the network did."""
    config = replace(config, max_attempts=1)
    try:
        async with asyncio.timeout(DEADLINE_SECONDS):
            return await _detect(config, rest)
    except BotAdapterError as exc:
        return Detection(classify_failure(exc), redact(str(exc))[:300])
    except TimeoutError:
        return Detection(ProbeOutcome.TIMEOUT, "the bot answers too slowly for us to work it out")


async def _detect(config: HttpBotConfig, rest: Any) -> Detection:
    left = MAX_MESSAGES
    correlation = f"{uuid.uuid4()}:detect"

    async def ask(adapter: Any, body: dict[str, Any]) -> tuple[int, Any]:
        nonlocal left
        left -= 1
        answer: tuple[int, Any] = await adapter.post(body, correlation_id=correlation)
        return answer

    places: list[tuple[Any, str | None]] = [("none", None)]
    if config.token.get_secret_value():
        places = [("bearer", None), *(("header", name) for name in KEY_HEADERS)]
    for key_in, header in places:
        adapter = _adapter(config, key_in, header, rest)
        status, payload = await ask(adapter, {})
        if status not in (401, 403):
            break
    if status in (401, 403, 404, 405, 429, 502, 503, 504):
        raise adapter._failure(status, payload, "answer a message")
    if 200 <= status < 300 and _said_something(payload):
        return Detection("unknown_format", "the bot answers even an empty message")

    refusal = adapter._shown(payload) if payload is not None else f"status {status}"
    for field in dict.fromkeys([*_wanted(payload), *MESSAGE_FIELDS]):
        body = _body(field)
        for _ in range(2):
            if left <= 0:
                break
            status, payload = await ask(adapter, body)
            if 200 <= status < 300 and _said_something(payload):
                example = _with_session(body, payload)
                return Detection(
                    ProbeOutcome.CONNECTED, "", example, payload, key_in, header
                )  # fmt: skip
            # Right field, but it will not talk without a conversation id.
            needs = SESSION_FIELD.search(" ".join(_texts(payload)))
            if needs is None or needs[1] in body:
                break
            body = {**body, needs[1]: f"bhashabench-{uuid.uuid4().hex[:12]}"}
    return Detection("unknown_format", f"the bot refused every common format: {refusal}")


def _with_session(body: dict[str, Any], payload: Any) -> dict[str, Any]:
    """Send back the conversation id the bot's answer carries, under its name."""
    if "messages" in body or len(body) > 1:
        return body
    found = _session_in(payload)
    return body if found is None else {**body, found: "abc123"}


def _session_in(value: Any) -> str | None:
    if isinstance(value, dict):
        for name, item in value.items():
            if SESSION_FIELD.fullmatch(name) and isinstance(item, str | int) and item != "":
                return str(name)
        value = list(value.values())
    if isinstance(value, list):
        return next((name for item in value if (name := _session_in(item))), None)
    return None


__all__ = ["Detection", "detect"]
