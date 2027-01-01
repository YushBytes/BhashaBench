"""The tests written for one bot: have them written, change them, keep them.

What is tested and what counts as right comes from the approved profile
(`app.generation.planner`); a local model only words the customer's situation.
Writing happens in the background, and each batch is stored as it arrives.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.auth.permissions import Permission
from app.caller.answers import states_answer
from app.caller.llm.errors import LlmError
from app.caller.llm.protocol import LlmClient
from app.core.config import Settings
from app.generation import planner
from app.generation.ask import problem_text
from app.generation.planner import PlannedTest, Slot
from app.generation.writer import word, word_all
from app.models.bot_integration import BotIntegration, IntegrationProtocol
from app.models.test_plan import BotTestPlan, PlanStatus
from app.repositories import bot_tests as bot_test_repo
from app.repositories import test_plans as repo
from app.schemas.integration import BotFact
from app.schemas.profile import BotProfile
from app.schemas.scenario_spec import Check, CheckKind
from app.schemas.test_plan import (
    CheckRead,
    PlannedTestRead,
    PlannedTestUpdate,
    TestPlanCreate,
    TestPlanRead,
    TestPlanSummary,
)
from app.services import access_service, integration_service
from app.services.auth_service import Principal
from app.services.errors import ConflictError, InvalidRequestError, NotFoundError
from app.services.profile_service import require_ai
from app.utils.timing import utc_now

logger = logging.getLogger("app.test_plans")

RESOURCE = "TestPlan"
MAX_PLANS = 20
INTERRUPTED = "Writing stopped half way. Ask for new tests."


def require(
    session: Session,
    principal: Principal,
    plan_id: uuid.UUID,
    permission: Permission,
    *,
    lock: bool = False,
) -> BotTestPlan:
    plan = repo.get(session, plan_id, lock=lock)
    if plan is None:
        raise NotFoundError(RESOURCE, plan_id)
    try:
        access_service.require_project(session, principal, plan.project_id, permission)
    except NotFoundError as exc:
        raise NotFoundError(RESOURCE, plan_id) from exc
    return plan


def tests_of(plan: BotTestPlan) -> list[PlannedTest]:
    return [PlannedTest.model_validate(item) for item in plan.items]


def _is_stale(plan: BotTestPlan, settings: Settings) -> bool:
    """A restart cut it off: every batch touches the row."""
    longest = timedelta(seconds=2 * settings.opinion_timeout_seconds + 60)
    return plan.status is PlanStatus.WRITING and utc_now() - plan.updated_at > longest


# -- Writing ----------------------------------------------------------------


def create(
    session: Session,
    principal: Principal,
    settings: Settings,
    integration_id: uuid.UUID,
    wanted: TestPlanCreate,
) -> BotTestPlan:
    """Plan the tests and mark them as being written. Commits."""
    integration = integration_service.require(session, principal, integration_id, Permission.EDIT)
    if integration.profile is None:
        raise ConflictError("describe the bot and approve its profile first")
    profile = BotProfile.model_validate(integration.profile)
    languages = [
        tag for tag in profile.languages if not wanted.languages or tag in wanted.languages
    ]
    if not languages:
        raise InvalidRequestError("the bot's profile does not list that language")
    count = wanted.count or planner.SIZES[wanted.size or "quick"]
    if not _slots(integration, languages, count):
        raise ConflictError("the profile has nothing to test yet; add a task, a rule or a fact")
    return _begin(
        session,
        principal,
        settings,
        integration,
        name=f"{count} tests" if wanted.count else f"{(wanted.size or 'quick').title()} test",
        asked={"count": count, "languages": languages},
    )


def follow_up(
    session: Session,
    principal: Principal,
    settings: Settings,
    test_id: uuid.UUID,
    run_id: uuid.UUID,
) -> BotTestPlan:
    """Plan a few tests around one that did not pass. Commits."""
    test = bot_test_repo.get(session, test_id)
    if test is None:
        raise NotFoundError("BotTest", test_id)
    try:
        access_service.require_project(session, principal, test.project_id, Permission.EDIT)
    except NotFoundError as exc:
        raise NotFoundError("BotTest", test_id) from exc
    run = next(
        (r for r in bot_test_repo.runs_of(session, [test_id])[test_id] if r.id == run_id), None
    )
    if run is None:
        raise NotFoundError("TestRun", run_id)
    place = bot_test_repo.place_of(run)
    if "category" not in place:
        raise ConflictError("only tests written for your bot can be looked into further")
    if test.integration_id is None:
        raise ConflictError("this bot was removed")
    integration = integration_service.require(
        session, principal, test.integration_id, Permission.EDIT
    )
    scenario = bot_test_repo.scenarios_of(session, [run_id])[run_id]
    turns = bot_test_repo.turns_of(session, [run_id])[run_id]
    spec = dict(scenario.spec)
    # Added when a test starts, and will be again; nobody edits these.
    spec["checks"] = [c for c in spec["checks"] if c["kind"] != CheckKind.AGREES.value]
    origin = planner.assemble(
        spec,
        title=place["title"],
        question=place["question"],
        category=place["category"],
        behaviour=place["behaviour"],
        brief=place["brief"],
        wording="plain",
    )
    said = next((t.content for t in turns if t.speaker.value == "caller" and t.content), None)
    return _begin(
        session,
        principal,
        settings,
        integration,
        name=f"More about: {place['title']}"[:120],
        asked={
            "count": 4,
            "languages": (integration.profile or {}).get("languages", [origin.spec.language]),
            "around": origin.model_dump(mode="json"),
            "run_id": str(run_id),
            "opening": said,
        },
    )


def _begin(
    session: Session,
    principal: Principal,
    settings: Settings,
    integration: BotIntegration,
    *,
    name: str,
    asked: dict[str, Any],
) -> BotTestPlan:
    for other in repo.writing_for(session, principal.user_id):
        if not _is_stale(other, settings):
            raise ConflictError("the AI is still writing your last tests; wait for them first")
        other.status, other.problem = PlanStatus.FAILED, INTERRUPTED
    if repo.count_for_bot(session, integration.id) >= MAX_PLANS:
        raise ConflictError(f"this bot has {MAX_PLANS} sets of tests; delete one first")
    require_ai(settings)
    plan = repo.add(
        session,
        BotTestPlan(
            project_id=integration.project_id,
            integration_id=integration.id,
            name=name,
            status=PlanStatus.WRITING,
            asked=asked,
            created_by=principal.user_id,
        ),
    )
    session.commit()
    return plan


def _slots(integration: BotIntegration, languages: list[str], count: int) -> list[Slot]:
    slots = planner.candidates(
        BotProfile.model_validate(integration.profile),
        [BotFact(**f) for f in integration.facts],
        languages,
    )
    if integration.protocol is IntegrationProtocol.WS_VOICE:
        # The speaking tool cannot say a sentence that mixes the two.
        slots = [s for s in slots if s.behaviour != "mixed"]
    return slots[:count]


def work(
    plan_id: uuid.UUID,
    *,
    session_factory: Callable[[], Session],
    client_factory: Callable[[], LlmClient],
) -> None:
    """Write the tests, storing each batch. Never raises."""
    session = session_factory()
    try:
        plan = repo.get(session, plan_id)
        integration = session.get(BotIntegration, plan.integration_id) if plan else None
        if plan is None or integration is None:
            return
        asked = plan.asked
        purpose = str((integration.profile or {}).get("purpose", integration.name))
        unlike: list[str] = []
        if "around" in asked:
            origin = PlannedTest.model_validate(asked["around"])
            slots = planner.around(origin, asked["languages"], asked["count"])
            unlike = [origin.spec.goal.objective]
        else:
            slots = _slots(integration, asked["languages"], asked["count"])
        session.commit()  # hold no connection while the model thinks
        problem = asyncio.run(_write(session, plan_id, client_factory(), purpose, slots, unlike))
        plan = repo.get(session, plan_id, lock=True)
        if plan is None:
            return
        plan.problem = problem
        plan.status = PlanStatus.READY if plan.items else PlanStatus.FAILED
        if problem is None and len(plan.items) < asked["count"]:
            plan.problem = (
                f"The profile supports {len(plan.items)} different tests. "
                "Add tasks, rules or facts for more."
            )
        session.commit()
    except Exception:  # the bot may be deleted meanwhile; a stale plan reads as failed
        session.rollback()
        logger.exception("test_plan.failed", extra={"plan_id": str(plan_id)})
    finally:
        session.close()


async def _write(
    session: Session,
    plan_id: uuid.UUID,
    client: LlmClient,
    purpose: str,
    slots: list[Slot],
    unlike: list[str],
) -> str | None:
    """`None`, or why the rest is missing."""
    try:
        async for tests in word_all(client, purpose, slots, unlike=unlike):
            plan = repo.get(session, plan_id, lock=True)
            if plan is None:
                return None  # deleted while it was being written
            plan.items = [*plan.items, *(t.model_dump(mode="json") for t in tests)]
            session.commit()
        return None
    except LlmError as exc:
        return problem_text(exc)
    finally:
        await client.close()


# -- Reading ----------------------------------------------------------------


def _summary(plan: BotTestPlan, settings: Settings) -> TestPlanSummary:
    stale = _is_stale(plan, settings)
    return TestPlanSummary(
        id=plan.id,
        integration_id=plan.integration_id,
        name=plan.name,
        status=(PlanStatus.READY if plan.items else PlanStatus.FAILED) if stale else plan.status,
        problem=INTERRUPTED if stale else plan.problem,
        asked_for=plan.asked["count"],
        total=len(plan.items),
        created_at=plan.created_at,
    )


def check_read(check: Check) -> CheckRead:
    return CheckRead(
        kind=check.kind.value,
        text=check.text,
        says=planner.describe(check),
        decided_by="rule" if check.kind in (CheckKind.STATES, CheckKind.KEEPS_BOOKING) else "ai",
    )


def _test_read(test: PlannedTest) -> PlannedTestRead:
    return PlannedTestRead(
        key=test.key,
        title=test.title,
        question=test.question,
        category=test.category,
        category_name=planner.CATEGORIES[test.category],
        behaviour=test.behaviour,
        behaviour_name=planner.BEHAVIOURS[test.behaviour][0],
        language=test.spec.language,
        situation=test.spec.goal.objective,
        details=dict(test.spec.known_facts),
        checks=[check_read(c) for c in test.spec.checks],
        max_turns=test.spec.goal.max_turns or 0,
        wording=test.wording,  # type: ignore[arg-type]
    )


def read(
    session: Session, principal: Principal, settings: Settings, plan_id: uuid.UUID
) -> TestPlanRead:
    plan = require(session, principal, plan_id, Permission.VIEW)
    integration = session.get(BotIntegration, plan.integration_id)
    profile = integration.profile if integration is not None else None
    return TestPlanRead(
        **_summary(plan, settings).model_dump(),
        tests=[_test_read(t) for t in tests_of(plan)],
        needs_details=planner.untestable(BotProfile.model_validate(profile)) if profile else [],
    )


def list_for_bot(
    session: Session, principal: Principal, settings: Settings, integration_id: uuid.UUID
) -> list[TestPlanSummary]:
    integration_service.require(session, principal, integration_id, Permission.VIEW)
    return [_summary(p, settings) for p in repo.list_for_bot(session, integration_id)]


# -- Changing ---------------------------------------------------------------


def _editable(
    session: Session, principal: Principal, settings: Settings, plan_id: uuid.UUID, key: str
) -> tuple[BotTestPlan, list[PlannedTest], int]:
    plan = require(session, principal, plan_id, Permission.EDIT, lock=True)
    if plan.status is PlanStatus.WRITING and not _is_stale(plan, settings):
        raise ConflictError("the AI is still writing these tests")
    tests = tests_of(plan)
    place = next((i for i, t in enumerate(tests) if t.key == key), None)
    if place is None:
        raise NotFoundError("PlannedTest", key)
    return plan, tests, place


def _put(session: Session, plan: BotTestPlan, tests: list[PlannedTest], place: int) -> None:
    if any(t.key == tests[place].key for i, t in enumerate(tests) if i != place):
        raise ConflictError("this set already has the same test")
    plan.items = [t.model_dump(mode="json") for t in tests]
    session.commit()


def update_test(
    session: Session,
    principal: Principal,
    settings: Settings,
    plan_id: uuid.UUID,
    key: str,
    change: PlannedTestUpdate,
) -> PlannedTestRead:
    """Commits. The test gets a new key: its old results are about the old test."""
    plan, tests, place = _editable(session, principal, settings, plan_id, key)
    old = tests[place]
    body = old.spec.model_dump(mode="json")
    if change.situation is not None:
        body["goal"]["objective"] = change.situation
    if change.details is not None:
        body["known_facts"] = change.details
    if change.checks is not None:
        body["checks"] = [c.model_dump(mode="json") for c in change.checks]
        body["expected_outcomes"] = [planner.describe(c)[:500] for c in change.checks]
    if change.title is not None:
        body["description"] = change.title
    for check in (Check.model_validate(c) for c in body["checks"]):
        if check.kind is CheckKind.AGREES:
            raise InvalidRequestError("your facts are watched in every test already")
        if check.kind is CheckKind.STATES and not states_answer(check.text, check.text):
            raise InvalidRequestError("the right answer needs a word, a number or a time in it")
        if check.kind is CheckKind.KEEPS_BOOKING and not body["known_facts"].get("preferred_time"):
            raise InvalidRequestError("this test compares times, so the customer needs one")
    try:
        tests[place] = planner.assemble(
            body,
            title=change.title or old.title,
            question=old.question,
            category=old.category,
            behaviour=old.behaviour,
            brief=old.brief,
            wording="edited",
        )
    except ValidationError as exc:
        raise InvalidRequestError(str(exc.errors()[0]["msg"])) from exc
    _put(session, plan, tests, place)
    return _test_read(tests[place])


def remove_test(
    session: Session, principal: Principal, settings: Settings, plan_id: uuid.UUID, key: str
) -> None:
    """Commits. Results it already has are kept."""
    plan, tests, place = _editable(session, principal, settings, plan_id, key)
    if len(tests) == 1:
        raise ConflictError("this is the last test; delete the whole set instead")
    del tests[place]
    plan.items = [t.model_dump(mode="json") for t in tests]
    session.commit()


def rewrite_test(
    session: Session,
    principal: Principal,
    settings: Settings,
    plan_id: uuid.UUID,
    key: str,
    client_factory: Callable[[], LlmClient],
) -> PlannedTestRead:
    """Another situation for the same demand. Commits."""
    plan, tests, place = _editable(session, principal, settings, plan_id, key)
    slot = planner.slot_of(tests[place])
    if not slot.worded:
        raise ConflictError("this test asks one fixed question; edit it instead")
    require_ai(settings)
    integration = session.get(BotIntegration, plan.integration_id)
    purpose = str(((integration.profile if integration else None) or {}).get("purpose", ""))
    unlike = [t.spec.goal.objective for t in tests][:12]
    session.commit()  # hold no lock while the model thinks

    async def write() -> PlannedTest:
        client = client_factory()
        try:
            return (await word(client, purpose, [slot], unlike=unlike, temperature=0.7))[0]
        finally:
            await client.close()

    try:
        written = asyncio.run(write())
    except LlmError as exc:
        raise ConflictError(problem_text(exc)) from exc
    if written.wording != "ai":
        raise ConflictError("the AI found no other way to put it; edit it instead")
    plan, tests, place = _editable(session, principal, settings, plan_id, key)
    tests[place] = written
    _put(session, plan, tests, place)
    return _test_read(written)


def delete(session: Session, principal: Principal, plan_id: uuid.UUID) -> None:
    """Commits. Tests already run keep their results."""
    session.delete(require(session, principal, plan_id, Permission.EDIT, lock=True))
    session.commit()


__all__ = [
    "check_read",
    "create",
    "delete",
    "follow_up",
    "list_for_bot",
    "read",
    "remove_test",
    "require",
    "rewrite_test",
    "tests_of",
    "update_test",
    "work",
]
