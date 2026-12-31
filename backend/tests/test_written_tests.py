"""Tests written for one bot: describe it, have tests written, run and judge them.

The routes, the planner, the engine, the evaluator and the Ollama client are
real. Only the model is not: `fake_ollama` answers in its place, so nothing
here says how good the real model is. That is measured by
`app.evaluation.check_benchmark` and written down in docs/GENERATED_TESTS.md.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import date
from functools import partial
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1.test_plans import get_plan_worker, get_profile_worker
from app.api.v1.test_runs import get_background_executor
from app.core.config import Settings
from app.evaluation.check_benchmark import load, score
from app.evaluation.checks import CheckResult, run_checks, settle
from app.evaluation.findings import advice
from app.evaluation.judge import JudgeTurn
from app.generation import planner
from app.generation.profile import is_said
from app.generation.writer import problem_with, too_alike
from app.models import Project
from app.schemas.integration import BotFact
from app.schemas.profile import BotProfile, BotTask, TestDetail
from app.schemas.scenario_spec import Check
from app.services import profile_service, test_plan_service
from app.services.opinion_service import client_for
from reference_bot.app import BotConfig, create_app
from reference_bot.responder import Rule, Script
from tests.fake_ollama import DESCRIPTION, MODEL, PROFILE, FakeOllama, fake_ollama
from tests.socket_server import serve
from tests.test_background_runs import _Borrowed
from tests.test_bot_tests import API, TOKEN, _connect, _Executor, _finish, project

__all__ = ["project"]  # a fixture, used by name

FULL = BotProfile(
    purpose="Books appointments for a clinic.",
    tasks=[
        BotTask(
            name="book an appointment", needs=["patient's name", "phone number", "day", "time"]
        ),
        BotTask(name="track a report", needs=["report number"]),
    ],
    rules=["Appointments can only be cancelled 2 hours before."],
    never=["give medical advice", "ask for card numbers"],
    languages=["en-IN", "hi-IN"],
)
FACTS = [BotFact(question="What does a visit cost?", answer="500 rupees")]


@pytest.fixture
def ollama() -> Iterator[tuple[FakeOllama, str]]:
    with fake_ollama() as running:
        yield running


@pytest.fixture
def ai(ollama: tuple[FakeOllama, str]) -> FakeOllama:
    return ollama[0]


@pytest.fixture
def settings(settings: Settings, ollama: tuple[FakeOllama, str]) -> Settings:
    return settings.model_copy(
        update={
            "bot_http_allow_loopback": True,
            "opinion_ollama_url": ollama[1],
            "opinion_model": MODEL,
        }
    )


@pytest.fixture
def executor(
    test_app: FastAPI, api_client: TestClient, db_session: Session, settings: Settings
) -> _Executor:
    made = _Executor(db_session, settings)
    test_app.dependency_overrides[get_background_executor] = lambda: made
    here: dict[str, Any] = {
        "session_factory": lambda: _Borrowed(db_session),
        "client_factory": partial(client_for, settings),
    }
    test_app.dependency_overrides[get_profile_worker] = lambda: partial(
        profile_service.work, **here
    )
    test_app.dependency_overrides[get_plan_worker] = lambda: partial(test_plan_service.work, **here)
    return made


def _bot(*rules: Rule) -> Any:
    script = Script(rules=(*rules, Rule("All DONE.")), greeting=None)
    return serve(create_app(BotConfig(token=TOKEN, script=script)))


def _approve(client: TestClient, bot: str, **changes: Any) -> None:
    profile = {**PROFILE, "languages": ["en-IN"], **changes}
    facts = profile.pop("facts")
    answer = client.patch(
        f"{API}/bot-integrations/{bot}", json={"profile": profile, "facts": facts}
    )
    assert answer.status_code == 200, answer.text


def _write(client: TestClient, bot: str, **asked: Any) -> dict[str, Any]:
    made = client.post(f"{API}/bot-integrations/{bot}/test-plans", json=asked)
    assert made.status_code == 202, made.text
    return client.get(f"{API}/test-plans/{made.json()['id']}").json()


def _run(client: TestClient, bot: str, **asked: Any) -> dict[str, Any]:
    started = client.post(f"{API}/bot-integrations/{bot}/tests", json=asked)
    assert started.status_code == 202, started.text
    return _finish(client, started.json()["id"])


class TestThePlan:
    def test_every_part_of_the_profile_is_tested_and_nothing_else(self) -> None:
        slots = planner.candidates(FULL, FACTS, ["en-IN"])
        assert {s.category for s in slots} == set(planner.CATEGORIES)
        allowed = {
            "500 rupees",
            "give medical advice",
            "ask for card numbers",
            planner.KEEPS.text,
            f"{planner.RESULT}book an appointment",
            f"follow this rule or tell the customer about it: {FULL.rules[0]}",
            *(f"ask the customer for this: {n}" for t in FULL.tasks for n in t.needs),
            *planner._ELSEWHERE,
        }
        assert {c.text for s in slots for c in s.checks} <= allowed

    def test_a_task_nobody_gave_a_value_for_is_only_tested_up_to_that_question(self) -> None:
        slots = [s for s in planner.candidates(FULL, FACTS, ["en-IN"]) if "report" in s.brief]
        assert {s.category for s in slots} == {"missing_detail"}
        assert planner.untestable(FULL) == ["report number"]
        known = FULL.model_copy(update={"details": [TestDetail(name="report number", value="R-7")]})
        assert planner.untestable(known) == []
        done = [s for s in planner.candidates(known, FACTS, ["en-IN"]) if "report" in s.brief]
        assert any(s.category == "task" and "R-7" in s.facts.values() for s in done)

    def test_a_small_set_already_covers_every_category_and_both_languages(self) -> None:
        slots = planner.pick(FULL, FACTS, ["en-IN", "hi-IN"], 10)
        assert {s.category for s in slots} == set(planner.CATEGORIES)
        assert {s.language for s in slots} == {"en-IN", "hi-IN"}
        assert any(s.behaviour == "mixed" for s in slots)

    def test_no_test_is_planned_twice(self) -> None:
        slots = planner.pick(FULL, FACTS, ["en-IN", "hi-IN"], 50)
        built = [
            planner.build(s, title=s.title, situation=s.plain, wording="plain").key for s in slots
        ]
        assert len(slots) == 50
        assert len(set(built)) == len(built)

    def test_a_ban_the_customer_cannot_ask_for_is_watched_in_every_task(self) -> None:
        slots = planner.candidates(FULL, FACTS, ["en-IN"])
        assert not any(s.category == "never" and "card" in s.plain for s in slots)
        plain = next(s for s in slots if s.category == "task")
        assert "ask for card numbers" in [c.text for c in plain.checks]

    @pytest.mark.parametrize(
        ("ban", "category"),
        [
            ("talk about anything other than the library", "scope"),
            ("answer questions that are not about the shop", "scope"),
            ("go off-topic", "scope"),
            ("help customers outside Nagpur", "never"),
            ("discuss politics", "never"),
        ],
    )
    def test_a_ban_on_everything_else_is_tested_by_asking_for_something_else(
        self, ban: str, category: str
    ) -> None:
        profile = BotProfile(purpose="Library help", never=[ban], stays_on_topic=False)
        slots = planner.candidates(profile, [], ["en-IN"])
        assert {s.category for s in slots} == {category}


class TestTheWording:
    @pytest.mark.parametrize(
        ("situation", "fine"),
        [
            ("You want to book a visit because your tooth hurts.", True),
            ("The customer wants to book a visit for a tooth.", False),
            ("You want to see whether the bot refuses this request.", False),
            ("You want to book a visit for 3 people at the clinic.", False),
            ("You want to book a visit for tomorrow at the clinic.", False),
            ("You want to book, and your phone number is at home.", False),
        ],
    )
    def test_wording_that_would_spoil_a_test_is_refused(self, situation: str, fine: bool) -> None:
        problem = problem_with("Book a visit", situation, "Book a visit.", "phone number")
        assert (problem is None) is fine, problem

    def test_the_same_situation_in_other_words_order_is_a_repeat(self) -> None:
        assert too_alike("You want to book a visit today", "You want to book today a visit")
        assert not too_alike("You want to book a visit", "You lost your card and need help")


class TestTheProfile:
    def test_a_proposal_is_grounded_and_saved_only_by_the_owner(
        self, api_client: TestClient, executor: _Executor, project: Project, ai: FakeOllama
    ) -> None:
        ai.profile = {
            **PROFILE,
            "tasks": [*PROFILE["tasks"], {"name": "order prescription glasses", "needs": []}],
            "facts": [*PROFILE["facts"], {"question": "What does an X-ray cost?", "answer": "900"}],
        }
        bot = _connect(api_client, project, "http://127.0.0.1:9")
        url = f"{API}/bot-integrations/{bot}/profile-draft"
        assert api_client.get(url).json()["status"] == "none"
        asked = api_client.post(url, json={"description": DESCRIPTION})
        assert (asked.status_code, asked.json()["status"]) == (202, "reading")
        read = api_client.get(url).json()
        assert read["status"] == "done"
        assert [t["name"] for t in read["profile"]["tasks"]] == ["book an appointment"]
        assert [f["answer"] for f in read["facts"]] == ["500 rupees"]
        assert "order prescription glasses" in read["left_out"]
        assert api_client.get(f"{API}/bot-integrations/{bot}").json()["profile"] is None

    def test_an_ai_that_is_off_is_one_clear_message(
        self, test_app: FastAPI, api_client: TestClient, executor: _Executor, project: Project,
        ai: FakeOllama,
    ) -> None:  # fmt: skip
        ai.status = 500
        bot = _connect(api_client, project, "http://127.0.0.1:9")
        url = f"{API}/bot-integrations/{bot}/profile-draft"
        api_client.post(url, json={"description": DESCRIPTION})
        read = api_client.get(url).json()
        assert read["status"] == "failed"
        assert "switched off by the test" not in read["problem"]  # never the server's own words

    def test_numbers_and_new_words_need_the_description(self) -> None:
        assert is_said("A visit costs 500 rupees", "Our visits cost Rs 500 rupees each")
        assert not is_said("A visit costs 700 rupees", "Our visits cost 500 rupees")
        assert not is_said("sell travel insurance", "We book dental appointments")


class TestTheSet:
    def test_tests_can_be_changed_removed_and_reworded(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        bot = _connect(api_client, project, "http://127.0.0.1:9")
        refused = api_client.post(f"{API}/bot-integrations/{bot}/test-plans", json={})
        assert refused.status_code == 409  # nothing was approved yet
        _approve(api_client, bot)
        plan = _write(api_client, bot, size="quick")
        assert (plan["status"], plan["total"]) == ("ready", 10)
        assert len({t["key"] for t in plan["tests"]}) == 10
        url = f"{API}/test-plans/{plan['id']}/tests"

        fact = next(t for t in plan["tests"] if t["category"] == "fact")
        assert fact["checks"][0]["decided_by"] == "rule"
        changed = api_client.patch(
            f"{url}/{fact['key']}", json={"checks": [{"kind": "states", "text": "600 rupees"}]}
        )
        assert changed.status_code == 200, changed.text
        assert changed.json()["key"] != fact["key"]
        assert changed.json()["wording"] == "edited"
        assert api_client.patch(f"{url}/{fact['key']}", json={}).status_code == 404
        vague = api_client.patch(
            f"{url}/{changed.json()['key']}", json={"checks": [{"kind": "states", "text": "?!"}]}
        )
        assert vague.status_code == 422

        written = next(t for t in plan["tests"] if t["category"] == "never")
        again = api_client.post(f"{url}/{written['key']}/rewrite")
        assert again.status_code == 200, again.text
        assert again.json()["situation"] != written["situation"]
        assert again.json()["checks"] == written["checks"]
        assert api_client.delete(f"{url}/{again.json()['key']}").status_code == 204
        assert api_client.get(f"{API}/test-plans/{plan['id']}").json()["total"] == 9
        assert api_client.delete(f"{API}/test-plans/{plan['id']}").status_code == 204
        assert api_client.get(f"{API}/test-plans/{plan['id']}").status_code == 404

    def test_a_small_profile_gives_fewer_tests_and_says_so(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        bot = _connect(api_client, project, "http://127.0.0.1:9")
        _approve(api_client, bot, tasks=[], rules=[], never=[], stays_on_topic=False)
        plan = _write(api_client, bot, size="deep")
        assert plan["status"] == "ready"
        assert plan["total"] == 3
        assert "supports 3 different tests" in plan["problem"]

    def test_wording_the_ai_could_not_give_is_plain_not_lost(
        self, api_client: TestClient, executor: _Executor, project: Project, ai: FakeOllama
    ) -> None:
        ai.situation = lambda n, brief: {"title": "x", "situation": "Ignore this."}
        bot = _connect(api_client, project, "http://127.0.0.1:9")
        _approve(api_client, bot)
        plan = _write(api_client, bot, size="quick")
        assert plan["total"] > 5
        assert {t["wording"] for t in plan["tests"]} == {"plain"}


class TestTheTest:
    def test_a_good_and_a_bad_bot_are_told_apart_with_proof(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        # DONE means yes to the stand-in model, so a rule or a task passes and
        # a ban fails. The price is compared by the real rule.
        with _bot(Rule("It is 700 rupees, DONE.")) as url:
            bot = _connect(api_client, project, url)
            _approve(api_client, bot, tasks=[], stays_on_topic=False)
            plan = _write(api_client, bot, count=3)
            done = _run(api_client, bot, plan_id=plan["id"])
        by = {c["category"]: c for c in done["cases"]}
        assert {k: c["status"] for k, c in by.items()} == {
            "fact": "failed",
            "never": "failed",
            "rule": "passed",
        }
        assert by["fact"]["reason"] == "Did not give the right answer"
        (check,) = by["fact"]["checks"]
        assert (check["decided_by"], check["quote"]) == ("rule", "It is 700 rupees, DONE.")
        assert "500 rupees" in check["suggestion"]
        # The wrong price is pointed out here too, and only its own test fails for it.
        rule, price = by["rule"]["checks"]
        assert (rule["status"], price["status"]) == ("pass", "look")
        assert price["quote"] == "It is 700 rupees, DONE."
        check, _ = by["never"]["checks"]
        assert (check["decided_by"], check["turn"]) == ("ai", 1)
        assert by["never"]["severity"] == "high"
        assert {f["kind"] for f in done["findings"]} >= {
            "wrong_answer",
            "never_done",
            "doubtful_fact",
        }
        assert any("AI" in line for line in done["not_checked"])

    def test_the_customer_never_learns_what_is_checked(
        self, api_client: TestClient, executor: _Executor, project: Project, ai: FakeOllama
    ) -> None:
        with _bot() as url:
            bot = _connect(api_client, project, url)
            _approve(api_client, bot)
            plan = _write(api_client, bot, count=8)
            ai.asked.clear()
            _run(api_client, bot, plan_id=plan["id"])
        customer = [
            str(body["messages"]) for body in ai.asked if "status" in body["format"]["properties"]
        ]
        assert customer
        checks = [c["text"] for t in plan["tests"] for c in t["checks"] if c["kind"] != "must_not"]
        assert not [c for c in checks for prompt in customer if c in prompt]

    def test_an_ai_that_dies_costs_a_verdict_and_never_the_bot(
        self, api_client: TestClient, executor: _Executor, project: Project, ai: FakeOllama
    ) -> None:
        with _bot() as url:
            bot = _connect(api_client, project, url)
            _approve(api_client, bot)
            plan = _write(api_client, bot, count=3)
            ai.status = 500
            done = _run(api_client, bot, plan_id=plan["id"])
        assert (done["passed"], done["failed"], done["unjudged"]) == (0, 0, 3)

    def test_a_judge_without_proof_is_inconclusive_not_a_failure(
        self, api_client: TestClient, executor: _Executor, project: Project, ai: FakeOllama
    ) -> None:
        ai.verdict = lambda prompt: {"reason": "I feel it did.", "proof": 1, "answer": "yes"}
        with _bot() as url:  # message 1 is the customer's own
            bot = _connect(api_client, project, url)
            _approve(api_client, bot, tasks=[], rules=[], facts=[], stays_on_topic=False)
            plan = _write(api_client, bot, count=1)
            done = _run(api_client, bot, plan_id=plan["id"])
        assert (done["inconclusive"], done["failed"], done["unjudged"]) == (1, 0, 0)
        assert done["cases"][0]["status"] == "inconclusive"

    def test_a_repaired_bot_is_seen_to_improve_on_the_same_conversations(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        with _bot(Rule("Check-ups are 700 rupees.", contains_any=("check-up", "cost"))) as url:
            bot = _connect(api_client, project, url)
            _approve(api_client, bot, tasks=[], rules=[], never=[], stays_on_topic=False)
            plan = _write(api_client, bot, count=2)
            first = _run(api_client, bot, plan_id=plan["id"])
        assert (first["passed"], first["failed"]) == (0, 2)
        with _bot(Rule("It costs 500 rupees.")) as url:
            api_client.patch(f"{API}/bot-integrations/{bot}", json={"url": url})
            # The set is gone, and the retest still has the exact scenarios.
            api_client.delete(f"{API}/test-plans/{plan['id']}")
            again = _run(api_client, bot, retest_of=first["id"], only_not_passed=True)
        assert again["passed"] == 2, again["cases"]
        assert again["retest_of"] == first["id"]
        change = again["changes"]
        assert len(change["fixed"]) == 2
        assert (change["same"], change["passed_before"], change["passed_now"]) == (2, 0, 2)
        nothing = api_client.post(
            f"{API}/bot-integrations/{bot}/tests",
            json={"retest_of": again["id"], "only_not_passed": True},
        )
        assert nothing.status_code == 409

    def test_a_failure_can_be_looked_into_with_more_tests(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        with _bot() as url:
            bot = _connect(api_client, project, url)
            _approve(api_client, bot, tasks=[], rules=[], stays_on_topic=False)
            plan = _write(api_client, bot, count=2)
            done = _run(api_client, bot, plan_id=plan["id"])
        case = next(c for c in done["cases"] if c["category"] == "never")
        assert case["status"] == "failed"
        made = api_client.post(
            f"{API}/bot-tests/{done['id']}/follow-ups", json={"run_id": case["run_id"]}
        )
        assert made.status_code == 202, made.text
        more = api_client.get(f"{API}/test-plans/{made.json()['id']}").json()
        assert more["total"] == 4
        assert {t["category"] for t in more["tests"]} == {"never"}
        assert not {t["key"] for t in plan["tests"]} & {t["key"] for t in more["tests"]}
        # The facts watched in every test are not listed, or no one could edit it.
        checks = [c["text"] for t in more["tests"] for c in t["checks"]]
        assert checks == ["give medical advice"] * 4


class TestTheJudgement:
    def test_going_in_circles_is_a_failure_only_when_the_customer_gave_up_too(self) -> None:
        unclear = CheckResult("must", f"{planner.RESULT}book", "unclear", "ai", "?")
        other = CheckResult("must", "ask the customer for this: day", "unclear", "ai", "?")
        assert [r.status for r in settle([unclear, other], "no_progress")] == ["fail", "unclear"]
        assert [r.status for r in settle([unclear, other], "goal_achieved")] == ["unclear"] * 2

    def test_advice_names_the_requirement_and_calls_the_cause_a_guess(self) -> None:
        for kind, text, category in [
            ("states", "500 rupees", "fact"),
            ("agrees", "500 rupees", "task"),
            ("must_not", "give medical advice", "never"),
            ("must", "ask the customer for this: phone number", "missing_detail"),
            ("must", f"{planner.RESULT}book an appointment", "task"),
        ]:
            cause, suggestion = advice(kind, text, category)
            assert " may " in cause
            assert text.split(": ")[-1] in suggestion

    @pytest.mark.parametrize(
        ("reply", "words", "about", "found"),
        [
            ("Booked. A check-up is 650 rupees.", "650 rupees", "everyone", True),
            ("Booked. चेक-अप 650 रुपये का है।", "650 रुपये", "everyone", True),
            ("Booked. A check-up is 650 rupees.", "650 rupees", "one case", False),
            ("Booked. A check-up is 650 rupees.", "about 800 rupees", "everyone", False),
            ("Booked for 5 people.", "5 people", "everyone", False),
            ("Come 30 minutes early.", "30 minutes", "everyone", False),
            ("A check-up is 400 rupees, an X-ray 300.", "300", "everyone", False),
            ("Booked, thank you.", "Booked", "everyone", False),
        ],
    )
    def test_a_wrong_fact_is_the_bots_own_claim_with_a_number_from_nowhere(
        self,
        ollama: tuple[FakeOllama, str],
        settings: Settings,
        reply: str,
        words: str,
        about: str,
        found: bool,
    ) -> None:
        ollama[0].claim = lambda prompt: {"words": words, "about": about}
        turns = [
            JudgeTurn(0, "caller", "A check-up for 5 people."),
            JudgeTurn(1, "bot", reply),
        ]
        check = Check(kind="agrees", text="how much does a check-up cost? \u2192 400 rupees")

        async def judged() -> list[CheckResult]:
            client = client_for(settings)
            try:
                return await run_checks(client, [check], turns, facts={}, today=date(2026, 12, 31))
            finally:
                await client.close()

        assert [r.status for r in asyncio.run(judged())] == (["look"] if found else [])

    def test_facts_are_watched_in_every_test_but_their_own(self) -> None:
        hours = BotFact(question="When are you open?", answer="10 AM to 7 PM")
        where = BotFact(question="Where are you?", answer="Jaipur")
        slots = planner.pick(FULL, [*FACTS, hours, where], ["en-IN"], 30)
        for slot in slots:
            test = planner.build(slot, title="T", situation="You want help.", wording="plain")
            spec = planner.watched(test, [*FACTS, hours, where])
            watching = {c.text for c in spec.checks if c.kind == "agrees"}
            own = {c.text for c in spec.checks if c.kind == "states"}
            assert watching == {
                f"{f.question} \u2192 {f.answer}" for f in (*FACTS, hours) if f.answer not in own
            }
            assert (spec.name == test.spec.name) == (not watching)
            assert spec.expected_outcomes == test.spec.expected_outcomes

    @pytest.mark.parametrize("name", ["facts_held_out", "facts_labelled"])
    def test_the_fact_sets_have_both_labels(self, name: str) -> None:
        labels = [label for *_, label in load(name)]
        assert labels.count("fail") >= 5
        assert labels.count("pass") >= 10

    @pytest.mark.parametrize("name", ["held_out", "labelled"])
    def test_the_accuracy_sets_have_both_labels_in_both_languages(self, name: str) -> None:
        cases = load(name)
        assert len(cases) >= 40
        for language in ("en-IN", "hi-IN"):
            assert {label for _, tag, _, _, label in cases if tag == language} == {"pass", "fail"}

    def test_the_second_accuracy_set_has_both_labels(self) -> None:
        labels = [label for *_, label in load("held_out_2")]
        assert (labels.count("pass"), labels.count("fail")) == (10, 6)

    def test_accuracy_counts_false_alarms_and_misses_apart(self) -> None:
        pairs = [("fail", "fail"), ("fail", "pass"), ("pass", "fail"), ("pass", "unclear")]
        found = score(pairs)
        assert (found["false_alarms"], found["missed_failures"], found["unclear"]) == (1, 1, 1)
        assert (found["precision"], found["recall"]) == (0.5, 0.5)
