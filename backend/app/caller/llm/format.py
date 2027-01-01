"""How one kind of caller is prompted and read back."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from app.caller.llm.models import LlmMessage
from app.caller.schemas import CallerContext, CallerDecision


class _Messages(Protocol):
    def __call__(
        self, context: CallerContext, *, max_message_chars: int
    ) -> tuple[LlmMessage, ...]: ...


class _Schema(Protocol):
    def __call__(self, context: CallerContext, *, max_message_chars: int) -> dict[str, Any]: ...


class _Parse(Protocol):
    def __call__(self, text: str, context: CallerContext, *, provider: str) -> CallerDecision: ...


@dataclass(frozen=True, slots=True)
class TurnFormat:
    prompt_version: str
    may_speak: Callable[[CallerContext], bool]
    build_messages: _Messages
    response_schema: _Schema
    parse: _Parse


__all__ = ["TurnFormat"]
