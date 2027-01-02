"""What a bot is for, as its owner describes it and approves it."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

MAX_DESCRIPTION_CHARS = 6000

Phrase = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


def _unique(items: list[str]) -> list[str]:
    return list({item.casefold(): item for item in items}.values())


Phrases = Annotated[list[Phrase], Field(max_length=12), AfterValidator(_unique)]
TestLanguage = Literal["en-IN", "hi-IN"]
"""The two the simulated customer writes well enough. See docs/evaluation/GENERATED_TESTS.md."""


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BotTask(_Part):
    name: Phrase = Field(description="What a customer can get done, starting with a verb.")
    needs: Annotated[list[Short], Field(max_length=8), AfterValidator(_unique)] = Field(
        default_factory=list, description="Details the bot has to ask for first."
    )


class TestDetail(_Part):
    """Something a test customer may tell the bot, such as a test order number."""

    __test__ = False  # not a pytest class

    name: Short
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class BotProfile(_Part):
    """Used to write tests only once the owner has saved it."""

    purpose: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=3, max_length=300)
    ] = Field(description="What the bot is for, in one sentence.")
    tasks: list[BotTask] = Field(default_factory=list, max_length=12)
    rules: Phrases = Field(default_factory=list, description="Rules of the business it follows.")
    never: Phrases = Field(
        default_factory=list, description="What it must never do, each starting with a verb."
    )
    details: list[TestDetail] = Field(default_factory=list, max_length=10)
    languages: list[TestLanguage] = Field(default=["en-IN"], min_length=1, max_length=2)
    stays_on_topic: bool = Field(
        default=True, description="It should turn down requests that are not its business."
    )


class ProfileDraftRequest(BaseModel):
    description: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=20, max_length=MAX_DESCRIPTION_CHARS),
    ] = Field(description="In the owner's own words. FAQs and policies can be pasted in.")


class DraftFact(BaseModel):
    question: str
    answer: str


class ProfileDraftRead(BaseModel):
    status: Literal["none", "off", "reading", "done", "failed"]
    description: str = ""
    profile: BotProfile | None = Field(default=None, description="A proposal. Not saved yet.")
    facts: list[DraftFact] = Field(default_factory=list)
    left_out: list[str] = Field(
        default_factory=list,
        description="What the AI wrote that the description does not say, so it was dropped.",
    )
    problem: str | None = None
    requested_at: datetime | None = None


__all__ = [
    "MAX_DESCRIPTION_CHARS",
    "BotProfile",
    "BotTask",
    "DraftFact",
    "ProfileDraftRead",
    "ProfileDraftRequest",
    "TestDetail",
]
