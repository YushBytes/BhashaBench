"""Turn an owner's description into a proposed profile, in the background.

Only a proposal: it is kept in `BotIntegration.profile_draft`, and nothing is
tested from it. The owner corrects it and saves the result as `profile`.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.orm import Session

from app.auth.permissions import Permission
from app.caller.llm.clients.ollama import not_ready
from app.caller.llm.errors import LlmError
from app.caller.llm.protocol import LlmClient
from app.core.config import Settings
from app.generation.ask import UnusableAnswerError, problem_text
from app.generation.profile import Draft, draft
from app.models.bot_integration import BotIntegration
from app.repositories import bot_integrations as repo
from app.services import integration_service
from app.services.auth_service import Principal
from app.services.errors import ConflictError
from app.utils.timing import utc_now

logger = logging.getLogger("app.profiles")
READING, DONE, FAILED = "reading", "done", "failed"


def require_ai(settings: Settings) -> None:
    """One clear message now, not a failure a minute from now.

    Raises:
        ConflictError: the model on this computer cannot answer.
    """
    if not settings.opinion_ollama_url:
        raise ConflictError("the AI is switched off on this server (OPINION_OLLAMA_URL is empty)")
    if problem := not_ready(settings.opinion_ollama_url, settings.opinion_model):
        raise ConflictError(f"the AI cannot be used: {problem}")


def read(
    session: Session, principal: Principal, settings: Settings, integration_id: uuid.UUID
) -> dict[str, Any]:
    """The proposal as stored. One that a restart cut off is a failure."""
    integration = integration_service.require(session, principal, integration_id, Permission.VIEW)
    stored = dict(integration.profile_draft or {})
    if not stored:
        return {"status": "none" if settings.opinion_ollama_url else "off"}
    longest = timedelta(seconds=2 * settings.opinion_timeout_seconds + 60)  # it may ask twice
    if stored["status"] == READING and utc_now() - _when(stored) > longest:
        return {**stored, "status": FAILED, "problem": "This was interrupted. Try again."}
    return stored


def _when(stored: dict[str, Any]) -> datetime:
    return datetime.fromisoformat(stored["requested_at"])


def request(
    session: Session,
    principal: Principal,
    settings: Settings,
    integration_id: uuid.UUID,
    description: str,
) -> dict[str, Any]:
    """Keep the description and mark it as being read. Commits."""
    integration = integration_service.require(session, principal, integration_id, Permission.EDIT)
    if read(session, principal, settings, integration_id)["status"] == READING:
        raise ConflictError("the AI is already reading this bot's description")
    require_ai(settings)
    stored = {
        "status": READING,
        "requested_at": utc_now().isoformat(),
        "description": description,
    }
    integration.profile_draft = stored
    session.commit()
    return stored


def work(
    integration_id: uuid.UUID,
    *,
    session_factory: Callable[[], Session],
    client_factory: Callable[[], LlmClient],
) -> None:
    """Read the description and store the proposal. Never raises."""
    session = session_factory()
    try:
        requested = dict(_integration(session, integration_id).profile_draft or {})
        session.commit()  # hold no connection while the model thinks
        try:
            found = asyncio.run(_draft(client_factory(), requested["description"]))
            outcome = {
                "status": DONE,
                "profile": found.profile.model_dump(mode="json"),
                "facts": [f.model_dump() for f in found.facts],
                "left_out": found.left_out,
            }
        except (LlmError, UnusableAnswerError) as exc:
            outcome = {"status": FAILED, "problem": problem_text(exc)}
        integration = _integration(session, integration_id)
        session.refresh(integration)
        if (integration.profile_draft or {}).get("requested_at") == requested["requested_at"]:
            integration.profile_draft = {**requested, **outcome}
        session.commit()
    except Exception:  # the bot may be deleted meanwhile; `read` reports the rest
        session.rollback()
        logger.exception("profile.failed", extra={"integration_id": str(integration_id)})
    finally:
        session.close()


def _integration(session: Session, integration_id: uuid.UUID) -> BotIntegration:
    integration = repo.get(session, integration_id)
    if integration is None:
        raise LookupError(integration_id)
    return integration


async def _draft(client: LlmClient, description: str) -> Draft:
    try:
        return await draft(client, description)
    finally:
        await client.close()


__all__ = ["read", "request", "require_ai", "work"]
