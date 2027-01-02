"""A chatbot a workspace has connected so it can be tested ("bring your own bot").

One row is one external bot: how it is spoken to (one of the two published
protocols in `docs/guides/BOT_PROTOCOL.md`, or its own `message_format`), where it
lives, and the key BhashaBench sends it. The bot itself is never built or hosted here.

- **The token is stored encrypted** (`app/core/secretbox.py`), bound to this
  row's id, and is never returned by any route: responses carry only
  `credential_hint`, the last four characters.
- **"Connected" is earned, not declared.** `check_status` starts
  `unverified`, becomes `connected` only when a real connection check through
  the adapter succeeded, and falls back to `unverified` whenever the URL or
  the credential changes. Runs may use only a `connected` integration.
- **The integration belongs to a project**, like a suite, so tenancy is the
  project's: a run may use an integration only from its own suite's project.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    LargeBinary,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class IntegrationProtocol(StrEnum):
    """How a connected bot is spoken to. Named as the adapters are."""

    HTTP = "http"
    """`bhashabench-text-bot/1`: text over HTTPS. Tests what a bot says, not audio."""
    WS_VOICE = "ws_voice"
    """`bhashabench-voice-bot/1`: streaming 16 kHz PCM over a WebSocket."""
    CUSTOM = "custom"
    """Text over HTTPS in the bot's own JSON format, described by `message_format`."""


class CheckStatus(StrEnum):
    UNVERIFIED = "unverified"
    """Saved, never checked - or changed since the last check."""
    CONNECTED = "connected"
    """The last connection check through the real adapter succeeded."""
    FAILED = "failed"
    """The last connection check failed; `last_check` says why."""


def _enum(cls: type[StrEnum], name: str) -> Enum:
    return Enum(
        cls,
        name=name,
        create_constraint=True,
        native_enum=False,
        values_callable=lambda e: [m.value for m in e],
    )


class BotIntegration(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "bot_integrations"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_bot_integrations_project_name"),
        Index("ix_bot_integrations_project_id", "project_id"),
        CheckConstraint(
            "(protocol = 'custom') = (message_format IS NOT NULL)", name="message_format_if_custom"
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    protocol: Mapped[IntegrationProtocol] = mapped_column(
        _enum(IntegrationProtocol, "bot_integration_protocol"), nullable=False
    )
    url: Mapped[str] = mapped_column(String(2048), nullable=False)
    message_format: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    """`app.pipeline.bots.message_format.MessageFormat`, for `custom` only."""
    credential_sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    """AES-GCM ciphertext of the bot's key, bound to `id`. Never returned."""
    credential_hint: Mapped[str] = mapped_column(String(8), nullable=False)
    """Empty when the bot has no key (only a `custom` bot may have none)."""
    facts: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    """Questions with the answers the owner expects: `app.schemas.integration.BotFact`."""
    profile: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    """What the bot is for, as its owner approved it: `app.schemas.profile.BotProfile`."""
    profile_draft: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True
    )
    """The owner's own words and what the AI made of them. Never used by a test."""
    bookings_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    """Lists the bookings the bot has made, so a test can see whether one was saved."""
    bookings_credential_sealed: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    """The list's own key, sealed like the bot's. `None` when it needs none."""
    bookings_credential_hint: Mapped[str | None] = mapped_column(String(8), nullable=True)
    default_language: Mapped[str] = mapped_column(String(16), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    check_status: Mapped[CheckStatus] = mapped_column(
        _enum(CheckStatus, "bot_integration_check_status"),
        nullable=False,
        default=CheckStatus.UNVERIFIED,
        server_default=CheckStatus.UNVERIFIED.value,
    )
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_check: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    """The last check's outcome, message, latency and verified capabilities."""


__all__ = ["BotIntegration", "CheckStatus", "IntegrationProtocol"]
