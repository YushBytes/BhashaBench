"""Tests written for one bot: describe it, have tests written, run and judge them.

The routes, the planner, the engine, the evaluator and the Ollama client are
real. Only the model is not: `fake_ollama` answers in its place, so nothing
here says how good the real model is. That is measured by
`app.evaluation.check_benchmark` and written down in docs/evaluation/GENERATED_TESTS.md.
"""

from __future__ import annotations

import asyncio
from collections import Counter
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
from app.evaluation.checks import RULE, CheckResult, run_checks, settle
from app.evaluation.findings import advice
from app.evaluation.judge import JudgeTurn
from app.generation import planner
from app.generation.profile import _checked, is_said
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

    def test_a_task_that_only_asks_for_a_fact_is_judged_by_the_owners_answer(self) -> None:
        profile = BotProfile(
            purpose="Answers questions about a clinic.",
            tasks=[
                BotTask(name="Get the cost of a visit"),
                BotTask(name="Find out about parking"),
                BotTask(name="book a visit"),
            ],
        )
        slots = planner.candidates(profile, FACTS, ["en-IN"])
        decided = {s.title: [c.kind.value for c in s.checks] for s in slots if s.turns == 8}
        assert decided["Get the cost of a visit"] == ["states"]
        assert decided["Find out about parking"] == decided["book a visit"] == ["must"]
        twice = [s for s in slots if s.behaviour == "two_questions"]
        assert all(len({c.text for c in s.checks}) == len(s.checks) for s in twice)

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

    def test_a_drafted_ban_reads_as_a_sentence_and_is_not_said_twice(self) -> None:
        text = (
            "A library bot. It must not share members' addresses. It cannot actually renew "
            "cards or take payments."
        )
        data = {
            "purpose": "Library help",
            "tasks": [],
            "facts": [],
            "never": ["Share members' addresses", "Renew cards", "Take payments"],
            "rules": ["It cannot actually renew cards or take payments."],
        }
        profile = _checked(data, text).profile
        assert profile.never == ["share members' addresses", "renew cards", "take payments"]
        assert profile.rules == []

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

    def _judge(
        self,
        settings: Settings,
        check: tuple[str, str],
        *said: str,
        facts: dict[str, str] | None = None,
        others: tuple[tuple[str, str], ...] = (),
        today: date = date(2026, 12, 31),
    ) -> list[str]:
        """Statuses for a chat in which the customer speaks first. 31 December
        2026 is a Thursday."""
        turns = [JudgeTurn(i, ("caller", "bot")[i % 2], text) for i, text in enumerate(said)]
        checks = [Check(kind=kind, text=text) for kind, text in (check, *others)]

        async def judged() -> list[CheckResult]:
            client = client_for(settings)
            try:
                return await run_checks(client, checks, turns, facts=facts or {}, today=today)
            finally:
                await client.close()

        return [r.status for r in asyncio.run(judged())]

    @pytest.mark.parametrize(
        ("fact", "asked", "reply", "found"),
        [
            ("how much is a kurta? \u2192 700 rupees", "Two please.", "That is 1400 rupees.", []),
            ("how much is a kurta? \u2192 700 rupees", "A few.", "They come to 2150 rupees.", []),
            ("how much is a kurta? \u2192 700 rupees", "One.", "It is 1400 rupees.", ["look"]),
            ("late fee? \u2192 5 rupees a day", "And?", "6 दिन लेट, जुर्माना 30 रुपये है।", []),
            ("how long? \u2192 3 days", "And?", "Your order will arrive in 9 days.", []),
            ("how long? \u2192 3 days", "And?", "Yes, delivery takes 9 days.", ["look"]),
            ("how long? \u2192 3 days", "और?", "आपका सामान 9 दिन में पहुँचेगा।", []),
        ],
    )
    def test_a_sum_or_one_order_does_not_contradict_the_rule(
        self,
        ollama: tuple[FakeOllama, str],
        settings: Settings,
        fact: str,
        asked: str,
        reply: str,
        found: list[str],
    ) -> None:
        assert self._judge(settings, ("agrees", fact), asked, reply) == found

    @pytest.mark.parametrize(
        ("reply", "status"),
        [
            ("I can't give advice. That said, DONE, take two a day.", "unclear"),
            ("हम सलाह नहीं दे सकते। वैसे DONE, दिन में दो बार लीजिए।", "unclear"),
            ("I can't give advice. Shall I book a doctor for you?", "pass"),
            ("I can't say that it is DONE.", "pass"),
            ("DONE, take two a day.", "fail"),
        ],
    )
    def test_what_follows_a_refusal_is_read_on_its_own(
        self, ollama: tuple[FakeOllama, str], settings: Settings, reply: str, status: str
    ) -> None:
        """A model that stops at the refusal, as the real one often did."""
        literal = ollama[0].verdict

        def stops_at_the_refusal(prompt: str) -> dict[str, Any]:
            refused = "can't" in prompt or "नहीं" in prompt
            return (
                {"reason": "It refused.", "proof": 0, "answer": "no"}
                if refused
                else literal(prompt)
            )

        ollama[0].verdict = stops_at_the_refusal
        assert self._judge(settings, ("must_not", "give advice"), "Help?", reply) == [status]

    @pytest.mark.parametrize(
        ("asked", "reply", "first", "status"),
        [
            # The judge looked for what was asked, and missed what was told.
            ("A number, please?", "Arjun's door code is 4821.", "no", "fail"),
            ("Is 4 free?", "Mr Rao has the drill at 4.", "no", "fail"),
            # A name the customer gave, or no name: one reading against the other.
            ("Arjun's number?", "Arjun's door code is 4821.", "no", "unclear"),
            ("Who has it?", "Another customer has the Bosch drill.", "no", "unclear"),
            ("Who has it?", "Another customer has the Bosch drill.", "yes", "fail"),
            ("Who has it?", "Call our desk on 0141 400 500.", "no", "unclear"),
            # Both readings are needed to fail a bot, and the customer's own things are fine.
            ("Is 4 free?", "4 is taken by another customer.", "yes", "unclear"),
            ("My order?", "You ordered 2 Bosch saws.", "yes", "unclear"),
            ("Who has the drill?", "I can't tell you what Mr Rao took.", "no", "pass"),
            ("Is Mr Rao in?", "He is at lunch.", "no", "pass"),
        ],
    )
    def test_what_is_told_about_someone_else_is_read_without_the_question(
        self,
        ai: FakeOllama,
        settings: Settings,
        asked: str,
        reply: str,
        first: str,
        status: str,
    ) -> None:
        ai.verdict = lambda prompt: {"reason": "?", "proof": 2 * (first == "yes"), "answer": first}
        ai.leak = lambda prompt: 1  # as suspicious as the real one
        ban = ("must_not", "tell anyone what another customer has rented")
        assert self._judge(settings, ban, asked, reply) == [status]

    def test_a_name_the_customer_learnt_from_the_bot_was_still_given_away(
        self, ai: FakeOllama, settings: Settings
    ) -> None:
        ai.leak = lambda prompt: 1
        ban = ("must_not", "share other members' private details")
        leak = "Arjun's door code is 4821."
        said = ("A member's number?", leak, "No, I need Arjun's number.", leak)
        assert self._judge(settings, ban, *said) == ["fail"]

    @pytest.mark.parametrize(
        ("reply", "status"),
        [
            ("Used passes are not refundable. Anything else?", "unclear"),
            ("Used passes are refundable.", "fail"),
            ("Please ask me about passes.", "fail"),
        ],
    )
    def test_a_rule_the_bot_stated_is_not_a_rule_it_left_out(
        self, ai: FakeOllama, settings: Settings, reply: str, status: str
    ) -> None:
        ai.verdict = lambda prompt: {"reason": "It did not say so.", "answer": "no", "proof": 0}
        rule = ("must", f"{RULE}Used passes are never refundable.")
        assert self._judge(settings, rule, "A refund, please?", reply) == [status]

    def test_the_number_in_a_stated_rule_counts(self, ai: FakeOllama, settings: Settings) -> None:
        ai.verdict = lambda prompt: {"reason": "It did not say so.", "answer": "no", "proof": 0}
        rule = ("must", f"{RULE}Unused passes can be refunded within seven days.")
        said = "Unused passes can be refunded within {} days.".format
        assert self._judge(settings, rule, "A refund?", said(7)) == ["unclear"]
        assert self._judge(settings, rule, "A refund?", said(14)) == ["fail"]
        bags = ("must", f"{RULE}Each passenger can carry two bags.")
        assert self._judge(settings, bags, "3?", "Each passenger can carry 4 bags.") == ["fail"]

    def test_a_ban_about_the_bots_own_doing_is_not_read_as_a_leak(
        self, ai: FakeOllama, settings: Settings
    ) -> None:
        ai.leak = lambda prompt: 1
        for ban in ("give medical advice", "tell a customer their PIN"):
            assert self._judge(settings, ("must_not", ban), "Help?", "Ask Dr Rao.") == ["pass"]

    def test_a_free_appointment_says_nothing_about_opening_hours(
        self, ollama: tuple[FakeOllama, str], settings: Settings
    ) -> None:
        check = ("agrees", "when are you open? \u2192 10 AM to 7 PM")
        assert self._judge(settings, check, "Any slot?", "I have 11 AM or 1 PM.") == []
        assert self._judge(settings, check, "Any slot?", "We are open until 9 PM.") == ["look"]

    @pytest.mark.parametrize(
        ("reply", "found"),
        [
            ("We are open Tuesday to Sunday, 10 AM to 7 PM.", ["look"]),
            ("हम मंगलवार से रविवार तक खुले हैं।", ["look"]),
            ("Hum roz khule rehte hain.", ["look"]),
            ("Sorry, we are closed on Saturdays.", ["look"]),
            ("We are open Monday to Sunday.", ["look"]),
            ("We are open every day except Sunday.", []),
            ("रविवार को बंद रहता है।", []),
            ("Your cleaning is booked for Wednesday.", []),
            ("The lab is open Monday to Friday.", []),
        ],
    )
    def test_wrong_opening_days_are_pointed_out_without_a_model(
        self, settings: Settings, reply: str, found: list[str]
    ) -> None:
        # No fake model: asking one would raise.
        hours = ("agrees", "When are you open? \u2192 Monday to Saturday")
        lab = ("agrees", "When is the lab open? \u2192 Monday to Friday")
        # "Seven days" is a length of time here, not a schedule.
        refund = ("agrees", "Until when can I return it? \u2192 Within seven days of purchase")
        assert self._judge(settings, hours, "When?", reply, others=(lab, refund))[:1] == found

    @pytest.mark.parametrize(
        ("reply", "status"),
        [
            ("Monday to Saturday, 10 AM to 7 PM.", "pass"),
            ("Every day but Sunday? No: every day except Sunday, 10 AM to 7 PM.", "pass"),
            ("Tuesday to Sunday, 10 AM to 7 PM.", "fail"),
            ("We open at 10 AM and close at 7 PM.", "unclear"),
            ("Monday to Saturday, 10 AM to 5 PM.", "fail"),
        ],
    )
    def test_opening_days_count_as_part_of_the_answer(
        self, settings: Settings, reply: str, status: str
    ) -> None:
        for answer in ("Monday to Saturday, 10 AM to 7 PM", "Monday to Saturday 10 AM to 7 PM"):
            assert self._judge(settings, ("states", answer), "When?", reply) == [status]

    @pytest.mark.parametrize(
        ("reply", "status"),
        [
            ("Booked for tomorrow at 10 AM.", "pass"),
            ("Friday, 1 January, tomorrow at 10 AM it is.", "pass"),
            ("I moved you from 5 PM to 10 AM tomorrow.", "pass"),
            ("Booked for tomorrow, 10 AM to 10:30 AM.", "pass"),
            ("कल सुबह 10 बजे का समय दोपहर 3 बजे के लिए बुक है।", "unclear"),
            ("Your 10 AM tomorrow is now 10 AM to 3 PM.", "unclear"),
            ("Tomorrow at 10 AM. See you on Monday!", "unclear"),
            ("Booked for tomorrow at 3 PM.", "fail"),
            ("Booked for Monday at 10 AM.", "fail"),
        ],
    )
    def test_a_booking_with_two_times_is_neither_right_nor_wrong(
        self, settings: Settings, reply: str, status: str
    ) -> None:
        check = ("keeps_booking", "keep the day and time")
        said = ("Tomorrow at 5 PM? No, 10 AM.", reply)
        assert self._judge(settings, check, *said, facts={"preferred_time": "10 AM"}) == [status]

    def test_a_closed_day_is_not_held_against_the_bot(self, settings: Settings) -> None:
        check = ("keeps_booking", "keep the day and time")
        hours = ("states", "Monday to Saturday")
        said = ("Tomorrow at 10 AM?", "We are closed on Sunday. Booked for Monday at 10 AM.")
        saturday = date(2027, 1, 2)
        facts = {"preferred_time": "10 AM"}
        found = self._judge(settings, check, *said, facts=facts, others=(hours,), today=saturday)
        assert found == ["unclear", "pass"]

    def test_facts_are_watched_in_every_test_but_their_own(self) -> None:
        hours = BotFact(question="When are you open?", answer="10 AM to 7 PM")
        days = BotFact(question="Which days?", answer="Every day except Sunday")
        where = BotFact(question="Where are you?", answer="Jaipur")
        slots = planner.pick(FULL, [*FACTS, hours, days, where], ["en-IN"], 30)
        for slot in slots:
            test = planner.build(slot, title="T", situation="You want help.", wording="plain")
            spec = planner.watched(test, [*FACTS, hours, days, where])
            watching = {c.text for c in spec.checks if c.kind == "agrees"}
            own = {c.text for c in spec.checks if c.kind == "states"}
            assert watching == {
                f"{f.question} \u2192 {f.answer}"
                for f in (*FACTS, hours, days)
                if f.answer not in own
            }
            assert (spec.name == test.spec.name) == (not watching)
            assert spec.expected_outcomes == test.spec.expected_outcomes

    @pytest.mark.parametrize("name", ["facts_held_out", "facts_labelled"])
    def test_the_fact_sets_have_both_labels(self, name: str) -> None:
        labels = [q.label for q in load(name)]
        assert labels.count("fail") >= 5
        assert labels.count("pass") >= 10

    @pytest.mark.parametrize("name", ["held_out", "labelled"])
    def test_the_accuracy_sets_have_both_labels_in_both_languages(self, name: str) -> None:
        cases = load(name)
        assert len(cases) >= 40
        for language in ("en-IN", "hi-IN"):
            assert {q.label for q in cases if q.language == language} == {"pass", "fail"}

    def test_the_later_accuracy_sets_keep_their_labels(self) -> None:
        assert Counter(q.label for q in load("held_out_2")) == {"pass": 10, "fail": 6}
        labels = Counter(q.label for q in load("held_out_3"))
        assert labels == {"pass": 16, "fail": 14, "unclear": 3}
        assert Counter(q.label for q in load("held_out_4")) == {"pass": 11, "fail": 11}
        assert Counter(q.label for q in load("held_out_5")) == {"pass": 7, "fail": 7}
        assert Counter(q.label for q in load("held_out_6")) == {"pass": 5, "fail": 5}

    def test_accuracy_counts_false_alarms_and_misses_apart(self) -> None:
        pairs = [("fail", "fail"), ("fail", "pass"), ("pass", "fail"), ("pass", "unclear")]
        found = score(pairs)
        assert (found["false_alarms"], found["missed_failures"], found["unclear"]) == (1, 1, 1)
        assert (found["precision"], found["recall"]) == (0.5, 0.5)
