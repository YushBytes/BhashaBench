"""SQL for the tests written for one bot. Never commits; the service does."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.test_plan import BotTestPlan, PlanStatus


def get(session: Session, plan_id: uuid.UUID, *, lock: bool = False) -> BotTestPlan | None:
    """`lock` before changing `items`: it is read, changed and written back whole."""
    if not lock:
        return session.get(BotTestPlan, plan_id)
    return session.get(BotTestPlan, plan_id, with_for_update=True, populate_existing=True)


def add(session: Session, plan: BotTestPlan) -> BotTestPlan:
    session.add(plan)
    session.flush()
    return plan


def list_for_bot(session: Session, integration_id: uuid.UUID) -> list[BotTestPlan]:
    """Newest first."""
    return list(
        session.scalars(
            select(BotTestPlan)
            .where(BotTestPlan.integration_id == integration_id)
            .order_by(BotTestPlan.created_at.desc(), BotTestPlan.id)
        )
    )


def count_for_bot(session: Session, integration_id: uuid.UUID) -> int:
    return (
        session.scalar(
            select(func.count())
            .select_from(BotTestPlan)
            .where(BotTestPlan.integration_id == integration_id)
        )
        or 0
    )


def writing_for(session: Session, user_id: uuid.UUID) -> list[BotTestPlan]:
    return list(
        session.scalars(
            select(BotTestPlan).where(
                BotTestPlan.created_by == user_id, BotTestPlan.status == PlanStatus.WRITING
            )
        )
    )


__all__ = ["add", "count_for_bot", "get", "list_for_bot", "writing_for"]
