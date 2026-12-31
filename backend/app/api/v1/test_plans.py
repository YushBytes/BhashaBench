"""Describe a bot, and have tests written for it.

Thin routes over `profile_service` and `test_plan_service`, which check
access: reading needs `view` in the project, everything else `edit`. The two
slow steps answer at once and work in the background; poll the matching GET.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from functools import partial
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status

from app.api.deps import CurrentPrincipal, DbSession, SettingsDep
from app.caller.llm.protocol import LlmClient
from app.db.session import get_session_factory
from app.schemas.common import ErrorResponse
from app.schemas.profile import ProfileDraftRead, ProfileDraftRequest
from app.schemas.test_plan import (
    FollowUpCreate,
    PlannedTestRead,
    PlannedTestUpdate,
    TestPlanCreate,
    TestPlanRead,
    TestPlanSummary,
)
from app.services import profile_service
from app.services import test_plan_service as service
from app.services.opinion_service import client_for

router = APIRouter(tags=["test-plans"])

_ERRORS: dict[int | str, dict[str, object]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
}
REWRITE_SECONDS = 25.0
"""One test is worded while the person waits, and the website gives up at 30."""

Worker = Callable[[uuid.UUID], None]


def get_profile_worker(settings: SettingsDep) -> Worker:
    """What reads a description after the response. Tests replace it."""
    return partial(
        profile_service.work,
        session_factory=get_session_factory(),
        client_factory=partial(client_for, settings),
    )


def get_plan_worker(settings: SettingsDep) -> Worker:
    """What writes tests after the response. Tests replace it."""
    return partial(
        service.work,
        session_factory=get_session_factory(),
        client_factory=partial(client_for, settings),
    )


def get_rewrite_client(settings: SettingsDep) -> Callable[[], LlmClient]:
    quick = min(settings.opinion_timeout_seconds, REWRITE_SECONDS)
    return partial(client_for, settings.model_copy(update={"opinion_timeout_seconds": quick}))


@router.post(
    "/bot-integrations/{integration_id}/profile-draft",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Have a description turned into a profile",
    description="A proposal only. Correct it, then save it as `profile` with PATCH.",
    responses=_ERRORS,
)
def draft_profile(
    integration_id: uuid.UUID,
    payload: ProfileDraftRequest,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
    background: BackgroundTasks,
    worker: Annotated[Worker, Depends(get_profile_worker)],
) -> ProfileDraftRead:
    stored = profile_service.request(
        session, principal, settings, integration_id, payload.description
    )
    background.add_task(worker, integration_id)
    return ProfileDraftRead(**stored)


@router.get(
    "/bot-integrations/{integration_id}/profile-draft",
    summary="The proposed profile",
    responses=_ERRORS,
)
def get_profile_draft(
    integration_id: uuid.UUID,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> ProfileDraftRead:
    return ProfileDraftRead(**profile_service.read(session, principal, settings, integration_id))


@router.post(
    "/bot-integrations/{integration_id}/test-plans",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Have tests written for a bot",
    description=(
        "From its approved profile and facts. What is tested and what counts as right is "
        "decided by rules; a local AI words the customer's situation. The tests arrive in "
        "small batches."
    ),
    responses=_ERRORS,
)
def create_test_plan(
    integration_id: uuid.UUID,
    payload: TestPlanCreate,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
    background: BackgroundTasks,
    worker: Annotated[Worker, Depends(get_plan_worker)],
) -> TestPlanRead:
    plan = service.create(session, principal, settings, integration_id, payload)
    background.add_task(worker, plan.id)
    return service.read(session, principal, settings, plan.id)


@router.get(
    "/bot-integrations/{integration_id}/test-plans",
    summary="A bot's sets of tests, newest first",
    responses=_ERRORS,
)
def list_test_plans(
    integration_id: uuid.UUID,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> list[TestPlanSummary]:
    return service.list_for_bot(session, principal, settings, integration_id)


@router.post(
    "/bot-tests/{bot_test_id}/follow-ups",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Have a few more tests written around one that failed",
    responses=_ERRORS,
)
def create_follow_up(
    bot_test_id: uuid.UUID,
    payload: FollowUpCreate,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
    background: BackgroundTasks,
    worker: Annotated[Worker, Depends(get_plan_worker)],
) -> TestPlanRead:
    plan = service.follow_up(session, principal, settings, bot_test_id, payload.run_id)
    background.add_task(worker, plan.id)
    return service.read(session, principal, settings, plan.id)


@router.get("/test-plans/{plan_id}", summary="One set of tests", responses=_ERRORS)
def get_test_plan(
    plan_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession, settings: SettingsDep
) -> TestPlanRead:
    return service.read(session, principal, settings, plan_id)


@router.delete(
    "/test-plans/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a set of tests",
    description="Results of tests that already ran are kept.",
    responses=_ERRORS,
)
def delete_test_plan(
    plan_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession
) -> Response:
    service.delete(session, principal, plan_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/test-plans/{plan_id}/tests/{key}", summary="Change one test", responses=_ERRORS)
def update_planned_test(
    plan_id: uuid.UUID,
    key: str,
    payload: PlannedTestUpdate,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> PlannedTestRead:
    return service.update_test(session, principal, settings, plan_id, key, payload)


@router.delete(
    "/test-plans/{plan_id}/tests/{key}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove one test",
    responses=_ERRORS,
)
def remove_planned_test(
    plan_id: uuid.UUID,
    key: str,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
) -> Response:
    service.remove_test(session, principal, settings, plan_id, key)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/test-plans/{plan_id}/tests/{key}/rewrite",
    summary="Have one test worded another way",
    description="What it checks stays the same.",
    responses=_ERRORS,
)
def rewrite_planned_test(
    plan_id: uuid.UUID,
    key: str,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
    client_factory: Annotated[Callable[[], LlmClient], Depends(get_rewrite_client)],
) -> PlannedTestRead:
    return service.rewrite_test(session, principal, settings, plan_id, key, client_factory)


__all__ = ["router"]
