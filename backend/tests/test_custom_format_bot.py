# ruff: noqa: F811 - the shared fixtures are imported by name, then used by name
"""Connecting a bot in its own message format, without changing the bot.

The end-to-end tests run against two practice bots on a real loopback socket
(`reference_bot/formats.py`), neither of which speaks BhashaBench's protocol,
and both of which refuse a connector that loses the conversation.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.outbound import OutboundPolicy
from app.models import BotIntegration, Project
from app.pipeline.bots.http_custom import CustomTextBotAdapter
from app.pipeline.bots.http_text import HttpBotConfig
from app.pipeline.bots.message_format import Conversation, FormatError, MessageFormat
from app.pipeline.errors import (
    BotAuthenticationError,
    BotProtocolError,
    BotTargetRefusedError,
    BotUnavailableError,
)
from reference_bot.app import BotConfig, create_app
from reference_bot.responder import load_path
from tests.socket_server import serve, unused_port
from tests.test_bot_tests import (  # noqa: F401 - pytest finds fixtures by name
    API,
    SCRIPT,
    TOKEN,
    _connect,
    _finish,
    _start,
    executor,
    project,
    settings,
)

CHAT: dict[str, Any] = {
    "example": {"message": "Hello", "conversation_id": "abc-123"},
    "message_path": ["message"],
    "reply_path": ["data", "reply"],
    "session_path": ["conversation_id"],
    "reply_session_path": ["data", "conversation_id"],
    "key_in": "header",
    "key_header": "X-API-Key",
}
MESSAGES: dict[str, Any] = {
    "example": {"messages": [{"role": "user", "content": "Hello"}]},
    "message_path": ["messages", 0, "content"],
    "reply_path": [0, "text"],
}
SIMPLE: dict[str, Any] = {
    "example": {"text": "Hello"},
    "message_path": ["text"],
    "reply_path": ["reply"],
}


def _format(base: dict[str, Any], **changes: Any) -> MessageFormat:
    return MessageFormat.model_validate({**base, **changes})


@pytest.fixture(scope="module")
def bots() -> Iterator[str]:
    with serve(create_app(BotConfig(token=TOKEN, script=load_path(str(SCRIPT))))) as url:
        yield url


class TestBuildingTheMessage:
    def test_the_rest_of_the_example_is_sent_unchanged(self) -> None:
        fmt = _format(SIMPLE, example={"text": "Hello", "channel": "web", "options": {"n": 1}})
        body = Conversation(fmt, "id").body("I need a doctor")
        assert body == {"text": "I need a doctor", "channel": "web", "options": {"n": 1}}
        assert fmt.example["text"] == "Hello"

    def test_our_conversation_id_is_sent_every_time_when_the_bot_makes_none(self) -> None:
        fmt = _format(CHAT, reply_session_path=None)
        talk = Conversation(fmt, "ours")
        assert talk.body("a")["conversation_id"] == "ours"
        talk.read("a", {"data": {"reply": "b"}})
        assert talk.body("c")["conversation_id"] == "ours"

    def test_the_bots_own_id_is_left_out_first_and_sent_back_after(self) -> None:
        talk = Conversation(_format(CHAT), "ours")
        assert "conversation_id" not in talk.body("a")
        talk.read("a", {"data": {"reply": "b", "conversation_id": 42}})
        assert talk.body("c")["conversation_id"] == 42
        # A later answer may leave the id out; the one we have still holds.
        talk.read("c", {"data": {"reply": "d"}})
        assert talk.body("e")["conversation_id"] == 42

    def test_a_first_answer_without_the_promised_id_is_an_error(self) -> None:
        with pytest.raises(FormatError, match=r"no conversation id at 'data\.conversation_id'"):
            Conversation(_format(CHAT), "ours").read("a", {"data": {"reply": "b"}})

    def test_a_list_of_messages_carries_the_whole_conversation(self) -> None:
        fmt = _format(
            MESSAGES,
            example={
                "messages": [
                    {"role": "system", "content": "Be kind"},
                    {"role": "user", "content": "Hi"},
                    {"role": "bot", "content": "Hello"},
                    {"role": "user", "content": "Help"},
                ]
            },
            message_path=["messages", 3, "content"],
        )
        talk = Conversation(fmt, "id")
        talk.read("one", [{"text": "two"}])
        assert talk.body("three")["messages"] == [
            {"role": "system", "content": "Be kind"},
            {"role": "user", "content": "one"},
            {"role": "bot", "content": "two"},
            {"role": "user", "content": "three"},
        ]


class TestReadingTheAnswer:
    @pytest.mark.parametrize(
        ("path", "answer", "expected"),
        [
            (["reply"], {"reply": "Hi"}, "Hi"),
            ([], "Hi", "Hi"),
            (["a", "b"], {"a": {"b": "Hi"}}, "Hi"),
            ([0, "text"], [{"text": "One."}, {"image": "x"}, {"text": "Two."}], "One.\nTwo."),
            ([0, "text"], [], ""),
            (["reply"], {"reply": None}, ""),
            (
                ["m", 1, "content"],
                {"m": [{"role": "user", "content": "a"}, {"role": "bot", "content": "b"},
                       {"role": "user", "content": "c"}, {"role": "bot", "content": "d"}]},
                "d",
            ),
        ],
    )  # fmt: skip
    def test_the_words_are_found(self, path: list[Any], answer: Any, expected: str) -> None:
        fmt = _format(SIMPLE, reply_path=path)
        assert Conversation(fmt, "id").read("x", answer) == expected

    @pytest.mark.parametrize(
        "answer", [{"error": "busy"}, {"reply": {"text": "Hi"}}, {"reply": 3}, "Hi", []]
    )
    def test_an_answer_without_them_is_an_error_not_silence(self, answer: Any) -> None:
        with pytest.raises(FormatError, match="no text at 'reply'"):
            Conversation(_format(SIMPLE), "id").read("x", answer)

    def test_parts_with_no_text_at_all_are_an_error(self) -> None:
        with pytest.raises(FormatError):
            Conversation(_format(MESSAGES), "id").read("x", [{"image": "a"}, {"image": "b"}])


class TestWhatIsRefused:
    @pytest.mark.parametrize(
        ("base", "changes", "reason"),
        [
            (SIMPLE, {"message_path": ["nope"]}, "message_path does not point"),
            (SIMPLE, {"example": {"text": 3}}, "message_path does not point"),
            (SIMPLE, {"example": {"text": "Hi", "api_key": "sk-1"}}, "contains a key"),
            (SIMPLE, {"example": {"text": "Hi", "a": [{"password": "x"}]}}, "contains a key"),
            (SIMPLE, {"example": {"text": "Hi\x00"}}, "null character"),
            (SIMPLE, {"example": {"text": "Hi", "n": float("nan")}}, "cannot carry"),
            (SIMPLE, {"example": {"text": "\ud800"}}, "cannot carry"),
            (SIMPLE, {"example": {"text": "x" * 17_000}}, "longer than"),
            (SIMPLE, {"session_path": ["text"]}, "cannot be the same field"),
            (SIMPLE, {"session_path": ["nope"]}, "session_path does not point"),
            (SIMPLE, {"reply_session_path": ["id"]}, "needs session_path"),
            (SIMPLE, {"key_in": "header"}, "key_header is needed"),
            (SIMPLE, {"key_header": "X-Key"}, "key_header is needed"),
            (SIMPLE, {"key_in": "header", "key_header": "Host"}, "not a header name"),
            (SIMPLE, {"key_in": "header", "key_header": "X Key\r\nA"}, "not a header name"),
        ],
    )
    def test_a_format_that_cannot_work(
        self, base: dict[str, Any], changes: dict[str, Any], reason: str
    ) -> None:
        assert reason in str(_format(base, **changes).problem())

    @pytest.mark.parametrize("fmt", [CHAT, MESSAGES, SIMPLE])
    def test_the_formats_used_here_are_fine(self, fmt: dict[str, Any]) -> None:
        assert _format(fmt).problem() is None

    def test_an_ordinary_setting_is_not_mistaken_for_a_key(self) -> None:
        example = {"text": "Hi", "max_tokens": "200", "keyword": "x", "api_key": ""}
        assert _format(SIMPLE, example=example).problem() is None


def _adapter(url: str, fmt: MessageFormat, *, token: str = TOKEN, **rest: Any) -> Any:
    policy = rest.pop("policy", OutboundPolicy.from_setting("127.0.0.1", allow_loopback=True))
    config = HttpBotConfig(
        base_url=url, token=SecretStr(token), policy=policy, timeout_seconds=5, backoff_seconds=0
    )
    return CustomTextBotAdapter(config, fmt)


def _talk(adapter: Any, *messages: str) -> list[str]:
    async def talk() -> list[str]:
        run = uuid.uuid4()
        session = await adapter.open_session(run_id=run, language="en-IN")
        return [
            (
                await adapter.send_text(m, session_id=session.session_id, run_id=run, turn_index=i)
            ).text
            for i, m in enumerate(messages)
        ]

    return asyncio.run(talk())


class _Fixed:
    """A bot that always gives one answer and remembers what it was sent."""

    def __init__(self, status: int, answer: Any) -> None:
        self.status, self.answer = status, answer
        self.requests: list[tuple[dict[str, str], Any]] = []

    def app(self) -> FastAPI:
        app = FastAPI()

        @app.post("/hook/")
        async def hook(request: Request) -> Response:
            self.requests.append((dict(request.headers), json.loads(await request.body())))
            if isinstance(self.answer, bytes):
                return Response(self.answer, self.status)
            return JSONResponse(self.answer, self.status)

        return app


class TestOverARealSocket:
    @pytest.mark.parametrize(("path", "fmt"), [("/chat", CHAT), ("/messages", MESSAGES)])
    def test_a_conversation_with_each_practice_bot(
        self, bots: str, path: str, fmt: dict[str, Any]
    ) -> None:
        replies = _talk(
            _adapter(bots + path, _format(fmt)), "I want an appointment", "It is Rahul Sharma."
        )
        assert replies[0].replace("\n", " ") == "Sure. May I have your name?"
        assert replies[1] == "What date and time would you like?"

    def test_a_wrong_key_is_an_authentication_error(self, bots: str) -> None:
        with pytest.raises(BotAuthenticationError):
            _talk(_adapter(f"{bots}/chat", _format(CHAT), token="wrong"), "Hello")

    def test_a_bot_without_a_key_is_sent_none(self) -> None:
        bot = _Fixed(200, {"reply": "Hi"})
        with serve(bot.app()) as url:
            fmt = _format(SIMPLE, key_in="none")
            assert _talk(_adapter(f"{url}/hook/", fmt, token=""), "Hello") == ["Hi"]
        headers, body = bot.requests[0]
        assert "authorization" not in headers
        assert body == {"text": "Hello"}

    def test_a_failed_message_is_not_sent_twice(self) -> None:
        bot = _Fixed(503, {"detail": "busy"})
        with serve(bot.app()) as url, pytest.raises(BotUnavailableError, match="busy"):
            _talk(_adapter(f"{url}/hook/", _format(SIMPLE)), "Hello")
        assert len(bot.requests) == 1

    @pytest.mark.parametrize("answer", [b"<html>hello</html>", {"other": "Hi"}])
    def test_an_answer_in_another_shape_breaks_the_format(self, answer: Any) -> None:
        with serve(_Fixed(200, answer).app()) as url, pytest.raises(BotProtocolError):
            _talk(_adapter(f"{url}/hook/", _format(SIMPLE)), "Hello")

    def test_a_key_the_bot_echoes_is_not_repeated(self) -> None:
        key = "plain-looking-value"
        with (
            serve(_Fixed(400, {"seen": f"got {key} from you"}).app()) as url,
            pytest.raises(BotProtocolError) as caught,
        ):
            _talk(_adapter(f"{url}/hook/", _format(SIMPLE), token=key), "Hello")
        assert "from you" in str(caught.value)
        assert key not in str(caught.value)

    def test_a_private_address_is_refused_like_any_other_bot(self) -> None:
        policy = OutboundPolicy.from_setting("127.0.0.1")
        with pytest.raises(BotTargetRefusedError):
            _adapter(f"http://127.0.0.1:{unused_port()}/", _format(SIMPLE), policy=policy)


class TestConnectingOne:
    @pytest.mark.parametrize(("path", "fmt"), [("/chat", CHAT), ("/messages", MESSAGES)])
    def test_an_unchanged_bot_is_checked_and_fully_tested(
        self,
        api_client: TestClient,
        project: Project,
        bots: str,
        executor: Any,
        path: str,
        fmt: dict[str, Any],
    ) -> None:
        bot = _connect(api_client, project, bots + path, protocol="custom", message_format=fmt)
        checked = api_client.post(f"{API}/bot-integrations/{bot}/check").json()
        assert checked["ok"] is True, checked
        last = checked["integration"]["last_check"]
        assert last["protocol"] == "custom"
        assert last["detail"]["reply"].startswith("Sorry, I did not understand.")
        assert last["verified"]["session_lifecycle"] is None

        started = _start(api_client, bot, "en-IN", "hi-IN")
        assert started.status_code == 202, started.text
        result = _finish(api_client, started.json()["id"])
        # The same script gives the same result as it does in our own format.
        assert (result["passed"], result["failed"], result["unjudged"]) == (8, 2, 0)

    def test_a_wrong_reply_field_stops_the_test_with_a_reason(
        self,
        api_client: TestClient,
        project: Project,
        bots: str,
        executor: Any,
    ) -> None:
        fmt = {**CHAT, "reply_path": ["answer"]}
        bot = _connect(api_client, project, f"{bots}/chat", protocol="custom", message_format=fmt)
        checked = api_client.post(f"{API}/bot-integrations/{bot}/check").json()
        assert checked["ok"] is False
        assert "no text at 'answer'" in checked["integration"]["last_check"]["message"]
        assert "not in the format" in _start(api_client, bot).text
        assert executor.executed == []

    def test_changing_the_format_needs_a_new_check(
        self,
        api_client: TestClient,
        project: Project,
        bots: str,
    ) -> None:
        bot = _connect(api_client, project, f"{bots}/chat", protocol="custom", message_format=CHAT)
        api_client.post(f"{API}/bot-integrations/{bot}/check")
        url = f"{API}/bot-integrations/{bot}"
        same = api_client.patch(url, json={"protocol": "custom", "message_format": CHAT}).json()
        assert same["check_status"] == "connected"
        moved = api_client.patch(
            url, json={"url": f"{bots}/messages", "message_format": MESSAGES}
        ).json()
        assert moved["check_status"] == "unverified"
        assert moved["message_format"]["reply_path"] == [0, "text"]
        assert api_client.post(f"{url}/check").json()["ok"] is True

    def test_a_bot_can_move_between_our_format_and_its_own(
        self,
        api_client: TestClient,
        project: Project,
        bots: str,
    ) -> None:
        bot = _connect(api_client, project, bots)
        url = f"{API}/bot-integrations/{bot}"
        assert api_client.patch(url, json={"protocol": "custom"}).status_code == 422
        own = api_client.patch(
            url, json={"protocol": "custom", "url": f"{bots}/chat", "message_format": CHAT}
        )
        assert own.json()["protocol"] == "custom", own.text
        back = api_client.patch(url, json={"protocol": "http", "url": bots}).json()
        assert (back["protocol"], back["message_format"]) == ("http", None)
        assert api_client.post(f"{url}/check").json()["ok"] is True

    def test_a_bot_that_stops_using_a_key_no_longer_has_one_stored(
        self,
        api_client: TestClient,
        project: Project,
    ) -> None:
        bot = _connect(
            api_client, project, "https://bot.example.com/a", protocol="custom",
            message_format=SIMPLE,
        )  # fmt: skip
        url = f"{API}/bot-integrations/{bot}"
        keyless = {**SIMPLE, "key_in": "none"}
        assert (
            api_client.patch(url, json={"message_format": keyless}).json()["credential_hint"] == ""
        )
        refused = api_client.patch(url, json={"message_format": SIMPLE})
        assert refused.status_code == 422
        assert "key is missing" in refused.text

    @pytest.mark.parametrize(
        ("changes", "reason"),
        [
            ({"message_format": None}, "message_format is needed"),
            ({"protocol": "http"}, "only then"),
            ({"token": ""}, "key is missing"),
            ({"token": "two words"}, "contains a space"),
            ({"token": "ключ"}, "plain characters"),
            ({"url": "wss://bot.example.com"}, "must start with https"),
            ({"url": "https://bot.example.com/?api_key=abc"}, "carries a key"),
            ({"message_format": {**SIMPLE, "key_in": "none"}}, "have no key"),
        ],
    )
    def test_details_that_cannot_work_are_refused(
        self,
        api_client: TestClient,
        project: Project,
        changes: dict[str, Any],
        reason: str,
    ) -> None:
        body = {
            "name": "Own", "protocol": "custom", "url": "https://bot.example.com/chat",
            "token": "k3y", "message_format": SIMPLE, **changes,
        }  # fmt: skip
        response = api_client.post(f"{API}/projects/{project.id}/bot-integrations", json=body)
        assert response.status_code == 422, response.text
        assert reason in response.text

    @pytest.mark.parametrize("example", [{"text": "Hi", "api_key": "sk-hidden"}, "sk-hidden"])
    def test_a_key_pasted_into_the_example_is_not_echoed(
        self,
        api_client: TestClient,
        project: Project,
        example: Any,
    ) -> None:
        body = {
            "name": "Own", "protocol": "custom", "url": "https://bot.example.com/chat",
            "token": "k3y", "message_format": {**SIMPLE, "example": example},
        }  # fmt: skip
        response = api_client.post(f"{API}/projects/{project.id}/bot-integrations", json=body)
        assert response.status_code == 422
        assert "sk-hidden" not in response.text

    def test_the_database_refuses_a_custom_bot_without_a_format(
        self,
        api_client: TestClient,
        project: Project,
        db_session: Session,
    ) -> None:
        bot = _connect(
            api_client, project, "https://bot.example.com/a", protocol="custom",
            message_format=SIMPLE,
        )  # fmt: skip
        row = db_session.get(BotIntegration, uuid.UUID(bot))
        assert row is not None
        row.message_format = None
        with (
            pytest.raises(IntegrityError, match="message_format_if_custom"),
            db_session.no_autoflush,
        ):
            db_session.flush()
        db_session.rollback()
