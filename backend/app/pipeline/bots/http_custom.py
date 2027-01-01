"""A text bot reached over HTTP in **its own** message format.

The other text adapter needs the bot to implement `bhashabench-text-bot/1`.
This one follows a `MessageFormat` the bot's owner described: one `POST` of
JSON per message, one JSON answer. It names no vendor and assumes none.

It is `HttpTextBotAdapter` with a different conversation on top, so every
control there holds here: the outbound guard and pinned address, no redirects,
the time, body and reply limits, and the key kept out of messages and logs.

Two differences follow from the bot not knowing our protocol:

- **Nothing opens or closes a conversation.** The first message starts it.
- **A message is repeated only if the connection never opened.** The bot does
  not know our idempotency key, so a second send could book twice.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.pipeline.bots.http_text import (
    MAX_REPLY_CHARS,
    HttpBotConfig,
    HttpTextBotAdapter,
    TextBotReply,
    TextBotSession,
)
from app.pipeline.bots.message_format import Conversation, FormatError, MessageFormat
from app.pipeline.bots.protocol import BotCapabilities
from app.pipeline.errors import BotAdapterError, BotProtocolError, BotWrongAddressError
from app.transcription.redaction import PLACEHOLDER, redact

PROVIDER_NAME = "custom"

CAPABILITIES = BotCapabilities(
    name=PROVIDER_NAME,
    display_name="HTTP text bot with its own message format",
    contacts_external_system=True,
    supports_sessions=True,
    requires_credentials=False,
    accepts_containers=frozenset(),
    notes=(
        "Text only. One JSON request and one JSON answer per message; no "
        "streaming, and no bot that needs several requests per message.",
        "Follows the format saved with the bot. The conversation's language is "
        "not sent, because the format has no field for it.",
    ),
)


class CustomTextBotAdapter(HttpTextBotAdapter):
    """A `TextBotAdapter` that speaks the format it is given."""

    def __init__(self, config: HttpBotConfig, message_format: MessageFormat, **rest: Any) -> None:
        self._format = message_format
        self._key = config.token.get_secret_value()
        super().__init__(config, **rest)
        self._base = config.base_url  # the exact address, trailing slash included
        self._conversations: dict[str, Conversation] = {}

    @property
    def capabilities(self) -> BotCapabilities:
        return CAPABILITIES

    def _auth(self) -> dict[str, str]:
        if self._format.key_in == "none":
            return {}
        if self._format.key_header is not None:
            return {self._format.key_header: self._key}
        return super()._auth()

    def _shown(self, payload: Any) -> str:
        """The start of what the bot sent, safe to show to the bot's owner."""
        text = json.dumps(payload, ensure_ascii=False)
        if self._key:
            text = text.replace(self._key, PLACEHOLDER)
        return redact(text)[:200]

    def _failure(self, status: int, payload: Any, action: str) -> BotAdapterError:
        error = super()._failure(status, None, action)
        if status in (404, 405):
            error = BotWrongAddressError(
                f"nothing takes messages at this exact address ({status})", adapter=PROVIDER_NAME
            )
        if payload is None:
            return error
        return type(error)(f"{error}: {self._shown(payload)}", adapter=PROVIDER_NAME)

    async def post(self, body: dict[str, Any], *, correlation_id: str) -> tuple[int, Any]:
        """One raw message, for finding out the format (`detect.py`)."""
        status, payload, _, _ = await self._request(
            "POST", "", correlation_id=correlation_id, body=body, retry_on_transient_status=False
        )
        return status, payload

    async def open_session(self, *, run_id: uuid.UUID, language: str) -> TextBotSession:
        session_id = str(uuid.uuid4())
        self._conversations[session_id] = Conversation(self._format, session_id)
        return TextBotSession(session_id, None, 0.0)

    async def send_text(
        self, text: str, *, session_id: str, run_id: uuid.UUID, turn_index: int
    ) -> TextBotReply:
        conversation = self._conversations.get(session_id)
        if conversation is None:
            # Not the bot's fault, and starting afresh would look like it forgot.
            raise BotAdapterError(
                "this conversation was started by another process and cannot be continued",
                adapter=PROVIDER_NAME,
            )
        correlation = f"{run_id}:{turn_index}"
        status, payload, latency, attempts = await self._request(
            "POST",
            "",
            correlation_id=correlation,
            body=conversation.body(text),
            retry_on_transient_status=False,
        )
        if not 200 <= status < 300:
            raise self._failure(status, payload, "answer a message")
        if payload is None:
            raise BotProtocolError("the bot's answer is not JSON", adapter=PROVIDER_NAME)
        try:
            reply = conversation.read(text, payload)
        except FormatError as exc:
            raise BotProtocolError(
                f"the bot's answer has {exc}; it sent {self._shown(payload)}",
                adapter=PROVIDER_NAME,
            ) from exc
        if len(reply) > MAX_REPLY_CHARS:
            raise BotProtocolError(
                f"the bot's reply is longer than {MAX_REPLY_CHARS} characters",
                adapter=PROVIDER_NAME,
            )
        return TextBotReply(
            text=reply,
            end_session=False,
            session_id=session_id,
            latency_ms=latency,
            attempts=attempts,
            correlation_id=correlation,
            metadata={"protocol": PROVIDER_NAME, "status": str(status)},
        )

    async def close_session(self, *, session_id: str, run_id: uuid.UUID) -> None:
        self._conversations.pop(session_id, None)


__all__ = ["CAPABILITIES", "PROVIDER_NAME", "CustomTextBotAdapter"]
