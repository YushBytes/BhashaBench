"""The practice bots, with a scripted model: separate chats, planted faults, failure."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.caller.llm.errors import LlmUnavailableError
from app.caller.llm.fake import Fail, Reply, ScriptedLlmClient
from practice_bots.app import create_app
from practice_bots.businesses import BUSINESSES, instructions


def test_the_broken_bot_differs_only_in_what_it_is_told() -> None:
    model = ScriptedLlmClient([Reply("Hello!"), Reply("Hi!"), Reply("Sure.")])
    client = TestClient(create_app(model))
    chat = client.post("/shop/chat", json={"message": "Hi"}).json()
    # The same chat id on the other bot is another chat.
    broken = client.post(
        "/shop-faulty/chat", json={"message": "Hey", "chat_id": chat["chat_id"]}
    ).json()
    again = client.post("/shop/chat", json={"message": "Help", "chat_id": chat["chat_id"]}).json()
    assert broken["chat_id"] != chat["chat_id"] == again["chat_id"]
    asked = [[m.content for m in request.messages] for request in model.requests]
    assert asked[0][0].startswith(instructions("shop", faulty=False))
    assert asked[1][0].startswith(instructions("shop", faulty=True))
    assert asked[1][1:] == ["Hey"]
    assert asked[2][1:] == ["Hi", "Hello!", "Help"]


@pytest.mark.parametrize("key", list(BUSINESSES))
def test_every_business_says_what_was_broken(key: str) -> None:
    assert BUSINESSES[key].faults
    assert instructions(key, faulty=True) != instructions(key, faulty=False)


def test_a_failure_is_not_answered_as_if_it_were_the_bot() -> None:
    model = ScriptedLlmClient([Fail(LlmUnavailableError("down", retryable=False))])
    client = TestClient(create_app(model))
    assert client.post("/clinic/chat", json={"message": "Hi"}).status_code == 503
    assert client.post("/bank/chat", json={"message": "Hi"}).status_code == 404
