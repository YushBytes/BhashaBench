# ruff: noqa: F811 - the shared fixtures are imported by name, then used by name
"""Finding out how a bot takes messages, and saying plainly why it cannot be reached.

Each bot here runs on a real loopback socket and is written the way a stranger
would write it: none knows BhashaBench, and each refuses what it cannot read.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.testclient import TestClient
from pydantic import BaseModel, SecretStr

from app.core.outbound import OutboundPolicy
from app.models import Project
from app.pipeline.bots.detect import MAX_MESSAGES, Detection, detect
from app.pipeline.bots.http_text import HttpBotConfig
from tests.socket_server import serve
from tests.test_bot_tests import API, project, settings  # noqa: F401 - fixtures by name

LOCAL = OutboundPolicy.from_setting("127.0.0.1", allow_loopback=True)
Answer = Callable[[dict[str, Any], dict[str, str]], Any]


class _Question(BaseModel):
    question: str


class _Bot:
    def __init__(self, answer: Answer) -> None:
        self._answer, self.asked = answer, []  # type: ignore[var-annotated]

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.post("/chat")
        async def chat(request: Request) -> Response:
            body = json.loads(await request.body())
            self.asked.append(body)
            given = self._answer(body, dict(request.headers))
            return given if isinstance(given, Response) else JSONResponse(given)

        return app


def _no(status: int, text: str) -> JSONResponse:
    return JSONResponse({"error": text}, status)


def _find(app: FastAPI, *, path: str = "/chat", token: str = "") -> Detection:
    with serve(app) as url:
        return asyncio.run(
            detect(
                HttpBotConfig(
                    base_url=url + path, token=SecretStr(token), policy=LOCAL, timeout_seconds=5
                )
            )
        )


class TestTheCommonFormats:
    def test_the_field_the_bot_asks_for_is_tried_next(self) -> None:
        app = FastAPI()

        @app.post("/chat")
        def chat(body: _Question) -> dict[str, str]:
            return {"answer": "Hi, how can I help?"}

        found = _find(app)
        assert (found.outcome, found.example) == ("connected", {"question": "Hello"})
        assert found.reply == {"answer": "Hi, how can I help?"}
        assert found.key_in == "none"

    def test_a_list_of_messages(self) -> None:
        def answer(body: dict[str, Any], _: Any) -> Any:
            said = body.get("messages")
            return {"reply": "Hi"} if isinstance(said, list) else _no(400, "bad request")

        found = _find(_Bot(answer).app())
        assert found.example == {"messages": [{"role": "user", "content": "Hello"}]}

    def test_the_bots_own_conversation_id_is_sent_back(self) -> None:
        def answer(body: dict[str, Any], _: Any) -> Any:
            if "message" not in body:
                return _no(422, "message is required")
            return {"data": {"text": "Hi", "chat_id": "c-1"}}

        assert _find(_Bot(answer).app()).example == {"message": "Hello", "chat_id": "abc123"}

    def test_a_bot_that_needs_a_conversation_id_first_gets_one(self) -> None:
        def answer(body: dict[str, Any], _: Any) -> Any:
            missing = next((f for f in ("text", "session_id") if f not in body), None)
            return _no(400, f"missing field: {missing}") if missing else {"reply": "Hi"}

        example = _find(_Bot(answer).app()).example
        assert example is not None and set(example) == {"text", "session_id"}


class TestTheKey:
    def test_it_is_found_in_another_header(self) -> None:
        def answer(body: dict[str, Any], headers: dict[str, str]) -> Any:
            if headers.get("x-api-key") != "k1":
                return _no(401, "no key")
            return {"reply": "Hi"} if "message" in body else _no(400, "message")

        found = _find(_Bot(answer).app(), token="k1")
        assert (found.key_in, found.key_header) == ("header", "X-API-Key")

    def test_a_refused_key_is_said_and_never_repeated(self) -> None:
        bot = _Bot(lambda _, headers: _no(401, f"bad {headers.get('authorization', '')}"))
        found = _find(bot.app(), token="my-plain-key")
        assert found.outcome == "authentication_failed"
        assert found.example is None
        assert "my-plain-key" not in found.message


class TestWhatIsNotGuessed:
    def test_a_bot_that_answers_an_empty_message_shows_nothing(self) -> None:
        bot = _Bot(lambda *_: {"reply": "Hello! Ask me anything."})
        assert _find(bot.app()).outcome == "unknown_format"
        assert bot.asked == [{}]

    def test_an_uncommon_format_is_asked_for_within_the_limit(self) -> None:
        bot = _Bot(lambda *_: _no(400, "utterance_xml with a session_id is required"))
        found = _find(bot.app())
        assert found.outcome == "unknown_format"
        assert "utterance_xml" in found.message
        assert len(bot.asked) <= MAX_MESSAGES

    def test_a_refusal_sent_as_200_is_not_an_answer(self) -> None:
        bot = _Bot(lambda *_: {"error": "unknown request"})
        assert _find(bot.app()).outcome == "unknown_format"


class TestALinkThatIsNotABot:
    @pytest.mark.parametrize("status", [200, 403, 404])
    def test_a_large_web_page_is_called_a_web_page(self, status: int) -> None:
        """The first link tried in the owner's own testing was a web page over 64 KB,
        and was reported as "the response exceeded 65536 bytes"."""
        page = "<html>" + "x" * 200_000
        bot = _Bot(lambda *_: Response(page, status, media_type="text/html"))
        found = _find(bot.app())
        assert found.outcome == "not_a_bot"
        assert "web page" in found.message and "65536" not in found.message

    def test_a_large_answer_that_is_not_a_page_still_hits_the_limit(self) -> None:
        bot = _Bot(lambda *_: {"reply": "x" * 70_000})
        found = _find(bot.app())
        assert found.outcome == "protocol_error" and "65536" in found.message

    def test_a_wrong_path(self) -> None:
        assert _find(FastAPI(), path="/nothing-here").outcome == "not_a_bot"


class TestThroughTheApi:
    def _detect(self, client: TestClient, project: Project, url: str) -> Any:
        return client.post(
            f"{API}/projects/{project.id}/bot-integrations/detect", json={"url": url}
        )

    def test_it_saves_nothing(self, api_client: TestClient, project: Project) -> None:
        bot = _Bot(lambda body, _: {"reply": "Hi"} if "message" in body else _no(400, "message"))
        with serve(bot.app()) as url:
            found = self._detect(api_client, project, url + "/chat").json()
        assert found["example"] == {"message": "Hello"} and found["reply"] == {"reply": "Hi"}
        assert api_client.get(f"{API}/projects/{project.id}/bot-integrations").json() == []

    def test_a_name_nobody_has_is_not_called_a_refusal(
        self, api_client: TestClient, project: Project
    ) -> None:
        found = self._detect(api_client, project, "http://no-such-bot.invalid:8099/chat").json()
        assert found["outcome"] == "host_not_found"
        assert "https" not in found["message"]

    def test_the_outbound_guard_still_decides(
        self, api_client: TestClient, project: Project
    ) -> None:
        found = self._detect(api_client, project, "http://169.254.169.254/chat").json()
        assert found["outcome"] == "target_refused"
