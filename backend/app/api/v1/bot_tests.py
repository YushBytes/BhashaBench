"""Automatic bot tests: "Test my bot".

Thin routes over `app.services.bot_test_service`, which checks access: reading
needs `view` in the project, starting and stopping need `edit`.
"""

from __future__ import annotations

import uuid

from anyio import from_thread
from fastapi import APIRouter, Query, status

from app.api.access import Authenticated
from app.api.deps import CurrentPrincipal, DbSession, SettingsDep
from app.api.v1.test_runs import BackgroundExecutorDep, EngineFactoryDep
from app.pipeline.bot_test_runner import bot_test_runner
from app.schemas.bot_test import (
    BotTestRead,
    BotTestStart,
    BotTestSummary,
    PackCaseRead,
    TestPackRead,
)
from app.schemas.common import ErrorResponse
from app.services import bot_test_service
from app.services.test_packs import packs

router = APIRouter(tags=["bot-tests"])

_ERRORS: dict[int | str, dict[str, object]] = {
    status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse},
    status.HTTP_403_FORBIDDEN: {"model": ErrorResponse},
    status.HTTP_404_NOT_FOUND: {"model": ErrorResponse},
    status.HTTP_409_CONFLICT: {"model": ErrorResponse},
}


@router.get(
    "/test-packs",
    summary="What a bot can be tested on",
    dependencies=[Authenticated],
    responses={status.HTTP_401_UNAUTHORIZED: {"model": ErrorResponse}},
)
def list_test_packs() -> list[TestPackRead]:
    return [
        TestPackRead(
            key=p.key,
            version=p.version,
            name=p.name,
            description=p.description,
            languages=list(p.languages),
            cases=[PackCaseRead(key=c.key, title=c.title, question=c.question) for c in p.cases],
        )
        for p in packs().values()
    ]


@router.post(
    "/bot-integrations/{integration_id}/tests",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Test a connected bot",
    description=(
        "Checks the connection, then runs every conversation by itself: a pack in each "
        "language, the tests written for this bot, or an earlier test again. "
        "Answers at once; poll `GET /bot-tests/{id}`. 409 if the bot "
        "cannot be reached or is already being tested."
    ),
    responses=_ERRORS,
)
def start_bot_test(
    integration_id: uuid.UUID,
    payload: BotTestStart,
    principal: CurrentPrincipal,
    session: DbSession,
    settings: SettingsDep,
    factory: EngineFactoryDep,
    executor: BackgroundExecutorDep,
) -> BotTestRead:
    test = bot_test_service.start(
        session,
        principal,
        settings,
        integration_id,
        pack_key=payload.pack,
        languages=payload.languages,
        plan_id=payload.plan_id,
        retest_of=payload.retest_of,
        only_not_passed=payload.only_not_passed,
        condition=payload.condition,
        engine_factory=factory,
    )
    answer = bot_test_service.read(session, principal, test.id)
    from_thread.run_sync(bot_test_runner().submit, test.id, executor)
    return answer


@router.get(
    "/projects/{project_id}/bot-tests",
    summary="The project's bot tests, newest first",
    responses=_ERRORS,
)
def list_bot_tests(
    project_id: uuid.UUID,
    principal: CurrentPrincipal,
    session: DbSession,
    integration_id: uuid.UUID | None = Query(default=None, description="Only this bot's."),
    latest: bool = Query(default=False, description="Only the newest test of each bot."),
) -> list[BotTestSummary]:
    """At most the 50 newest."""
    return bot_test_service.list_for_project(
        session, principal, project_id, integration_id=integration_id, latest=latest
    )


@router.get("/bot-tests/{bot_test_id}", summary="Progress and findings", responses=_ERRORS)
def get_bot_test(
    bot_test_id: uuid.UUID, principal: CurrentPrincipal, session: DbSession
) -> BotTestRead:
    return bot_test_service.read(session, principal, bot_test_id)


@router.post(
    "/bot-tests/{bot_test_id}/cancel",
    summary="Stop a test",
    description="Finished conversations keep their results.",
    responses=_ERRORS,
)
def cancel_bot_test(
    bot_test_id: uuid.UUID,
    principal: CurrentPrincipal,
    session: DbSession,
    factory: EngineFactoryDep,
) -> BotTestRead:
    bot_test_service.cancel(session, principal, bot_test_id, engine_factory=factory)
    return bot_test_service.read(session, principal, bot_test_id)


__all__ = ["router"]
