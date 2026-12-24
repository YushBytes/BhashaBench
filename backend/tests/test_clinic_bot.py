"""The demo clinic bot, with a scripted model: memory, failure, and its page."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.caller.llm.errors import LlmUnavailableError
from app.caller.llm.fake import Fail, Reply, ScriptedLlmClient
from clinic_bot.app import create_app


def test_it_remembers_one_chat_and_never_mixes_two() -> None:
    model = ScriptedLlmClient([Reply("Your name?"), Reply("What time?"), Reply("Hello!")])
    client = TestClient(create_app(model))
    first = client.post("/chat", json={"message": "I need a doctor"}).json()
    assert first["answer"] == "Your name?"
    second = client.post("/chat", json={"message": "Rahul", "chat_id": first["chat_id"]}).json()
    assert second["chat_id"] == first["chat_id"]
    assert [m.content for m in model.requests[1].messages[1:]] == [
        "I need a doctor",
        "Your name?",
        "Rahul",
    ]
    other = client.post("/chat", json={"message": "Hi", "chat_id": "someone-elses"}).json()
    assert other["chat_id"] not in ("someone-elses", first["chat_id"])
    assert [m.content for m in model.requests[2].messages[1:]] == ["Hi"]


def test_a_failed_reply_is_a_503_and_is_not_remembered() -> None:
    model = ScriptedLlmClient(
        [Reply("Hello!"), Fail(LlmUnavailableError("down", retryable=False)), Reply("Sure.")]
    )
    client = TestClient(create_app(model))
    chat_id = client.post("/chat", json={"message": "Hi"}).json()["chat_id"]
    body = {"message": "Book it", "chat_id": chat_id}
    assert client.post("/chat", json=body).status_code == 503
    assert client.post("/chat", json=body).status_code == 200
    assert [m.content for m in model.requests[2].messages[1:]] == ["Hi", "Hello!", "Book it"]


def test_the_page_says_it_is_a_demo() -> None:
    page = TestClient(create_app(ScriptedLlmClient([]))).get("/")
    assert page.status_code == 200
    assert "The clinic is not real" in page.text
