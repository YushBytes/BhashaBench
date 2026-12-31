"""Request and response shapes for automatic bot tests."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.evaluation.findings import CaseStatus
from app.models.bot_test import BotTestStatus, CallCondition


class PackCaseRead(BaseModel):
    key: str
    title: str
    question: str = Field(description="What this conversation finds out about the bot.")


class TestPackRead(BaseModel):
    __test__ = False  # not a pytest class

    key: str
    version: int
    name: str
    description: str
    languages: list[str]
    cases: list[PackCaseRead]


class BotTestStart(BaseModel):
    """A ready-made pack, tests written for this bot, or an earlier test again."""

    pack: str = Field(default="appointment", max_length=60, description="From `GET /test-packs`.")
    languages: list[str] = Field(
        default_factory=list,
        max_length=20,
        description="Each case of a pack is run once in each language. Needed for a pack only.",
    )
    plan_id: uuid.UUID | None = Field(
        default=None, description="Run these tests written for the bot, instead of a pack."
    )
    retest_of: uuid.UUID | None = Field(
        default=None, description="Run the same conversations as this finished test of the bot."
    )
    only_not_passed: bool = Field(
        default=False, description="With `retest_of`: leave out what passed."
    )
    condition: CallCondition | None = Field(
        default=None,
        description="Voice bots only: how the line or the customer's speech is changed. "
        "Left out, a clean line, or what `retest_of` used.",
    )


class BotTestSummary(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    integration_id: uuid.UUID | None = Field(description="`null` once the bot was removed.")
    bot_name: str
    pack: str
    pack_name: str
    pack_version: int
    languages: list[str]
    status: BotTestStatus
    created_at: datetime
    finished_at: datetime | None
    total: int
    passed: int
    failed: int
    unjudged: int = Field(
        description="Ended for a reason that says nothing about the bot; in neither count."
    )
    inconclusive: int = Field(
        description="Held and read, but the replies settle it neither way; in neither count."
    )
    plan_id: uuid.UUID | None = Field(description="The tests written for this bot, if it ran them.")
    retest_of: uuid.UUID | None
    condition: CallCondition = Field(description="Always `clean` for a text bot.")


class FindingRead(BaseModel):
    kind: str
    severity: str = Field(
        description="`problem` made a conversation fail; `warning` did not; `unjudged` is "
        "not about the bot."
    )
    title: str
    detail: str
    run_ids: list[uuid.UUID] = Field(description="The conversations that show it.")


class CaseCheckRead(BaseModel):
    says: str = Field(description="What the bot was judged on.")
    status: str = Field(description="`pass`, `fail` or `unclear`.")
    decided_by: str = Field(description="`rule`, or `ai` for a local model, which can be wrong.")
    reason: str
    turn: int | None = Field(description="The turn that shows it.")
    quote: str | None = Field(description="The bot's own words from that turn.")
    possible_cause: str | None = Field(description="A guess: the bot is only seen from outside.")
    suggestion: str | None


class BotTestCaseRead(BaseModel):
    run_id: uuid.UUID
    case: str
    title: str
    question: str
    language: str
    status: CaseStatus
    reason: str | None = Field(description="Why it did not pass; `null` if it did or is not over.")
    severity: str | None = Field(description="`high`, `medium` or `low` for a failure.")
    category: str | None = Field(
        description="What part of the profile it tests, for a written test."
    )
    category_name: str | None
    behaviour_name: str | None
    situation: str | None = Field(description="What the simulated customer wanted.")
    checks: list[CaseCheckRead]


class ReplyTimeRead(BaseModel):
    typical_ms: float = Field(description="Median of every reply, by nearest rank.")
    slowest_ms: float
    replies: int
    slow_after_ms: float = Field(description="Replies above this are reported as slow.")


class ChangesRead(BaseModel):
    previous_test_id: uuid.UUID
    previous_finished_at: datetime | None
    previous_condition: CallCondition
    fixed: list[uuid.UUID] = Field(description="Runs of this test that failed last time.")
    broken: list[uuid.UUID] = Field(description="Runs of this test that passed last time.")
    same: int = Field(description="Conversations that are in both tests, word for word.")
    passed_before: int = Field(description="How many of those passed last time.")
    passed_now: int
    typical_ms_before: float | None


class BotTestRead(BotTestSummary):
    voice: bool = Field(description="Spoken with the bot, so its replies are what we heard.")
    findings: list[FindingRead]
    cases: list[BotTestCaseRead]
    reply_time: ReplyTimeRead | None = Field(description="`null` until a reply was measured.")
    changes: ChangesRead | None = Field(
        description="Against the bot's previous finished test with the same questions."
    )
    not_checked: list[str] = Field(description="What this test cannot tell you.")


__all__ = [
    "BotTestCaseRead",
    "BotTestRead",
    "BotTestStart",
    "BotTestSummary",
    "CaseCheckRead",
    "ChangesRead",
    "FindingRead",
    "PackCaseRead",
    "ReplyTimeRead",
    "TestPackRead",
]
