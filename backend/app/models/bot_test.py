"""One automatic test of a connected bot: a pack of scenarios run together.

The row only groups. Each conversation is an ordinary `TestRun` pointing here
through `bot_test_id`, scored by the ordinary evaluator, so nothing about a
result lives in two places. The bot's name is copied because the integration
may be deleted while its results are kept.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class BotTestStatus(StrEnum):
    RUNNING = "running"
    """Created and not finished: conversations are waiting or in progress."""
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class BotTest(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "bot_tests"
    __table_args__ = (
        CheckConstraint("(status = 'running') = (finished_at IS NULL)", name="finished_at_matches"),
        Index("ix_bot_tests_project_id", "project_id"),
        Index("ix_bot_tests_integration_id", "integration_id"),
        # At most one test of a bot at a time, whichever worker creates it.
        Index(
            "uq_bot_tests_running_integration",
            "integration_id",
            unique=True,
            postgresql_where=text("status = 'running'"),
        ),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    integration_id: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("bot_integrations.id", ondelete="SET NULL"),
        nullable=True,
    )
    bot_name: Mapped[str] = mapped_column(String(120), nullable=False)
    pack_key: Mapped[str] = mapped_column(String(60), nullable=False)
    pack_version: Mapped[int] = mapped_column(nullable=False)
    languages: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    status: Mapped[BotTestStatus] = mapped_column(
        Enum(
            BotTestStatus,
            name="bot_test_status",
            create_constraint=True,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=BotTestStatus.RUNNING,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


__all__ = ["BotTest", "BotTestStatus"]
