"""Looks in the owner's booking list before and after a conversation.

What is kept is only whether the booking appeared and which of its details
were wrong, under `NAMESPACE` in the run's metadata. The list itself, which can
hold real customers' details, is never stored or logged.
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass
from datetime import date
from itertools import pairwise
from typing import Any

from sqlalchemy.orm import Session

from app.caller.providers.deterministic import accepted_changes
from app.core.config import Settings
from app.evaluation.bookings import compare
from app.generation.planner import CUSTOMER_NAMES
from app.models.bot_integration import BotIntegration
from app.models.bot_test import WRITTEN_FOR_BOT, BotTest
from app.models.test_run import TestRun
from app.pipeline.bots.booking_list import BookingList
from app.pipeline.errors import (
    BotAdapterError,
    BotAuthenticationError,
    BotHostNotFoundError,
    BotProtocolError,
    BotTargetRefusedError,
    BotTimeoutError,
)
from app.pipeline.modes import RunOutcome
from app.repositories import bot_tests as repo
from app.repositories import pipeline_runs as run_repo
from app.services import integration_service
from app.services.errors import ConflictError
from app.services.test_packs import get_pack
from app.utils.timing import today_in_india

NAMESPACE = "booking_check"
WAITING = {"status": "waiting"}
RETRY_AFTER_SECONDS = (0.0, 2.0, 5.0)
"""A bot may save a moment after it answers."""

_PROBLEMS: tuple[tuple[type[BotAdapterError], str], ...] = (
    (BotAuthenticationError, "it did not accept the key"),
    (BotHostNotFoundError, "there is no computer with the name in its link"),
    (BotTargetRefusedError, "our safety rules do not let us contact this address"),
    (BotTimeoutError, "it took too long to answer"),
    (BotProtocolError, "it did not answer with a JSON list of bookings"),
)


@dataclass(frozen=True, slots=True)
class Watch:
    """One conversation's view of the list. `before` is `None` if it was unreadable."""

    run_id: uuid.UUID
    bookings: BookingList | None
    before: Any
    today: date


def require_readable(integration: BotIntegration, settings: Settings) -> None:
    """One clear message before the test, not ten conversations left unjudged."""
    try:
        bookings = integration_service.booking_list_of(integration, settings)
        assert bookings is not None
        asyncio.run(bookings.read())
    except BotAdapterError as exc:
        why = next((text for kind, text in _PROBLEMS if isinstance(exc, kind)), "nothing answered")
        raise ConflictError(
            f"could not start the test: the booking list could not be read, {why}"
        ) from exc


async def begin(session: Session, settings: Settings, run_id: uuid.UUID) -> Watch | None:
    """Read the list before the conversation; `None` when this run has no such check."""
    run = session.get(TestRun, run_id)
    if run is None or NAMESPACE not in (run.run_metadata or {}):
        return None
    used = run_repo.pipeline_metadata_of(run)["bot_integration"]["id"]
    integration = session.get(BotIntegration, uuid.UUID(used))
    today = today_in_india()
    bookings, before = None, None
    try:
        if integration is not None:
            bookings = integration_service.booking_list_of(integration, settings)
        if bookings is not None:
            before = await bookings.read()
    except (BotAdapterError, ConflictError):
        pass  # recorded as unread by `finish`
    return Watch(run_id, bookings, before, today)


async def finish(session: Session, watch: Watch) -> None:
    """Read it again and record what appeared. Commits."""
    run = session.get(TestRun, watch.run_id)
    if run is None:
        return
    session.refresh(run)
    if run_repo.pipeline_metadata_of(run).get("outcome") != RunOutcome.GOAL_ACHIEVED.value:
        return  # nothing was announced, so there is nothing to look for
    test = session.get(BotTest, run.bot_test_id)
    assert test is not None
    language = repo.place_of(run)["language"]
    facts = repo.scenarios_of(session, [run.id])[run.id].spec["known_facts"]
    names = {value for key, value in facts.items() if key.endswith("_name")}
    if test.pack_key == WRITTEN_FOR_BOT:
        names |= CUSTOMER_NAMES
    else:
        names |= {
            value
            for spec in get_pack(test.pack_key).specs.values()
            for key, value in spec.known_facts.items()
            if key.endswith("_name")
        }
    turns = repo.turns_of(session, [run.id])[run.id]
    accepted = accepted_changes(
        [
            (bot.content or "", caller.content or "")
            for bot, caller in pairwise(turns)
            if bot.speaker.value == "bot"
        ],
        language=language,
        known_facts=facts,
        today=watch.today,
    )
    found: dict[str, Any] = {"status": "unread"}
    if watch.bookings is not None and watch.before is not None:
        for seconds in RETRY_AFTER_SECONDS:
            await asyncio.sleep(seconds)
            try:
                after = await watch.bookings.read()
            except BotAdapterError:
                continue
            found = compare(
                watch.before,
                after,
                names=names,
                time=facts["preferred_time"],
                today=watch.today,
                accepted=[{"preferred_date": "day", "preferred_time": "time"}[k] for k in accepted],
            )
            if found == {"status": "saved", "wrong": []}:
                break
    run.run_metadata = {**run.run_metadata, NAMESPACE: found}
    session.commit()


__all__ = ["NAMESPACE", "WAITING", "Watch", "begin", "finish", "require_readable"]
