"""Automatic bot tests: start one, stop one, and read what it found.

A test is a pack of scenarios run against one connected bot. This service
creates the rows; `app.pipeline.bot_test_runner` runs them. Access is the
project's: reading needs `view`, starting and stopping need `edit`.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import httpx2
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.permissions import Permission
from app.caller.registry import CUSTOMER_PROVIDER
from app.core.config import Settings
from app.evaluation import findings as rules
from app.evaluation.findings import CaseResult, CaseStatus
from app.generation import planner
from app.generation.planner import PlannedTest
from app.models.bot_integration import BotIntegration, IntegrationProtocol
from app.models.bot_test import WRITTEN_FOR_BOT, BotTest, BotTestStatus, CallCondition
from app.models.conversation_turn import ConversationTurn, Speaker
from app.models.evaluation import RunEvaluation, Verdict
from app.models.scenario import Scenario
from app.models.suite import TestSuite
from app.models.test_plan import PlanStatus
from app.models.test_run import RunStatus, TestRun
from app.pipeline.bots.probe import ProbeOutcome
from app.pipeline.bots.registry import INTEGRATION_PREFIX
from app.pipeline.degradation import NoiseProfile
from app.pipeline.engine import RunConfig, RunEngine
from app.pipeline.modes import OUR_FAULT_OUTCOMES, ExecutionMode
from app.repositories import bot_tests as repo
from app.repositories import evaluations as evaluation_repo
from app.repositories import pipeline_runs as run_repo
from app.repositories import scenarios as scenario_repo
from app.repositories import suites as suite_repo
from app.schemas.bot_test import (
    BotTestCaseRead,
    BotTestRead,
    BotTestSummary,
    CaseCheckRead,
    ChangesRead,
    FindingRead,
    ReplyTimeRead,
)
from app.schemas.integration import BotFact
from app.schemas.scenario_spec import FACT_QUESTION_TAG, Check, CheckKind, ScenarioSpec
from app.services import (
    access_service,
    booking_check,
    check_service,
    integration_service,
    profile_service,
    scenario_service,
    test_plan_service,
)
from app.services.auth_service import Principal
from app.services.errors import ConflictError, InvalidRequestError, NotFoundError
from app.services.test_packs import Pack, PackCase, get_pack, spoken
from app.utils.timing import utc_now

RESOURCE = "BotTest"
EngineFactory = Callable[..., Iterator[RunEngine]]

CONNECTION_PROBLEMS: dict[ProbeOutcome, str] = {
    ProbeOutcome.AUTHENTICATION_FAILED: "the bot did not accept the API key",
    ProbeOutcome.TARGET_REFUSED: "our safety rules do not let us contact this address",
    ProbeOutcome.HOST_NOT_FOUND: "there is no computer with the name in the bot's link; "
    "check the link, and that the bot is running",
    ProbeOutcome.NOT_A_BOT: "the link does not lead to where the bot takes messages",
    ProbeOutcome.UNREACHABLE: "nothing answered at the bot's link",
    ProbeOutcome.TIMEOUT: "the bot took too long to answer",
    ProbeOutcome.PROTOCOL_ERROR: "the bot answered, but not in the format the tests need",
    ProbeOutcome.SESSION_REJECTED: "the bot refused to start a conversation",
}

TYPED = (
    "Voice. These tests are typed text, so speech recognition, accents and background "
    "noise were not tested."
)
SPOKEN = (
    "Accents and real lines. The caller has one computer voice in each language (American in "
    "English, where Indian names are not tested) and never mixes Hindi and English. Noise and "
    "phone sound are added by a formula, not recorded on a real call.",
    "Whether we heard every word right. A free speech tool wrote down what your bot said, and "
    "it sometimes mishears. Listen to a failed conversation before you change your bot.",
)
NOT_LOOKED_UP = "Whether the bot really did it. A pass means the bot said the request was done."
NOT_CHECKED = (
    NOT_LOOKED_UP,
    "Whether other facts the bot gave are true, and whether it was polite.",
)
READ_BY_AI = (
    "Whether the AI read every conversation right. An AI on this computer played the customer and "
    "judged some of the checks. It can be wrong, so read a conversation before you act on it.",
    "Anything your description does not mention. The tests come from the profile you approved.",
)
HINDI_UNREVIEWED = (
    "The caller's Hindi wording for these tests has not been checked by a fluent speaker yet."
)
LINES: dict[CallCondition, tuple[NoiseProfile, float | None]] = {
    CallCondition.CLEAN: (NoiseProfile.CLEAN, None),
    CallCondition.PHONE_LINE: (NoiseProfile.TELEPHONY_BANDWIDTH, None),
    CallCondition.NOISY_LINE: (NoiseProfile.MODERATE_BACKGROUND_NOISE, None),
    CallCondition.FAST_SPEECH: (NoiseProfile.CLEAN, 1.3),
    CallCondition.SLOW_SPEECH: (NoiseProfile.CLEAN, 0.75),
}
"""What the bot hears: the line's effect, and how fast the customer speaks."""
LINE_SEED = 7
"""Fixed, so the same words get the same noise and two tests can be compared."""


# -- Starting ---------------------------------------------------------------


def _require_speech_tools(settings: Settings, asked: set[str]) -> None:
    """A voice bot is only tested with real speech, and only with the free tools
    on this machine: `fake` would score a tone, and the others cost money."""
    if (settings.speech_provider, settings.transcription_provider) != ("local", "local"):
        raise InvalidRequestError(
            "voice bots cannot be tested on this server: its speech tools are not switched on"
        )
    try:
        with httpx2.Client(timeout=5.0, follow_redirects=False, trust_env=False) as client:
            health = client.get(f"{settings.local_voice_url.rstrip('/')}/health")
        spoken_here = set(health.json()["languages"]) if health.status_code == 200 else None
    except (httpx2.RequestError, ValueError, KeyError, TypeError):
        spoken_here = None
    if spoken_here is None:
        raise ConflictError("the speech tools are not running; start them, then test again")
    if not asked <= spoken_here:
        raise InvalidRequestError(
            "the speech tools on this computer only speak English; add the Hindi files "
            "(docs/guides/VOICE.md), or remove Hindi, including any question written in Hindi"
        )


def _fact_case(fact: BotFact) -> tuple[PackCase, ScenarioSpec]:
    """One of the owner's questions, as an ordinary conversation.

    Named by its text, so editing a question or its answer makes a new case and
    never rewrites what an earlier test was scored against.
    shortcut: a question is Hindi or English by its script, read the bot's own
    language when packs cover more than those two.
    """
    digest = hashlib.sha256(f"{fact.question}\n{fact.answer}".encode()).hexdigest()[:16]
    language = "hi-IN" if re.search(r"[\u0900-\u097F]", fact.question) else "en-IN"
    spec = ScenarioSpec.model_validate(
        {
            "name": f"fact_{digest}",
            "description": fact.question,
            "language": language,
            "tags": [FACT_QUESTION_TAG],
            "persona": {"identity": "Customer"},
            "goal": {"objective": fact.question, "max_turns": 4},
            "expected_outcomes": [fact.answer],
        }
    )
    return PackCase(f"fact-{digest}", fact.question, f"Right answer: {fact.answer}"), spec


def _seeded_suite(
    session: Session, project_id: uuid.UUID, pack: Pack, facts: Sequence[ScenarioSpec]
) -> TestSuite:
    """The project's suite holding this pack version, created on first use."""
    suite = suite_repo.get_by_name(session, pack.suite_name, project_id)
    if suite is None:
        suite = suite_repo.add(
            session,
            TestSuite(name=pack.suite_name, description=pack.description, project_id=project_id),
        )
    for spec in (*pack.specs.values(), *facts):
        if scenario_repo.get_by_name_in_suite(session, suite.id, spec.name) is None:
            scenario_repo.add(
                session, Scenario(suite_id=suite.id, **scenario_service.columns_of(spec))
            )
    return suite


def _written_suite(
    session: Session, integration: BotIntegration, tests: Sequence[PlannedTest]
) -> tuple[TestSuite, list[Scenario]]:
    """The suite holding every version of every test written for this bot."""
    name = f"Written for bot {integration.id}"
    suite = suite_repo.get_by_name(session, name, integration.project_id)
    if suite is None:
        suite = suite_repo.add(
            session,
            TestSuite(
                name=name,
                description="Written from the bot's approved profile.",
                project_id=integration.project_id,
            ),
        )
    found = []
    for test in tests:
        spec = planner.watched(test, [BotFact(**f) for f in integration.facts])
        scenario = scenario_repo.get_by_name_in_suite(session, suite.id, spec.name)
        if scenario is None:
            scenario = scenario_repo.add(
                session, Scenario(suite_id=suite.id, **scenario_service.columns_of(spec))
            )
        found.append(scenario)
    return suite, found


def _written_place(test: PlannedTest) -> dict[str, Any]:
    return {
        "case": test.key,
        "title": test.title,
        "question": test.question,
        "language": test.spec.language,
        "category": test.category,
        "behaviour": test.behaviour,
        "brief": test.brief,
    }


def _repeated(
    session: Session, integration: BotIntegration, test_id: uuid.UUID, only_not_passed: bool
) -> tuple[BotTest, list[tuple[dict[str, Any], Scenario]]]:
    """An earlier test's own scenarios, so that nothing but the bot has changed."""
    earlier = repo.get(session, test_id)
    if earlier is None or earlier.integration_id != integration.id:
        raise NotFoundError(RESOURCE, test_id)
    if earlier.status is BotTestStatus.RUNNING:
        raise ConflictError("this test has not finished yet")
    cases = _results(session, [earlier])[earlier.id]
    if only_not_passed:
        cases = [c for c in cases if c.status is not CaseStatus.PASSED]
        if not cases:
            raise ConflictError("everything passed in this test, so there is nothing to repeat")
    runs = {r.id: r for r in repo.runs_of(session, [earlier.id])[earlier.id]}
    scenarios = repo.scenarios_of(session, list(runs))
    return earlier, [(repo.place_of(runs[c.run_id]), scenarios[c.run_id]) for c in cases]


def start(
    session: Session,
    principal: Principal,
    settings: Settings,
    integration_id: uuid.UUID,
    *,
    pack_key: str = "",
    languages: Sequence[str] = (),
    plan_id: uuid.UUID | None = None,
    retest_of: uuid.UUID | None = None,
    only_not_passed: bool = False,
    condition: CallCondition | None = None,
    engine_factory: EngineFactory,
) -> BotTest:
    """Check the connection, then create the test and one waiting run per case.

    What is run is one of three: `retest_of` repeats an earlier test's exact
    scenarios, `plan_id` runs tests written for this bot, `pack_key` a pack.

    Commits. The connection is checked every time, so a bot that is down gives
    one clear message instead of a page of conversations that could not start.
    """
    integration = integration_service.require(session, principal, integration_id, Permission.EDIT)
    pack: Pack | None = None
    earlier: BotTest | None = None
    written: list[PlannedTest] = []
    repeated: list[tuple[dict[str, Any], Scenario]] = []
    if retest_of is not None:
        earlier, repeated = _repeated(session, integration, retest_of, only_not_passed)
        chosen = list(dict.fromkeys(place["language"] for place, _ in repeated))
    elif plan_id is not None:
        plan = test_plan_service.require(session, principal, plan_id, Permission.EDIT)
        if plan.integration_id != integration.id:
            raise NotFoundError(test_plan_service.RESOURCE, plan_id)
        if plan.status is PlanStatus.WRITING:
            raise ConflictError("the AI is still writing these tests")
        written = test_plan_service.tests_of(plan)
        if not written:
            raise ConflictError("this set has no tests")
        chosen = list(dict.fromkeys(t.spec.language for t in written))
    else:
        pack = get_pack(pack_key)
        chosen = [tag for tag in pack.languages if tag in languages]
        unknown = sorted(set(languages) - set(pack.languages))
        if unknown:
            raise InvalidRequestError(
                f"these tests are not available in {', '.join(unknown)}; "
                f"choose from {', '.join(pack.languages)}"
            )
        if not chosen:
            raise InvalidRequestError("choose at least one language")
    needs_ai = bool(written) or any(s.spec.get("checks") for _, s in repeated)
    if needs_ai:
        profile_service.require_ai(settings)
    voice = integration.protocol is IntegrationProtocol.WS_VOICE
    condition = condition or (earlier.condition if earlier else CallCondition.CLEAN)
    if not voice and condition is not CallCondition.CLEAN:
        raise InvalidRequestError("only a voice bot can be tested on a different kind of line")
    noise, speed = LINES[condition]
    if repo.is_running(session, integration_id):
        raise ConflictError("this bot is already being tested")

    if voice:
        asked = set(chosen)
        if pack is not None:
            asked |= {_fact_case(BotFact(**f))[1].language for f in integration.facts}
            pack = spoken(pack)
        _require_speech_tools(settings, asked)
    _, probe = integration_service.check(
        session, principal, settings, integration_id, language=chosen[0]
    )
    session.commit()  # the check's result is kept either way
    if not probe.ok:
        raise ConflictError(
            "could not start the test: "
            + CONNECTION_PROBLEMS.get(probe.outcome, "the bot could not be reached")
        )

    if integration.bookings_url and (
        pack.is_booking
        if pack is not None
        else any(_books(s) for s in (*(t.spec for t in written), *_specs(repeated)))
    ):
        booking_check.require_readable(integration, settings)

    # The server talks to only a few bots at once, so one account gets one turn.
    if (other := repo.running_for(session, principal.user_id)) is not None:
        raise ConflictError(
            f"your test of '{other.bot_name}' is still running; "
            "start this one when it has finished, or stop that one"
        )

    try:
        test = repo.add(
            session,
            BotTest(
                project_id=integration.project_id,
                integration_id=integration.id,
                bot_name=integration.name,
                pack_key=pack.key if pack else earlier.pack_key if earlier else WRITTEN_FOR_BOT,
                pack_version=pack.version if pack else earlier.pack_version if earlier else 1,
                plan_id=earlier.plan_id if earlier else plan_id,
                retest_of=retest_of,
                languages=chosen,
                condition=condition,
                status=BotTestStatus.RUNNING,
                created_by=principal.user_id,
            ),
        )
        planned = repeated
        if pack is not None:
            facts = [_fact_case(BotFact(**fact)) for fact in integration.facts]
            suite = _seeded_suite(
                session, integration.project_id, pack, [spec for _, spec in facts]
            )
            for case, spec in [
                *((case, pack.specs[case.key, tag]) for case in pack.cases for tag in chosen),
                *facts,
            ]:
                scenario = scenario_repo.get_by_name_in_suite(session, suite.id, spec.name)
                assert scenario is not None
                planned.append(
                    (
                        {
                            "case": case.key,
                            "title": case.title,
                            "question": case.question,
                            "language": spec.language,
                        },
                        scenario,
                    )
                )
        elif written:
            _, scenarios = _written_suite(session, integration, written)
            planned = [(_written_place(t), s) for t, s in zip(written, scenarios, strict=True)]
    except IntegrityError as exc:  # someone else started one at the same moment
        session.rollback()
        raise ConflictError("a test is already being started; try again in a moment") from exc

    used = integration_service.for_new_run(
        session, principal, settings, integration_id, planned[0][1].suite_id, None
    )
    caller = CUSTOMER_PROVIDER if needs_ai else None
    engines = engine_factory(f"{INTEGRATION_PREFIX}{integration_id}", caller, speed)
    engine = next(engines)
    try:
        for position, (place, scenario) in enumerate(planned):
            run = engine.create(
                suite_id=scenario.suite_id,
                scenario_id=scenario.id,
                config=RunConfig(
                    mode=ExecutionMode.EXTERNAL_BOT_TEST if voice else ExecutionMode.TEXT_BOT_TEST,
                    bot_adapter=used.protocol,
                    noise_profile=noise,
                    seed=LINE_SEED,
                ),
            )
            meta = run_repo.pipeline_metadata_of(run)
            meta["bot_integration"] = used.as_metadata()
            if caller:
                meta["caller"] = caller
            if speed is not None:
                meta["caller_speed"] = speed
            run_repo.update_pipeline_metadata(session, run, meta)
            run.bot_test_id = test.id
            run.run_metadata = {
                **run.run_metadata,
                repo.NAMESPACE: {**place, "position": position},
            }
            if integration.bookings_url and _books(ScenarioSpec.model_validate(scenario.spec)):
                run.run_metadata[booking_check.NAMESPACE] = booking_check.WAITING
    finally:
        engines.close()  # type: ignore[attr-defined]
    session.commit()
    return test


def _specs(repeated: Sequence[tuple[dict[str, Any], Scenario]]) -> list[ScenarioSpec]:
    return [ScenarioSpec.model_validate(s.spec) for _, s in repeated]


def _books(spec: ScenarioSpec) -> bool:
    """Whether a new booking should appear in the owner's list."""
    return "preferred_date" in spec.known_facts and (
        not spec.checks or any(c.kind is CheckKind.KEEPS_BOOKING for c in spec.checks)
    )


# -- Reading ----------------------------------------------------------------


def require(
    session: Session, principal: Principal, test_id: uuid.UUID, permission: Permission
) -> BotTest:
    test = repo.get(session, test_id)
    if test is None:
        raise NotFoundError(RESOURCE, test_id)
    try:
        access_service.require_project(session, principal, test.project_id, permission)
    except NotFoundError as exc:
        raise NotFoundError(RESOURCE, test_id) from exc
    return test


def _checks(run: TestRun) -> list[dict[str, Any]]:
    stored = (run.run_metadata or {}).get(check_service.NAMESPACE) or {}
    return list(stored.get("results") or [])


def _status(test: BotTest, run: TestRun, evaluation: RunEvaluation | None) -> CaseStatus:
    if run.status is RunStatus.PENDING:
        return CaseStatus.WAITING
    if run.status is RunStatus.RUNNING:
        return CaseStatus.RUNNING
    if evaluation is None:  # finished, and scored a moment from now
        scoring = test.status is BotTestStatus.RUNNING and run.status is not RunStatus.CANCELLED
        return CaseStatus.RUNNING if scoring else CaseStatus.UNJUDGED
    if evaluation.verdict is Verdict.UNDETERMINED and _checks(run):
        outcome = run_repo.pipeline_metadata_of(run).get("outcome")
        if outcome not in OUR_FAULT_OUTCOMES and any(
            c["status"] == "unclear" for c in _checks(run)
        ):
            return CaseStatus.INCONCLUSIVE
    return {
        Verdict.PASS: CaseStatus.PASSED,
        Verdict.FAIL: CaseStatus.FAILED,
        Verdict.UNDETERMINED: CaseStatus.UNJUDGED,
    }[evaluation.verdict]


def _result(
    test: BotTest,
    run: TestRun,
    evaluation: RunEvaluation | None,
    turns: Sequence[ConversationTurn] = (),
) -> CaseResult:
    place = repo.place_of(run)
    bot = [t for t in turns if t.speaker is Speaker.BOT]
    rule_ids = frozenset(
        rule
        for t in turns
        if t.speaker is Speaker.CALLER
        for rule in t.turn_metadata.get("rule_ids", [])
    )
    status = _status(test, run, evaluation)
    outcome = run_repo.pipeline_metadata_of(run).get("outcome")
    if status is CaseStatus.UNJUDGED and any(t.content is None for t in bot):
        outcome = "reply_unheard"
    checks = _checks(run)
    if status is CaseStatus.INCONCLUSIVE:
        outcome = "unclear"
    elif status is CaseStatus.UNJUDGED and "problem" in (
        (run.run_metadata or {}).get(check_service.NAMESPACE) or {}
    ):
        outcome = "ai_unavailable"
    elif status is CaseStatus.FAILED and (failed := [c for c in checks if c["status"] == "fail"]):
        rank = ("high", "medium", "low")
        outcome = min(
            (rules.failed_check_outcome(c["kind"], place["category"]) for c in failed),
            key=lambda o: rank.index(rules.SEVERITY.get(o, "medium")),
        )
    # The run says "no progress", or that a question was heard; these say why
    # it failed.
    elif "bot.wrong_day.kept" in rule_ids:
        outcome = "wrong_day"
    elif "bot.wrong_time.kept" in rule_ids:
        outcome = "wrong_time"
    elif outcome == "goal_achieved" and evaluation is not None:
        look = (run.run_metadata or {}).get(booking_check.NAMESPACE, {})
        if status is CaseStatus.FAILED:
            wrong = look.get("wrong")  # the first wrong detail names the problem
            outcome = (
                "booking_not_saved"
                if look.get("status") == "missing"
                else f"saved_wrong_{wrong[0]}"
                if wrong
                else "wrong_answer"
            )
        elif status is CaseStatus.UNJUDGED and look:
            outcome = "bookings_unread"
    return CaseResult(
        run_id=run.id,
        case=place["case"],
        title=place["title"],
        question=place["question"],
        language=place["language"],
        status=status,
        outcome=outcome,
        doubtful_fact=any(c["status"] == "look" for c in checks),
        latencies_ms=tuple(
            float(t.turn_metadata["latency_ms"])
            for t in bot
            if t.turn_metadata.get("latency_ms") is not None
        ),
        # `None` is our failure to read a reply; only "" is the bot's silence.
        empty_replies=sum(1 for t in bot if t.content is not None and not t.content.strip()),
        caller_rules=rule_ids,
        category=place.get("category"),
    )


def _results(
    session: Session, tests: Sequence[BotTest], *, with_turns: bool = False
) -> dict[uuid.UUID, list[CaseResult]]:
    runs = repo.runs_of(session, [t.id for t in tests])
    run_ids = [r.id for group in runs.values() for r in group]
    scored = evaluation_repo.latest_evaluations(session, run_ids)
    turns = repo.turns_of(session, run_ids) if with_turns else {}
    return {
        t.id: [_result(t, r, scored.get(r.id), turns.get(r.id, ())) for r in runs[t.id]]
        for t in tests
    }


def _summary(test: BotTest, cases: Sequence[CaseResult]) -> BotTestSummary:
    def count(status: CaseStatus) -> int:
        return sum(1 for c in cases if c.status is status)

    return BotTestSummary(
        id=test.id,
        project_id=test.project_id,
        integration_id=test.integration_id,
        bot_name=test.bot_name,
        pack=test.pack_key,
        pack_name="Tests written for this bot"
        if test.pack_key == WRITTEN_FOR_BOT
        else get_pack(test.pack_key).name,
        pack_version=test.pack_version,
        languages=test.languages,
        status=test.status,
        created_at=test.created_at,
        finished_at=test.finished_at,
        total=len(cases),
        passed=count(CaseStatus.PASSED),
        failed=count(CaseStatus.FAILED),
        unjudged=count(CaseStatus.UNJUDGED),
        inconclusive=count(CaseStatus.INCONCLUSIVE),
        plan_id=test.plan_id,
        retest_of=test.retest_of,
        condition=test.condition,
    )


def list_for_project(
    session: Session,
    principal: Principal,
    project_id: uuid.UUID,
    *,
    integration_id: uuid.UUID | None,
    latest: bool,
) -> list[BotTestSummary]:
    access_service.require_project(session, principal, project_id, Permission.VIEW)
    tests = (
        repo.latest_per_bot(session, project_id)
        if latest
        else repo.list_for_project(session, project_id, integration_id=integration_id)
    )
    results = _results(session, tests)
    return [_summary(t, results[t.id]) for t in tests]


def read(session: Session, principal: Principal, test_id: uuid.UUID) -> BotTestRead:
    test = require(session, principal, test_id, Permission.VIEW)
    cases = _results(session, [test], with_turns=True)[test.id]
    times = rules.typical_and_slowest(cases)
    runs = repo.runs_of(session, [test.id])[test.id]
    runs_by_id = {r.id: r for r in runs}
    scenarios = repo.scenarios_of(session, list(runs_by_id))
    voice = any(
        run_repo.pipeline_metadata_of(run).get("mode") == ExecutionMode.EXTERNAL_BOT_TEST.value
        for run in runs
    )
    not_checked = [*(SPOKEN if voice else (TYPED,)), *NOT_CHECKED]
    if test.pack_key == WRITTEN_FOR_BOT:
        not_checked = [not_checked[0], NOT_LOOKED_UP, *READ_BY_AI]
    elif "hi-IN" in test.languages:
        not_checked.append(HINDI_UNREVIEWED)
    if any(booking_check.NAMESPACE in run.run_metadata for run in runs):
        not_checked.remove(NOT_LOOKED_UP)
    previous = repo.previous_completed(session, test)
    changes = None
    if previous is not None:
        before = _results(session, [previous], with_turns=True)[previous.id]
        fixed, broken = rules.changes(cases, before)
        was = {(c.case, c.language): c for c in before}
        shared = [(c, was[c.case, c.language]) for c in cases if (c.case, c.language) in was]
        times_before = rules.typical_and_slowest([b for _, b in shared])
        changes = ChangesRead(
            previous_test_id=previous.id,
            previous_finished_at=previous.finished_at,
            previous_condition=previous.condition,
            fixed=[c.run_id for c in fixed],
            broken=[c.run_id for c in broken],
            same=len(shared),
            passed_before=sum(1 for _, b in shared if b.status is CaseStatus.PASSED),
            passed_now=sum(1 for c, _ in shared if c.status is CaseStatus.PASSED),
            typical_ms_before=times_before[0] if times_before else None,
        )
    return BotTestRead(
        **_summary(test, cases).model_dump(),
        voice=voice,
        findings=[
            FindingRead(
                kind=f.kind,
                severity=f.severity,
                title=f.title,
                detail=f.detail,
                run_ids=list(f.run_ids),
            )
            for f in rules.findings(cases)
        ],
        cases=[
            BotTestCaseRead(
                **_written_part(runs_by_id[c.run_id], scenarios.get(c.run_id), c),
                run_id=c.run_id,
                case=c.case,
                title=c.title,
                question=c.question,
                language=c.language,
                status=c.status,
                reason=(
                    rules.outcome_text(c.outcome, c.status)[0]
                    if c.status in (CaseStatus.FAILED, CaseStatus.UNJUDGED, CaseStatus.INCONCLUSIVE)
                    else None
                ),
            )
            for c in cases
        ],
        reply_time=(
            None
            if times is None
            else ReplyTimeRead(
                typical_ms=times[0],
                slowest_ms=times[1],
                replies=times[2],
                slow_after_ms=rules.SLOW_REPLY_MS,
            )
        ),
        changes=changes,
        not_checked=not_checked,
    )


def _written_part(run: TestRun, scenario: Scenario | None, case: CaseResult) -> dict[str, Any]:
    """What only a test written for the bot can say about itself."""
    place = repo.place_of(run)
    category = place.get("category")
    failed = case.status is CaseStatus.FAILED
    if category is None:
        return {
            "severity": rules.SEVERITY.get(case.outcome or "", "medium") if failed else None,
            "category": None,
            "category_name": None,
            "behaviour_name": None,
            "situation": None,
            "checks": [],
        }
    checks = []
    for c in _checks(run):
        cause, suggestion = (
            rules.advice(c["kind"], c["text"], category)
            if c["status"] in ("fail", "look")
            else (None, None)
        )
        checks.append(
            CaseCheckRead(
                says=planner.describe(Check(kind=c["kind"], text=c["text"])),
                status=c["status"],
                decided_by=c["decided_by"],
                reason=c["reason"],
                turn=c["turn"],
                quote=c["quote"],
                possible_cause=cause,
                suggestion=suggestion,
            )
        )
    return {
        "severity": rules.SEVERITY.get(case.outcome or "", "medium") if failed else None,
        "category": category,
        "category_name": planner.CATEGORIES[category],
        "behaviour_name": planner.BEHAVIOURS[place["behaviour"]][0],
        "situation": scenario.spec["goal"]["objective"] if scenario else None,
        "checks": checks,
    }


# -- Stopping ---------------------------------------------------------------


def cancel(
    session: Session, principal: Principal, test_id: uuid.UUID, *, engine_factory: EngineFactory
) -> None:
    """Stop a test. Conversations already finished keep their results. Commits."""
    test = require(session, principal, test_id, Permission.EDIT)
    if test.status is not BotTestStatus.RUNNING:
        raise ConflictError("this test has already finished")
    engines = engine_factory(None)  # cancelling never contacts the bot
    engine = next(engines)
    try:
        for run in repo.runs_of(session, [test.id])[test.id]:
            if run.status in (RunStatus.PENDING, RunStatus.RUNNING):
                engine.cancel(run.id)
    finally:
        engines.close()  # type: ignore[attr-defined]
    test.status = BotTestStatus.CANCELLED
    test.finished_at = utc_now()
    session.commit()


__all__ = ["cancel", "list_for_project", "read", "require", "start"]
