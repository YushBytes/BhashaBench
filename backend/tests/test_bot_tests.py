"""Automatic bot tests ("Test my bot"): the pack, the runner, the findings.

The end-to-end tests drive the real routes, runner, engine and evaluator
against the reference bot on a loopback socket, answering from
`reference_bot/practice.json` - a bot with one real flaw per pack: it does not
understand a caller who never says "appointment", and it turns away a complaint
that comes without an order number.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, Header
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.api.v1.test_runs import _adapter_spec, get_background_executor, get_engine_factory
from app.caller.analysis import has_topic
from app.core.config import Settings
from app.evaluation.findings import CaseResult, CaseStatus, changes, findings, typical_and_slowest
from app.models import BotTest, BotTestStatus, Project
from app.models import RunEvaluation as EvaluationModel
from app.models import TestRun as RunModel
from app.models.test_run import RunStatus
from app.pipeline.bot_test_runner import bot_test_runner
from app.pipeline.concurrency import get_run_slots
from app.pipeline.errors import RunCapacityExhaustedError
from app.repositories import bot_tests as repo
from app.repositories import pipeline_runs
from app.services import booking_check
from app.services.test_packs import packs
from app.utils.timing import today_in_india
from reference_bot.app import BotConfig, create_app
from reference_bot.responder import Rule, Script, load_path
from tests.auth_helpers import make_user
from tests.conftest import default_tenant
from tests.socket_server import serve, unused_port
from tests.test_background_runs import _Borrowed

API = "/api/v1"
TOKEN = "appointment-reference-bot-token-01"
SCRIPT = Path(__file__).parents[1] / "reference_bot" / "practice.json"


@pytest.fixture
def settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"bot_http_allow_loopback": True})


@pytest.fixture(scope="module")
def bot_url() -> Iterator[str]:
    with serve(create_app(BotConfig(token=TOKEN, script=load_path(str(SCRIPT))))) as url:
        yield url


class _Executor:
    """The production executor, bound to the test's rolled-back session."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self.settings = settings
        self.session_factory = lambda: _Borrowed(session)
        self.executed: list[uuid.UUID] = []
        self.error: Exception | None = None

    async def execute(self, run_id: uuid.UUID) -> None:
        if self.error is not None:
            error, self.error = self.error, None
            raise error
        self.executed.append(run_id)
        run = pipeline_runs.get_run(self._session, run_id)
        assert run is not None
        built = get_engine_factory(self.settings, self._session)(
            _adapter_spec(pipeline_runs.pipeline_metadata_of(run))
        )
        await next(built).run_to_completion(run_id)
        self._session.commit()


@pytest.fixture
def executor(
    test_app: FastAPI, api_client: TestClient, db_session: Session, settings: Settings
) -> _Executor:
    made = _Executor(db_session, settings)
    test_app.dependency_overrides[get_background_executor] = lambda: made
    return made


@pytest.fixture
def project(api_client: TestClient, db_session: Session) -> Project:
    return default_tenant(db_session)[2]


def _connect(client: TestClient, project: Project, url: str, **body: Any) -> str:
    response = client.post(
        f"{API}/projects/{project.id}/bot-integrations",
        json={"name": "Clinic bot", "protocol": "http", "url": url, "token": TOKEN, **body},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _start(client: TestClient, bot: str, *languages: str) -> Any:
    return client.post(
        f"{API}/bot-integrations/{bot}/tests", json={"languages": list(languages or ["en-IN"])}
    )


def _finish(client: TestClient, test_id: str) -> dict[str, Any]:
    client.portal.call(bot_test_runner().drain)  # type: ignore[attr-defined]
    return client.get(f"{API}/bot-tests/{test_id}").json()


class TestThePack:
    @pytest.mark.parametrize("key", list(packs()))
    def test_every_case_exists_in_every_language_with_the_same_facts(self, key: str) -> None:
        pack = packs()[key]
        assert set(pack.specs) == {(c.key, lang) for c in pack.cases for lang in pack.languages}
        for case in pack.cases:
            facts = [set(pack.specs[case.key, lang].known_facts) for lang in pack.languages]
            assert facts[0] == facts[1], case.key
            # A fact no question can name would be blurted out at the wrong time.
            assert all(has_topic(f) for f in facts[0])

    def test_the_catalogue_names_what_each_conversation_checks(
        self, api_client: TestClient
    ) -> None:
        listed = api_client.get(f"{API}/test-packs").json()
        assert [p["key"] for p in listed] == ["appointment", "callback", "complaint", "table"]
        for pack in listed:
            assert pack["languages"] == ["en-IN", "hi-IN"]
            assert len(pack["cases"]) == 5
            assert all(c["question"].endswith("?") for c in pack["cases"])


class TestTestMyBot:
    def test_one_request_runs_every_conversation_and_reports_the_real_flaw(
        self, api_client: TestClient, executor: _Executor, project: Project, bot_url: str
    ) -> None:
        bot = _connect(api_client, project, bot_url)
        started = _start(api_client, bot, "hi-IN", "en-IN")
        assert started.status_code == 202, started.text
        assert started.json()["status"] == "running"
        assert started.json()["total"] == 10

        done = _finish(api_client, started.json()["id"])
        assert done["status"] == "completed"
        assert (done["passed"], done["failed"], done["unjudged"]) == (8, 2, 0)
        failed = [c for c in done["cases"] if c["status"] == "failed"]
        assert {c["case"] for c in failed} == {"vague"}
        assert {c["language"] for c in failed} == {"en-IN", "hi-IN"}

        (problem,) = [f for f in done["findings"] if f["severity"] == "problem"]
        assert problem["kind"] == "no_progress"
        assert problem["title"] == failed[0]["reason"] == "Did not understand the caller"
        assert set(problem["run_ids"]) == {c["run_id"] for c in failed}
        assert done["reply_time"]["replies"] > 20
        assert done["changes"] is None
        assert any("Hindi" in line for line in done["not_checked"])

        turns = api_client.get(f"{API}/test-runs/{failed[0]['run_id']}/turns").json()["turns"]
        assert "please repeat" in turns[1]["text"]

    def test_the_complaint_pack_finds_a_different_flaw_in_the_same_bot(
        self, api_client: TestClient, executor: _Executor, project: Project, bot_url: str
    ) -> None:
        bot = _connect(api_client, project, bot_url)
        started = api_client.post(
            f"{API}/bot-integrations/{bot}/tests",
            json={"pack": "complaint", "languages": ["en-IN", "hi-IN"]},
        )
        assert started.status_code == 202, started.text
        done = _finish(api_client, started.json()["id"])
        assert (done["passed"], done["failed"], done["unjudged"]) == (8, 2, 0)
        failed = [c for c in done["cases"] if c["status"] == "failed"]
        assert [(c["case"], c["reason"]) for c in failed] == [
            ("missing_detail", "Turned the caller away")
        ] * 2
        # The complaint number it hands out is not a misquoted phone number.
        assert [f["kind"] for f in done["findings"]] == ["bot_refused"]

    @pytest.mark.parametrize(("pack", "flaw"), [("table", "mixed_language"), ("callback", "vague")])
    def test_the_booking_and_enquiry_packs_find_their_own_flaw(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        bot_url: str,
        pack: str,
        flaw: str,
    ) -> None:
        bot = _connect(api_client, project, bot_url)
        started = api_client.post(
            f"{API}/bot-integrations/{bot}/tests",
            json={"pack": pack, "languages": ["en-IN", "hi-IN"]},
        )
        done = _finish(api_client, started.json()["id"])
        failed = [(c["case"], c["reason"]) for c in done["cases"] if c["status"] == "failed"]
        assert failed == [(flaw, "Did not understand the caller")] * 2, done["cases"]
        assert (done["passed"], done["unjudged"]) == (8, 0)
        assert [f["kind"] for f in done["findings"]] == ["no_progress"]

    @pytest.mark.parametrize(
        ("rules", "passed", "kind", "title"),
        [
            ((), 0, "wrong_day", "Booked the wrong day"),
            (
                (
                    Rule("Yes, that is right.", contains_any=("is that correct",)),
                    Rule("Sorry. It is booked for tomorrow. That is confirmed.",
                         contains_any=("that is not right",)),
                ),
                5, "wrong_day_corrected", "Booked the wrong day at first",
            ),
        ],
        ids=["keeps it", "fixes it when told"],
    )  # fmt: skip
    def test_a_bot_that_books_the_wrong_day_is_caught(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        rules: tuple[Rule, ...],
        passed: int,
        kind: str,
        title: str,
    ) -> None:
        # Not a weekday: Monday is the right answer on a Sunday.
        wrong = Rule("Your appointment is booked for the day after tomorrow.")
        script = Script(rules=(*rules, wrong), greeting=None)
        with serve(create_app(BotConfig(token=TOKEN, script=script))) as url:
            started = _start(api_client, _connect(api_client, project, url))
            done = _finish(api_client, started.json()["id"])
        assert (done["passed"], done["failed"]) == (passed, 5 - passed)
        (finding,) = done["findings"]
        assert (finding["kind"], finding["title"]) == (kind, title)
        assert len(finding["run_ids"]) == 5
        assert {c["reason"] for c in done["cases"]} == {None if passed else title}

    def test_a_bot_that_books_the_wrong_time_is_caught(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        script = Script(rules=(Rule("Your appointment is booked for tomorrow at 3 PM."),))
        with serve(create_app(BotConfig(token=TOKEN, script=script))) as url:
            started = _start(api_client, _connect(api_client, project, url), "en-IN", "hi-IN")
            done = _finish(api_client, started.json()["id"])
        assert done["failed"] == 10
        assert [f["title"] for f in done["findings"]] == ["Booked the wrong time"]

    def test_the_owners_facts_are_asked_and_scored(
        self, api_client: TestClient, executor: _Executor, project: Project
    ) -> None:
        facts = [
            {"question": "What does a visit cost?", "answer": "500"},
            {"question": "When are you open?", "answer": "9 AM to 6 PM"},
            {"question": "क्या रविवार को क्लिनिक खुला है?", "answer": "बंद"},
        ]
        script = Script(
            rules=(
                Rule("A visit costs ₹1500.", contains_any=("cost",)),
                Rule("From 9:00 to 6 PM. Shall I book you in?", contains_any=("open",)),
                Rule("रविवार को क्लिनिक बंद रहता है।", contains_any=("रविवार",)),
                Rule("Your appointment is booked."),
            ),
            greeting=None,
        )
        with serve(create_app(BotConfig(token=TOKEN, script=script))) as url:
            bot = _connect(api_client, project, url, facts=facts)
            done = _finish(api_client, _start(api_client, bot).json()["id"])
        assert (done["total"], done["passed"], done["failed"]) == (8, 7, 1)
        cost, hours, sunday = done["cases"][-3:]
        assert (cost["title"], cost["question"]) == ("What does a visit cost?", "Right answer: 500")
        assert cost["reason"] == "Did not give the right answer"
        assert (hours["status"], hours["language"]) == ("passed", "en-IN")
        assert (sunday["status"], sunday["language"]) == ("passed", "hi-IN")
        assert [f["kind"] for f in done["findings"]] == ["wrong_answer"]
        turns = api_client.get(f"{API}/test-runs/{cost['run_id']}/turns").json()["turns"]
        assert turns[0]["text"] == "What does a visit cost?"

    @pytest.mark.parametrize(
        ("time", "adds", "title"),
        [
            ("10:00", True, None),
            ("15:00", True, "Saved the booking for the wrong time"),
            ("10:00", False, "Said it was booked, but it was not"),
        ],
        ids=["saved", "saved for 3 PM", "never saved"],
    )
    def test_the_owners_booking_list_decides(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
        db_session: Session,
        time: str,
        adds: bool,
        title: str | None,
    ) -> None:
        monkeypatch.setattr(booking_check, "RETRY_AFTER_SECONDS", (0.0, 0.0))
        app = create_app(BotConfig(token=TOKEN, script=load_path(str(SCRIPT))))
        day = f"{today_in_india() + timedelta(days=1)}"
        rows: list[dict[str, str]] = [
            {"id": "0", "name": "राहुल शर्मा", "date": day, "time": "10:00"}
        ]

        @app.get("/bookings")
        def bookings(authorization: str = Header()) -> dict[str, Any]:
            assert authorization == "Bearer list-key"
            if adds:  # each read finds one more, as if the bot had just saved it
                rows.append({**rows[0], "id": str(len(rows)), "time": time})
            return {"bookings": rows}

        with serve(app) as url:
            bot = _connect(
                api_client, project, url, bookings_url=f"{url}/bookings", bookings_token="list-key"
            )
            done = _finish(api_client, _start(api_client, bot).json()["id"])
        # "vague" fails for its own reason, before anything is announced.
        assert (done["passed"], done["failed"]) == ((0, 5) if title else (4, 1))
        assert [f["title"] for f in done["findings"] if f["kind"] != "no_progress"] == (
            [title] if title else []
        )
        assert not any("really did it" in line for line in done["not_checked"])
        if title is None:  # stopped before it was scored: our gap, not a wrong answer
            db_session.query(EvaluationModel).delete()
            db_session.flush()
            unscored = api_client.get(f"{API}/bot-tests/{done['id']}").json()
            assert "Gave a wrong answer" not in str(unscored["findings"])
        checks = [r.run_metadata["booking_check"] for r in db_session.query(RunModel)]
        assert "राहुल" not in json.dumps(checks, ensure_ascii=False)

    def test_an_unreadable_booking_list(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr(booking_check, "RETRY_AFTER_SECONDS", (0.0,))
        app = create_app(BotConfig(token=TOKEN, script=load_path(str(SCRIPT))))
        reads: list[int] = []

        @app.get("/bookings")
        def bookings() -> Any:
            reads.append(1)
            return [] if len(reads) == 1 else JSONResponse({}, 500)

        with serve(app) as url:
            nothing = _connect(api_client, project, url, bookings_url=f"{url}/nothing-here")
            refused = _start(api_client, nothing)
            assert refused.status_code == 409
            assert "booking list could not be read" in refused.json()["error"]["message"]
            bot = _connect(api_client, project, url, name="B", bookings_url=f"{url}/bookings")
            done = _finish(api_client, _start(api_client, bot).json()["id"])
        # Read once at the start, then lost: our gap, never the bot's failure.
        assert (done["passed"], done["failed"], done["unjudged"]) == (0, 1, 4)
        assert "Your booking list could not be read" in [f["title"] for f in done["findings"]]

    def test_facts_are_kept_replaced_and_validated(
        self, api_client: TestClient, project: Project, bot_url: str
    ) -> None:
        one = {"question": "What does a visit cost?", "answer": "500"}
        path = f"{API}/bot-integrations/{_connect(api_client, project, bot_url, facts=[one])}"
        assert api_client.patch(path, json={"name": "Renamed"}).json()["facts"] == [one]
        assert api_client.patch(path, json={"facts": []}).json()["facts"] == []
        for wrong in ([one, one], [{**one, "answer": "?!"}], [{**one, "question": ""}], [one] * 6):
            assert api_client.patch(path, json={"facts": wrong}).status_code == 422, wrong

    def test_testing_again_reports_what_changed(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        bot_url: str,
        db_session: Session,
    ) -> None:
        bot = _connect(api_client, project, bot_url)
        first = _finish(api_client, _start(api_client, bot).json()["id"])
        # The same bot, except that last time "simple" failed and "vague" passed.
        from app.models import RunEvaluation, Verdict

        flip = {"simple": Verdict.FAIL, "vague": Verdict.PASS}
        for case in first["cases"]:
            if case["case"] in flip:
                row = (
                    db_session.query(RunEvaluation)
                    .filter_by(test_run_id=uuid.UUID(case["run_id"]))
                    .one()
                )
                row.verdict = flip[case["case"]]
        # One rolled-back transaction shares one now(); order them by hand.
        earlier = db_session.get(BotTest, uuid.UUID(first["id"]))
        assert earlier is not None and earlier.finished_at is not None
        earlier.created_at = earlier.finished_at.replace(year=2025)
        db_session.flush()

        second = _finish(api_client, _start(api_client, bot).json()["id"])
        names = {c["run_id"]: c["case"] for c in second["cases"]}
        assert second["changes"]["previous_test_id"] == first["id"]
        assert [names[r] for r in second["changes"]["fixed"]] == ["simple"]
        assert [names[r] for r in second["changes"]["broken"]] == ["vague"]

        path = f"{API}/projects/{project.id}/bot-tests"
        assert [t["id"] for t in api_client.get(path).json()] == [second["id"], first["id"]]
        assert [t["id"] for t in api_client.get(path, params={"latest": True}).json()] == [
            second["id"]
        ]

    def test_one_account_runs_one_test_at_a_time(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        bot_url: str,
        db_session: Session,
        settings: Settings,
    ) -> None:
        first = _connect(api_client, project, bot_url)
        second = _connect(api_client, project, bot_url, name="Second bot")
        running = BotTest(
            project_id=project.id,
            integration_id=uuid.UUID(first),
            bot_name="Clinic bot",
            pack_key="appointment",
            pack_version=1,
            languages=["en-IN"],
            status=BotTestStatus.RUNNING,
            created_by=default_tenant(db_session)[0].id,
        )
        db_session.add(running)
        db_session.flush()
        refused = _start(api_client, second)
        assert refused.status_code == 409
        assert "'Clinic bot' is still running" in refused.json()["error"]["message"]

        colleague, _ = make_user(
            db_session, settings, api_client, workspace=default_tenant(db_session)[1]
        )
        running.created_by = colleague.user.id
        db_session.flush()
        assert _start(api_client, second).status_code == 202

    @pytest.mark.parametrize(
        ("change", "words"),
        [({"token": "a-wrong-token-0123456789"}, "API key"), ({"url": None}, "nothing answered")],
    )
    def test_a_bot_that_cannot_be_reached_is_one_message_and_no_test(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        bot_url: str,
        change: dict[str, Any],
        words: str,
    ) -> None:
        body = {"url": bot_url, **change}
        url = body.pop("url") or f"http://127.0.0.1:{unused_port()}"
        bot = _connect(api_client, project, url, **body)
        refused = _start(api_client, bot)
        assert refused.status_code == 409, refused.text
        assert words in refused.json()["error"]["message"]
        assert api_client.get(f"{API}/projects/{project.id}/bot-tests").json() == []
        assert api_client.get(f"{API}/bot-integrations/{bot}").json()["check_status"] == "failed"

    def test_a_voice_bot_and_an_unknown_language_are_refused_plainly(
        self, api_client: TestClient, executor: _Executor, project: Project, bot_url: str
    ) -> None:
        voice = _connect(api_client, project, "ws://127.0.0.1:9", protocol="ws_voice", name="v")
        assert "text bots only" in _start(api_client, voice).json()["error"]["message"]
        bot = _connect(api_client, project, bot_url)
        assert _start(api_client, bot, "ta-IN").status_code == 422
        assert (
            api_client.post(
                f"{API}/bot-integrations/{bot}/tests",
                json={"pack": "nope", "languages": ["en-IN"]},
            ).status_code
            == 404
        )


class TestTheRunner:
    @pytest.fixture
    def waiting(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        bot_url: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> dict[str, Any]:
        """A created test that no process has started."""
        monkeypatch.setattr(bot_test_runner(), "submit", lambda *_: None)
        started = _start(api_client, _connect(api_client, project, bot_url))
        assert started.status_code == 202, started.text
        monkeypatch.undo()
        return started.json()

    def _resume(self, client: TestClient, executor: _Executor) -> None:
        client.portal.call(bot_test_runner().resume, executor)  # type: ignore[attr-defined]

    def test_a_restart_carries_on_and_never_blames_the_bot_for_the_interruption(
        self,
        api_client: TestClient,
        executor: _Executor,
        waiting: dict[str, Any],
        db_session: Session,
    ) -> None:
        interrupted = db_session.get(RunModel, uuid.UUID(waiting["cases"][0]["run_id"]))
        assert interrupted is not None
        interrupted.status = RunStatus.RUNNING
        db_session.flush()
        self._resume(api_client, executor)
        done = _finish(api_client, waiting["id"])
        assert done["status"] == "completed"
        assert done["cases"][0]["status"] == "unjudged"
        assert (done["passed"], done["failed"], done["unjudged"]) == (3, 1, 1)
        assert interrupted.id not in executor.executed

    def test_a_full_server_makes_it_wait_not_fail(
        self,
        api_client: TestClient,
        executor: _Executor,
        waiting: dict[str, Any],
        settings: Settings,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setattr("app.pipeline.bot_test_runner.SLOT_WAIT_SECONDS", 0.0)
        executor.error = RunCapacityExhaustedError("every slot is taken")
        self._resume(api_client, executor)
        done = _finish(api_client, waiting["id"])
        assert done["unjudged"] == 0 and done["passed"] == 4
        assert get_run_slots(settings) is not None

    def test_a_crash_costs_one_conversation_not_the_test(
        self, api_client: TestClient, executor: _Executor, waiting: dict[str, Any]
    ) -> None:
        executor.error = RuntimeError("boom")
        self._resume(api_client, executor)
        done = _finish(api_client, waiting["id"])
        assert done["status"] == "completed"
        assert (done["passed"], done["failed"], done["unjudged"]) == (3, 1, 1)

    def test_stopping_keeps_the_bot_and_ends_every_conversation(
        self, api_client: TestClient, executor: _Executor, waiting: dict[str, Any]
    ) -> None:
        bot = f"{API}/bot-integrations/{waiting['integration_id']}"
        assert api_client.post(f"{bot}/tests", json={"languages": ["en-IN"]}).status_code == 409
        assert api_client.delete(bot).status_code == 409
        assert api_client.patch(bot, json={"token": "another-token-0123456789"}).status_code == 409

        stopped = api_client.post(f"{API}/bot-tests/{waiting['id']}/cancel")
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["status"] == "cancelled"
        assert stopped.json()["unjudged"] == 5
        assert api_client.post(f"{API}/bot-tests/{waiting['id']}/cancel").status_code == 409
        self._resume(api_client, executor)
        assert _finish(api_client, waiting["id"])["status"] == "cancelled"
        assert executor.executed == []

        assert api_client.delete(bot).status_code == 204
        kept = api_client.get(f"{API}/bot-tests/{waiting['id']}").json()
        assert kept["integration_id"] is None and kept["bot_name"] == "Clinic bot"

    def test_only_unfinished_tests_are_resumed(
        self, db_session: Session, waiting: dict[str, Any]
    ) -> None:
        assert repo.unfinished_ids(db_session) == [uuid.UUID(waiting["id"])]
        test = db_session.get(BotTest, uuid.UUID(waiting["id"]))
        assert test is not None and test.status is BotTestStatus.RUNNING


def _case(status: CaseStatus, outcome: str | None = None, **more: Any) -> CaseResult:
    return CaseResult(
        run_id=uuid.uuid4(),
        title="t",
        question="q",
        status=status,
        outcome=outcome,
        **{"case": "simple", "language": "en-IN", **more},
    )


class TestFindings:
    def test_problems_come_first_and_the_most_common_leads(self) -> None:
        cases = [
            _case(CaseStatus.UNJUDGED, "abandoned"),
            _case(CaseStatus.PASSED, "goal_achieved", latencies_ms=(100.0, 3000.1)),
            _case(CaseStatus.FAILED, "bot_refused"),
            _case(CaseStatus.FAILED, "no_progress"),
            _case(CaseStatus.FAILED, "no_progress"),
        ]
        assert [(f.severity, f.kind, len(f.run_ids)) for f in findings(cases)] == [
            ("problem", "no_progress", 2),
            ("problem", "bot_refused", 1),
            ("warning", "slow_reply", 1),
            ("unjudged", "abandoned", 1),
        ]

    def test_an_unjudged_conversation_is_never_evidence_about_the_bot(self) -> None:
        broken = _case(
            CaseStatus.UNJUDGED, "provider_error", empty_replies=2, latencies_ms=(9000.0,)
        )
        assert [f.severity for f in findings([broken])] == ["unjudged"]

    def test_caller_signals_become_warnings(self) -> None:
        case = _case(
            CaseStatus.PASSED,
            "goal_achieved",
            empty_replies=1,
            caller_rules=frozenset({"bot.wrong_fact", "bot.misheard", "bot.asked_again"}),
        )
        assert {f.kind for f in findings([case])} == {
            "wrong_detail", "empty_reply", "asked_to_repeat", "asked_again",
        }  # fmt: skip

    def test_a_clean_test_finds_nothing(self) -> None:
        assert findings([_case(CaseStatus.PASSED, "goal_achieved", latencies_ms=(3000.0,))]) == []

    def test_reply_times(self) -> None:
        assert typical_and_slowest([_case(CaseStatus.PASSED)]) is None
        cases = [_case(CaseStatus.PASSED, latencies_ms=(1.0, 9.0)), _case(CaseStatus.FAILED,
                 latencies_ms=(2.0, 3.0))]  # fmt: skip
        assert typical_and_slowest(cases) == (2.0, 9.0, 4)

    def test_a_change_needs_a_result_both_times(self) -> None:
        now = [_case(CaseStatus.PASSED), _case(CaseStatus.PASSED, language="hi-IN")]
        before = [_case(CaseStatus.UNJUDGED), _case(CaseStatus.FAILED, language="hi-IN")]
        fixed, broken = changes(now, before)
        assert (fixed, broken) == ([now[1]], [])
