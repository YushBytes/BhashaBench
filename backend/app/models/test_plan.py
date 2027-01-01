"""Tests written for one bot from its owner's description.

The scenarios live in `items` until a test is started; then each becomes an
ordinary `Scenario` row, named by its content, so an edited test never rewrites
one an earlier result was scored against.
"""

from __future__ import annotations

import uuid
from enum import StrEnum
from typing import Any

from sqlalchemy import Enum, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class PlanStatus(StrEnum):
    WRITING = "writing"
    READY = "ready"
    FAILED = "failed"


class BotTestPlan(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "bot_test_plans"
    __table_args__ = (Index("ix_bot_test_plans_integration_id", "integration_id"),)

    project_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    integration_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("bot_integrations.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[PlanStatus] = mapped_column(
        Enum(
            PlanStatus,
            name="bot_test_plan_status",
            create_constraint=True,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=PlanStatus.WRITING,
    )
    problem: Mapped[str | None] = mapped_column(String(300), nullable=True)
    """Why there are no tests, or fewer than were asked for."""
    asked: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    """What it was written from: size, languages, the profile, and for a
    follow-up the failure it looks into."""
    items: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    """`app.generation.planner.PlannedTest`, in the order they run."""
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


__all__ = ["BotTestPlan", "PlanStatus"]
