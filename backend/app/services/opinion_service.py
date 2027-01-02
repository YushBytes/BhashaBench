"""An AI's opinion of one finished conversation, on request.

It reads what the fixed rules cannot judge: did the bot get the details right,
was it polite. It is an opinion and never a result: it changes no verdict,
count or finding, and nobody has yet measured how often this model is right
(`docs/evaluation/JUDGE_VALIDATION.md`).

The model runs on the operator's own machine and can take minutes, so the
request only marks the run and the work happens after the response. The mark
and the answer live in the run's `run_metadata`, which outlives a restart.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.caller.llm.clients.ollama import OllamaClient
from app.caller.llm.protocol import LlmClient
from app.core.config import Settings
from app.evaluation.evaluator import gather_evidence
from app.evaluation.judge import (
    CONVERSATION_RUBRIC,
    JudgeInput,
    JudgeResult,
    JudgeTurn,
    judge,
)
from app.models import TestRun
from app.pipeline.modes import TERMINAL_STATUSES
from app.repositories import caller_conversations as caller_repo
from app.repositories import pipeline_runs
from app.services.errors import ConflictError, NotFoundError
from app.utils.timing import utc_now

logger = logging.getLogger("app.opinions")

NAMESPACE = "ai_opinion"
READING, DONE, FAILED = "reading", "done", "failed"

_one_at_a_time = threading.Lock()
"""A model on a personal machine serves one reader.
shortcut: one per process, move to a queue when several people share a server."""

MAX_CONVERSATION_BYTES = 8_000
"""Fits the model's 4,096-token window beside the questions and the answer, at
three bytes a token. Ollama silently drops what does not fit, and an opinion of
half a conversation would look like one of all of it."""

FAILURES = {
    "provider_unavailable": "Ollama is not running on this computer.",
    "timeout": "The AI took too long. Try again when the computer is less busy.",
    "bad_request": "Ollama refused the request. Check that the model is installed.",
    "busy": "The AI is reading another conversation. Try again in a minute.",
}
_OTHER_FAILURE = "The AI did not give an answer we could use."


def client_for(settings: Settings) -> LlmClient:
    return OllamaClient(
        base_url=settings.opinion_ollama_url,
        model=settings.opinion_model,
        timeout_seconds=settings.opinion_timeout_seconds,
    )


def _run(session: Session, run_id: uuid.UUID) -> TestRun:
    run = pipeline_runs.get_run(session, run_id)
    if run is None:
        raise NotFoundError("TestRun", run_id)
    return run


def _store(session: Session, run: TestRun, opinion: dict[str, Any]) -> None:
    # Reassigned, not mutated: SQLAlchemy does not see a change inside JSONB.
    run.run_metadata = {**(run.run_metadata or {}), NAMESPACE: opinion}
    session.commit()


def _longest(settings: Settings) -> timedelta:
    return timedelta(seconds=settings.opinion_timeout_seconds + 60)


def read(session: Session, run_id: uuid.UUID, settings: Settings) -> dict[str, Any] | None:
    """The stored opinion, or `None`. A reading that a restart cut off is a failure."""
    opinion = dict((_run(session, run_id).run_metadata or {}).get(NAMESPACE) or {})
    if not opinion:
        return None
    started = datetime.fromisoformat(opinion["requested_at"])
    if opinion["status"] == READING and utc_now() - started > _longest(settings):
        return {**opinion, "status": FAILED, "problem": _OTHER_FAILURE}
    return opinion


def request(session: Session, run_id: uuid.UUID, settings: Settings) -> dict[str, Any]:
    """Mark a finished conversation as being read. Commits."""
    if not settings.opinion_ollama_url:
        raise ConflictError("AI opinions are switched off on this server")
    run = _run(session, run_id)
    if pipeline_runs.pipeline_metadata_of(run).get("status") not in TERMINAL_STATUSES:
        raise ConflictError("this conversation has not finished yet")
    current = read(session, run_id, settings)
    if current and current["status"] == READING:
        raise ConflictError("the AI is already reading this conversation")
    turns = _input(session, run_id).turns
    if len(turns) < 2:
        raise ConflictError("there is nothing in this conversation to read")
    if sum(len(t.text.encode()) for t in turns) > MAX_CONVERSATION_BYTES:
        raise ConflictError("this conversation is too long for the AI to read in full")
    opinion = {"status": READING, "requested_at": utc_now().isoformat()}
    _store(session, run, opinion)
    return opinion


def _input(session: Session, run_id: uuid.UUID) -> JudgeInput:
    evidence = gather_evidence(session, run_id)
    conversation = pipeline_runs.conversation_of(session, run_id)
    turns = caller_repo.list_turns(session, conversation.id) if conversation else []
    scenario = caller_repo.get_scenario(session, conversation.scenario_id) if conversation else None
    spec = dict(scenario.spec) if scenario else {}
    return JudgeInput(
        language=evidence["language"],
        objective=str((spec.get("goal") or {}).get("objective", "")),
        expected_outcomes=tuple(evidence["expected_outcomes"]),
        turns=tuple(
            JudgeTurn(t.turn_index, t.speaker.value, t.content) for t in turns if t.content
        ),
    )


def work(
    run_id: uuid.UUID,
    *,
    session_factory: Callable[[], Session],
    client_factory: Callable[[], LlmClient],
) -> None:
    """Read the conversation and store what the model said. Never raises."""
    session = session_factory()
    try:
        requested = dict((_run(session, run_id).run_metadata or {})[NAMESPACE])
        if _one_at_a_time.acquire(blocking=False):
            try:
                judge_input = _input(session, run_id)
                session.commit()  # hold no connection while the model thinks
                outcome = _outcome(asyncio.run(_ask(client_factory(), judge_input)))
            finally:
                _one_at_a_time.release()
        else:
            outcome = {"status": FAILED, "problem": FAILURES["busy"]}
        _store(session, _run(session, run_id), {**requested, **outcome})
    except Exception:
        # The run may be deleted meanwhile. Otherwise `read` reports a failure
        # once the longest possible reading time has passed.
        session.rollback()
        logger.exception("opinion.failed", extra={"run_id": str(run_id)})
    finally:
        session.close()


async def _ask(client: LlmClient, judge_input: JudgeInput) -> JudgeResult:
    try:
        # One attempt: the same question at temperature 0 gets the same answer.
        return await judge(client, judge_input, rubric=CONVERSATION_RUBRIC, max_attempts=1)
    finally:
        await client.close()


def _outcome(result: JudgeResult) -> dict[str, Any]:
    if result.status != "judged":
        return {
            "status": FAILED,
            "problem": FAILURES.get(result.failure or "", _OTHER_FAILURE),
            "record": result.as_dict(),
        }
    return {"status": DONE, "model": result.model_requested, "record": result.as_dict()}


__all__ = ["client_for", "read", "request", "work"]
