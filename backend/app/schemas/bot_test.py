"""Request and response shapes for automatic bot tests."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.evaluation.findings import CaseStatus
from app.models.bot_test import BotTestStatus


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
    pack: str = Field(default="appointment", max_length=60, description="From `GET /test-packs`.")
    languages: list[str] = Field(
        min_length=1, max_length=20, description="Each case is run once in each language."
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


class FindingRead(BaseModel):
    kind: str
    severity: str = Field(
        description="`problem` made a conversation fail; `warning` did not; `unjudged` is "
        "not about the bot."
    )
    title: str
    detail: str
    run_ids: list[uuid.UUID] = Field(description="The conversations that show it.")


class BotTestCaseRead(BaseModel):
    run_id: uuid.UUID
    case: str
    title: str
    question: str
    language: str
    status: CaseStatus
    reason: str | None = Field(description="Why it did not pass; `null` if it did or is not over.")


class ReplyTimeRead(BaseModel):
    typical_ms: float = Field(description="Median of every reply, by nearest rank.")
    slowest_ms: float
    replies: int
    slow_after_ms: float = Field(description="Replies above this are reported as slow.")


class ChangesRead(BaseModel):
    previous_test_id: uuid.UUID
    previous_finished_at: datetime | None
    fixed: list[uuid.UUID] = Field(description="Runs of this test that failed last time.")
    broken: list[uuid.UUID] = Field(description="Runs of this test that passed last time.")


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
    "ChangesRead",
    "FindingRead",
    "PackCaseRead",
    "ReplyTimeRead",
    "TestPackRead",
]
