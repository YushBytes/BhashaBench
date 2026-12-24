"""Turns the scored conversations of one bot test into findings.

Pure: takes what the runs recorded and returns plain statements, each with the
conversations that prove it. Only observable facts are stated. Whether an
answer was *true* or *polite* is not observable here and is never claimed.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import StrEnum

SLOW_REPLY_MS = 3000.0
"""A judgement call, stated wherever it is used: longer than this is a pause a
caller notices."""


class CaseStatus(StrEnum):
    WAITING = "waiting"
    RUNNING = "running"
    PASSED = "passed"
    FAILED = "failed"
    UNJUDGED = "unjudged"
    """Ended for a reason that says nothing about the bot."""


@dataclass(frozen=True, slots=True)
class CaseResult:
    run_id: uuid.UUID
    case: str
    title: str
    question: str
    language: str
    status: CaseStatus
    outcome: str | None
    latencies_ms: tuple[float, ...] = ()
    empty_replies: int = 0
    caller_rules: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True, slots=True)
class Finding:
    kind: str
    severity: str
    """`problem` made a test fail; `warning` did not; `unjudged` is not about the bot."""
    title: str
    detail: str
    run_ids: tuple[uuid.UUID, ...]


OUTCOMES: dict[str, tuple[str, str]] = {
    "no_progress": (
        "Did not understand the caller",
        "The caller repeated or rephrased the request and still got no usable answer.",
    ),
    "wrong_day": (
        "Booked the wrong day",
        "The bot kept a day the caller did not ask for, even after being corrected twice.",
    ),
    "wrong_time": (
        "Booked the wrong time",
        "The bot kept a time the caller did not ask for, even after being corrected twice.",
    ),
    "wrong_answer": (
        "Did not give the right answer",
        "The bot's replies did not contain the answer you gave us for this question.",
    ),
    "booking_not_saved": (
        "Said it was booked, but it was not",
        "The bot told the caller it was booked, and no such booking appeared in your booking list.",
    ),
    "saved_wrong_day": (
        "Saved the booking for the wrong day",
        "The day in your booking list is not the one the caller wanted. Either the bot saved "
        "something else, or it chose a day without asking.",
    ),
    "saved_wrong_time": (
        "Saved the booking for the wrong time",
        "The time in your booking list is not the one the caller wanted. Either the bot saved "
        "something else, or it chose a time without asking.",
    ),
    "saved_wrong_name": (
        "Saved the booking without the caller's name",
        "A new booking appeared in your booking list, but not under the caller's name.",
    ),
    "reply_unheard": (
        "We could not hear a reply",
        "Our listening tool failed on something the bot said. This is our fault, not the bot's.",
    ),
    "bookings_unread": (
        "Your booking list could not be read",
        "The bot said it was booked, but your booking list did not answer, so we could not check.",
    ),
    "bot_refused": (
        "Turned the caller away",
        "The bot said it could not help, and said so again when the caller asked once more.",
    ),
    "bot_unintelligible": (
        "Sent empty replies",
        "The caller asked the bot to repeat itself and still got nothing.",
    ),
    "turn_budget_exhausted": (
        "Never confirmed the request",
        "The conversation reached its limit and the bot had not said it was done.",
    ),
    "bot_ended_session": (
        "Ended the conversation too early",
        "The bot closed the conversation before the caller got what they came for.",
    ),
    "bot_protocol_error": (
        "Sent a reply that could not be read",
        "The bot answered in a format that does not follow the connection guide.",
    ),
    "external_bot_unavailable": (
        "The bot could not be reached",
        "The connection failed during the test, so these conversations say nothing about the bot.",
    ),
    "cancelled": ("Stopped before it finished", "The test was stopped."),
    "abandoned": (
        "Interrupted on our side",
        "Our server stopped during the conversation. This is not the bot's fault.",
    ),
}
_OTHER_FAIL = ("Did not finish the request", "The caller did not get what they came for.")
_OTHER_UNJUDGED = ("Interrupted on our side", "Something failed on our side, not the bot's.")


def outcome_text(outcome: str | None, status: CaseStatus) -> tuple[str, str]:
    fallback = _OTHER_FAIL if status is CaseStatus.FAILED else _OTHER_UNJUDGED
    return OUTCOMES.get(outcome or "", fallback)


def findings(cases: Sequence[CaseResult]) -> list[Finding]:
    """Problems first, then warnings, then what could not be judged."""
    grouped: dict[tuple[str, str], list[CaseResult]] = {}
    for case in cases:
        if case.status is CaseStatus.FAILED:
            grouped.setdefault(("problem", case.outcome or "other"), []).append(case)
        elif case.status is CaseStatus.UNJUDGED:
            grouped.setdefault(("unjudged", case.outcome or "other"), []).append(case)

    def outcomes(severity: str) -> list[Finding]:
        rows = [(k[1], v) for k, v in grouped.items() if k[0] == severity]
        rows.sort(key=lambda row: -len(row[1]))
        return [
            Finding(
                kind=outcome,
                severity=severity,
                title=(text := outcome_text(outcome, group[0].status))[0],
                detail=text[1],
                run_ids=tuple(c.run_id for c in group),
            )
            for outcome, group in rows
        ]

    finished = [
        c for c in cases if c.status in (CaseStatus.PASSED, CaseStatus.FAILED)
    ]  # an unjudged conversation is evidence of nothing
    signals = (
        (
            "wrong_detail",
            "Got a number wrong",
            "The bot repeated a number differently from how the caller gave it.",
            [c for c in finished if "bot.wrong_fact" in c.caller_rules],
        ),
        (
            "wrong_day_corrected",
            "Booked the wrong day at first",
            "The bot said it was booked for a day the caller did not ask for. "
            "The caller had to correct it.",
            [c for c in finished if "bot.wrong_day" in c.caller_rules and c.outcome != "wrong_day"],
        ),
        (
            "wrong_time_corrected",
            "Booked the wrong time at first",
            "The bot said it was booked for a time the caller did not ask for. "
            "The caller had to correct it.",
            [
                c
                for c in finished
                if "bot.wrong_time" in c.caller_rules and c.outcome != "wrong_time"
            ],
        ),
        (
            "empty_reply",
            "Sent an empty reply",
            "At least one reply had no words in it.",
            [c for c in finished if c.empty_replies and c.outcome != "bot_unintelligible"],
        ),
        (
            "asked_to_repeat",
            "Asked the caller to repeat",
            "The bot did not understand something the first time.",
            [
                c
                for c in finished
                if "bot.misheard" in c.caller_rules and c.outcome != "no_progress"
            ],
        ),
        (
            "asked_again",
            "Asked for something it already knew",
            "The caller had already given this detail.",
            [c for c in finished if "bot.asked_again" in c.caller_rules],
        ),
        (
            "slow_reply",
            "Slow replies",
            f"At least one reply took longer than {SLOW_REPLY_MS / 1000:.0f} seconds.",
            [c for c in finished if any(ms > SLOW_REPLY_MS for ms in c.latencies_ms)],
        ),
    )
    warnings = [
        Finding(kind, "warning", title, detail, tuple(c.run_id for c in hit))
        for kind, title, detail, hit in signals
        if hit
    ]
    return [*outcomes("problem"), *warnings, *outcomes("unjudged")]


def typical_and_slowest(cases: Sequence[CaseResult]) -> tuple[float, float, int] | None:
    """Median (nearest rank), maximum and count of every measured reply time."""
    times = sorted(ms for c in cases for ms in c.latencies_ms)
    if not times:
        return None
    return times[math.ceil(len(times) / 2) - 1], times[-1], len(times)


def changes(
    now: Sequence[CaseResult], before: Sequence[CaseResult]
) -> tuple[list[CaseResult], list[CaseResult]]:
    """`(fixed, broken)` since an earlier test, for cases judged both times."""
    was = {(c.case, c.language): c.status for c in before}
    fixed = [
        c
        for c in now
        if c.status is CaseStatus.PASSED and was.get((c.case, c.language)) is CaseStatus.FAILED
    ]
    broken = [
        c
        for c in now
        if c.status is CaseStatus.FAILED and was.get((c.case, c.language)) is CaseStatus.PASSED
    ]
    return fixed, broken


__all__ = [
    "SLOW_REPLY_MS",
    "CaseResult",
    "CaseStatus",
    "Finding",
    "changes",
    "findings",
    "outcome_text",
    "typical_and_slowest",
]
