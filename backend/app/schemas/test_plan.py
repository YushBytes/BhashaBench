"""Request and response shapes for the tests written for one bot."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.generation.planner import MAX_TESTS
from app.models.test_plan import PlanStatus
from app.schemas.profile import TestLanguage
from app.schemas.scenario_spec import Check


class TestPlanCreate(BaseModel):
    __test__ = False  # not a pytest class

    size: Literal["quick", "standard", "deep"] | None = Field(
        default="quick", description="About 10, 25 or 50 tests."
    )
    count: int | None = Field(
        default=None, ge=1, le=MAX_TESTS, description="An exact number, instead of `size`."
    )
    languages: list[TestLanguage] = Field(
        default_factory=list, max_length=2, description="Empty: the languages in the profile."
    )


class FollowUpCreate(BaseModel):
    run_id: uuid.UUID = Field(description="A conversation of this test that did not pass.")


Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
Situation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=500)]


class PlannedTestUpdate(BaseModel):
    """Omitted fields stay as they are."""

    model_config = ConfigDict(extra="forbid")

    title: Title | None = None
    situation: Situation | None = Field(default=None, description="What the customer wants.")
    checks: list[Check] | None = Field(
        default=None, min_length=1, max_length=6, description="What the bot is judged on."
    )
    details: dict[str, str] | None = Field(
        default=None, max_length=10, description="What the customer can tell the bot."
    )


class CheckRead(BaseModel):
    kind: str
    text: str
    says: str = Field(description="The check in one sentence.")
    decided_by: Literal["rule", "ai"]


class PlannedTestRead(BaseModel):
    key: str = Field(description="Changes when the test does.")
    title: str
    question: str = Field(description="What it finds out about the bot.")
    category: str
    category_name: str
    behaviour: str
    behaviour_name: str
    language: str
    situation: str
    details: dict[str, str]
    checks: list[CheckRead]
    max_turns: int
    wording: Literal["ai", "plain", "edited"]


class TestPlanSummary(BaseModel):
    __test__ = False  # not a pytest class

    id: uuid.UUID
    integration_id: uuid.UUID
    name: str
    status: PlanStatus
    problem: str | None
    asked_for: int
    total: int
    created_at: datetime


class TestPlanRead(TestPlanSummary):
    tests: list[PlannedTestRead]
    needs_details: list[str] = Field(
        description="Details no test customer can give, so tasks that need them are only "
        "tested up to that question. Add them to the profile to test the rest."
    )


__all__ = [
    "CheckRead",
    "FollowUpCreate",
    "PlannedTestRead",
    "PlannedTestUpdate",
    "TestPlanCreate",
    "TestPlanRead",
    "TestPlanSummary",
]
