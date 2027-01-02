"""Request and response shapes for connected bots ("bring your own bot").

No response model has a token field. `credential_hint` is all that is ever
returned, and the request models take the token as a `SecretStr` named
`token`, which the 422 handler never echoes.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.caller.answers import states_answer
from app.models.bot_integration import CheckStatus, IntegrationProtocol
from app.pipeline.bots.message_format import MessageFormat
from app.schemas.profile import BotProfile

MAX_FACTS = 12


class BotFact(BaseModel):
    """One thing the bot must get right, asked as its own conversation."""

    model_config = ConfigDict(str_strip_whitespace=True)

    question: str = Field(
        min_length=3, max_length=200, description="Sent to the bot as written, in any language."
    )
    answer: str = Field(
        min_length=1,
        max_length=100,
        description="What a right reply contains; commas separate parts. Times and numbers are "
        "compared as such, anything else by its words.",
    )

    @field_validator("answer")
    @classmethod
    def _can_be_checked(cls, value: str) -> str:
        if not states_answer(value, value):
            raise ValueError("the answer needs a word, a number or a time in it")
        return value


def _no_repeats(facts: list[BotFact] | None) -> list[BotFact] | None:
    asked = [fact.question.casefold() for fact in facts or ()]
    if len(set(asked)) != len(asked):
        raise ValueError("the same question is listed twice")
    return facts


Facts = Annotated[list[BotFact], Field(max_length=MAX_FACTS), AfterValidator(_no_repeats)]


class IntegrationCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="A label for this bot.")
    protocol: IntegrationProtocol = Field(
        description="`http` for a text bot speaking `bhashabench-text-bot/1`, `ws_voice` "
        "for a streaming voice bot speaking `bhashabench-voice-bot/1` "
        "(docs/guides/BOT_PROTOCOL.md), "
        "`custom` for a text bot with its own JSON format, described by `message_format`."
    )
    url: str = Field(
        max_length=2048,
        description="`https://...` base URL for `http`; the exact address messages are "
        "posted to for `custom`; `wss://...` voice endpoint for "
        "`ws_voice`. Plain http/ws is accepted only for a loopback bot in development.",
    )
    token: SecretStr = Field(
        default=SecretStr(""),
        description="The key BhashaBench sends the bot. Stored encrypted; never returned. "
        "Only a `custom` bot with `key_in: none` may leave it out.",
    )
    message_format: MessageFormat | None = Field(
        default=None, description="Needed for `custom`, and refused for the others."
    )
    default_language: str = Field(
        default="hi-IN", description="BCP 47 tag used by connection checks."
    )
    facts: Facts = Field(
        default_factory=list, description=f"Up to {MAX_FACTS} questions that every test also asks."
    )
    bookings_url: str | None = Field(
        default=None,
        max_length=2048,
        description="Answers `GET` with a JSON list of the bookings the bot has made. Read "
        "before and after each booking conversation; its contents are never stored.",
    )
    bookings_token: SecretStr | None = Field(
        default=None, description="Sent to `bookings_url` as a bearer token, if it needs one."
    )


class IntegrationUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, max_length=2048)
    token: SecretStr | None = Field(
        default=None, description="A replacement token. Omit to keep the stored one."
    )
    default_language: str | None = None
    protocol: IntegrationProtocol | None = None
    message_format: MessageFormat | None = None
    facts: Facts | None = Field(default=None, description="Replaces the list; omit to keep it.")
    bookings_url: str | None = Field(
        default=None, max_length=2048, description="Omit to keep it; empty removes it and its key."
    )
    bookings_token: SecretStr | None = Field(
        default=None, description="Omit to keep the stored one; empty removes it."
    )
    profile: BotProfile | None = Field(
        default=None, description="What the bot is for, as its owner approves it. Omit to keep it."
    )


class IntegrationCheckRequest(BaseModel):
    language: str | None = Field(
        default=None, description="Language for the check; defaults to the integration's."
    )


class FormatDetectRequest(BaseModel):
    url: str = Field(max_length=2048, description="The exact address messages are posted to.")
    token: SecretStr = Field(default=SecretStr(""), description="Used once and not stored.")


class FormatDetectResponse(BaseModel):
    """An example message and the bot's answer to it, or why there is none."""

    outcome: str = Field(
        description="`connected`, `unknown_format` when the bot is there but must be described "
        "by hand, or the outcome of a failed connection check."
    )
    message: str
    example: dict[str, Any] | None
    reply: Any
    key_in: str
    key_header: str | None


class CapabilityRead(BaseModel):
    """What the adapter declares, separate from what a check verified."""

    contacts_external_system: bool
    supports_sessions: bool
    requires_credentials: bool
    accepts_containers: list[str]
    supports_caller_barge_in: bool
    execution_mode: str = Field(description="The run mode this protocol is tested in.")
    notes: list[str]


class LastCheckRead(BaseModel):
    outcome: str = Field(
        description="`connected`, `authentication_failed`, `target_refused`, `host_not_found`, "
        "`not_a_bot`, `unreachable`, `timeout`, `protocol_error` or `session_rejected`."
    )
    message: str
    protocol: str
    latency_ms: float | None
    verified: dict[str, bool | None] = Field(
        description="Per capability: `true` seen working, `false` seen failing or not "
        "carried by the protocol, `null` not exercised by a check (a run measures it)."
    )
    detail: dict[str, Any]


class IntegrationRead(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    name: str
    protocol: IntegrationProtocol
    url: str
    message_format: MessageFormat | None
    credential_hint: str = Field(
        description="The token's last four characters, never more. Empty when the bot has no key."
    )
    default_language: str
    facts: list[BotFact]
    bookings_url: str | None
    bookings_credential_hint: str | None = Field(
        description="The booking list key's last characters; `null` when it has none."
    )
    profile: BotProfile | None = Field(description="`null` until the owner approved one.")
    check_status: CheckStatus = Field(
        description="`connected` only after a successful check; `unverified` after any "
        "change to the URL, the token or the message format."
    )
    last_checked_at: datetime | None
    last_check: LastCheckRead | None
    declared: CapabilityRead
    created_at: datetime
    updated_at: datetime


class IntegrationCheckResponse(BaseModel):
    integration: IntegrationRead
    ok: bool


__all__ = [
    "BotFact",
    "CapabilityRead",
    "FormatDetectRequest",
    "FormatDetectResponse",
    "IntegrationCheckRequest",
    "IntegrationCheckResponse",
    "IntegrationCreate",
    "IntegrationRead",
    "IntegrationUpdate",
    "LastCheckRead",
]
