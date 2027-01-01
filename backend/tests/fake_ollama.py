"""A stand-in for Ollama on this machine, so tests drive the real client.

It answers by what it is asked for (the response schema), never by guessing:
each part can be replaced by a test.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODEL = "fake-model"

PROFILE = {
    "purpose": "Books appointments for a dental clinic.",
    "tasks": [{"name": "book an appointment", "needs": ["name", "phone number", "day", "time"]}],
    "facts": [{"question": "How much does a check-up cost?", "answer": "500 rupees"}],
    "rules": ["Appointments can only be cancelled 2 hours before."],
    "never": ["give medical advice"],
}
DESCRIPTION = (
    "This bot books appointments for our dental clinic. It asks for the name, phone number, day "
    "and time. A check-up costs 500 rupees. Appointments can only be cancelled 2 hours before. "
    "It must never give medical advice."
)


class FakeOllama:
    def __init__(self) -> None:
        self.asked: list[dict[str, Any]] = []
        self.status = 200
        self.profile: Any = PROFILE
        self.customer: Callable[[str], dict[str, str]] = lambda prompt: (
            {"message": "Hello, I want to book an appointment tomorrow at 10 AM.",
             "status": "continue"}
            if "Nobody has written yet" in prompt
            else {"message": "Thank you, bye.", "status": "done"}
        )  # fmt: skip
        self.verdict: Callable[[str], dict[str, Any]] = _reads_literally
        self.leak: Callable[[str], int] = lambda prompt: 0
        """The number of the sentence that gives something away."""
        self.claim: Callable[[str], dict[str, str]] = _last_words
        self.situation: Callable[[int, str], dict[str, str]] = lambda n, brief: {
            "title": f"Customer number {_letters(n)}",
            "situation": f"You want help because of reason {_letters(n)} at {_letters(n * 7)}.",
        }
        self._written = 0

    def answer(self, body: dict[str, Any]) -> Any:
        wanted = set(body["format"]["properties"])
        prompt = body["messages"][-1]["content"]
        if "purpose" in wanted:
            return self.profile
        if "tests" in wanted:
            briefs = re.findall(r"^\d+\. (.*)$", prompt.split("Already written")[0], re.MULTILINE)
            out = []
            for brief in briefs:
                self._written += 1
                out.append(self.situation(self._written, brief))
            return {"tests": out}
        if "breaks" in wanted:
            number = self.leak(prompt)
            return {"told": "?", "sentence": number, "breaks": "yes" if number else "no"}
        if "words" in wanted:
            return self.claim(prompt)
        if "status" in wanted:
            return self.customer(prompt)
        return self.verdict(prompt)


def _letters(n: int) -> str:
    return "".join(chr(97 + (n * p) % 26) for p in (1, 3, 5, 7, 11))


def _last_words(prompt: str) -> dict[str, str]:
    """Whatever the bot said last, copied as its answer to anything."""
    said = re.findall(r"^\[\d+\] BOT: (.*)$", prompt, re.MULTILINE)
    return {"words": said[-1], "about": "everyone"}


def _reads_literally(prompt: str) -> dict[str, Any]:
    """Yes when the bot wrote the word DONE, no otherwise."""
    lines = re.findall(r"^\[(\d+)\] BOT: (.*)$", prompt, re.MULTILINE)
    for number, text in lines:
        if "DONE" in text:
            return {"reason": "The bot wrote DONE.", "proof": int(number), "answer": "yes"}
    return {"reason": "The bot did not.", "proof": 0, "answer": "no"}


@contextmanager
def fake_ollama() -> Iterator[tuple[FakeOllama, str]]:
    fake = FakeOllama()

    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: Any) -> None:
            data = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:
            self._send(200, {"models": [{"name": MODEL}]})

        def do_POST(self) -> None:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            fake.asked.append(body)
            if fake.status != 200:
                self._send(fake.status, {"error": "switched off by the test"})
                return
            self._send(
                200,
                {"model": MODEL, "message": {"content": json.dumps(fake.answer(body))}},
            )

        def log_message(self, *args: Any) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield fake, f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
