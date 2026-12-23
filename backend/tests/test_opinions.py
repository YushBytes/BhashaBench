"""AI opinions: the local-only Ollama client, and the request, wait and read flow.

No model runs here. The client is driven through a mock transport, and the
flow by the scripted client over a real finished conversation.
"""

# The bot-test fixtures are shared, and pytest finds them by name.
# ruff: noqa: F811

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.api.v1.evaluation import get_opinion_worker
from app.caller.llm.clients.ollama import OllamaClient, problem_with
from app.caller.llm.errors import (
    LlmBadRequestError,
    LlmError,
    LlmInvalidResponseError,
    LlmTimeoutError,
    LlmUnavailableError,
)
from app.caller.llm.fake import Fail, Reply, ScriptedLlmClient
from app.caller.llm.models import LlmMessage, LlmRequest, LlmRole
from app.core.config import Settings
from app.evaluation.judge import CONVERSATION_RUBRIC
from app.models import Project
from app.models import TestRun as RunModel
from app.services import opinion_service
from tests.test_background_runs import _Borrowed
from tests.test_bot_tests import (  # noqa: F401
    API,
    _connect,
    _Executor,
    _finish,
    _start,
    bot_url,
    executor,
    project,
)

LOCAL = "http://localhost:11434"
REQUEST = LlmRequest(
    messages=(LlmMessage(LlmRole.USER, "hello"),),
    max_output_tokens=50,
    temperature=0.0,
    seed=7,
    response_schema={"type": "object"},
)


def _complete(handler: Callable[[httpx2.Request], httpx2.Response]) -> Any:
    async def go() -> Any:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            client = OllamaClient(base_url=LOCAL, model="m:4b", timeout_seconds=5, client=http)
            return await client.complete(REQUEST)

    return asyncio.run(go())


class TestTheClient:
    @pytest.mark.parametrize(
        ("url", "model"),
        [
            ("https://ollama.com", "m"),
            ("http://192.168.1.4:11434", "m"),
            ("http://localhost.evil.test:11434", "m"),
            ("http://user:pw@localhost:11434", "m"),
            ("http://localhost:11434/elsewhere", "m"),
            (LOCAL, "gemma4:cloud"),
            (LOCAL, "gpt-oss:120b-cloud"),
            (LOCAL, ""),
        ],
    )
    def test_nothing_that_could_leave_this_machine_is_accepted(self, url: str, model: str) -> None:
        assert problem_with(url, model)
        with pytest.raises(ValueError):
            OllamaClient(base_url=url, model=model, timeout_seconds=1)
        with pytest.raises(ValidationError, match="OPINION_"):
            Settings(_env_file=None, opinion_ollama_url=url, opinion_model=model)

    def test_it_is_off_unless_an_address_is_given(self) -> None:
        assert Settings(_env_file=None).opinion_ollama_url == ""
        assert problem_with("http://host.docker.internal:11434", "qwen3.5:4b") is None

    def test_it_sends_the_documented_request_and_reads_the_reply(self) -> None:
        sent: list[httpx2.Request] = []

        def handler(request: httpx2.Request) -> httpx2.Response:
            sent.append(request)
            return httpx2.Response(
                200,
                json={
                    "model": "m:4b",
                    "message": {"role": "assistant", "content": "{}"},
                    "done_reason": "stop",
                    "prompt_eval_count": 12,
                    "eval_count": 3,
                },
            )

        reply = _complete(handler)
        body = json.loads(sent[0].content)
        assert str(sent[0].url) == f"{LOCAL}/api/chat"
        assert body["stream"] is False and body["think"] is False
        assert body["format"] == {"type": "object"}
        assert body["options"] == {
            "num_predict": 50,
            "num_ctx": 4096,
            "temperature": 0.0,
            "seed": 7,
        }
        assert (reply.text, reply.usage.input_tokens, reply.usage.output_tokens) == ("{}", 12, 3)
        assert reply.cost is None

    @pytest.mark.parametrize(
        ("answer", "error"),
        [
            (httpx2.Response(404, json={"error": "model 'm:4b' not found"}), LlmBadRequestError),
            (httpx2.Response(500, text="oops"), LlmBadRequestError),
            (httpx2.Response(200, json={"message": {"content": " "}}), LlmInvalidResponseError),
            (httpx2.Response(200, text="not json"), LlmInvalidResponseError),
            (httpx2.ConnectError("refused"), LlmUnavailableError),
            (httpx2.ReadTimeout("slow"), LlmTimeoutError),
        ],
    )
    def test_every_failure_is_a_normal_one(self, answer: Any, error: type[LlmError]) -> None:
        def handler(_: httpx2.Request) -> httpx2.Response:
            if isinstance(answer, Exception):
                raise answer
            return answer

        with pytest.raises(error):
            _complete(handler)


def _reply(**scores: str) -> Reply:
    return Reply(
        json.dumps(
            {
                "judgements": [
                    {
                        "criterion_id": c.id,
                        "score": scores.get(c.id, "pass"),
                        "evidence_turns": [1],
                        "explanation": f"about {c.id}",
                    }
                    for c in CONVERSATION_RUBRIC.criteria
                ]
            }
        )
    )


class TestAskingForAnOpinion:
    @pytest.fixture
    def settings(self, settings: Settings) -> Settings:
        return settings.model_copy(
            update={"bot_http_allow_loopback": True, "opinion_ollama_url": LOCAL}
        )

    @pytest.fixture
    def run_id(
        self,
        api_client: TestClient,
        executor: _Executor,
        project: Project,
        bot_url: str,
    ) -> str:
        bot = _connect(api_client, project, bot_url)
        done = _finish(api_client, _start(api_client, bot).json()["id"])
        return done["cases"][0]["run_id"]

    @pytest.fixture
    def script(self, test_app: FastAPI, db_session: Session) -> Callable[..., ScriptedLlmClient]:
        def use(*replies: Any) -> ScriptedLlmClient:
            client = ScriptedLlmClient(list(replies))
            test_app.dependency_overrides[get_opinion_worker] = lambda: (
                lambda run_id: opinion_service.work(
                    run_id,
                    session_factory=lambda: _Borrowed(db_session),  # type: ignore[arg-type,return-value]
                    client_factory=lambda: client,
                )
            )
            return client

        return use

    def test_the_opinion_is_stored_and_changes_no_result(
        self, api_client: TestClient, run_id: str, script: Callable[..., ScriptedLlmClient]
    ) -> None:
        path = f"{API}/test-runs/{run_id}"
        before = api_client.get(f"{path}/evaluations").json()
        assert api_client.get(f"{path}/opinion").json()["status"] == "none"

        script(_reply(details_match="fail"))
        asked = api_client.post(f"{path}/opinion")
        assert asked.status_code == 202, asked.text
        assert asked.json()["status"] == "reading"

        opinion = api_client.get(f"{path}/opinion").json()
        assert opinion["status"] == "done"
        assert [j["answer"] for j in opinion["judgements"]] == ["pass", "fail", "pass"]
        assert all(j["question"].endswith("?") for j in opinion["judgements"])
        assert api_client.get(f"{path}/evaluations").json() == before

    @pytest.mark.parametrize(
        ("replies", "words"),
        [
            ([Fail(LlmUnavailableError("down", retryable=False))], "Ollama is not running"),
            ([Fail(LlmTimeoutError("slow", retryable=False))], "too long"),
            ([Reply("nonsense"), Reply("nonsense")], "could use"),
        ],
    )
    def test_a_failure_says_what_to_do_and_can_be_retried(
        self,
        api_client: TestClient,
        run_id: str,
        script: Callable[..., ScriptedLlmClient],
        replies: list[Any],
        words: str,
    ) -> None:
        path = f"{API}/test-runs/{run_id}/opinion"
        script(*replies)
        api_client.post(path)
        failed = api_client.get(path).json()
        assert failed["status"] == "failed" and words in failed["problem"]
        assert failed["judgements"] == []
        script(_reply())
        assert api_client.post(path).status_code == 202
        assert api_client.get(path).json()["status"] == "done"

    def test_a_conversation_too_long_to_read_in_full_is_refused(
        self,
        api_client: TestClient,
        run_id: str,
        script: Callable[..., ScriptedLlmClient],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        client = script(_reply())
        monkeypatch.setattr(opinion_service, "MAX_CONVERSATION_BYTES", 50)
        refused = api_client.post(f"{API}/test-runs/{run_id}/opinion")
        assert refused.status_code == 409
        assert "too long" in refused.json()["error"]["message"]
        assert client.remaining == 1

    def test_only_one_conversation_is_read_at_a_time(
        self, api_client: TestClient, run_id: str, script: Callable[..., ScriptedLlmClient]
    ) -> None:
        client = script(_reply())
        with opinion_service._one_at_a_time:
            api_client.post(f"{API}/test-runs/{run_id}/opinion")
        assert (
            "another conversation"
            in api_client.get(f"{API}/test-runs/{run_id}/opinion").json()["problem"]
        )
        assert client.remaining == 1

    def test_a_second_request_waits_and_a_lost_one_becomes_a_failure(
        self,
        api_client: TestClient,
        test_app: FastAPI,
        run_id: str,
        db_session: Session,
    ) -> None:
        path = f"{API}/test-runs/{run_id}/opinion"
        test_app.dependency_overrides[get_opinion_worker] = lambda: lambda _run_id: None
        assert api_client.post(path).status_code == 202
        assert api_client.get(path).json()["status"] == "reading"
        assert api_client.post(path).status_code == 409

        run = db_session.get(RunModel, uuid.UUID(run_id))
        assert run is not None
        lost = {**run.run_metadata["ai_opinion"], "requested_at": "2026-01-01T00:00:00+00:00"}
        run.run_metadata = {**run.run_metadata, "ai_opinion": lost}
        db_session.flush()
        assert api_client.get(path).json()["status"] == "failed"
        assert api_client.post(path).status_code == 202


class TestSwitchedOff:
    def test_the_website_is_told_and_nothing_can_be_asked(
        self, api_client: TestClient, executor: _Executor, project: Project, bot_url: str
    ) -> None:
        bot = _connect(api_client, project, bot_url)
        run_id = _finish(api_client, _start(api_client, bot).json()["id"])["cases"][0]["run_id"]
        path = f"{API}/test-runs/{run_id}/opinion"
        assert api_client.get(path).json()["status"] == "off"
        assert api_client.post(path).status_code == 409

    @pytest.fixture
    def settings(self, settings: Settings) -> Settings:
        return settings.model_copy(update={"bot_http_allow_loopback": True})
