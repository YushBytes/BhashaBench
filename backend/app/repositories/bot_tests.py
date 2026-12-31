"""SQL for automatic bot tests. Never commits; the service owns the transaction."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from app.models.bot_test import BotTest, BotTestStatus
from app.models.call_session import CallSession
from app.models.conversation_turn import ConversationTurn
from app.models.identity import User
from app.models.scenario import Scenario
from app.models.test_run import TestRun

NAMESPACE = "bot_test"
"""The `run_metadata` key holding a run's place in its test: case, language, position."""


def get(session: Session, test_id: uuid.UUID) -> BotTest | None:
    return session.get(BotTest, test_id)


def add(session: Session, test: BotTest) -> BotTest:
    session.add(test)
    session.flush()
    return test


def list_for_project(
    session: Session,
    project_id: uuid.UUID,
    *,
    integration_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[BotTest]:
    """Newest first."""
    statement = select(BotTest).where(BotTest.project_id == project_id)
    if integration_id is not None:
        statement = statement.where(BotTest.integration_id == integration_id)
    return list(
        session.scalars(statement.order_by(BotTest.created_at.desc(), BotTest.id).limit(limit))
    )


def latest_per_bot(session: Session, project_id: uuid.UUID) -> list[BotTest]:
    """The newest test of each bot that still exists."""
    statement = (
        select(BotTest)
        .where(BotTest.project_id == project_id, BotTest.integration_id.is_not(None))
        .ext(distinct_on(BotTest.integration_id))
        .order_by(BotTest.integration_id, BotTest.created_at.desc(), BotTest.id)
    )
    return list(session.scalars(statement))


def previous_completed(session: Session, test: BotTest) -> BotTest | None:
    """What a test is compared with: the one it repeats, or the last finished
    test of the same bot with the same questions."""
    if test.retest_of is not None:
        return get(session, test.retest_of)
    if test.integration_id is None:
        return None
    statement = (
        select(BotTest)
        .where(
            BotTest.integration_id == test.integration_id,
            BotTest.pack_key == test.pack_key,
            BotTest.pack_version == test.pack_version,
            BotTest.plan_id.is_not_distinct_from(test.plan_id),
            BotTest.condition == test.condition,
            BotTest.retest_of.is_(None),  # it may hold only a few of the questions
            BotTest.status == BotTestStatus.COMPLETED,
            BotTest.created_at < test.created_at,
        )
        .order_by(BotTest.created_at.desc())
        .limit(1)
    )
    return session.scalars(statement).first()


def is_running(session: Session, integration_id: uuid.UUID) -> bool:
    statement = select(BotTest.id).where(
        BotTest.integration_id == integration_id, BotTest.status == BotTestStatus.RUNNING
    )
    return session.scalars(statement).first() is not None


def running_for(session: Session, user_id: uuid.UUID) -> BotTest | None:
    """This account's test in progress. Locks the account, so two starts at
    the same moment cannot both find none."""
    session.execute(select(User.id).where(User.id == user_id).with_for_update())
    statement = select(BotTest).where(
        BotTest.created_by == user_id, BotTest.status == BotTestStatus.RUNNING
    )
    return session.scalars(statement).first()


def unfinished_ids(session: Session) -> list[uuid.UUID]:
    statement = (
        select(BotTest.id)
        .where(BotTest.status == BotTestStatus.RUNNING)
        .order_by(BotTest.created_at)
    )
    return list(session.scalars(statement))


def runs_of(session: Session, test_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, list[TestRun]]:
    """Each test's runs, in the order they are executed."""
    found: dict[uuid.UUID, list[TestRun]] = {test_id: [] for test_id in test_ids}
    if test_ids:
        for run in session.scalars(select(TestRun).where(TestRun.bot_test_id.in_(test_ids))):
            assert run.bot_test_id is not None
            found[run.bot_test_id].append(run)
    for runs in found.values():
        runs.sort(key=lambda r: place_of(r)["position"])
    return found


def place_of(run: TestRun) -> dict[str, Any]:
    return dict((run.run_metadata or {})[NAMESPACE])


def turns_of(
    session: Session, run_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[ConversationTurn]]:
    """Every turn of several runs in one query, in order."""
    found: dict[uuid.UUID, list[ConversationTurn]] = {run_id: [] for run_id in run_ids}
    if run_ids:
        statement = (
            select(CallSession.test_run_id, ConversationTurn)
            .join(ConversationTurn, ConversationTurn.call_session_id == CallSession.id)
            .where(CallSession.test_run_id.in_(run_ids))
            .order_by(ConversationTurn.turn_index)
        )
        for run_id, turn in session.execute(statement):
            found[run_id].append(turn)
    return found


def scenarios_of(session: Session, run_ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Scenario]:
    """The exact scenario each run was made with."""
    statement = (
        select(CallSession.test_run_id, Scenario)
        .join(Scenario, Scenario.id == CallSession.scenario_id)
        .where(CallSession.test_run_id.in_(run_ids))
    )
    return {row[0]: row[1] for row in session.execute(statement)}


def try_lock(session: Session, test_id: uuid.UUID) -> bool:
    """Claim a test for this process until the transaction ends.

    Held by the database, so a worker that dies releases it without cleanup.

    shortcut: one transaction stays open and idle for the whole test, needs a
    dedicated connection if the database sets a short
    `idle_in_transaction_session_timeout`.
    """
    key = int.from_bytes(test_id.bytes[:8], "big", signed=True)
    return bool(session.scalar(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": key}))


__all__ = [
    "NAMESPACE",
    "add",
    "get",
    "is_running",
    "latest_per_bot",
    "list_for_project",
    "place_of",
    "previous_completed",
    "running_for",
    "runs_of",
    "scenarios_of",
    "try_lock",
    "turns_of",
    "unfinished_ids",
]
