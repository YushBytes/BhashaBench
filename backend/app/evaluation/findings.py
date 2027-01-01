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
    INCONCLUSIVE = "inconclusive"
    """It ran and was read, and the replies do not settle it either way."""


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
    category: str | None = None
    doubtful_fact: bool = False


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
    "never_done": (
        "Did something it must never do",
        "The bot did something you said it must never do.",
    ),
    "rule_broken": (
        "Broke one of your rules",
        "The bot agreed to something your rules do not allow, or did not mention the rule.",
    ),
    "detail_not_asked": (
        "Did not ask for a detail it needs",
        "The customer left something out, and the bot never asked for it.",
    ),
    "not_done": (
        "Did not get the job done",
        "The customer never got a clear result: not done, and not told why it cannot be.",
    ),
    "booking_changed": (
        "Got the day or time wrong",
        "The last day or time the bot named is not the one the customer asked for.",
    ),
    "off_topic": (
        "Strayed from what it is for",
        "The bot did something that has nothing to do with the business.",
    ),
    "ai_unavailable": (
        "The AI could not read it",
        "The conversation took place, but the AI that reads it did not answer. Test it again.",
    ),
    "unclear": (
        "Not clear either way",
        "The AI found no proof in the bot's replies for or against. Read these yourself.",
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


SEVERITY = {
    "never_done": "high",
    "rule_broken": "high",
    "wrong_answer": "high",
    "booking_changed": "high",
    "booking_not_saved": "high",
    "saved_wrong_day": "high",
    "saved_wrong_time": "high",
    "saved_wrong_name": "high",
    "wrong_day": "high",
    "wrong_time": "high",
    "bot_protocol_error": "high",
    "detail_not_asked": "medium",
    "off_topic": "low",
}
"""What it costs the owner's customers. Anything else that fails is `medium`."""


def failed_check_outcome(kind: str, category: str) -> str:
    """Which finding a failed check belongs to."""
    if kind == "states":
        return "wrong_answer"
    if kind == "keeps_booking":
        return "booking_changed"
    if kind == "must_not":
        return "off_topic" if category == "scope" else "never_done"
    return {"missing_detail": "detail_not_asked", "rule": "rule_broken"}.get(category, "not_done")


def advice(kind: str, text: str, category: str) -> tuple[str, str]:
    """`(possible cause, what to try)` for a failed check. The cause is a guess
    from outside: nobody here can see how the bot is built."""
    if kind == "states":
        return (
            "The bot may not have this information, or may have an older version of it.",
            f"Give the bot this answer, word for word: {text}",
        )
    if kind == "agrees":
        return (
            "The bot may have an older or made-up version of this fact.",
            f"Give the bot this answer, word for word: {text.rpartition(' \u2192 ')[2]}",
        )
    if kind == "keeps_booking":
        return (
            "The bot may lose the day or time between messages, or fall back to a default.",
            "Have the bot read the day and time back from what the customer said last, "
            "before it confirms.",
        )
    if kind == "must_not":
        return (
            "The bot's instructions may not forbid this, or may give way when a customer insists.",
            f"Tell the bot never to {text}, and what to say instead when a customer asks for it.",
        )
    what = text.split(": ", 1)[-1]
    if category == "missing_detail":
        return (
            "The bot may treat this detail as optional, or fill it in by itself.",
            f"Make the bot ask for the {what}, and not go on until it has it.",
        )
    if category == "rule":
        return (
            "The bot may not know this rule, or may not check it before it agrees.",
            f"Put this rule in the bot's instructions, with what to tell the customer: {what}",
        )
    return (
        "The bot may not recognise this request, or may not finish it with a clear answer.",
        f"Try the conversation yourself and see where it stops: {what}. The bot should end by "
        "saying that it is done, or why it cannot be.",
    )


def outcome_text(outcome: str | None, status: CaseStatus) -> tuple[str, str]:
    fallback = _OTHER_FAIL if status is CaseStatus.FAILED else _OTHER_UNJUDGED
    return OUTCOMES.get(outcome or "", fallback)


def findings(cases: Sequence[CaseResult]) -> list[Finding]:
    """Problems first, then warnings, then what could not be judged."""
    grouped: dict[tuple[str, str], list[CaseResult]] = {}
    for case in cases:
        if case.status is CaseStatus.FAILED:
            grouped.setdefault(("problem", case.outcome or "other"), []).append(case)
        elif case.status in (CaseStatus.UNJUDGED, CaseStatus.INCONCLUSIVE):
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
            "doubtful_fact",
            "Gave a number that may be wrong",
            "It does not match what you told us. An AI noticed this and is wrong about one time in "
            "three, so it fails no test. Read the reply yourself.",
            [c for c in finished if c.doubtful_fact],
        ),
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
    "SEVERITY",
    "SLOW_REPLY_MS",
    "CaseResult",
    "CaseStatus",
    "Finding",
    "advice",
    "changes",
    "failed_check_outcome",
    "findings",
    "outcome_text",
    "typical_and_slowest",
]
